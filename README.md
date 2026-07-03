# 新时代回测系统

A股日线/分钟线事件驱动回测框架，数据直接复用本地 parquet 文件，不额外拉取数据。

## 快速开始

```bash
cd /d/D/2026_06_新时代回测

# 日线回测示例
python main.py --freq daily --symbols 000001.SZ 000528.SZ --start 2020-01-01 --end 2024-12-31

# 分钟线回测示例
python main.py --freq minute --symbols 000001.SZ --start 2024-06-18 --end 2024-06-20
```

## 项目结构

```
.
├── backtest/          # 回测引擎（数据读取、撮合、主循环、绩效）
├── common/models.py   # 共享数据模型（Bar/Order/Trade/Portfolio）
├── strategies/        # 策略实现
├── 策略描述/          # 手写策略想法，模型读取后实现为代码
├── output/            # 回测输出，按策略名分子目录
├── main.py            # 入口脚本
└── requirements.txt   # 依赖
```

## 数据来源

读取固定目录，不联网：

- 日线：`D:\D\个股监测开发及数据存储\date_data\*.parquet`
- 分钟线：`D:\D\个股监测开发及数据存储\minite_data\*.parquet`

## 添加新策略

1. 在 `策略描述/` 下新建 `.md` 文件，写明入场、出场、仓位、过滤条件。
2. 或在 `strategies/` 下继承 `backtest.strategy.Strategy` 实现 `on_bar`。
3. 在 `main.py` 里替换使用的策略类。

## 输出说明

每次回测输出按策略名归类，生成独立目录 `output/<策略名>_<时间戳>/`，避免文件散乱：

- `portfolio.csv` —— 净值/现金/持仓市值序列
- `report.txt` —— 绩效报告
- `chart.png` —— 综合图表，包含：
  - 总资产曲线（含买入/卖出标记）
  - 现金余额变化
  - 累计收益率曲线
  - 历史回撤曲线
