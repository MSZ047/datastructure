# HJC 给 CHY 的合稿交接说明（方案三 v2.0）

> 生成日期：2026-12-29  
> 对应文件：`docs/report_drafts/HJC_sections.md`、`docs/process_logs/HJC_P1_log.md`、`docs/process_logs/HJC_P2_reflection.md`

## 1. 已交付的报告章节

`docs/report_drafts/HJC_sections.md` 包含合稿器 `CANONICAL_SECTIONS` 要求的全部 4 个 HJC 章节，标题与编号已按契约书写，未使用带编号的三级标题：

| 章节 | 内容状态 | 说明 |
|---|---|---|
| 2.1 数据集构成与分层划分统计 | 可合入终稿 | 表格 10 列，五类 + 合计的“实收 − 排除 = 训练 + 验证 + 测试”全部闭合；含 Black Sport、Precessed −13、Augmented 12,991 三项发现与排除数为 0 的复核说明 |
| 3.3 标签映射与混淆矩阵评测模块 | 可合入终稿 | 模块设计 + 11 组测试记录表（`rose_engine test-ds` 共 48 项全部通过）；表内“真实预测对拍”已注明仅验证 `cm-from-csv` 功能，不作为团队最终数字 |
| 6.2 混淆矩阵与错误混淆图分析 | 等正式输出后自动回填 | 所有评测数字使用 `{{BIND:...}}` 令牌（trad_*、deep_*、acc_gain_pp、best_k 等），引用 `{{FIG:outputs/figures/cm_dual_comparison.png|...}}`；待 `outputs/cm_trad.csv`、`outputs/cm_deep.csv`、`outputs/bench.json` 与双混淆矩阵图就绪后即可绑定 |
| 6.3 典型错分与翻盘案例剖析 | 等正式输出后复核样本编号 | 给出选样规则、五类错误成因观察框架、翻盘案例定义与后端等价性区分；正式报告中不写死任何个人预研编号 |

2.1 节结论文字（可直接引用）：

- 唯一正式数据源为 Original 原图 2,458 张（335 / 316 / 712 / 668 / 427），排除 0 张，按团队统一清单划分训练 1,720 / 验证 245 / 测试 493，测试集逐类 69 / 63 / 142 / 134 / 85。
- `Black Sport` 为原始 Test 目录黑斑病拼写错误（67 张），已通过别名映射合并到 0 类，黑斑病合计 335 张。
- Precessed 共 2,445 张，比 Original 少 13 张（干叶 −10、虫孔 −3，另 1 张黑斑病 Train→Test），不参与本组实验。
- Augmented 共 12,991 张（增强 Train 12,500 + Test 491），不能与 Original 相加，完全排除。
- dHash 阈值由 2 收紧为 1 后排除 0 张；全库两两最小距离 2 恰为 3 对，≤1 为 0 对。

6.3 节分析思路（已写入正文，供合稿/答辩复用）：

1. 虫孔 → 健康叶：小孔面积小、颜色浅，在 512 维全局平均池化特征中被大片叶面稀释。
2. 霜霉病 ↔ 黑斑病：霜霉病大片黄化/枯斑与黑斑病褐色坏死斑在颜色纹理上重叠，背景颜色与光照会加剧偏置。
3. 黑斑病 → 健康叶或霜霉病：早期零星小斑点被整叶绿色主导，全局特征不敏感，建议引入局部 patch 或病斑占比特征。
4. 健康叶 → 虫孔：红褐/暗色健康叶存在域偏移或疑似标签噪声，需人工复核。
5. 虫孔 → 黑斑病：深色圆孔透出背景，外观类似黑色圆斑，需局部纹理/边缘特征辅助。
6. 翻盘与等价性要区分：仅特征或 K 变化导致的预测翻转才算翻盘；`sort` 与 `heap`、`scan` 与 `hash` 必须 100% 一致，不一致是正确性缺陷而非翻盘。

## 2. 口径警告：不要使用旧报告与旧输出里的数字作为团队最终结果

