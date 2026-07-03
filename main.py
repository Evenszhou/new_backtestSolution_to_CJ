"""回测入口。"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from backtest import Broker, DataFeed, Engine, ParquetDataSource
from strategies.demo_strategy import DoubleMAStrategy


DATA_ROOTS = {
    "daily": Path("D:/D/个股监测开发及数据存储/date_data"),
    "minute": Path("D:/D/个股监测开发及数据存储/minite_data"),
}


def run_backtest(
    freq: str = "daily",
    symbols: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    initial_cash: float = 1_000_000.0,
    font_path: str | None = None,
):
    data_root = DATA_ROOTS[freq]
    source = ParquetDataSource(str(data_root), freq=freq)

    if not symbols:
        # 默认取前 3 只股票
        symbols = source.list_symbols()[:3]
        print(f"未指定股票，默认使用: {symbols}")

    feed = DataFeed(source)
    feed.add_symbols(symbols, start=start and datetime.fromisoformat(start), end=end and datetime.fromisoformat(end))

    broker = Broker(
        initial_cash=initial_cash,
        commission_rate=0.00025,
        min_commission=5.0,
        slippage=0.0,
        t1=True,
        limit_up_down=False,
    )
    strategy = DoubleMAStrategy(symbols=symbols, fast=5, slow=10)

    engine = Engine(feed, broker, strategy)
    metrics = engine.run()

    # 输出目录：output/<策略名>_<时间戳>/
    strategy_name = strategy.__class__.__name__
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = Path("output") / f"{strategy_name}_{timestamp}"
    output_dir.mkdir(parents=True, exist_ok=True)

    # 保存净值序列
    portfolio_path = output_dir / "portfolio.csv"
    metrics.df.to_csv(portfolio_path)

    # 保存绩效报告
    report = metrics.summary()
    report_path = output_dir / "report.txt"
    report_path.write_text(report, encoding="utf-8")

    # 保存图表
    chart_path = output_dir / "chart.png"
    metrics.plot(
        save_path=str(chart_path),
        strategy_name=strategy_name,
        trades=broker.trades,
        font_path=font_path,
    )

    print("\n" + "=" * 40)
    print(report)
    print(f"输出目录: {output_dir}")
    print(f"  - {portfolio_path.name}")
    print(f"  - {report_path.name}")
    print(f"  - {chart_path.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="新时代回测系统")
    parser.add_argument("--freq", choices=["daily", "minute"], default="daily", help="数据频率")
    parser.add_argument("--symbols", nargs="+", default=None, help="股票代码，如 000001.SZ 000528.SZ")
    parser.add_argument("--start", default=None, help="开始日期 2020-01-01")
    parser.add_argument("--end", default=None, help="结束日期 2024-12-31")
    parser.add_argument("--cash", type=float, default=1_000_000.0, help="初始资金")
    parser.add_argument("--font", default=None, help="手动指定中文字体文件路径，如 C:/Windows/Fonts/msyh.ttc")
    args = parser.parse_args()

    run_backtest(
        freq=args.freq,
        symbols=args.symbols,
        start=args.start,
        end=args.end,
        initial_cash=args.cash,
        font_path=args.font,
    )
