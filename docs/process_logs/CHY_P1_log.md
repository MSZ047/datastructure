# 成员 CHY 个人开发过程日志（P1）

> 责任人：CHY（系统架构与跨模块契约统稿、C11 CLI 路由骨架、传统 18 维视觉特征工程、交互演示与防泄露测试工具、学术 300 DPI 出图脚本、Word 自动化合稿与 D10 质检审计器）  
> 记录纪律：严格区分 **`[已完成]`** 与 **`[待执行]`**，只记录本工作区真实发生的设计决策与实测命令结果；严禁虚构尚未开展的实验数据、时间戳或代写队友（YB / XDH / LWF / HJC）日志。

---

## 阶段一：D1–D2 架构冻结与 CHY 独立模块交付 `[已完成]`

### 1. 跨模块接口与契约冻结 `[已完成]`
- **交付物**：
  - `docs/CONTRACTS_CHY.md`：冻结 `RFEAT001` 24 字节小端二进制头协议、传统 18 维特征严格顺序与数学定义、`predict-one` JSON 输出格式、`outputs/bench.json`、`outputs/cm_*.csv`、`outputs/pred_*.csv` 及结构图追踪日志 `s1_trace.json` / `s2_trace.json` 格式。
  - `configs/default.json`：统一冻结随机种子 `seed = 42`、分层比例 `7:1:2`、$K$ 候选集 `[1, 3, 5, 7, 9]`、默认 $K = 3$、`DIST_EPS = 1e-12`、传统特征阈值（`256×256`、`0.15`、`0.20`、`1e-12`）与 5 类中英文规范名称及拼写别名（如 `"black sport"` → `"Black Spot"`）。
  - `src_c/common.h` 与 `src_c/cli_handlers.h`：冻结 `OpsCounter`、`NeighborItem`、`SampleRecord`、`RoseBackend`、`RoseLookup` 及 9 个子命令回调结构体，明确 C11 引擎与队友核心模块（XDH / LWF / HJC）的零侵入边界。
  - `requirements-core.txt`：收敛跨平台轻量依赖（`numpy`、`Pillow`、`matplotlib`、`python-docx`、`pytest`），无需 PyTorch 即可在 Windows 与 WSL Linux 复现全部非深度模块。
- **关键工程决策**：采用 `cli_handlers.h` 回调接口 + 独立 `tests/stub_handlers.c` 开发桩，既保证 CHY 在 D2 即可端到端自测 CLI 路由、UTF-8 输出与防泄露工具，又严格不越界编写队友的 `max_heap.c`、`knn.c`、`hash_table.c`、`data_io.c`、`confusion_matrix.c` 核心实现。

### 2. 报告自动化合稿与 D10 终审审计器交付 `[已完成]`
- **交付物**：
  - `src_py/assemble_report.py`：实现 `load_and_verify_outputs()` 数学对账（5×5 非负整数检查、`samples_meta.csv` 测试集逐类行和核对、`sum(diag)/sum(all) == accuracy` $10^{-9}$ 容差校验）、Plan 3 v2.0 规范顺序 Markdown→DOCX 合稿器（自动剥离无关的旧模板专页与内部答辩速查块，保留公共 §4.4；统一 SimSun/Microsoft YaHei/Calibri 排版；支持双大括号数据绑定令牌替换与 300 DPI PNG 嵌入）、默认硬性发布门禁（缺失实测数据或残留任何六角括号提示符、待办标记、未绑定令牌时拒绝输出终稿）以及 `--audit-docx` / `--audit-data` 审计模式。
  - `docs/report_drafts/CHY_sections.md`：完成 1.1 摘要、2.2.1 传统 18 维视觉特征工程（含 18 维完整定义与病理学映射表）、4.3 实验一与实验二对照设计（含 `0_fake_HealthyLeaf.jpg` 黑盒防泄露协议）、图 1/2/3 标准图注及 CHY 专属答辩必背题速查；所有实验指标槽位全部采用自动化数据绑定令牌标注，零伪造数据。
  - `docs/process_logs/CHY_P1_log.md`、`docs/process_logs/CHY_P2_reflection.md` 与 `docs/PPT_OUTLINE_CHY.md`：完成个人过程日志、技术反思与 10 页五人分工答辩 PPT 蓝图。
- **本阶段真实验证记录**（详细输出已留档于验收记录）：
  - `python3 src_py/assemble_report.py --help`：正常输出完整 CLI 参数说明（退出码 `0`）。
  - 预览合稿烟雾测试（`--allow-draft --out /tmp/test_draft_report.docx`）：正常生成带预览警示头部的文档（退出码 `0`）。
  - D10 审计器拦截测试（`--audit-docx /tmp/test_draft_report.docx`）：准确检出预览版中残留的模板提示符、未绑定数据令牌与预览横幅，返回非零退出码 `1`。
  - 洁净文档放行测试（对 `/tmp` 构造的无占位符规范 `.docx` 执行 `--audit-docx`）：返回 `0` 项拦截问题，退出码 `0`。
  - 全部临时测试文件已于验证后清理，保持真实 `outputs/` 目录洁净无任何合成假数据。

---

## 阶段二：D3–D4 真实数据集 18 维特征批量提取与单图一致性验证 `[已完成]`

- **协同落地**：
  1. PR #4（合并提交 `234156e`）合入 `src_c/main.c`、`src_c/cli_handlers.h`、`src_py/extract_trad.py`、`src_py/demo_cli.py`、`src_py/plots.py`、`src_py/assemble_report.py`、`tests/test_integration.py` 及 CHY 专属文档，Ubuntu + Windows 双平台 CI 全绿。
  2. YB 于 PR #6（`a0bf9d2`）调用 CHY 的 `src_py/extract_trad.py` 对全量 2,458 张原图完成批量提取与仅训练集拟合标准化，正式导出 `artifacts/features_trad_18.bin`（精确 `177,000 B = 24 + 2458 × 18 × 4`）与 `artifacts/norm_stats_trad_18.json`。
