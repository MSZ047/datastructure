# 基于机器视觉的玫瑰花叶病虫害检测系统（《数据结构》课程设计 · 选题 3 · 方案三 创新型）

纯 C11 自编 **K 近邻分类器**（手写归并排序 + 容量 K 大根堆两种后端、三级投票）与 **链地址法哈希表**（`sample_id → 特征库行号`），
配合冻结 **ResNet18 512 维**深度特征与自编 **18 维传统特征**，完成玫瑰叶片 5 类病害单标签整图分类。
Python 负责特征工程、实验编排、出图与对账，通过 `subprocess` 调用独立可执行程序 `rose_engine`（不用 ctypes）。

> 正式交付链路（Line B）：`src_c/` + `src_py/` + `artifacts/` + `configs/` + `rose_engine` CLI，详见 [`docs/MAINLINE.md`](docs/MAINLINE.md)。
> 早期 ctypes 原型目录（`src/`、`native/`、`data/`、`results/`）只在 git 历史里保留，**不在本提交包内**，不用于正式实验与演示。

## 1. 运行环境要求

- CMake ≥ 3.16、C11 编译器（GCC / Clang / MSVC / MinGW）
- Python 3.10+
- 轻量依赖（`requirements-core.txt`）：`numpy`、`pillow`、`matplotlib`、`pytest`、`python-docx`、`python-pptx`
  → 跑 C 引擎、传统特征、单图演示、出图、对账只需要这些，**不需要 PyTorch**
- 只有重提深度特征或跑深度在线单图 `query_deep.py` 才需要 PyTorch/torchvision（`requirements-extract.txt`，CUDA 权重 `resnet18-f37072fd.pth` 已缓存于 `~/.cache/torch/hub/checkpoints/`）

## 2. 两步快速跑通（无原图也可跑）

**① 编译**

```bash
./build.sh                 # Linux/macOS → build/rose_engine（Release）
./build.sh --debug         # Debug + ASan/UBSan → build-debug/rose_engine
# Windows：双击 build.bat，或 cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --config Release
```

**② 测试**

```bash
./build/rose_engine test-ds    # 数据结构全量自测：HJC 48 项 + HashTable + SeqList + MaxHeap/KNN + ★ConfusionGraph
./build/rose_engine test-ae    # A–E 边界样例：K=3→1 霜霉病，K=1→3 健康叶
ctest --test-dir build --output-on-failure          # 5 个测试目标
python tests/test_integration.py                    # 22 项集成测试（含防泄漏、防泄漏改名、出图模板）
```

## 3. 数据与特征资产（`artifacts/` 已随包提供）

- 统一划分：`artifacts/split_manifest.csv` —— Original 原图 2,458 张，64×64 灰度 NCC≥0.96 同源聚类后按簇分层 7:1:2（seed 42）：
  **train 1,720 / val 247 / test 491**；`sample_id` 为 `R00000`～`R02457`，`row_idx` 即 `.bin` 行号。
- 特征：`features_deep_512.bin`（5,034,008 B，冻结 ResNet18 去 fc 512 维，GPU batch=1，在线/离线 `max|diff|=0`）、
  `features_trad_18.bin`（177,000 B，18 维：RGB/HSV 统计、Sobel/Laplacian、边缘密度、暗像素比例、超绿指数）。
- 标准化：`deep_512_norm.json`、`norm_stats_trad_18.json`（仅 train 1,720 条拟合；单图在线也必须用同一个 norm）。
- `samples_meta.csv`（含表头 2,459 行，列 `row_idx,sample_id,split,label_id,label_en,rel_path`）与 `.bin` 行一一对应；
  25 张 test 演示图在 `artifacts/demo_samples/`（索引 `demo_samples_index.csv`）。
- RFEAT001 格式：24 字节小端头（魔数 `RFEAT001` 8B + version/n_samples/dim/dtype 各 4B uint32）+ 行主序 float32。
- 需要重新下载/校验请用 GitHub Release **`v0.2-data`**（`v0.2-data.zip` 包内带 `artifacts/` 前缀，解压到仓库根目录）：<https://github.com/MSZ047/datastructure/releases/tag/v0.2-data>。
  旧的 `v0.1-data`（batch=32 旧深度特征）与 `v0.1-data-lastest`（拼写错误 + 缺前缀）已过时。

## 4. 一键演示（4 条核心命令 + 脚本）

