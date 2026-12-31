# 成员 HJC 个人开发过程日志（P1）

> 责任人：HJC（基础 C11 模块 `label_map` / `confusion_matrix`、`cm-from-csv` 子命令、样本清点核算、测试记录与误分看图分析）  
> 记录纪律：只记录本人工作区真实发生的操作与可核对证据（Git 提交、文件产物、终端日志），按真实日期与时间先后书写；不虚构尚未完成的结果，不代写队友内容。

---

## 阶段一：数据集摸底与个人基线搭建（2026-12-28 下午至晚间）`[已完成]`

- **完成内容**：在 Windows 本机完成 Original / Precessed / Augmented 三套数据清点与差异核对。Original 共 2,458 张（335 / 316 / 712 / 668 / 427）；Precessed 共 2,445 张，比 Original 少 13 张（干叶少 10 张、虫孔少 3 张，另有 1 张黑斑病由 Train 移至 Test）；Augmented 共 12,991 张（增强 Train 12,500 张 + Test 491 张），确认不能与 Original 相加并排除。
- **排雷记录**：发现原始 `Test` 目录下黑斑病目录拼写为 `Black Sport`（67 张），与 `Train` 下的 `Black Spot`（268 张）不一致，明确必须按英文类别名映射并兼容该别名。
- **dHash 阈值复核**：初版按汉明距离阈值 2 排除 3 对近重复图（有效 2,455 张）；逐对复核后把阈值收紧为 1，全部保留（有效 2,458 张）。全库两两距离最小值为 2，且恰为这 3 对，距离不大于 1 的对数为 0；复核过程沉淀为报告图 P2 的初版与修订版。
- **产物与证据**：`data/inventory.json`、`data/split.csv`、`results/dhash_pairs.txt`、`report/figures/figP2_initial.png`、`report/figures/figP2_revised.png`，以及 `F:\temp` 下 12-28 15:36–16:16 的管线、实验、演示与出图日志。

## 阶段二：迁入团队仓库并对齐统一数据划分（2026-12-29 上午至 14:31）`[已完成]`

- **09:48** 在个人分支 `feat/hjc-base-qa` 完成项目首次提交（`1caf78e`）；**10:25** 重跑回归测试并刷新测试产物（`d31c858`）；**10:37** 将个人工程整理迁入团队仓库主线（`caf570b`）。
- **11:06** 合入 YB 的数据集审计与分层 7∶1∶2 划分 PR #2（`ff03541`、`1031f35`）；**12:58** 在本地合并最新 `main`（`83650da`）。
- **14:22** 按 YB 当时的统一划分清单 `artifacts/split_manifest.csv` 重生成全部结果、图表与说明文档（`00dac60`）：当时为训练 1,720 / 验证 245 / 测试 493，五类实收 − 排除 = 训练 + 验证 + 测试逐行闭合，排除 0 张（该清单随后在 15:24 的 PR #5 中更新为 NCC 聚类口径，最新数字见阶段四）。
- **14:27** 合入 YB 的深度特征与演示样本 PR #3（`6021f51`、`2d2c6ea`、`e6ad826`），**14:31** 快进合并到 `main`。
- **验证**：`outputs/ledger_2_1.md`、`outputs/ledger_2_1.csv`、`outputs/split_manifest.csv`、`outputs/excluded_samples.csv` 均由 `src/run_hjc_plan.py` 重新生成并核对通过。

## 阶段三：按团队契约整改 C 模块并接入统一引擎（2026-12-29 14:55–15:20）`[已完成]`

- **接口统一**：`src_c/label_map.h` 改为包含 `src_c/common.h` 复用 `NUM_CLASSES`；`src_c/confusion_matrix.h` 复用 `SAMPLE_ID_MAX`，明细表上限 `MAX_SAMPLES` 为 1024，足以覆盖 493 张测试集并保留余量。
- **缺陷修复**：审查发现 `cm_add_sample` 先调用 `cm_add` 累加矩阵、后检查 `sample_id` 与容量的顺序缺陷，失败时会把矩阵“加脏”；改为先完成全部合法性检查再累加，并补充空编号、越界类别、明细表写满 1024 条后拒绝第 1025 条等边界测试，使自测项从 40 项增加到 48 项。同时把 `cm_save_misclassified_csv` 的注释改为与实现一致：成功返回写出的误分张数，打开文件失败返回 -1。
- **统一构建与入口**：`CMakeLists.txt` 把 `label_map`、`confusion_matrix`、`test_cm`、`cm_from_csv` 直接编入 `rose_engine`；`src_c/main.c` 增加 `test-ds` 与 `cm-from-csv` 子命令；CI 增加 Release 与 ASan+UBSan 下的 `test-ds` 步骤；删除 `src_c` 下旧的独立构建脚本，`src/run_hjc_plan.py` 改为调用统一可执行文件。
- **15:08** 本地运行 `build\rose_engine.exe test-ds` 返回码 0，输出“自测汇总：48 / 48 通过”“ALL TESTS PASSED”；**15:14** 提交 `1298869`（`fix(src_c): 修复混淆矩阵原子失败并统一接入 rose_engine test-ds`）。
- **15:18** 运行 `python -X utf8 src/run_hjc_plan.py --engine build/rose_engine.exe`，台账核算、自测、C 混淆矩阵对拍全部通过，`OVERALL: PASS`；**15:20** 合并 CHY 的 CLI 路由与可视化 PR #4（`194efe2`）。
- **产物与证据**：`src_c/label_map.h/.c`、`src_c/confusion_matrix.h/.c`、`src_c/cm_from_csv.h/.c`、`src_c/test_cm.h/.c`、`results/hjc_c_selftest.txt`、`outputs/HJC_Plan执行记录.md`。

