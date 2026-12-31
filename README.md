# 基于机器视觉的玫瑰花叶病虫害检测系统（选题 3 · 方案三）

> ## ⚠ 正式交付说明（Line B 主线，先看这里）
>
> **正式交付、演示、实验与报告只使用 Line B（纯 C11 CLI 主线）：**
> `src_c/`（C11 可执行程序 `rose_engine`）+ `src_py/`（Python 外围）+ `artifacts/`（RFEAT001 特征缓存与划分清单）+ `configs/default.json`。
> Python 通过 `subprocess` 调用独立可执行程序 `rose_engine`，**不使用 ctypes 动态库**。
>
> `src/`、`native/`、`data/`、`results/` 是早期 ctypes 原型线（Line A）的历史目录，
> **仅保留作历史参考，不用于正式实验与演示，正式提交压缩包不包含它们**；
> 本文档下方从「早期原型线（Line A）历史说明」开始的内容均已过时，仅供追溯。
>
> - 最新数据资产：Release **`v0.2-data`**（`v0.2-data.zip` 包内带 `artifacts/` 前缀，解压到仓库根目录）。
> - `rose_engine` 的 9 个核心子命令（test-ds / test-ae / verify-equiv / select-k / predict-one /
>   predict-batch / bench / dump-vec / graph-analyze）加 `cm-from-csv` **全部为真实实现**，
>   输出 JSON 均带 `"stub_mode": false`；`tests/stub_handlers.c` 不再被编译链接。
> - 构建与测试：`./build.sh` → `./build/rose_engine test-ds` → `ctest --test-dir build --output-on-failure`；
>   `./build.sh --debug` 为 ASan+UBSan 版；`python tests/test_integration.py` 跑集成测试。
> - 详细说明见 [`docs/MAINLINE.md`](docs/MAINLINE.md)。

---

## 早期原型线（Line A）历史说明

《数据结构》课程设计 · 方案三（创新型）：**预训练 ResNet18 冻结深度特征 + 自编 C11 K 近邻分类器**。  
核心数据结构全部自写：**容量为 K 的大根堆**（近邻筛选）与**链地址法哈希表**（`sample_id → 特征库行号`），经 ctypes 由 Python 调用；Python 负责数据准备、特征提取、实验编排、可视化与报告生成。

## 结果速览（真实运行值）

数据为 Kaggle Rose Leaf Disease Dataset 的 **Original 原图 2,458 张**（不使用增强集 12,991 张，不使用 Processed 版），采用团队最新统一划分清单 `artifacts/split_manifest.csv`（YB PR #5：64×64 灰度 NCC≥0.96 近重复聚类后分层 7∶1∶2，seed=42）：

| 项目 | 训练 / 验证 / 测试 | 说明 |
|---|---:|---|
| 样本数 | 1,720 / 247 / 491 | 本组 `data/split.csv` 保留 `S0001…S2458` 稳定编号，按 `rel_path` 映射团队清单 |
| 验证集选参（K∈{1,3,5}） | 深度 K=1：225/247 = 91.09%<br>传统 K=5：211/247 = 85.43% | 取验证最高准确率，并列取较大 K；最终深度 K=1、传统 K=5 |
| 测试集 | 深度 K=1：443/491 = **90.22%**<br>传统 K=5：426/491 = **86.76%** | 深度比传统高 3.46 个百分点；逐图预测见 `results/predictions_*_test.csv` |
| 结构对照（深度 K=5，491 查询，3 次中位数） | 邻居顺序 / 预测一致 491/491 | 仅筛选：108.12 → 10.50 ms（约 10.30×）<br>全流程：902.22 → 815.52 ms（约 9.6%） |
| 关键字比较（K=5） | 7,959,488 → 912,889 | 约 8.72×；额外空间 165,120 → 82,800 B（私有） |
| 哈希表 vs 顺序扫描（2,458 次查找） | ASL 1.3303 vs 1,229.5 | 中位数 2.670 ms vs 136.790 ms（约 51.2×） |

> 口径：`results/metrics.json` 是全部指标的最终数据源；`results/experiments.json`、`results/scaling_structure.csv` 记录结构实验与规模扩展。报告中的数字与这些文件一致。

## 环境与依赖

