"""绩效指标与绘图。"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd

from common.models import Portfolio, Trade


class Metrics:
    """回测绩效计算。"""

    def __init__(self, portfolios: List[Portfolio], trades: List[Trade], initial_cash: float):
        self.portfolios = portfolios
        self.trades = trades
        self.initial_cash = initial_cash
        self.df = self._to_dataframe()

    def _to_dataframe(self) -> pd.DataFrame:
        if not self.portfolios:
            return pd.DataFrame()
        return pd.DataFrame(
            [
                {
                    "timestamp": p.timestamp,
                    "cash": p.cash,
                    "positions_value": p.positions_value,
                    "total_value": p.total_value,
                }
                for p in self.portfolios
            ]
        ).set_index("timestamp")

    @property
    def total_return(self) -> float:
        if self.df.empty:
            return 0.0
        return (self.df["total_value"].iloc[-1] - self.initial_cash) / self.initial_cash

    @property
    def annual_return(self) -> float:
        if self.df.empty:
            return 0.0
        days = max((self.df.index[-1] - self.df.index[0]).days, 1)
        years = days / 252
        return (1 + self.total_return) ** (1 / years) - 1 if years > 0 else 0.0

    @property
    def sharpe_ratio(self, risk_free: float = 0.03) -> float:
        if len(self.df) < 2:
            return 0.0
        returns = self.df["total_value"].pct_change().dropna()
        if returns.std() == 0:
            return 0.0
        excess = returns.mean() * 252 - risk_free
        return excess / (returns.std() * np.sqrt(252))

    @property
    def max_drawdown(self) -> float:
        if self.df.empty:
            return 0.0
        cummax = self.df["total_value"].cummax()
        drawdown = (self.df["total_value"] - cummax) / cummax
        return drawdown.min()

    @property
    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        # 按 symbol 配对买卖计算胜率
        buys = {}
        wins = 0
        total = 0
        for t in self.trades:
            if t.side.value == "buy":
                buys[t.symbol] = buys.get(t.symbol, 0) + t.amount
            else:
                cost = buys.get(t.symbol, 0)
                revenue = t.amount
                if cost > 0:
                    total += 1
                    if revenue > cost:
                        wins += 1
                    buys[t.symbol] = max(cost - revenue, 0)
        return wins / total if total else 0.0

    def summary(self) -> str:
        return (
            f"初始资金: {self.initial_cash:,.2f}\n"
            f"期末总值: {self.df['total_value'].iloc[-1]:,.2f}\n"
            f"总收益率: {self.total_return * 100:.2f}%\n"
            f"年化收益: {self.annual_return * 100:.2f}%\n"
            f"夏普比率: {self.sharpe_ratio:.2f}\n"
            f"最大回撤: {self.max_drawdown * 100:.2f}%\n"
            f"交易笔数: {len(self.trades)}\n"
        )

    def plot(
        self,
        save_path: Optional[str] = None,
        strategy_name: str = "Strategy",
        trades: Optional[List[Trade]] = None,
        font_path: Optional[str] = None,
        daily_df: Optional[pd.DataFrame] = None,
    ):
        try:
            import matplotlib
            import matplotlib.font_manager as fm
            import matplotlib.pyplot as plt

            # 清理可能过期的字体缓存
            try:
                cache_dir = Path(matplotlib.get_cachedir())
                for cache_file in cache_dir.glob("*font*"):
                    cache_file.unlink(missing_ok=True)
            except Exception:
                pass

            self._font_prop = None
            chosen_font_name = None
            chosen_path = None

            if font_path and Path(font_path).exists():
                # 用户指定字体文件
                prop = fm.FontProperties(fname=font_path)
                chosen_font_name = prop.get_name()
                chosen_path = font_path
                self._font_prop = prop
            else:
                # 按字体族名查找，优先 Windows 常用中文字体
                candidates = [
                    "Microsoft YaHei",
                    "SimHei",
                    "SimSun",
                    "Noto Sans SC",
                    "Noto Serif SC",
                    "STKaiti",
                ]
                for font_name in candidates:
                    try:
                        found = fm.findfont(fm.FontProperties(family=font_name), fallback_to_default=False)
                        if found and "DejaVu" not in found and Path(found).exists():
                            prop = fm.FontProperties(fname=found)
                            chosen_font_name = prop.get_name()
                            chosen_path = found
                            self._font_prop = prop
                            break
                    except Exception:
                        continue

            if chosen_font_name:
                matplotlib.rcParams["font.family"] = "sans-serif"
                matplotlib.rcParams["font.sans-serif"] = [chosen_font_name, "DejaVu Sans"]
                matplotlib.rcParams["axes.unicode_minus"] = False
                print(f"图表使用字体: {chosen_font_name} ({chosen_path})")
            else:
                print("警告：未找到中文字体，图表中文可能显示为方框")
        except ImportError:
            print("matplotlib 未安装，跳过绘图")
            return

        if self.df.empty:
            print("没有可绘制数据")
            return

        trades = trades or []
        df = self.df.copy()
        df["return_pct"] = (df["total_value"] / self.initial_cash - 1) * 100
        cummax = df["total_value"].cummax()
        df["drawdown"] = (df["total_value"] - cummax) / cummax * 100

        # 把买卖点映射到净值曲线上的对应时刻
        buy_times, buy_values = [], []
        sell_times, sell_values = [], []
        for t in trades:
            if t.timestamp in df.index:
                value = df.loc[t.timestamp, "total_value"]
            else:
                # 取最近的一个净值时刻
                value = df["total_value"].asof(t.timestamp)
            if t.side.value == "buy":
                buy_times.append(t.timestamp)
                buy_values.append(value)
            else:
                sell_times.append(t.timestamp)
                sell_values.append(value)

        fp = getattr(self, "_font_prop", None)

        def apply_font(obj):
            if fp is not None and hasattr(obj, "set_fontproperties"):
                obj.set_fontproperties(fp)

        def style_axis(ax, title, ylabel):
            apply_font(ax.set_title(title))
            apply_font(ax.set_ylabel(ylabel))
            for label in ax.get_xticklabels() + ax.get_yticklabels():
                apply_font(label)
            leg = ax.get_legend()
            if leg:
                for text in leg.get_texts():
                    apply_font(text)
            ax.grid(True, alpha=0.3)

        has_kline = daily_df is not None and not daily_df.empty
        n_rows = 5 if has_kline else 4
        fig, axes = plt.subplots(n_rows, 1, figsize=(14, 14 if has_kline else 12), sharex=not has_kline)
        if n_rows == 1:
            axes = [axes]
        apply_font(fig.suptitle(f"{strategy_name} 回测结果", fontsize=14))

        ax_idx = 0

        # 1. 日K线 + 买卖点（仅回测区间）
        if has_kline:
            ax = axes[ax_idx]
            ax_idx += 1
            start_date = df.index.min().normalize()
            end_date = df.index.max().normalize()
            self._plot_candlestick(ax, daily_df, trades, start_date, end_date)
            style_axis(ax, "日K线（红涨绿跌）", "价格")

        # 2. 净值 + 买卖点
        ax = axes[ax_idx]
        ax_idx += 1
        df["total_value"].plot(ax=ax, label="总资产", color="steelblue")
        ax.axhline(self.initial_cash, color="gray", linestyle="--", linewidth=0.8, label="初始资金")
        if buy_times:
            ax.scatter(buy_times, buy_values, marker="^", color="red", s=60, zorder=5, label="买入")
        if sell_times:
            ax.scatter(sell_times, sell_values, marker="v", color="green", s=60, zorder=5, label="卖出")
        ax.legend(loc="upper left")
        style_axis(ax, "总资产曲线", "净值")

        # 3. 现金
        ax = axes[ax_idx]
        ax_idx += 1
        df["cash"].plot(ax=ax, color="orange", label="现金")
        ax.legend(loc="upper left")
        style_axis(ax, "现金余额变化", "现金")

        # 4. 增长率
        ax = axes[ax_idx]
        ax_idx += 1
        df["return_pct"].plot(ax=ax, color="purple", label="累计收益率(%)")
        ax.axhline(0, color="gray", linestyle="--", linewidth=0.8)
        ax.legend(loc="upper left")
        style_axis(ax, "累计收益率", "收益率(%)")

        # 5. 回撤
        ax = axes[ax_idx]
        ax_idx += 1
        df["drawdown"].plot(ax=ax, color="red", label="回撤(%)")
        ax.fill_between(df.index, df["drawdown"], 0, color="red", alpha=0.3)
        ax.legend(loc="lower left")
        style_axis(ax, "历史回撤", "回撤(%)")

        plt.tight_layout(rect=[0, 0, 1, 0.97])
        if save_path:
            plt.savefig(save_path, dpi=150)
            print(f"图表已保存: {save_path}")
        else:
            plt.show()

    @staticmethod
    def _plot_candlestick(
        ax,
        daily_df: pd.DataFrame,
        trades: List[Trade],
        start_date: pd.Timestamp,
        end_date: pd.Timestamp,
    ):
        """绘制回测区间内的日K线并在买卖日当天标注。"""
        import matplotlib.dates as mdates

        df = daily_df.copy().sort_values("trade_date")
        # 使用真实未复权价绘制K线，更直观
        o_col = "raw_open" if "raw_open" in df.columns else "open"
        h_col = "raw_high" if "raw_high" in df.columns else "high"
        l_col = "raw_low" if "raw_low" in df.columns else "low"
        c_col = "raw_close" if "raw_close" in df.columns else "close"

        # 仅保留回测区间内的日线
        mask = (df["trade_date"] >= start_date) & (df["trade_date"] <= end_date)
        df = df.loc[mask]

        for _, row in df.iterrows():
            color = "red" if row[c_col] >= row[o_col] else "green"
            ax.plot([row["trade_date"], row["trade_date"]], [row[l_col], row[h_col]], color=color, linewidth=0.8)
            ax.plot([row["trade_date"], row["trade_date"]], [row[o_col], row[c_col]], color=color, linewidth=3)

        # 按日期聚合买卖标记
        buy_dates: set = set()
        sell_dates: set = set()
        for t in trades:
            d = pd.Timestamp(t.timestamp.date())
            if t.side.value == "buy":
                buy_dates.add(d)
            else:
                sell_dates.add(d)

        for d in buy_dates:
            day = df[df["trade_date"] == d]
            if not day.empty:
                ax.scatter(d, day[l_col].iloc[0] * 0.97, marker="^", color="red", s=80, zorder=5, label="买入" if not buy_dates else "")

        for d in sell_dates:
            day = df[df["trade_date"] == d]
            if not day.empty:
                ax.scatter(d, day[h_col].iloc[0] * 1.03, marker="v", color="green", s=80, zorder=5, label="卖出" if not sell_dates else "")

        # 仅显示一次图例
        handles, labels = ax.get_legend_handles_labels()
        if handles:
            by_label = dict(zip(labels, handles))
            ax.legend(by_label.values(), by_label.keys(), loc="upper left")

        # 只在首尾显示日期标签，避免拥挤
        if not df.empty:
            ticks = [df["trade_date"].iloc[0], df["trade_date"].iloc[-1]]
            ax.set_xticks(ticks)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
            for label in ax.get_xticklabels():
                label.set_rotation(0)
                label.set_horizontalalignment("center")
