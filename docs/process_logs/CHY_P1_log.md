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

## 阶段二：D3–D4 真实数据集 18 维特征批量提取与单图一致性验证 `[待执行]`

- **前置依赖**：等待 YB 交付真实数据集分层划分文件 `samples_meta.csv` 及仅训练集拟合的 `norm_stats.json`。
- **计划执行与验收项**：
  1. 运行 `extract_trad.py` 批量生成真实数据集 `feat_trad_raw.bin` 与 `feat_trad_norm.bin`，校验 `RFEAT001` 文件头与总字节数 `24 + n_samples * 18 * 4` 精确匹配。
  2. 抽样验证批量提取向量与单图接口提取向量的最大绝对误差 `< 1e-6`，并检查全矩阵零 `NaN`/`Inf`。
  3. 记录真实运行命令、耗时与校验结果（待实测后回填）。

---

## 阶段三：D5–D6 C11 引擎跨成员联调（切换真实后端）`[待执行]`

- **前置依赖**：等待 XDH（`data_io.c`、`hash_table.c`、`benchmark.c`、`confusion_graph.c`）、LWF（`max_heap.c`、`knn.c`）、HJC（`label_map.c`、`confusion_matrix.c`）交付各自 C11 源码并通过单元测试。
- **计划执行与验收项**：
  1. 将构建目标从 `tests/stub_handlers.c` 切换至团队联调桥接层，在 `-std=c11 -Wall -Wextra -Wpedantic` 与 ASan/UBSan 下零警告零内存错误编译通过。
  2. 依次运行 `rose_engine test-ds`、`test-ae --e-dist 1.5 --trace`、`verify-equiv`、`select-k`，确认 `stub_mode: false` 且全排序与定容最大堆 100% 等价。
  3. 对真实黑斑病测试图运行 `demo_cli.py --anti-leak-test`，留存 `0_fake_HealthyLeaf.jpg` 改名零偏差日志。

---

## 阶段四：D7–D8 真实实验全量出图与数据对账 `[待执行]`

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