- Windows 11 或 Linux；Python 3.13（3.10+ 应可用）
- C11 编译器：`gcc` / `clang`，或 `ziglang`（`python -m ziglang cc`，Windows 无 MinGW 时自动回退）
- CMake ≥ 3.16（根 `CMakeLists.txt` 统一构建 `rose_engine` 与 `test-ds` / `cm-from-csv` 子命令）
- 安装依赖：

```bash
pip install -r requirements.txt
# 如需 CPU 版 PyTorch，可先安装：
# pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

### 编译 C11 核心

```bash
python native/build.py
# 输出 native/build/rose_core.dll（Linux 为 librose_core.so）；也可指定：
# python native/build.py --cc gcc
# ROSE_CC=clang python native/build.py
```

HJC 的 `label_map` / `confusion_matrix` 两个基础 C 模块已直接编入根 CMake 目标 `rose_engine`（与 `common.h` 共用 `NUM_CLASSES`、`SAMPLE_ID_MAX` 等常量），不再单独编译 `test_cm.exe` / `cm_from_csv.exe`：

```bash
./build.sh                    # Linux/macOS 用根 build.sh；Windows 用根 build.bat
./build/rose_engine test-ds  # 统一数据结构测试（label_map 边界 + 5 张假样本手算 + cm_add_sample 原子失败等）
./build/rose_engine cm-from-csv outputs/pred_deep_test_for_cm.csv outputs/cm_test.csv outputs/misclassified.csv 0 2
```

- `test-ds` 通过返回 0、失败返回 1；本组 `test_cm.c` 的 48 项检查全部通过。
- CI（`.github/workflows/ci.yml`）在 Release 与 ASan+UBSan 构建后均执行 `rose_engine test-ds`。
- Windows 下可执行文件为 `build\rose_engine.exe`（或 `build\Release\rose_engine.exe`）。

## 数据准备

原始数据不进 Git（体量大，见 `.gitignore`），需放在：

```text
data/real/Original_Rose_leaf_Disease_Dataset/
  Train/<5 个英文类别目录>/*.jpg
  Test /<5 个英文类别目录>/*.jpg
```

来源包：`F:\选题3-数据集\ros\Original_Rose_leaf_Disease_Dataset.zip`（本地）。解压后运行：

```bash
python -X utf8 src/prepare_data.py --raw data/real/Original_Rose_leaf_Disease_Dataset --out data --seed 42 --near-dup 1 --split-manifest artifacts/split_manifest.csv
```

- 只扫描 Original 原图，忽略增强/Processed 目录；逐张校验图像、MD5 精确去重、dHash 近重复检查（`--near-dup 1` 下排除 0 张；全库两两距离最小值 2，共 3 对，详见 `python src/check_dhash.py` → `results/dhash_pairs.txt`）。
- `--split-manifest artifacts/split_manifest.csv` 来自 `main` 上 YB 的 PR #5（当前清单 sha256 `a9a05c66…`，NCC≥0.96 近重复聚类）：严格校验 2,458 行、`rel_path`/标签/数量一致后，按相对路径映射 `split`；`data/inventory.json` 记录 `split_source=team_manifest`。
- 标签只按英文目录名映射：`Black Spot`（兼容数据中的拼写变体 `Black Sport`）→ 0 黑斑病、`Downy Mildew` → 1 霜霉病、`Dry Leaf` → 2 干叶、`Healthy Leaf` → 3 健康叶、`Insect Hole` → 4 虫孔。
- 统一重划分后，测试集样本的 `path` 可能位于原始 `Train` 目录（如演示样本 S0170），这是重划分结果而非数据泄漏。

特征提取（已有缓存时复用）：

```bash
python -X utf8 src/features.py --which trad   # 58 维手工特征，约 45 s
python -X utf8 src/features.py --which deep   # ResNet18 冻结 512 维，约 78 s（CPU）
```

## 一键复现主流程

```bash
python -X utf8 src/run_pipeline.py        # 验证选参 + 测试集评估 → results/metrics.json, predictions_*.csv
python -X utf8 src/run_experiments.py     # 结构对照、哈希 vs 扫描、规模扩展、K 敏感性 → results/experiments.json
python -X utf8 src/check_acceptance.py    # 验收样例 A–E、边界、哈希冲突、单图 vs 批量 → results/acceptance_tests.json
```

单图演示（默认即 S0170 / 深度 / K=5）：

```bash
python -X utf8 src/demo_single.py --sample S0170 --k 5 --feature deep --log results/demo_S0170_deep_k5.log
python -X utf8 src/demo_single.py --sample S0170 --k 5 --feature traditional --log results/demo_S0170_traditional_k5.log
python -X utf8 src/demo_single.py --sample S0170 --k 1 --feature traditional --log results/demo_S0170_traditional_k1.log
# 任意外部图片：python src/demo_single.py --image <图片路径>（仅用像素特征预测）
```

生成图表与报告：

```bash
python -X utf8 src/make_figures.py        # → report/figures/*.png（全部数值来自 results/ 与 data/）
python -X utf8 src/build_report.py        # → report/玫瑰花叶病虫害检测系统_课程设计报告.docx
```

HJC 个人部分（台账、C 混淆矩阵对拍、误分分析与画廊）：

```bash
./build.sh                                  # 或 Windows 的 build.bat：先由 CMake 构建 rose_engine
python -X utf8 src/run_hjc_plan.py          # 调 rose_engine test-ds 与 cm-from-csv
# 若已用 CMake 构建好 rose_engine，也可显式指定产物（不重新构建）：
python -X utf8 src/run_hjc_plan.py --engine build/rose_engine.exe
```

## 目录与关键文件

| 路径 | 说明 |
|---|---|
| `native/rose_core.c` / `.h` | C11 核心：容量 K 大根堆、链地址法哈希表、投票、批量/单图预测 |
| `native/build.py` | 跨平台 C11 动态库编译脚本 |
| `src/rose_core.py` | ctypes 封装（`RoseKNN`、`RoseHashTable`） |
| `src/prepare_data.py` / `src/features.py` | 数据清点与统一清单映射；传统 58 维 / ResNet18 512 维特征与缓存 |
| `src/run_pipeline.py` / `src/run_experiments.py` | 主实验与结构对照实验 |
| `src/check_acceptance.py` | 自测与验收（堆边界、堆不变式、哈希冲突、C vs Python 对拍等） |
| `src/demo_single.py` | 单图逐步跟踪演示 |
| `src/run_hjc_plan.py`、`src_c/` | HJC 的实验室账、C 混淆矩阵模块、`rose_engine test-ds` / `cm-from-csv` 子命令、误分导出 |
| `CMakeLists.txt`、`.github/workflows/ci.yml` | 统一构建 `rose_engine` 并在 CI 运行 `test-ds`（含 ASan+UBSan） |
| `src/make_figures.py` / `build_report.py` / `report_content_*.py` | 插图与报告生成（模板 `report/template/report_template.docx`） |
| `data/split.csv`、`data/features_*.npz` | 稳定编号划分清单与特征矩阵（样本行号与 `split.csv` 一一对应） |
| `artifacts/split_manifest.csv` | 团队最新统一划分清单（YB PR #5：NCC≥0.96 近重复聚类，1,720 / 247 / 491） |
| `results/`、`outputs/`、`report/` | 指标、实验、逐图预测、HJC 交付物、图表与报告 |
| `configs/default.json` | 关键参数与类别映射说明（与实际实现保持一致） |

## 自测与一致性

```bash
python -X utf8 src/check_acceptance.py     # 所有验收项应通过
python -X utf8 src/check_dhash.py          # dHash 两两距离统计
```

`check_acceptance.py` 覆盖：任务书 A–E 样例（K=3 近邻 C,D,B，票数 [0,2,0,1,0] → 类别 1 霜霉病；K=1 → 类别 3 健康叶）、等距按编号、K=0/K>n 拒绝、500 组随机数据 C 堆 / C 归并 / Python 参考排序三方对拍、100 组堆不变式、构造冲突与真实库哈希冲突、缺失编号 S9999、单图 vs 批量特征与预测一致性等。

## 已知限制

- 深度特征是冻结的 ResNet18 全局平均池化特征，未微调、未做数据增强；单张图对 K 与特征较敏感（例如 S0170：深度 K=1/3/5 均正确，传统 K=1 正确、K=5（验证选参）误判霜霉病；S0265、S0512 则 K=1 错、K=5 对）。
- 距离计算占 K=5 全流程耗时约 98.7%，堆只优化近邻筛选阶段；更大规模可引入 SIMD/向量化、KD-tree/ball tree 或近似最近邻。
- 深度特征提取离线耗时约 78 s（2,458 张，CPU），训练与测试均不包含该离线开销。
- 报告中的姓名、学号、记录人、作者等信息保留 `〔待填〕/〔填写〕` 占位，提交前请按实际填写。
