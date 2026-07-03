"""回测系统共享数据模型。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(Enum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(Enum):
    PENDING = "pending"
    FILLED = "filled"
    PARTIAL = "partial"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class Bar:
    """单根 K 线。

    open/high/low/close 默认使用前复权价（用于信号计算），
    raw_* 为真实未复权价（用于撮合/估值），
    adj_factor 为原始复权因子，
    indicators 为预计算的技术指标字典。
    """

    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    pre_close: Optional[float] = None  # 前复权 pre_close
    raw_open: Optional[float] = None
    raw_high: Optional[float] = None
    raw_low: Optional[float] = None
    raw_close: Optional[float] = None
    raw_pre_close: Optional[float] = None
    adj_factor: Optional[float] = None
    indicators: dict = field(default_factory=dict)

    @property
    def change_pct(self) -> float:
        # 涨跌幅按真实未复权价计算
        close = self.raw_close if self.raw_close is not None else self.close
        pre_close = self.raw_pre_close if self.raw_pre_close is not None else self.pre_close
        if pre_close and pre_close > 0:
            return (close - pre_close) / pre_close * 100
        return 0.0


@dataclass
class Signal:
    """策略产生的交易信号。"""

    symbol: str
    side: OrderSide
    size: Optional[float] = None  # 目标数量；None 由仓位管理决定
    target_weight: Optional[float] = None  # 目标仓位权重 0-1
    price: Optional[float] = None  # 限价；None 按市价
    reason: str = ""


@dataclass
class Order:
    """订单。"""

    id: str
    symbol: str
    side: OrderSide
    size: float
    price: Optional[float]
    order_type: OrderType = OrderType.MARKET
    status: OrderStatus = OrderStatus.PENDING
    filled_size: float = 0.0
    filled_price: float = 0.0
    create_time: Optional[datetime] = None
    update_time: Optional[datetime] = None
    reject_reason: str = ""


@dataclass
class Position:
    """持仓。"""

    symbol: str
    total_size: float = 0.0
    available_size: float = 0.0  # T+1 可用：今天买的不能卖
    avg_cost: float = 0.0

    @property
    def market_value(self, price: float = 0.0) -> float:
        return self.total_size * price


@dataclass
class Trade:
    """成交记录。"""

    symbol: str
    side: OrderSide
    size: float
    price: float
    amount: float
    commission: float
    timestamp: datetime


@dataclass
class Portfolio:
    """某一时刻的账户快照。"""

    timestamp: datetime
    cash: float
    positions_value: float
    total_value: float
    positions: dict[str, Position] = field(default_factory=dict)
