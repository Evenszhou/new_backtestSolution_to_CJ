"""均线突破策略批量单资产回测入口。"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from backtest import Broker, DualDataFeed, Engine
from strategies.ma_breakout_strategy import MABreakoutStrategy


DATA_ROOTS = {
    "daily": Path("D:/D/个股监测开发及数据存储/date_data"),
    "minute": Path("D:/D/个股监测开发及数据存储/minite_data"),
}


def run_single_backtest(
    symbol: str,
    start: datetime,
    end: datetime,
    initial_cash: float = 2_000_000.0,
    font_path: str | None = None,
    symbol_name: str | None = None,
):
    """对单只标的跑一次均线突破回测。"""
    feed = DualDataFeed(
        daily_root=str(DATA_ROOTS["daily"]),
        minute_root=str(DATA_ROOTS["minute"]),
    )
    feed.load_symbol(symbol, start=start, end=end)

    broker = Broker(
        initial_cash=initial_cash,
        commission_rate=0.00025,
        min_commission=5.0,
        slippage=0.0,
        t1=True,
        limit_up_down=False,  # 策略内部自行处理涨停/跌停
    )
    strategy = MABreakoutStrategy(symbol=symbol, initial_cash=initial_cash)

    engine = Engine(feed, broker, strategy)
    metrics = engine.run()

    strategy_name = strategy.__class__.__name__
    display_name = f"{symbol}_{symbol_name}" if symbol_name else symbol
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = display_name.replace(".", "_").replace(" ", "_")
    output_dir = Path("output") / f"{strategy_name}_{safe_name}_{timestamp}"
    output_dir.mkdir(parents=True, exist_ok=True)

    portfolio_path = output_dir / "portfolio.csv"
    metrics.df.to_csv(portfolio_path)

    # 成交明细
    if broker.trades:
        trades_df = pd.DataFrame(
            [
                {
                    "timestamp": t.timestamp,
                    "symbol": t.symbol,
                    "side": t.side.value,
                    "size": t.size,
                    "price": t.price,
                    "amount": t.amount,
                    "commission": t.commission,
                }
                for t in broker.trades
            ]
        )
        trades_df.to_csv(output_dir / "trades.csv", index=False)

    report = metrics.summary()
    report_path = output_dir / "report.txt"
    report_path.write_text(report, encoding="utf-8")

    chart_path = output_dir / "chart.png"
    metrics.plot(
        save_path=str(chart_path),
        strategy_name=f"{strategy_name} {display_name}",
        trades=broker.trades,
        font_path=font_path,
        daily_df=feed.daily_df,
    )

    return {
        "symbol": symbol,
        "symbol_name": symbol_name,
        "output_dir": output_dir,
        "report": report,
        "trades": len(broker.trades),
    }


def load_pool(path: str) -> tuple[list[str], dict[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    symbols = [item["ts_code"] for item in data["representatives"]]
    names = {item["ts_code"]: item["name"] for item in data["representatives"]}
    return symbols, names


def main():
    parser = argparse.ArgumentParser(description="均线突破策略批量回测")
    parser.add_argument("--pool", default="策略描述/sector_representatives_均线突破20260703.json", help="标的池 JSON")
    parser.add_argument("--symbols", nargs="+", default=None, help="指定股票代码，覆盖 pool")
    parser.add_argument("--start", default="2024-06-18", help="回测开始日期")
    parser.add_argument("--end", default="2025-06-18", help="回测结束日期")
    parser.add_argument("--cash", type=float, default=2_000_000.0, help="每只标的初始资金")
    parser.add_argument("--font", default=None, help="中文字体路径")
    args = parser.parse_args()

    start = datetime.fromisoformat(args.start)
    # 结束日期按当天收盘处理，避免 --end 2024-12-31 被解析为 00:00 而漏掉整天数据
    end = datetime.fromisoformat(args.end).replace(hour=23, minute=59, second=59)

    symbols = args.symbols
    symbol_names: dict[str, str] = {}
    if not symbols:
        symbols, symbol_names = load_pool(args.pool)
    else:
        _, symbol_names = load_pool(args.pool)

    results = []
    for symbol in symbols:
        try:
            name = symbol_names.get(symbol, "")
            print(f"\n正在回测: {symbol} {name}")
            res = run_single_backtest(
                symbol=symbol,
                start=start,
                end=end,
                initial_cash=args.cash,
                font_path=args.font,
                symbol_name=name,
            )
            results.append(res)
            print(res["report"])
            print(f"输出目录: {res['output_dir']}")
        except Exception as e:
            print(f"[ERROR] {symbol} 回测失败: {e}")
            results.append({"symbol": symbol, "error": str(e)})

    # 汇总报告
    summary_path = Path("output") / f"MABreakout_summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    lines = ["均线突破策略批量回测汇总", "=" * 40]
    for r in results:
        name = r.get("symbol_name", "")
        label = f"{r['symbol']} {name}".strip()
        if "error" in r:
            lines.append(f"{label}: 失败 - {r['error']}")
        else:
            lines.append(f"{label}: {r['trades']} 笔交易")
            lines.append(r["report"])
            lines.append("-" * 40)
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n汇总报告: {summary_path}")


if __name__ == "__main__":
    main()