- 仓库中 `report/玫瑰花叶病虫害检测系统_课程设计报告.docx` 与 `src/report_content_*.py` 是 HJC 个人预研版，内部传统特征是 58 维、深度特征是个人自提 `data/features_deep.npz`，样本编号为 `S0001…S2458`，其中 91.89% / 84.18%、6.2 矩阵表、6.3 的 S 编号样本均不是团队统一口径，**不得合入终稿**。
- 已做独立核对：团队冻结的 `artifacts/features_deep_512.bin` 与 `data/features_deep.npz` 原始 512 维特征不一致（按 `rel_path` 对齐后没有一行完全相同）。用 `artifacts/features_deep_512.bin` 和仅用训练集拟合的 `artifacts/deep_512_norm.json` 做纯 Python 暴力 KNN 预演（非正式引擎输出，仅供团队提前排查问题，禁止写入报告）：

| 预演项 | 结果 |
|---|---|
| 验证集 K=1 / K=3 / K=5 | 209/245 = 85.31% / 214/245 = 87.35% / 214/245 = 87.35% |
| 测试集 K=1 | 439/493 = 89.05% |
| K=1 测试集最大误分方向 | 虫孔→健康叶 23 张；霜霉病→黑斑病 12 张；黑斑病→霜霉病 5 张；健康叶→虫孔 5 张；虫孔→黑斑病 4 张 |

该预演说明：正式引擎跑出的团队数字很可能与 91.89% 不同，6.2/6.3 必须等 `rose_engine` 切换正式后端后以 `outputs/cm_trad.csv`、`outputs/cm_deep.csv`、`outputs/pred_*.csv`、`outputs/err_*.csv` 为准。

## 3. HJC 侧已完成的代码与验证（当前 main）

- 提交：`1298869`（`fix(src_c): 修复混淆矩阵原子失败并统一接入 rose_engine test-ds`）、`194efe2`（合入 CHY PR #4）。
- 已接入统一入口：`rose_engine test-ds`（48/48 通过）、`rose_engine cm-from-csv <pred.csv> <cm.csv> <misclassified.csv> [true_id pred_id]`。
- 已修复：`cm_add_sample` 先校验后累加（原子失败）、`cm_save_misclassified_csv` 注释与返回值一致、`label_map.h` / `confusion_matrix.h` 复用 `common.h`、CI 增加 `test-ds`（Release + ASan/UBSan）。
- 已修正 2.1 台账：`outputs/ledger_2_1.md` 表格数据行从 11 列改为 10 列（`src/run_hjc_plan.py` 同步修改）；`outputs/ledger_2_1.csv` 仍保留 `kept` 列，数字已核对无误。
- 当前 `rose_engine` 仍链接 `tests/stub_handlers.c`（`test-ds` 其余队友部分为开发桩），待 XDH/LWF 模块与 `src_c/cli_bridge.c` 合入后自动切换为正式引擎。

## 4. 合稿时请 CHY 注意

1. `HJC_sections.md` 中所有 `{{BIND:...}}` 关键字均已存在于 `assemble_report.load_and_verify_outputs()` 的绑定字典（trad_total / trad_correct / trad_accuracy_pct / trad_macro_f1 / cm_trad_top_err / deep_* / acc_gain_pp / best_k），不需要新增绑定实现。
2. 6.2 节引用了 `outputs/figures/cm_dual_comparison.png`，需先由 `src_py/plots.py --all-from-outputs` 基于正式输出生成该图，否则合稿器会因缺图拦截。
3. `HJC_P1_log.md` 与 `HJC_P2_reflection.md` 已按真实时间线书写（12-28 下午至晚间、12-29 09:48–15:20 及随后整理），未出现同一天写成多天排期的问题；5 人分工表、姓名、学号等由合稿/各成员本人补充。
4. 本人未修改 `tests/stub_handlers.c` 以外的队友代码，也未把个人 `native/` / `src/` 预研内容混入正式评测链路。