## 阶段四：跟进最新 main 清单并同步个人预研管线（2026-12-29 15:55–16:20）`[已完成]`

- **15:55** 本地同步 `origin/main`，跟上 YB 新合入的 PR #5（`74ba638` / `ef19ec1`，近重复聚类由 dHash 改为 64×64 灰度 NCC≥0.96 后分层 7∶1∶2）与 PR #6（`a0bf9d2` / `97e3e59`，训练集归一化后的 18 维传统特征 `artifacts/features_trad_18.bin` 与 `artifacts/norm_stats_trad_18.json`）。
- 核对最新 `artifacts/split_manifest.csv` 与 `artifacts/samples_meta.csv`：2,458 张，训练 **1,720** / 验证 **247** / 测试 **491**，逐类测试数 **67 / 63 / 143 / 133 / 85**（清单 sha256 `a9a05c66cb71…`），五类“实收 − 排除 = 训练 + 验证 + 测试”继续全部闭合，排除 0 张。
- 用最新清单重跑个人预研管线以保持仓库内旧产物与新划分一致：`src/prepare_data.py --split-manifest artifacts/split_manifest.csv` 重写 `data/split.csv`、`data/inventory.json`、`data/class_inventory.csv`；`src/features.py --which trad/deep` 复用特征缓存并按新 split 刷新标注；`src/run_pipeline.py` 重算验证选参与测试指标；`src/run_experiments.py`、`src/check_acceptance.py`、`src/run_hjc_plan.py --engine build/rose_engine.exe` 全部返回 0。
- 个人预研管线在新划分下的结果（**个人 58 维传统特征与自提深度特征口径，非团队统一特征口径**）：传统 58 维验证选出 K=5（211/247 = 85.43%），测试集 426/491 = 86.76%；深度 512 维验证选出 K=1（225/247 = 91.09%），测试集 443/491 = 90.22%，误分 48 张、覆盖 7 个误分类对；`run_hjc_plan.py` 的台账核算、`rose_engine test-ds` 48 项自测与 C 混淆矩阵对拍全部通过（`OVERALL: PASS`）。`outputs/ledger_2_1.md`、`outputs/cm_test*.csv`、`outputs/err_test.csv`、`outputs/hjc_error_analysis.md` 已同步更新。
- 修复 `outputs/ledger_2_1.md` 核算表数据行比表头多一列“保留数”导致的错位问题（同步修改生成脚本 `src/run_hjc_plan.py`，Markdown 表严格保持 10 列，保留数由“实收 − 排除”隐式给出；CSV 仍保留 `kept` 列）；`src/prepare_data.py` 与 `src/run_hjc_plan.py` 中关于旧 dHash 划分的描述同步改为最新 NCC≥0.96 聚类划分。
- 按 CHY 合稿器的章节约定编写 `docs/report_drafts/HJC_sections.md`，交付本人负责的 2.1、3.3、6.2、6.3 四节正文；其中 2.1、3.3 为可直接合入的确定内容，6.2、6.3 的团队评测数字全部改用 `{{BIND:...}}` 数据绑定，等待统一引擎正式输出后再由合稿器自动回填与对账。
- 明确口径边界：经独立核对，团队冻结的 `artifacts/features_deep_512.bin` 与个人 `data/features_deep.npz` 原始特征不一致，个人预研结果不作为团队最终评测数字写入正式报告；6.2 与 6.3 必须以团队正式 `outputs/cm_*.csv`、`outputs/pred_*.csv` 与 `outputs/err_*.csv` 为准重新核验。
- 编写本人独立的 `docs/process_logs/HJC_P1_log.md`（本文件）与 `docs/process_logs/HJC_P2_reflection.md`，并整理给 CHY 的交接说明 `outputs/HJC_handoff_for_CHY.md`。
- **后续待办（依赖队友）**：等待 XDH 的 `hash_table` / `data_io` 与 LWF 的 `max_heap` / `knn` 模块及 `src_c/cli_bridge.c` 合入，把 `rose_engine` 从开发桩模式切换为正式引擎；随后运行正式 `predict-batch` 产出 `outputs/cm_trad.csv`、`outputs/cm_deep.csv`、`outputs/bench.json` 等文件，再由 `assemble_report.py` 回填本人 6.2、6.3 的绑定值并复核误分原图。
