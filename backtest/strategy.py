"""策略基类。"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from common.models import Bar, OrderSide, Signal


class Strategy:
    """策略基类。子类重写 on_bar 产生交易信号。"""

    def __init__(self, symbols: Optional[List[str]] = None):
        self.symbols = symbols or []
        self._bars: dict[str, list[Bar]] = {}  # 每个股票的 bar 历史

    def on_bar(self, bars: dict[str, Optional[Bar]]) -> List[Signal]:
        """
        每根 bar 调用一次。

        Args:
            bars: {symbol: Bar or None}，None 表示该股票当前时刻没有 bar。

        Returns:
            交易信号列表。
        """
        raise NotImplementedError

    def update_history(self, bars: dict[str, Optional[Bar]]):
        """保存 bar 历史，供策略计算指标。"""
        for symbol, bar in bars.items():
            if bar is None:
                continue
            if symbol not in self._bars:
                self._bars[symbol] = []
            self._bars[symbol].append(bar)

    def history(self, symbol: str, n: int = 20) -> list[Bar]:
        """获取最近 n 根 bar。"""
        return self._bars.get(symbol, [])[-n:]

    def on_trade_update(self, side: OrderSide, price: float, timestamp: datetime):
        """成交回调。子类可重写以跟踪实际成交价格。默认空实现。"""
        pass
