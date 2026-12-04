# Return-Curve Similarity Selection

简体中文 | [English](README.en.md)

`skill-return-curve-similarity` 是一个独立的 QuantSkills Community Project，用于执行 `Return-Curve Similarity Selection` 方法，并按冻结的时间边界输出可审计的研究结果。

## 适用边界

- 适用于：使用本仓库声明的 `Return-Curve Similarity Selection` 方法处理本地因子面板。
- 方法专属的排除条件和失败规则见 `SKILL.md`。
- Valid 和 OOS/holdout 不得违反 `SKILL.md` 中的冻结与防泄漏规则。

## 技术流程与两种输入模式

```mermaid
flowchart LR
 A[冻结 manifest] --> B{输入模式}
 B -->|panel| C[逐日标准化并构造多空尾部收益]
 B -->|curves| D[读取已实现 portfolio return / spread]
 C --> E[收益成熟与完整日历审计]
 D --> E
 E --> F[带符号 Pearson 相关]
 F --> G[Complete-linkage 阈值切树]
 G --> H[代表因子、排除表与审计收据]
```

| 模式 | 必需列 | 说明 |
|---|---|---|
| `--panel` | `date,ticker,forward_return,return_end_date` 加 manifest 因子列 | 从股票横截面构造因子组合收益 |
| `--curves` | `date,factor` 加 `portfolio_return` 或 `layer_spread` | 直接使用预计算日收益曲线；可选 `return_end_date` |

`--manifest` 在两种模式下都必需。Panel 模式中，有限前瞻收益必须满足 `formation_date < return_end_date <= train_end`；同一天混用不同成熟期限会失败。Curves 模式若提供 `return_end_date`，允许日期当天已经实现的收益，即 `date <= return_end_date <= train_end`。

## 方法原理

该方法按训练期因子组合收益曲线的有符号 Pearson 相关性去除冗余，不使用绝对相关。支持两种输入：

- `--panel`：从股票截面因子值和已成熟的 forward return 生成每日多空尾部收益差；
- `--curves`：直接读取预计算的 `portfolio_return` 或 `layer_spread` 曲线。

面板模式对每日因子值使用 `ddof=0` z-score，按稳定 ticker 顺序处理并列，取上下尾部等权收益差。只有 `return_end_date <= train_end` 的收益可以进入训练曲线。完成曲线审计后计算有符号相关矩阵，以 `distance = 1 - correlation` 构造 Complete-linkage 树，并在 `correlation >= threshold` 的位置切树，因此不需要预先指定簇数。

## 组合构造、聚类与代表因子

Panel 模式逐日、逐因子使用可用股票：横截面以 `ddof=0` 做 z-score，按 `ticker` 稳定打破排序并列，取上下 `tail_fraction` 等权组合，计算“上尾平均收益减下尾平均收益”。低于 `min_cross_section` 或横截面常量的日期会留下明确失败原因。

对完整 Train 日历上的曲线计算带符号 Pearson 相关：

```text
similarity(i,j) = corr(return_i, return_j)
distance(i,j) = 1 - similarity(i,j)
cut_distance = 1 - threshold
```

Complete-linkage 保证同簇最远成员也达到声明阈值。使用带符号相关意味着负相关因子不会仅因绝对相关高而合并。代表分数为 `0.80 × Train mean/std 百分位 + 0.20 × 簇内平均距离中心性`，并列按因子 ID 打破。

## 代表因子与失败策略

- 曲线必须覆盖完整可用 Train 日历，不进行填补。
- 高负相关曲线不会因为绝对相关性高而被合并。
- 每组按 `0.80 × Train mean/std 分位 + 0.20 × 平均距离中心性` 选择真实代表因子。
- 未达到最小天数、曲线不完整或常量曲线均保留明确失败原因。
- 若没有任何可用曲线，仍写出 `factor_audit.csv` 和失败收据，再拒绝生成空因子集。

## 关键参数与输出

| 参数 | 含义 |
|---|---|
| `--threshold` | 同组最低有符号相关性，范围 `(0, 1]` |
| `--min-train-days` | 因子收益曲线的最少训练日 |
| `--min-cross-section` | panel 模式下每日最少可用股票数 |
| `--tail-fraction` | panel 模式下每侧股票占比，范围 `(0, 0.5]` |
| `--manifest` | 必需的冻结候选因子清单 |

输出包括 `ranked_factor_set.json`、`cluster_members.csv`、`excluded_factors.csv`、`factor_audit.csv`、`train_correlation.npy`、`train_portfolio_returns.npy` 和 `audit_receipt.json`。

## 适用场景与限制

- 适合无需预设簇数、希望用可解释相关阈值直接去冗余的任务。
- 结果依赖收益口径、持有期、尾部比例和 Train 样本区间。
- 有符号相关会保留方向相反的因子；若需要绝对相关去重，应使用不同协议。
- Complete-linkage 要求组内所有成员均满足间接的最远距离约束。
- 样本内收益曲线相似不代表未来收益稳定。

## 研究披露

- 数据来源：仅使用公开数据、用户提供的本地数据或用户有权使用的材料，并记录数据血缘。
- 假设：明确时间语义、股票池、因子方向、缺失值和标签可用性。
- 参数：保存阈值、随机种子、时间切分、预处理和方法设置。
- 限制：披露样本依赖、不稳定性、近似计算、数据缺失和未覆盖的市场环境。
- 风险边界：所有产物仅用于量化研究与教育。

## 当前状态

- Catalog: `02.factor-selection`
- Workflow: `factor-screening`
- Validation: `runnable`
- License: `GPL-3.0-only`

当前仓库包含经过 smoke 测试的 Python CLI、独立依赖、合成示例和 pytest 测试。

## 可运行实现

```bash
python -m pip install -r requirements.txt
python scripts/run_return_curve_similarity.py \
  --curves /path/to/train_returns.parquet \
  --manifest /path/to/factors.json \
  --threshold 0.90 \
  --min-train-days 20 \
  --output-dir /path/to/output \
  --train-start 2020-01-01 \
  --train-end 2023-12-31
python -m pytest -q
```

核心结构化输出为 `ranked_factor_set.json`，其 Profile 为 `ranked-factor-set` 1.0.0；其余文件用于方法审计与复现。

## 入口

- `SKILL.md`：权威 Skill 指令和 QuantSkills frontmatter。
- `references/algorithm.md`：输入模式、成熟规则、公式、复杂度和实现映射。
- `references/protocol.md`：时间边界、输入审计和输出验收。
- `references/source_boundary.md`：数据、许可证、隐私和研究风险边界。

## 声明

本项目仅用于量化研究与教育，不构成投资建议、收益保证或生产上线批准。