```bash
# ① 传统 18 维单图在线预测（必须带 --norm-stats！）
python src_py/demo_cli.py --engine build/rose_engine --image <图片> \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv \
  --k 7 --backend heap --lookup hash
#  预期：中文预测报告（类别、Top-K 近邻、票数、距离和、OpsCounter）；切 --backend sort 或 --lookup scan 后预测不变，只有 ops 不同

# ② 现场改参 + 手算核对（A–E 样例）
./build/rose_engine test-ae --e-dist 1.5 --trace
#  预期：K=3 近邻 C(1), D(1), E(1.5)；votes=[1,1,0,1,0]、dist_sums=[1.5,1,0,1,0]；三类各 1 票，类 1 与类 3 距离和 1.0 平局取小类号 → 仍预测 1 霜霉病
./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R00042 --lookup hash
#  预期：found=true, row_idx=42 并打印向量前 N 维；换 --sample-id R99999 则 found=false，退出码 0

# ③ 防泄漏黑盒改名测试（把图复制成 Healthy Leaf/0_fake_HealthyLeaf.jpg 再预测，两次 JSON 全字段一致）
python src_py/demo_cli.py --engine build/rose_engine --image <图片> \
  --norm-stats artifacts/norm_stats_trad_18.json --feat artifacts/features_trad_18.bin \
  --meta artifacts/samples_meta.csv --k 7 --anti-leak-test --json
#  预期：{..., "passed": true, ...}

# ④ 全测试集等价核验 + 现场筛选误分
./build/rose_engine verify-equiv --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --k 7
#  预期：{"equivalent":true, "queries_checked":491, ...}
./build/rose_engine cm-from-csv outputs/pred_deep.csv build/live_demo_cm.csv build/live_demo_mis.csv 0 2
#  预期：[筛选] true=0(黑斑病) -> pred=2(干叶)：...（最终深度模型该格为 0 张）；换 4 3 可筛出最大误分对 30 张

# 或者一键跑完四幕（加 --pause 现场控节奏）
bash scripts/demo_all.sh            # 约 12 秒；--pause 每幕按回车继续；--filter t p 改筛选对
```

深度在线单图（需要原图与 torch）：`python src_py/query_deep.py --image <原图> --k 7 --print-report`（`--anti-leak` 深度防泄漏，`--verify-row-idx <row>` 自检在线/离线 max|diff|）。

## 5. 一键复现全部实验

```bash
# 完整版（有 13GB Original 原图；约 30 秒）
python src_py/run_formal_experiments.py --dataset-root "/home/mparker/Documents/PracticeWeek/选题3-数据集/ros/Original_Rose_leaf_Disease_Dataset" --engine build/rose_engine

# 无原图 / 无 PyTorch 的 Windows 队友精简版：跳过在线单图与误分原图重绘，其余照常重跑
python src_py/run_formal_experiments.py --engine build/rose_engine --skip-online-image

# 数据对账硬门禁（独立审计 cm/pred/bench/select_k）
python src_py/assemble_report.py --audit-data --meta artifacts/samples_meta.csv --outputs-dir outputs
```

输出：`outputs/select_k*.csv`、`pred_*.csv`、`cm_*.csv`、`err_*.csv`、`bench.json`、`bench_trad.json`、`verify_equiv_*.json`、
`equivalence_summary.json`、`predict_one.json`、`anti_leak_report.json`、`param_change_demo.json`、`s1_trace.json`/`s2_trace.json`、
`flip_cases.csv`、`outputs/figures/*.png`（9 张正式图）、`outputs/formal_manifest.json`（52 个产物 sha256）。

**正式实验口径（真实产物，K=7）**：测试集 491 张 —— 传统 18 维 424/491 = **86.35%**，深度 512 维 449/491 = **91.45%**（+5.09 个百分点，翻转净增益 +25）；
实验二：Sort 351.7 ms → Heap 270.2 ms（1.30×），关键比较 7,932,412 → 943,818（-88.1%），额外空间 137,600 B → 280 B；
索引：Scan 8.965 ms → Hash 0.079 ms（113×），建表 0.101 ms、额外 138,312 B。

**K 参数口径统一说明**：`configs/default.json` 中 `k_candidates` 取总 Plan v2.0 的验证候选全集 `[1,3,5,7,9]`，`selection_rule` 为 `max_val_accuracy_then_larger_k`；其中 `k_reference_only: [1]` 表示 K=1 仅作参考对照（K=1 时投票裁决与多节点大根堆下沉退化为平凡情形），正式采纳候选集为 `{3,5,7,9}`，两组在验证集 247 张上的 `select-k` 最优值均为 **K=7**，故实验一/二与单图演示统一冻结 `frozen_k: 7`（实验一固定 K 与算法只换特征）。CLI 侧 `main.c` 的 `--k` 默认值已同步为 `7`；`select-k` 的默认 `--ks` 为正式采纳候选 `3,5,7,9`（不含 K=1；如需查看 K=1 参考对照，显式传 `--ks 1,3,5,7,9`，其中 K=1 仅作参考、不参与正式采纳）；D2 阶段历史记录（`docs/design/`、`docs/analysis/`）中出现的 `[1,3,5]` 是当时冻结的早期候选，历史记录保持原样不改写，正式冻结口径以本节与 `configs/default.json` / `outputs/frozen_params.json` 为准。

