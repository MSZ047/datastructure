# MAINLINE —— 正式交付主线（Line B）说明

> 本文件是仓库交付口径的权威说明；与早期原型目录冲突时，以本文件为准。

## 1. 正式链路只有 Line B

**正式交付、演示、实验、报告和提交包只走 Line B（纯 C11 CLI 主线）：**

| 组成 | 路径 | 说明 |
|---|---|---|
| C11 引擎 | `src_c/` → 可执行程序 `rose_engine` | 9 个子命令 + `cm-from-csv` 全部真实实现 |
| Python 外围 | `src_py/` | 传统 18 维提取、深度 512 维提取、标准化、`demo_cli.py`、`plots.py`、`assemble_report.py` 等 |
| 特征与划分资产 | `artifacts/` | RFEAT001 `.bin` 特征缓存、`samples_meta.csv`、`split_manifest.csv`、演示图 |
| 配置 | `configs/default.json` | 冻结参数（K 候选、桶数 4999、FNV-1a-64、维度 18/512） |
| 构建 | `CMakeLists.txt`、`build.sh`、`build.bat` | CMake ≥ 3.16，C11 |

Python 通过 `subprocess.run` 调用独立可执行程序 `rose_engine`，不做 ctypes 动态库加载。

## 2. Line A 仅为历史参考

以下目录是早期原型线（Line A），保留在 git 历史与当前工作树中仅作历史参考，**不用于正式实验与演示，正式提交压缩包不包含它们**：

- `src/`：早期 Python 编排脚本（注意比 `src_py/` 少一个下划线）
- `native/`：ctypes 动态库 `rose_core.c` 及其构建脚本
- `data/`：旧 `features_*.npz`、`split.csv`（`S0001…S2458` 编号）
- `results/`：旧的 S 编号实验结果（旧 K 值、旧 58 维传统特征、旧准确率）

> 红线：`src/` 里的 `hash_table.py`/`max_heap.py` 等 Python 实现不是考核对象，**考核用的数据结构是 `src_c/` 里的 C11 实现**。

## 3. `rose_engine` 子命令（全部为真实实现）

| 子命令 | 实现位置 | 说明 |
|---|---|---|
| `test-ds` | `src_c/ds_selftest.c` | HJC label_map/confusion_matrix 48 项 + HashTable + SeqList + MaxHeap/KNN 边界 + ★ConfusionGraph；可导出 S1/S2 trace |
| `test-ae` | `src_c/cli_bridge.c` → `src_c/test_suite.c` | A–E 玩具样例，默认 E=2.0，`--e-dist 1.5` 现场改参，`--trace` 逐步堆日志 |
| `verify-equiv` | `src_c/test_suite.c` | 全测试集 Sort vs Heap 等价性核验 |
| `select-k` | `src_c/test_suite.c` | 只用验证集选 K（验证准确率最高，并列取较大 K） |
| `predict-one` | `src_c/engine_bridge.c` | 单查询向量预测（JSON 输出，`stub_mode: false`） |
| `predict-batch` | `src_c/engine_bridge.c` | 批量预测，输出 pred/cm/err CSV（cm 为 6 列契约格式） |
| `bench` | `src_c/engine_bridge.c` | LWF 真实 KNN（`mock_knn: false`）+ Scan vs Hash 基准，3 轮中位数 |
| `dump-vec` | `src_c/engine_bridge.c` | 按 sample_id 查特征向量前 N 维（hash / scan），不存在的键返回 found=false 且退出码 0 |
| `graph-analyze` | `src_c/engine_bridge.c` | ★ConfusionGraph：从 cm CSV 建有向带权混淆图并做 BFS/抽查/守恒分析 |
| `cm-from-csv` | `src_c/cm_from_csv.c` | 由 predictions CSV 生成混淆矩阵 / 误分 CSV（支持按 (true, pred) 筛选） |

`tests/stub_handlers.c` 是早期联调阶段 CHY 的假数据桩，**正式构建不再编译链接它**（文件保留在磁盘上仅供历史追溯）。

## 4. 模块归属（与计划一致）

| 成员 | 模块 | 关键文件 |
|---|---|---|
| YB | 数据划分 / 深特征一致性 / 集成桥接 / Release | `artifacts/split_manifest.csv`、`src_c/engine_bridge.c`、`src_c/ds_selftest.c`、`src_c/confusion_graph.c` |
| XDH | HashTable / SeqList / data_io / benchmark / timer | `src_c/hash_table.c`、`seq_list.c`、`data_io.c`、`benchmark.c`、`timer.c` |
| LWF | MaxHeap / KNN / test_suite | `src_c/max_heap.c`、`knn.c`、`test_suite.c` |
| HJC | label_map / confusion_matrix / cm_from_csv | `src_c/label_map.c`、`confusion_matrix.c`、`test_cm.c`、`cm_from_csv.c` |
| CHY | CLI 路由 / 传统特征 / plots / 集成测试 | `src_c/main.c`、`src_py/extract_trad.py`、`demo_cli.py`、`plots.py`、`tests/test_integration.py` |

## 5. 数据资产 Release

最新数据资产为 **`v0.2-data`**：`v0.2-data.zip`（5.4 MiB，包内路径以 `artifacts/` 开头，解压到仓库根目录即可）。
- 深度特征：ResNet18 冻结 512 维，GPU `batch_size=1`，在线/离线 `max|diff| = 0`。
- 传统特征：18 维（RGB6 + HSV6 + 梯度/边缘/暗像素/超绿指数）。
- 划分：NCC≥0.96 近重复聚类分层 7:1:2，train 1720 / val 247 / test 491。
- 旧的 `v0.1-data`（batch=32 旧深度特征）和 `v0.1-data-lastest`（拼写错误 + 缺 `artifacts/` 前缀）已过时。

## 6. 常用命令

```bash
./build.sh                      # Release 构建 → build/rose_engine
./build.sh --debug              # Debug + ASan/UBSan 构建 → build-debug/rose_engine
ctest --test-dir build --output-on-failure
./build/rose_engine test-ds
python tests/test_integration.py
python src_py/verify_online_offline.py
```

Windows：`build.bat` 或 `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --config Release`。