- **真实验证结果**：
  - 对 `artifacts/demo_samples/` 下全部 25 张真实演示图执行 `python3 -m src_py.extract_trad --manifest artifacts/demo_samples_index.csv --dataset-root artifacts/demo_samples --path-col demo_file --out-npy /tmp/demo_trad_25.npy --verify-consistency 25`：单图与批量最大绝对误差 `max|diff| = 0.00000000e+00 (< 1e-5)`，零 `NaN`/`Inf`。

---

## 阶段三：D4–D5 C11 真引擎跨成员联调与中期单图演示留档（P1-D5）`[已完成]`

- **联调现状**（同步至 `origin/main` `a18cf34`，含 PR #7–#12）：
  - XDH（`seq_list`/`hash_table`/`data_io`/`timer`/`benchmark`）、LWF（`max_heap`/`knn`/`test_suite`/`cli_bridge`）、HJC（`label_map`/`confusion_matrix`/`cm_from_csv`）及 YB（`engine_bridge`/`ds_selftest`/`confusion_graph`）已全部合入主线，`rose_engine` 正式切换为全真实 C11 引擎（`stub_mode: false`、`mock_knn: false`）。
- **本阶段真实验证记录**：
  1. 双模式编译与 CTest：`./build.sh`（Release）与 `./build.sh --debug`（ASan + UBSan）零警告构建通过；`ctest --test-dir build-debug --output-on-failure` 全部 5 组 C11 单测（`max_heap_lwf`、`knn_lwf`、`xdh_core_suite`、`benchmark_smoke`、`confusion_graph_suite`）100% 通过。
  2. 真实黑斑病样本单图预测与防泄露改名自测（命令：`python3 -m src_py.demo_cli --image artifacts/demo_samples/R00589.jpg --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv --norm-stats artifacts/norm_stats_trad_18.json --k 3 --backend heap --lookup hash --anti-leak-test`）：
     - 预测结果：`黑斑病 (Black Spot, label_id=0)`，Top-3 近邻 `R00640 (1.127440)`、`R00590 (1.207350)`、`R00992 (1.575427)`，投票 `[2, 1, 0, 0, 0]`，`OpsCounter`: `dist_calcs=1720, comparisons=1756, swaps_or_moves=38, extra_bytes=120 B`，`stub_mode: false`。
     - 恶意改名 `<tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg` 对照验证：`L2_diff = 0.0`，全字段 JSON 100% 字节级一致。
  3. 端到端出图与数据对账联调预演（仅输出至 `/tmp`，不污染正式 `outputs/`）：使用真引擎 `test-ds`（S1/S2 trace）、`predict-batch`、`bench`、`predict-one` 全量驱动 `plots.py --all-from-outputs` 与 `assemble_report.py --audit-data`，全部 7 张 300 DPI 中文图一次出图无错、数据对账通过。
  4. 修复 `tests/test_integration.py` 中 `test_real_artifacts_demo_samples_when_available` 指向真实 `artifacts/features_trad_18.bin` 与 `artifacts/norm_stats_trad_18.json`，并补充真引擎防泄露与真实 S1/S2 trace 出图自动化测试。

---

## 阶段四：D7–D8 真实实验全量冻结出图与数据对账 `[待执行]`

- **前置依赖**：全队在真实测试集产出 `outputs/cm_trad.csv`、`outputs/cm_deep.csv`、`outputs/bench.json`、`outputs/select_k.csv`、`outputs/pred_trad.csv`、`outputs/pred_deep.csv` 及结构追踪 JSON。
- **计划执行与验收项**：
  1. 运行 `python3 src_py/assemble_report.py --audit-data --outputs-dir outputs --meta <samples_meta.csv>`，确认 5×5 混淆矩阵每行和与 `samples_meta.csv` 测试集逐类数量 100% 吻合且准确率误差 `< 1e-9`。
  2. 运行 `python3 src_py/plots.py --all-from-outputs --outputs-dir outputs` 基于真实 `outputs/` 文件一键生成 300 DPI `fig1_system_architecture.png`、`figA1_knn_heap_flowchart.png`、`figS1_hash_collision.png`、`figS2_maxheap_siftdown.png`、`fig2_bench_comparison.png`、`fig3_single_predict_demo.png`、`cm_dual_comparison.png`，核查中文字体无乱码、无遮挡。

---

## 阶段五：D9–D10 五人合稿、终稿硬门禁审计与答辩预演 `[待执行]`

- **前置依赖**：YB / XDH / LWF / HJC 各自提交负责章节的 `docs/report_drafts/*.md` 及各自独立的 `P1`、`P2` 过程日志。
- **计划执行与验收项**：
  1. 不带 `--allow-draft` 运行 `python3 src_py/assemble_report.py --meta <samples_meta.csv> --out outputs/Rose_Leaf_Disease_Report_Plan3.docx`，要求通过硬性发布门禁一次性生成正式终稿。
  2. 运行 `python3 src_py/assemble_report.py --audit-docx outputs/Rose_Leaf_Disease_Report_Plan3.docx --audit-data --outputs-dir outputs --meta <samples_meta.csv>`，要求退出码严格为 `0`。
  3. 按 `docs/PPT_OUTLINE_CHY.md` 完成 10 页 PPT 实测数据回填、五人串讲计时与现场 Demo 断网备份演练。