## 6. 报告、PPT 与提交包再生成

```bash
# 填好 configs/student_info.json（5 人姓名学号、班级、组号、指导教师）并收齐 7.5 确认后：
python src_py/build_official_report.py --strict-final      # → report/玫瑰花叶病虫害检测系统_课程设计报告.docx
# 学生信息未填时可先看排版预览：python src_py/build_official_report.py --allow-draft-preview → outputs/report_draft_preview.docx
python src_py/build_ppt.py                                 # → report/玫瑰花叶病虫害检测系统_答辩PPT.pptx（10 主线 + 2 备查）
python src_py/package_submission.py --out-dir /home/mparker/Documents/PracticeWeek --group-no "<组号>"   # 白名单提交包
```

配套文档：`docs/DEFENSE_QA_GUIDE.md`（5 人必背题 + 22 题“先预测再运行”实测表 + 40 分钟模拟答辩流程单）、
`docs/WINDOWS_复现步骤_HJC_CHY.md`（Windows PowerShell 干净目录复现）、`docs/MAINLINE.md`、`docs/CONTRACTS_CHY.md`、
`docs/process_logs/`（P1/P2 过程记录、彩排与断网验证日志）。

## 7. 目录结构

| 路径 | 说明 |
|---|---|
| `src_c/` | C11 引擎源码：`main.c`、`engine_bridge.c`、`ds_selftest.c`、`hash_table.c`、`seq_list.c`、`data_io.c`、`benchmark.c`、`timer.c`、`max_heap.c`、`knn.c`、`test_suite.c`、`confusion_graph.c`、`label_map.c`、`confusion_matrix.c`、`test_cm.c`、`cm_from_csv.c` |
| `src_py/` | Python 外围：`extract_deep.py`、`extract_trad.py`、`normalize.py`、`demo_cli.py`、`query_deep.py`、`run_formal_experiments.py`、`make_aux_figures.py`、`plots.py`、`assemble_report.py`、`build_official_report.py`、`build_ppt.py`、`package_submission.py` |
| `tests/` | `test_integration.py` 与 C 单测（`test_max_heap_lwf.c`、`test_knn_lwf.c`、`test_xdh_core.c`、`test_benchmark.c`、`test_confusion_graph.c`） |
| `scripts/` | `demo_all.sh` 现场四幕演示脚本 |
| `artifacts/` | RFEAT001 特征缓存、划分清单、标准化参数、25 张演示图 |
| `configs/` | `default.json`（冻结 K=7、桶 4999、FNV-1a）、`student_info.json` |
| `outputs/` | 正式实验 CSV/JSON、9 张 300 DPI 图（`figures/`）、运行日志（`formal_logs/`） |
| `report/` | 官方模板终稿 `.docx` 与答辩 `.pptx` |
| `docs/` | 契约、设计、审计、必背题库、过程记录 |
| `CMakeLists.txt`、`build.sh`、`build.bat` | 构建（CMake ≥3.16，C11，可选 ASan/UBSan） |

## 8. 团队分工（五人）

| 成员 | 主要贡献 |
|---|---|
| YB | 数据治理与 NCC≥0.96 同源划分、ResNet18 512d（GPU batch=1 一致性）、构建/CI、引擎集成桥接与 ★ConfusionGraph、正式实验与图表、Release |
| XDH | 链地址法 HashTable、SeqList、RFEAT001 读取 `data_io`、`benchmark` 适配层、`timer` |
| LWF | 容量 K 大根堆、KNN 双后端与三级投票、B-1 比较器非传递性审计修复、`test-ae`/`verify-equiv`/`select-k` 验收 |
| CHY | 跨模块契约、CLI 路由、18 维传统特征、`demo_cli` 防泄漏、`plots.py` 出图、`assemble_report --audit-data`、集成测试 |
| HJC | `label_map`、`confusion_matrix`、`cm-from-csv`、样本台账与误分分析 |

> 课程：数据结构课程设计 · 选题 3 方案三；提交材料不含 13GB 原图与旧 Line A 原型目录。
