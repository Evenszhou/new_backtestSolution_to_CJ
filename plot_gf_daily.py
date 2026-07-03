"""按当前回测引擎提取赣锋锂业近一年日线并画图。"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from backtest.data_feed import ParquetDataSource
from backtest.indicators import attach_indicators

FONT_PATH = "C:/Windows/Fonts/NotoSansSC-VF.ttf"
from matplotlib import font_manager
font_manager.fontManager.addfont(FONT_PATH)
plt.rcParams["font.family"] = font_manager.FontProperties(fname=FONT_PATH).get_name()
plt.rcParams["axes.unicode_minus"] = False

DATA_ROOT = "D:/D/个股监测开发及数据存储/date_data"
SYMBOL = "002460.SZ"
OUTPUT_PATH = Path("赣锋锂业_一年日线.png")


def main():
    end = datetime.now().replace(hour=23, minute=59, second=59)
    start = end - timedelta(days=365)

    source = ParquetDataSource(DATA_ROOT, freq="daily")
    df = source.load(SYMBOL, start=start, end=end)
    df = attach_indicators(df, time_col="trade_date")

    print(f"读取到 {len(df)} 条日线，日期范围 {df['trade_date'].min().date()} ~ {df['trade_date'].max().date()}")

    # 绘图
    fig, axes = plt.subplots(
        nrows=2,
        ncols=1,
        figsize=(14, 8),
        gridspec_kw={"height_ratios": [3, 1]},
        sharex=True,
    )
    ax_price, ax_vol = axes

    ax_price.plot(df["trade_date"], df["close"], label="close", linewidth=1.2, color="black")
    for period, color in [(5, "orange"), (10, "blue"), (20, "green"), (60, "red")]:
        col = f"ma{period}_daily"
        if col in df.columns:
            ax_price.plot(df["trade_date"], df[col], label=col, linewidth=0.8, color=color, alpha=0.8)

    ax_price.set_title(f"赣锋锂业 {SYMBOL} 近一年日线（前复权）")
    ax_price.set_ylabel("Price")
    ax_price.legend(loc="upper left")
    ax_price.grid(True, alpha=0.3)

    # 成交量，颜色按涨跌
    colors = ["red" if c >= o else "green" for c, o in zip(df["close"], df["open"])]
    ax_vol.bar(df["trade_date"], df["vol"] / 1e4, color=colors, width=0.8, alpha=0.7)
    ax_vol.set_ylabel("Volume (万手)")
    ax_vol.set_xlabel("Date")
    ax_vol.grid(True, alpha=0.3)

    plt.tight_layout()
    fig.savefig(OUTPUT_PATH, dpi=150, bbox_inches="tight")
    print(f"图表已保存: {OUTPUT_PATH.resolve()}")


if __name__ == "__main__":
    main()
