"""示例策略：双均线金叉/死叉。"""
from __future__ import annotations

from typing import List, Optional

from common.models import Bar, OrderSide, Signal
from backtest.strategy import Strategy


class DoubleMAStrategy(Strategy):
    """
    双均线策略：
    - 5 日均线向上穿越 10 日均线买入
    - 5 日均线向下穿越 10 日均线卖出
    """

    def __init__(self, symbols: Optional[List[str]] = None, fast: int = 5, slow: int = 10):
        super().__init__(symbols)
        self.fast = fast
        self.slow = slow

    def on_bar(self, bars: dict[str, Optional[Bar]]) -> List[Signal]:
        signals = []
        for symbol, bar in bars.items():
            if bar is None:
                continue

            hist = self.history(symbol, self.slow + 5)
            if len(hist) < self.slow:
                continue

            closes = [b.close for b in hist]
            ma_fast = sum(closes[-self.fast:]) / self.fast
            ma_slow = sum(closes[-self.slow:]) / self.slow
            prev_fast = sum(closes[-self.fast - 1:-1]) / self.fast
            prev_slow = sum(closes[-self.slow - 1:-1]) / self.slow

            pos = self.get_position(symbol) if hasattr(self, "get_position") else None
            # 简化：只看当前金叉/死叉状态，不严格判断穿越点
            if ma_fast > ma_slow and prev_fast <= prev_slow:
                signals.append(
                    Signal(symbol=symbol, side=OrderSide.BUY, target_weight=0.5, reason="金叉")
                )
            elif ma_fast < ma_slow and prev_fast >= prev_slow:
                signals.append(
                    Signal(symbol=symbol, side=OrderSide.SELL, size=1e9, reason="死叉")
                )

        return signals
