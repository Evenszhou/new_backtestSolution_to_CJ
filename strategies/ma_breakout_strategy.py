"""均线突破策略。

入场：下午 13:00-14:59，5 日涨跌幅 ±3% 内，且前复权分钟收盘价跌破昨日所有可用月均线。
出场：
  - 止盈：建仓后（T+1 次日起），前复权分钟收盘价突破昨日日均线中最近一根。
  - 止损：浮亏 ≥ 7%，或盘中跌停触发止损（T+1 次日起执行）。
过滤：
  - 涨停不考虑买入。
  - 开盘首 bar 即跌停按停牌处理（全天跳过）。
  - 停牌（无 bar）跳过。
"""
from __future__ import annotations

from datetime import datetime, time
from typing import List, Optional

from common.models import Bar, OrderSide, Signal
from backtest.strategy import Strategy


class MABreakoutStrategy(Strategy):
    """均线突破策略（单资产、全仓进出）。"""

    def __init__(
        self,
        symbol: str,
        initial_cash: float = 2_000_000.0,
        entry_start: time = time(13, 0),
        entry_end: time = time(14, 59),
        max_5d_return: float = 3.0,
        stop_loss_pct: float = 7.0,
    ):
        super().__init__(symbols=[symbol])
        self.symbol = symbol
        self.initial_cash = initial_cash
        self.entry_start = entry_start
        self.entry_end = entry_end
        self.max_5d_return = max_5d_return
        self.stop_loss_pct = stop_loss_pct

        self._entry_price: Optional[float] = None  # 真实未复权买入价
        self._entry_date: Optional[datetime] = None  # 建仓日期
        self._stop_triggered: bool = False  # 盘中跌停/止损已触发，待可卖时离场
        self._last_date: Optional[datetime] = None
        self._suspended_today: bool = False

    def on_bar(self, bars: dict[str, Optional[Bar]]) -> List[Signal]:
        bar = bars.get(self.symbol)
        if bar is None:
            return []

        signals: List[Signal] = []
        current_date = bar.timestamp.date()
        t = bar.timestamp.time()

        # 新的一天：判断是否开盘跌停
        if self._last_date != current_date:
            self._last_date = current_date
            self._suspended_today = self._is_open_limit_down(bar)

        if self._suspended_today:
            return []

        # 以 Broker 持仓为真实仓位状态
        pos = self.broker.get_position(self.symbol) if hasattr(self, "broker") else None
        holding = pos.total_size > 0 if pos else False

        if holding:
            signals.extend(self._check_exit(bar, current_date))
        else:
            signals.extend(self._check_entry(bar, t))

        return signals

    def _is_open_limit_down(self, bar: Bar) -> bool:
        """开盘即跌停：用昨日未复权 pre_close 判断当前真实价是否跌停。"""
        if bar.raw_pre_close is None or bar.raw_pre_close <= 0:
            return False
        down_limit = round(bar.raw_pre_close * 0.9, 2)
        exec_price = bar.raw_close if bar.raw_close is not None else bar.close
        return exec_price <= down_limit

    def _is_limit_up(self, bar: Bar) -> bool:
        """涨停判断（买入过滤）。"""
        if bar.raw_pre_close is None or bar.raw_pre_close <= 0:
            return False
        up_limit = round(bar.raw_pre_close * 1.1, 2)
        exec_price = bar.raw_close if bar.raw_close is not None else bar.close
        return exec_price >= up_limit

    def _check_entry(self, bar: Bar, t: time) -> List[Signal]:
        # 时间窗口
        if not (self.entry_start <= t <= self.entry_end):
            return []

        # 涨停不买入
        if self._is_limit_up(bar):
            return []

        ind = bar.indicators

        # 5 日涨跌幅
        return_5d = ind.get("return_5d")
        if return_5d is None or abs(return_5d) > self.max_5d_return:
            return []

        # 跌破昨日所有可用月均线：当前前复权价 < 各月均线
        monthly_mas = [ind.get(k) for k in self._monthly_ma_keys()]
        monthly_mas = [v for v in monthly_mas if v is not None]
        if not monthly_mas:
            return []

        close = bar.close  # 前复权分钟收盘价
        if any(close >= ma for ma in monthly_mas):
            return []

        return [
            Signal(
                symbol=self.symbol,
                side=OrderSide.BUY,
                target_weight=1.0,
                reason="跌破月均线",
            )
        ]

    def _check_exit(self, bar: Bar, current_date) -> List[Signal]:
        # T+1：建仓当日不可卖出
        if self._entry_date is not None and current_date == self._entry_date.date():
            # 但允许记录盘中跌停/止损触发，次日执行
            if self._should_stop_loss(bar):
                self._stop_triggered = True
            return []

        # 若之前已触发止损/跌停，可卖时立即离场
        if self._stop_triggered:
            self._stop_triggered = False
            return [
                Signal(
                    symbol=self.symbol,
                    side=OrderSide.SELL,
                    size=1e9,
                    reason="止损/跌停触发（T+1 延后执行）",
                )
            ]

        # 止损：浮亏 ≥ 7%
        if self._should_stop_loss(bar):
            return [
                Signal(
                    symbol=self.symbol,
                    side=OrderSide.SELL,
                    size=1e9,
                    reason="止损",
                )
            ]

        # 止盈：突破昨日日均线中距离当前股价最近的一根
        daily_mas = [bar.indicators.get(k) for k in self._daily_ma_keys()]
        daily_mas = [v for v in daily_mas if v is not None]
        if not daily_mas:
            return []

        hist = self.history(self.symbol, 2)
        if len(hist) < 2:
            return []

        curr_close = bar.close  # 前复权分钟收盘价
        prev_close = hist[-2].close

        # 以昨日日均线中距离上一分钟收盘价最近的一根为参照
        nearest_ma = min(daily_mas, key=lambda ma: abs(ma - prev_close))
        if prev_close <= nearest_ma < curr_close:
            return [
                Signal(
                    symbol=self.symbol,
                    side=OrderSide.SELL,
                    size=1e9,
                    reason="止盈",
                )
            ]

        return []

    def _should_stop_loss(self, bar: Bar) -> bool:
        if self._entry_price is None or self._entry_price <= 0:
            return False
        exec_price = bar.raw_close if bar.raw_close is not None else bar.close
        return exec_price <= self._entry_price * (1 - self.stop_loss_pct / 100)

    @staticmethod
    def _monthly_ma_keys() -> List[str]:
        return [f"ma{p}_monthly" for p in (5, 10, 20, 30, 60)]

    @staticmethod
    def _daily_ma_keys() -> List[str]:
        return [f"ma{p}_daily" for p in (5, 10, 20, 30, 60)]

    def on_trade_update(self, side: OrderSide, price: float, timestamp: datetime):
        """由 Broker/引擎在成交后调用，更新策略内部状态。"""
        if side == OrderSide.BUY:
            self._entry_price = price
            self._entry_date = timestamp
            self._stop_triggered = False
        elif side == OrderSide.SELL:
            self._entry_price = None
            self._entry_date = None
            self._stop_triggered = False
