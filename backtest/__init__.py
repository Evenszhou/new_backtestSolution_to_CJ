"""轻量事件驱动回测引擎。"""

from .engine import Engine
from .broker import Broker
from .strategy import Strategy
from .data_feed import DataFeed, ParquetDataSource
from .dual_feed import DualDataFeed
from .utils import Metrics
from .indicators import attach_indicators, compute_ma, compute_macd, MA_PERIODS, MACD_PARAMS

__all__ = [
    "Engine",
    "Broker",
    "Strategy",
    "DataFeed",
    "DualDataFeed",
    "ParquetDataSource",
    "Metrics",
    "attach_indicators",
    "compute_ma",
    "compute_macd",
    "MA_PERIODS",
    "MACD_PARAMS",
]
