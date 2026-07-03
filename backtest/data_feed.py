"""数据读取与对齐。"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

import pandas as pd

from common.models import Bar
from .indicators import attach_indicators, MA_PERIODS, MACD_PARAMS


class ParquetDataSource:
    """从外部 parquet 目录读取日线或分钟线数据。"""

    def __init__(self, root_path: str, freq: str = "daily"):
        """
        Args:
            root_path: parquet 文件根目录，例如 D:/D/个股监测开发及数据存储/date_data
            freq: 'daily' 或 'minute'
        """
        self.root = Path(root_path)
        self.freq = freq.lower()
        if self.freq not in ("daily", "minute"):
            raise ValueError("freq 必须是 'daily' 或 'minute'")

    def list_symbols(self) -> list[str]:
        """列出所有股票代码，如 ['000001.SZ', '000528.SZ']。"""
        symbols = []
        for f in self.root.glob("*.parquet"):
            code = f.stem.split("_")[0]
            # 日线/分钟数据文件命名是 000001_平安银行，后缀需要补 .SZ/.SH
            # 这里统一按 .SZ 处理；如有沪市数据可后续扩展映射
            symbols.append(f"{code}.SZ")
        return sorted(set(symbols))

    def load(
        self,
        symbol: str,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> pd.DataFrame:
        """读取单个股票的 parquet 数据。"""
        code = symbol.split(".")[0]
        files = list(self.root.glob(f"{code}_*.parquet"))
        if not files:
            raise FileNotFoundError(f"找不到 {symbol} 的数据文件")

        df = pd.read_parquet(files[0])

        if self.freq == "daily":
            time_col = "trade_date"
            df[time_col] = pd.to_datetime(df[time_col], format="%Y%m%d")
        else:
            time_col = "trade_time"
            df[time_col] = pd.to_datetime(df[time_col])

        df = df.sort_values(time_col)
        df["symbol"] = symbol

        # 若存在 adj_factor，则计算前复权价用于信号计算，同时保留真实价用于撮合
        if "adj_factor" in df.columns and not df.empty:
            latest_factor = df["adj_factor"].iloc[-1]
            if pd.notna(latest_factor) and latest_factor != 0:
                fwd_factor = df["adj_factor"] / latest_factor
                # 保留真实价格
                for col in ("open", "high", "low", "close"):
                    df[f"raw_{col}"] = df[col]
                if "pre_close" in df.columns:
                    df["raw_pre_close"] = df["pre_close"]
                # 前复权：raw * adj_factor(old) / adj_factor(new)
                for col in ("open", "high", "low", "close"):
                    df[col] = df[col] * fwd_factor
                if "pre_close" in df.columns:
                    df["pre_close"] = df["pre_close"] * fwd_factor

        if start:
            df = df[df[time_col] >= start]
        if end:
            df = df[df[time_col] <= end]

        return df.reset_index(drop=True)


class DataFeed:
    """多品种数据 Feed，按时间对齐输出 Bar。"""

    def __init__(self, source: ParquetDataSource):
        self.source = source
        self._data: dict[str, pd.DataFrame] = {}
        self._iterators: dict[str, Iterator[Bar]] = {}

    def add_symbol(self, symbol: str, start: Optional[datetime] = None, end: Optional[datetime] = None):
        df = self.source.load(symbol, start, end)
        if self.source.freq == "daily":
            df = attach_indicators(df, time_col="trade_date")
        self._data[symbol] = df

    def add_symbols(self, symbols: list[str], start: Optional[datetime] = None, end: Optional[datetime] = None):
        for s in symbols:
            self.add_symbol(s, start, end)

    def __iter__(self) -> Iterator[dict[str, Optional[Bar]]]:
        """按时间戳逐根输出每个 symbol 的当前 Bar。"""
        # 合并所有 bar 到一个列表，按时间排序
        rows = []
        for symbol, df in self._data.items():
            time_col = "trade_date" if self.source.freq == "daily" else "trade_time"
            for _, r in df.iterrows():
                rows.append((r[time_col], symbol, r))

        rows.sort(key=lambda x: x[0])

        current_bars: dict[str, Optional[Bar]] = {}
        current_ts: Optional[datetime] = None

        for ts, symbol, r in rows:
            if current_ts != ts:
                if current_ts is not None:
                    yield current_bars
                current_ts = ts
                current_bars = {s: None for s in self._data}

            bar = self._row_to_bar(symbol, r)
            current_bars[symbol] = bar

        if current_ts is not None:
            yield current_bars

    def _row_to_bar(self, symbol: str, r: pd.Series) -> Bar:
        is_daily = self.source.freq == "daily"
        time_col = "trade_date" if is_daily else "trade_time"

        def _float(col: str, default=None):
            if col in r and pd.notna(r[col]):
                return float(r[col])
            return default

        pre_close = _float("pre_close") if is_daily else None
        raw_pre_close = _float("raw_pre_close") if is_daily else None

        # 挂载预计算指标到 bar.indicators
        indicators: dict[str, float] = {}
        if is_daily:
            for p in MA_PERIODS:
                for suffix in ("daily", "weekly", "monthly"):
                    key = f"ma{p}_{suffix}"
                    val = _float(key)
                    if val is not None:
                        indicators[key] = val
            for suffix in ("daily", "weekly", "monthly"):
                for key in (f"macd_dif_{suffix}", f"macd_dea_{suffix}", f"macd_macd_{suffix}"):
                    val = _float(key)
                    if val is not None:
                        indicators[key] = val

        return Bar(
            symbol=symbol,
            timestamp=r[time_col],
            open=_float("open", 0.0),
            high=_float("high", 0.0),
            low=_float("low", 0.0),
            close=_float("close", 0.0),
            volume=_float("vol", 0.0),
            amount=_float("amount", 0.0),
            pre_close=pre_close,
            raw_open=_float("raw_open"),
            raw_high=_float("raw_high"),
            raw_low=_float("raw_low"),
            raw_close=_float("raw_close"),
            raw_pre_close=raw_pre_close,
            adj_factor=_float("adj_factor"),
            indicators=indicators,
        )
