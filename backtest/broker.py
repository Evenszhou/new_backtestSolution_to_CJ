"""账户与撮合。"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from common.models import Bar, Order, OrderSide, OrderStatus, OrderType, Position, Portfolio, Trade


class Broker:
    """A股风格经纪商：T+1、佣金、滑点、涨跌停、不允许做空。"""

    def __init__(
        self,
        initial_cash: float = 1_000_000.0,
        commission_rate: float = 0.00025,
        min_commission: float = 5.0,
        slippage: float = 0.0,
        t1: bool = True,
        limit_up_down: bool = False,
    ):
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.commission_rate = commission_rate
        self.min_commission = min_commission
        self.slippage = slippage  # 单边滑点，如 0.001 表示千分之一
        self.t1 = t1
        self.limit_up_down = limit_up_down

        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self.pending_orders: list[Order] = []
        self._bought_today: set[str] = set()  # 记录当日买入的股票（T+1）
        self._last_prices: dict[str, float] = {}
        self._last_date = None

    @property
    def total_value(self) -> float:
        return self.cash + sum(p.total_size * self._last_prices.get(s, 0) for s, p in self.positions.items())

    def get_position(self, symbol: str) -> Position:
        if symbol not in self.positions:
            self.positions[symbol] = Position(symbol=symbol)
        return self.positions[symbol]

    def _exec_price(self, bar: Bar) -> float:
        """撮合/下单使用真实未复权价。"""
        return bar.raw_close if bar.raw_close is not None else bar.close

    def submit_order(self, signal, bar: Bar) -> Order:
        """根据信号提交订单。"""
        price = signal.price if signal.price is not None else self._exec_price(bar)
        size = signal.size if signal.size is not None else 0

        if signal.target_weight is not None:
            # 按目标仓位权重计算目标市值
            target_value = self.total_value * signal.target_weight
            size = int(target_value / price / 100) * 100  # A股 100 股一手

        order = Order(
            id=str(uuid.uuid4())[:8],
            symbol=signal.symbol,
            side=signal.side,
            size=abs(size),
            price=price,
            create_time=bar.timestamp,
        )

        if signal.price is None:
            order.order_type = OrderType.MARKET  # type: ignore
        else:
            order.order_type = OrderType.LIMIT  # type: ignore

        self.pending_orders.append(order)
        return order

    def on_bar(self, bars: dict[str, Optional[Bar]], timestamp: datetime):
        """每根 bar 结束时撮合挂单并更新市值。"""
        # 更新最新价格（用真实未复权价估值）
        for symbol, bar in bars.items():
            if bar:
                self._last_prices[symbol] = self._exec_price(bar)

        # 重置 T+1 买入标记（新的一天）
        if self.t1:
            current_date = timestamp.date()
            if getattr(self, "_last_date", None) != current_date:
                self._bought_today.clear()
                self._last_date = current_date
                # 释放持仓可用数量
                for p in self.positions.values():
                    p.available_size = p.total_size

        # 撮合订单
        remaining_orders = []
        for order in self.pending_orders:
            bar = bars.get(order.symbol)
            if bar is None:
                remaining_orders.append(order)
                continue

            filled = self._match(order, bar, timestamp)
            if filled and order.status == OrderStatus.FILLED:
                continue
            if order.status in (OrderStatus.PENDING, OrderStatus.PARTIAL):
                remaining_orders.append(order)

        self.pending_orders = remaining_orders

    def _match(self, order: Order, bar: Bar, timestamp: datetime) -> bool:
        exec_close = self._exec_price(bar)
        exec_pre_close = bar.raw_pre_close if bar.raw_pre_close is not None else bar.pre_close

        # 涨跌停检查（按真实未复权价）
        if self.limit_up_down and exec_pre_close:
            up_limit = round(exec_pre_close * 1.1, 2)
            down_limit = round(exec_pre_close * 0.9, 2)
            if order.side == OrderSide.BUY and exec_close >= up_limit:
                order.status = OrderStatus.REJECTED
                order.reject_reason = "涨停不可买入"
                return False
            if order.side == OrderSide.SELL and exec_close <= down_limit:
                order.status = OrderStatus.REJECTED
                order.reject_reason = "跌停不可卖出"
                return False

        # T+1：今天买入的股票今天不能卖
        if self.t1 and order.side == OrderSide.SELL:
            pos = self.get_position(order.symbol)
            if pos.available_size <= 0:
                order.status = OrderStatus.REJECTED
                order.reject_reason = "T+1 当日买入不可卖出"
                return False
            max_sell = min(order.size, pos.available_size)
        else:
            max_sell = order.size

        # 成交价：限价单按限价，否则按收盘价加滑点
        if order.side == OrderSide.BUY:
            fill_price = order.price * (1 + self.slippage)
        else:
            fill_price = order.price * (1 - self.slippage)

        fill_size = min(max_sell, order.size - order.filled_size)
        if fill_size <= 0:
            return False

        amount = fill_size * fill_price
        commission = max(amount * self.commission_rate, self.min_commission)

        if order.side == OrderSide.BUY:
            total_cost = amount + commission
            if total_cost > self.cash:
                # 资金不足，按可用资金最大买入（100 股取整）
                max_buy = int((self.cash - commission) / fill_price / 100) * 100
                fill_size = min(fill_size, max_buy)
                if fill_size <= 0:
                    order.status = OrderStatus.REJECTED
                    order.reject_reason = "资金不足"
                    return False
                amount = fill_size * fill_price
                commission = max(amount * self.commission_rate, self.min_commission)
                total_cost = amount + commission
            self.cash -= total_cost
        else:
            self.cash += amount - commission

        # 更新持仓
        pos = self.get_position(order.symbol)
        if order.side == OrderSide.BUY:
            old_value = pos.total_size * pos.avg_cost
            pos.total_size += fill_size
            pos.avg_cost = (old_value + amount) / pos.total_size
            if self.t1:
                self._bought_today.add(order.symbol)
            else:
                pos.available_size += fill_size
        else:
            pos.total_size -= fill_size
            pos.available_size -= fill_size
            if pos.total_size <= 0:
                pos.total_size = 0
                pos.available_size = 0
                pos.avg_cost = 0

        order.filled_size += fill_size
        order.filled_price = fill_price
        order.update_time = timestamp
        order.status = OrderStatus.FILLED if order.filled_size >= order.size else OrderStatus.PARTIAL

        self.trades.append(
            Trade(
                symbol=order.symbol,
                side=order.side,
                size=fill_size,
                price=fill_price,
                amount=amount,
                commission=commission,
                timestamp=timestamp,
            )
        )
        return True

    def get_portfolio(self, timestamp: datetime) -> Portfolio:
        positions_value = 0.0
        positions = {}
        for symbol, pos in self.positions.items():
            price = self._last_prices.get(symbol, 0)
            positions[symbol] = Position(
                symbol=symbol,
                total_size=pos.total_size,
                available_size=pos.available_size,
                avg_cost=pos.avg_cost,
            )
            positions_value += pos.total_size * price

        return Portfolio(
            timestamp=timestamp,
            cash=self.cash,
            positions_value=positions_value,
            total_value=self.cash + positions_value,
            positions=positions,
        )
