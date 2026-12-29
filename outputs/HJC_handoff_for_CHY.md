# HJC 给 CHY 的合稿交接说明（方案三 v2.0）

> 更新时间：2026-12-29 16:20  
> 对应文件：`docs/report_drafts/HJC_sections.md`、`docs/process_logs/HJC_P1_log.md`、`docs/process_logs/HJC_P2_reflection.md`  
> 基准：已同步到 `main` 最新提交 `97e3e59`（含 PR #5 NCC 聚类新划分、PR #6 归一化 18 维传统特征）

## 1. 已交付的报告章节

`docs/report_drafts/HJC_sections.md` 包含合稿器 `CANONICAL_SECTIONS` 要求的全部 4 个 HJC 章节，编号与契约一致，未使用带编号的三级标题：

| 章节 | 内容状态 | 说明 |
|---|---|---|
| 2.1 数据集构成与分层划分统计 | 可合入终稿 | 表格 10 列；按最新 `artifacts/split_manifest.csv`（NCC≥0.96 聚类分组后分层 7:1:2）：训练 1,720 / 验证 247 / 测试 491；五类 + 合计全部闭合，排除 0 张；含 Black Sport、Precessed −13、Augmented 12,991 与近重复复核说明 |
| 3.3 标签映射与混淆矩阵评测模块 | 可合入终稿 | 模块设计 + 11 组测试记录表（`rose_engine test-ds` 共 48 项全部通过）；“真实预测对拍”按最新 491 行口径写明，且仅用于验证 `cm-from-csv` 功能，不作为团队最终数字 |
| 6.2 混淆矩阵与错误混淆图分析 | 等正式输出后自动回填 | 全部评测数字使用 `{{BIND:...}}` 令牌（trad_*、deep_*、acc_gain_pp、best_k 等），引用 `{{FIG:outputs/figures/cm_dual_comparison.png|...}}`；行和核对写为 67 / 63 / 143 / 133 / 85，合计 491 |
| 6.3 典型错分与翻盘案例剖析 | 等正式输出后复核样本编号 | 给出选样规则、五类错误成因观察框架、翻盘与后端等价性的区分；正式报告不写死任何个人预研编号 |

2.1 节最新结论（可直接引用）：

- 唯一正式数据源为 Original 原图 2,458 张（335 / 316 / 712 / 668 / 427），排除 0 张；按最新 `artifacts/split_manifest.csv`（sha256 `a9a05c66cb71…`，YB 按 64×64 灰度 NCC≥0.96 近重复聚类分组后分层 7:1:2）划分：
  - 训练 1,720：234 / 221 / 498 / 468 / 299
  - 验证 247：34 / 32 / 71 / 67 / 43
  - 测试 491：67 / 63 / 143 / 133 / 85
- 旧版（PR #2/#3 时期）的 245 / 493 划分已被 PR #5 取代，请勿再引用 69 / 63 / 142 / 134 / 85 这组旧测试数。
- `Black Sport` 为原始 Test 目录黑斑病拼写错误（67 张），已通过别名映射合并到 0 类，黑斑病合计 335 张。
- Precessed 共 2,445 张，比 Original 少 13 张（干叶 −10、虫孔 −3，另 1 张黑斑病 Train→Test），不参与本组实验。
- Augmented 共 12,991 张（增强 Train 12,500 + Test 491），不能与 Original 相加，完全排除。
- `data/class_inventory.csv`、`outputs/ledger_2_1.md/.csv`、`outputs/split_manifest.csv` 与 `data/split.csv` 已按最新清单重算；此前 `ledger_2_1.md` 数据行多一列导致的错位已修复（脚本 `src/run_hjc_plan.py` 同步修改）。

## 2. 口径警告：不要使用旧报告或 HJC 个人预研数字作为团队最终结果

- 在最新 NCC 划分下，HJC 个人预研管线（传统 58 维手工特征 + 个人自提 ResNet18 深度特征 + 自有 ctypes KNN）重算结果为：
  - 传统 58 维：验证 K=5（211/247 = 85.43%），测试 426/491 = 86.76%；
  - 深度 512 维：验证 K=1（225/247 = 91.09%），测试 443/491 = 90.22%，误分 48 张。
- 这些数字与 HJC 旧报告（旧划分下的 91.89% / 84.18%）都不是团队统一口径：团队传统特征是 CHY 定义并归一化的 18 维 `artifacts/features_trad_18.bin`，深度特征是 YB 的 `artifacts/features_deep_512.bin`（预处理方式与 HJC 个人深度特征不同，实测两者原始特征不一致）。
- `report/玫瑰花叶病虫害检测系统_课程设计报告.docx`、`report/figures/*` 与 `src/report_content_*.py` 仍是 HJC 个人旧版（含 58 维、S 编号、旧划分、3 人分工表与占位符），只作个人参考，**不合入正式报告**。

