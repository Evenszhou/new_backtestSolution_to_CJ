"""技术指标计算：日/周/月多周期 MA、MACD。

为每日 bar 预计算 5/10/20/30/60 周期的日/周/月均线，
以及 (6,13,5) 参数下的日/周/月 MACD，并以字典形式挂载到 Bar.indicators。
"""
from __future__ import annotations

from typing import List

import pandas as pd


MA_PERIODS: List[int] = [5, 10, 20, 30, 60]
MACD_PARAMS = (6, 13, 5)  # fast, slow, signal


def compute_ma(close: pd.Series, period: int) -> pd.Series:
    """简单移动均线。"""
    return close.rolling(window=period, min_periods=period).mean()


def compute_macd(close: pd.Series, fast: int = 6, slow: int = 13, signal: int = 5) -> pd.DataFrame:
    """MACD 指标：dif / dea / macd。"""
    ema_fast = close.ewm(span=fast, adjust=False, min_periods=fast).mean()
    ema_slow = close.ewm(span=slow, adjust=False, min_periods=slow).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=signal, adjust=False, min_periods=signal).mean()
    macd = 2 * (dif - dea)
    return pd.DataFrame({"dif": dif, "dea": dea, "macd": macd})


def _resample_period_bars(df: pd.DataFrame, time_col: str, freq: str) -> pd.DataFrame:
    """将日线 resample 为周线/月线，返回以最后一个交易日为索引的 K 线。"""
    if freq == "weekly":
        period = df[time_col].dt.to_period("W-FRI")
    elif freq == "monthly":
        period = df[time_col].dt.to_period("M")
    else:
        raise ValueError(f"不支持的周期: {freq}")

    grouped = df.groupby(period)
    bars = pd.DataFrame(
        {
            "timestamp": grouped[time_col].last(),
            "open": grouped["open"].first(),
            "high": grouped["high"].max(),
            "low": grouped["low"].min(),
            "close": grouped["close"].last(),
            "vol": grouped["vol"].sum(),
            "amount": grouped["amount"].sum(),
        }
    )
    bars = bars.set_index("timestamp").sort_index()
    return bars


def _map_to_daily(daily_index: pd.DatetimeIndex, period_bars: pd.DataFrame) -> pd.DataFrame:
    """将周期指标按时间前向填充到日线索引上。"""
    return period_bars.reindex(daily_index, method="ffill")


def attach_indicators(df: pd.DataFrame, time_col: str = "trade_date") -> pd.DataFrame:
    """为日线 DataFrame 附加日/周/月 MA 与 MACD 指标列。

    生成的列名示例：
      - ma5_daily, ma10_daily, ..., ma60_daily
      - ma5_weekly, ..., ma60_monthly
      - macd_dif_daily, macd_dea_daily, macd_macd_daily
      - macd_dif_weekly, ..., macd_macd_monthly

    注意：周线/月线指标按周/月最后一个交易日生成后前向填充到每一天，
    因此需要加载足够长的历史数据才能保证回测起始日指标有效。
    """
    if df.empty:
        return df

    df = df.copy().sort_values(time_col)
    daily_index = pd.DatetimeIndex(df[time_col])

    # --- 日线指标 ---
    close_daily = df.set_index(time_col)["close"]
    for p in MA_PERIODS:
        df[f"ma{p}_daily"] = compute_ma(close_daily, p).values

    macd_daily = compute_macd(close_daily, *MACD_PARAMS)
    df["macd_dif_daily"] = macd_daily["dif"].values
    df["macd_dea_daily"] = macd_daily["dea"].values
    df["macd_macd_daily"] = macd_daily["macd"].values

    # --- 周线/月线指标 ---
    for freq in ("weekly", "monthly"):
        period_bars = _resample_period_bars(df, time_col, freq)
        if period_bars.empty:
            continue

        close_period = period_bars["close"]
        mapped = pd.DataFrame(index=daily_index)

        for p in MA_PERIODS:
            period_bars[f"ma{p}"] = compute_ma(close_period, p)
        macd_period = compute_macd(close_period, *MACD_PARAMS)
        period_bars["macd_dif"] = macd_period["dif"]
        period_bars["macd_dea"] = macd_period["dea"]
        period_bars["macd_macd"] = macd_period["macd"]

        indicator_cols = [f"ma{p}" for p in MA_PERIODS] + ["macd_dif", "macd_dea", "macd_macd"]
        mapped = _map_to_daily(daily_index, period_bars[indicator_cols])

        suffix = f"_{freq}"
        for col in indicator_cols:
            df[f"{col}{suffix}"] = mapped[col].values

    return df
