"""双频数据 Feed：日线指标 + 分钟线回测。

日线加载全历史（用于预热月/周/日均线），计算指标后向前平移一天，
再按日期挂载到分钟 bar 上。分钟线会复用当日的日线复权因子，
使分钟 close 与日线 MA 处于同一复权空间。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator, Optional

import pandas as pd

from common.models import Bar
from .data_feed import ParquetDataSource
from .indicators import attach_indicators, MA_PERIODS


# 均线周期集合
_DAILY_MA_KEYS = [f"ma{p}_daily" for p in MA_PERIODS]
_WEEKLY_MA_KEYS = [f"ma{p}_weekly" for p in MA_PERIODS]
_MONTHLY_MA_KEYS = [f"ma{p}_monthly" for p in MA_PERIODS]
_MACD_DAILY_KEYS = ["macd_dif_daily", "macd_dea_daily", "macd_macd_daily"]
_MACD_WEEKLY_KEYS = ["macd_dif_weekly", "macd_dea_weekly", "macd_macd_weekly"]
_MACD_MONTHLY_KEYS = ["macd_dif_monthly", "macd_dea_monthly", "macd_macd_monthly"]

_INDICATOR_KEYS = (
    _DAILY_MA_KEYS
    + _WEEKLY_MA_KEYS
    + _MONTHLY_MA_KEYS
    + _MACD_DAILY_KEYS
    + _MACD_WEEKLY_KEYS
    + _MACD_MONTHLY_KEYS
)


class DualDataFeed:
    """为单只标的加载日线（全历史）和分钟线（回测窗口），并对齐指标。"""

    def __init__(
        self,
        daily_root: str,
        minute_root: str,
    ):
        self.daily_source = ParquetDataSource(daily_root, freq="daily")
        self.minute_source = ParquetDataSource(minute_root, freq="minute")
        self.symbol: Optional[str] = None
        self._minute_df: Optional[pd.DataFrame] = None

    def load_symbol(
        self,
        symbol: str,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ):
        """加载标的：日线从最早可用数据预热，分钟线限定在回测窗口。"""
        self.symbol = symbol

        # 日线：加载全部可用历史到 end，确保 60 月均线可预热
        daily_df = self.daily_source.load(symbol, start=None, end=end)
        if daily_df.empty:
            raise ValueError(f"{symbol} 无日线数据")

        daily_df = attach_indicators(daily_df, time_col="trade_date")

        # 计算 5 日涨跌幅（用于入场），并前移到“昨日”视角
        daily_df["return_5d"] = (daily_df["close"] / daily_df["close"].shift(5) - 1) * 100

        # 所有指标前移一天：分钟 bar 用昨日收盘后计算出的指标
        for key in _INDICATOR_KEYS + ["return_5d"]:
            if key in daily_df.columns:
                daily_df[f"prev_{key}"] = daily_df[key].shift(1)

        # 建立日期 -> 指标/复权因子 的映射
        daily_df["date"] = daily_df["trade_date"].dt.date
        self._daily_lookup = daily_df.set_index("date")
        self.daily_df = daily_df

        # 分钟线：限定回测窗口
        minute_df = self.minute_source.load(symbol, start=start, end=end)
        if minute_df.empty:
            raise ValueError(f"{symbol} 在 {start}~{end} 无分钟数据")

        # 把日线复权因子挂到分钟 bar 上
        minute_df["date"] = pd.to_datetime(minute_df["trade_time"]).dt.date
        date_to_factor = self._daily_lookup["adj_factor"].to_dict()
        latest_factor = daily_df["adj_factor"].iloc[-1]
        minute_df["adj_factor"] = minute_df["date"].map(date_to_factor)

        # 前复权分钟价格，与日线 MA 同处一个复权空间
        valid = minute_df["adj_factor"].notna() & (minute_df["adj_factor"] != 0)
        fwd_factor = minute_df.loc[valid, "adj_factor"] / latest_factor
        for col in ("open", "high", "low", "close"):
            minute_df[f"raw_{col}"] = minute_df[col]
            minute_df.loc[valid, col] = minute_df.loc[valid, col] * fwd_factor

        # 日线 pre_close 用于涨跌停判断
        date_to_pre_close = self._daily_lookup["raw_pre_close"].to_dict()
        minute_df["raw_pre_close"] = minute_df["date"].map(date_to_pre_close)

        self._minute_df = minute_df.sort_values("trade_time").reset_index(drop=True)

    def __iter__(self) -> Iterator[dict[str, Optional[Bar]]]:
        """按分钟逐根输出 {symbol: Bar}。"""
        if self._minute_df is None or self.symbol is None:
            raise RuntimeError("请先调用 load_symbol")

        symbol = self.symbol
        for _, r in self._minute_df.iterrows():
            bar = self._row_to_bar(symbol, r)
            yield {symbol: bar}

    def _row_to_bar(self, symbol: str, r: pd.Series) -> Bar:
        date = r["date"]
        daily_row = self._daily_lookup.loc[date] if date in self._daily_lookup.index else None

        indicators: dict[str, float] = {}
        if daily_row is not None:
            for key in _INDICATOR_KEYS:
                prev_key = f"prev_{key}"
                if prev_key in daily_row and pd.notna(daily_row[prev_key]):
                    indicators[key] = float(daily_row[prev_key])
            if "prev_return_5d" in daily_row and pd.notna(daily_row["prev_return_5d"]):
                indicators["return_5d"] = float(daily_row["prev_return_5d"])

        def _float(col: str, default=None):
            if col in r and pd.notna(r[col]):
                return float(r[col])
            return default

        return Bar(
            symbol=symbol,
            timestamp=r["trade_time"],
            open=_float("open", 0.0),
            high=_float("high", 0.0),
            low=_float("low", 0.0),
            close=_float("close", 0.0),
            volume=_float("vol", 0.0),
            amount=_float("amount", 0.0),
            pre_close=None,
            raw_open=_float("raw_open"),
            raw_high=_float("raw_high"),
            raw_low=_float("raw_low"),
            raw_close=_float("raw_close"),
            raw_pre_close=_float("raw_pre_close"),
            adj_factor=_float("adj_factor"),
            indicators=indicators,
        )