## 3. 独立预演（非正式引擎输出，仅供团队提前核对，禁止写入报告）

为避免等全部 C 模块联调后才发现口径问题，HJC 用纯 Python 暴力 KNN 对团队冻结的 `.bin` 做了独立预演。核对时确认：`artifacts/features_deep_512.bin` 与 `artifacts/features_trad_18.bin` 都已经是**按新训练集归一化后的特征**（训练集逐列均值约 0、标准差约 1）；`deep_512_norm.json` / `norm_stats_trad_18.json` 记录的是已应用的训练集统计量，**在线查询与推理时不要再对库向量重复标准化**。

| 预演项 | 深度 512 维（`artifacts/features_deep_512.bin`） | 传统 18 维（`artifacts/features_trad_18.bin`） |
|---|---|---|
| 验证集 K=1 / K=3 / K=5 | 226/247 = 91.50% / 222/247 = 89.88% / 224/247 = 90.69% | 208/247 = 84.21% / 209/247 = 84.62% / 208/247 = 84.21% |
| 按“验证最高、并列取较大 K”选定 K | 1 | 3 |
| 测试集准确率 | 448/491 = 91.24% | 418/491 = 85.13% |
| 宏平均 F1 | 89.85% | 83.51% |
| 准确率差（深度 − 传统） | +6.11 个百分点 | — |
| 最大单向混淆对 | 虫孔→健康叶 27 张；霜霉病→黑斑病 7 张；黑斑病→霜霉病 4 张；健康叶→虫孔 2 张 | 虫孔→健康叶 33 张；健康叶→虫孔 11 张；干叶→霜霉病 7 张；霜霉病→黑斑病 6 张 |

深度 512 维 K=1 测试集预演矩阵（行=真实、列=预测）：

```text
[[62,  4,  0,  1,  0],
 [ 7, 55,  0,  1,  0],
 [ 0,  0,143,  0,  0],
 [ 0,  0,  0,131,  2],
 [ 1,  0,  0, 27, 57]]
```

传统 18 维 K=3 测试集预演矩阵：

```text
[[62,  4,  0,  1,  0],
 [ 6, 54,  3,  0,  0],
 [ 0,  7,136,  0,  0],
 [ 3,  0,  1,118, 11],
 [ 1,  2,  1, 33, 48]]
```

再次说明：上表只是 Python 预演，**不是正式 `rose_engine` 输出**，不得直接写入报告或冒充 `outputs/cm_*.csv`；正式数字必须由 `rose_engine select-k` / `predict-batch` 产出，并用 `assemble_report.py --audit-data` 对账。如果正式结果与预演不一致，应优先排查特征归一化是否被重复应用、行顺序、K 候选与平票规则。

## 4. HJC 侧已完成的代码与验证（当前 main）

- 提交：`1298869`（修复混淆矩阵原子失败并统一接入 `rose_engine test-ds`）、`194efe2`（合入 CHY PR #4）。
- 已接入统一入口：`rose_engine test-ds`（48/48 通过）、`rose_engine cm-from-csv <pred.csv> <cm.csv> <misclassified.csv> [true_id pred_id]`。
- 已修复：`cm_add_sample` 先校验后累加（原子失败）、`cm_save_misclassified_csv` 注释与返回值一致、`label_map.h` / `confusion_matrix.h` 复用 `common.h`、CI 增加 `test-ds`（Release + ASan/UBSan）。
- 当前 `rose_engine` 仍链接 `tests/stub_handlers.c`（`test-ds` 其余队友部分为开发桩），待 XDH/LWF 模块与 `src_c/cli_bridge.c` 合入后自动切换为正式引擎。

## 5. 合稿时请 CHY 注意

1. `HJC_sections.md` 中所有 `{{BIND:...}}` 关键字均已存在于 `assemble_report.load_and_verify_outputs()` 的绑定字典（trad_total / trad_correct / trad_accuracy_pct / trad_macro_f1 / cm_trad_top_err / deep_* / acc_gain_pp / best_k），不需要新增绑定实现。
2. 6.2 节引用了 `outputs/figures/cm_dual_comparison.png`，需先由 `src_py/plots.py --all-from-outputs` 基于正式输出生成该图，否则合稿器会因缺图拦截。
3. 合稿器的数据对账会读取 `artifacts/samples_meta.csv` 的最新测试集逐类数量（67 / 63 / 143 / 133 / 85），旧的 `outputs/HJC_Plan执行记录.md` 中 D5/D10 备注仍保留个人历史文字，不含正式报告章节，不影响合稿。
4. `HJC_P1_log.md` 与 `HJC_P2_reflection.md` 已按真实时间线书写（12-28 下午至晚间、12-29 09:48–16:20），未出现同一天写成多天排期的问题；5 人分工表、姓名、学号等由合稿/各成员本人补充。
5. 本人未修改 `src_c` 中队友负责的模块代码，正式评测链路仍以团队统一引擎为准。
