"""回测主引擎。"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from common.models import Portfolio, Signal
from .broker import Broker
from .data_feed import DataFeed
from .strategy import Strategy
from .utils import Metrics


class Engine:
    """事件驱动回测引擎。"""

    def __init__(
        self,
        data_feed: DataFeed,
        broker: Broker,
        strategy: Strategy,
    ):
        self.data_feed = data_feed
        self.broker = broker
        self.strategy = strategy
        self.strategy.broker = broker
        self.portfolios: List[Portfolio] = []

    def run(self) -> Metrics:
        """运行回测并返回绩效指标。"""
        self.portfolios = []
        self.strategy._bars = {}
        prev_trade_count = 0

        for bars in self.data_feed:
            timestamp = next(b.timestamp for b in bars.values() if b is not None)

            # 策略接收 bar 并产生信号
            self.strategy.update_history(bars)
            signals: List[Signal] = self.strategy.on_bar(bars)

            # 提交订单
            for signal in signals:
                bar = bars.get(signal.symbol)
                if bar:
                    self.broker.submit_order(signal, bar)

            # 撮合
            self.broker.on_bar(bars, timestamp)

            # 通知策略最新成交
            for trade in self.broker.trades[prev_trade_count:]:
                if hasattr(self.strategy, "on_trade_update"):
                    self.strategy.on_trade_update(trade.side, trade.price, trade.timestamp)
            prev_trade_count = len(self.broker.trades)

            # 记录净值
            portfolio = self.broker.get_portfolio(timestamp)
            self.portfolios.append(portfolio)

        return Metrics(self.portfolios, self.broker.trades, self.broker.initial_cash)
