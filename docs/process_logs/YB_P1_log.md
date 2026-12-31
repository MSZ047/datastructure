# 成员 YB 个人开发过程日志（P1）

> 责任人：YB（小马，Arch Linux 主控：数据治理与划分、ResNet18 深度特征、构建/CI、演示机）
> 说明：按真实发生日期与时间顺序记录，证据为仓库提交、文件产物与终端实测输出。

---

## 阶段一：环境摸底与仓库脚手架（2026-12-28）

- **环境实测**：Arch Linux（内核 7.3.9-arch1-1，x86_64）、GCC 16.2.1、CMake 4.5.2、Python 3.14.10、gdb 可用；无 valgrind / nvcc / uv / conda；NVIDIA GeForce RTX 5060 Laptop GPU（8151 MiB，驱动 620.85.02）；家目录剩余约 48G、内存 31GiB 可用约 23GiB。
- **虚拟环境与 GPU 冒烟**：建单一 `.venv`，装 torch 2.11.0+cu128 / torchvision 0.26.0+cu128；真张量乘法内核冒烟 `(x @ x).sum().item()` 在 sm_120 上通过（sum = 262144.0）。
- **D1 脚手架（PR #1，`fbe1b3d` → `a066d95`）**：`.gitignore`、`.gitattributes`（LF，`*.bat` CRLF）、`CMakeLists.txt`（VERSION 3.16，`-std=c11 -Wall -Wextra -Wpedantic -Wvla`）、`build.sh`（`--debug` 开 ASan+UBSan）、`build.bat`、`.github/workflows/ci.yml`（Ubuntu + Windows 双端编译与 `--version` 冒烟）、`configs/default.json`、`requirements-*.txt`、`src_c/common.h`、`src_c/main.c` 占位。
- **本机验证**：Release 与 ASan/UBSan 两种模式均零警告编过并运行正常。

## 阶段二：数据审计与 7:1:2 分层划分（2026-12-29 上午）

- **`src_py/inspect_raw.py`**：扫描 ros/ 下三个版本 → `outputs/dataset_audit.json`。核实 Original 2,458 张逐类吻合（335/316/712/668/427）；Precessed 2,445 张少 13 张（Dry Leaf 少 10、Insect Hole 少 3、Black Spot 1 张由 Train 移 Test）；Augmented 12,991 张排除。
- **`src_py/prepare_split.py`（PR #2，`ff03541` → `1031f35`）**：仅读 Original；`Black Sport` 归一化到 Black Spot→0，未命中直接报错；Pillow `verify()`+`load()` 零坏图（0 排除）；SHA256 精确去重零重复；dHash 阈值初版 4 出现 609 张链式大簇，先改为 0 得到 2,428 簇（23 个多图簇覆盖 53 张、最大簇 5）。
- **产物**：`artifacts/split_manifest.csv`、`artifacts/samples_meta.csv`、`artifacts/excluded_samples.csv`（0 行）、`outputs/split_summary.json`；五类 `实收 − 排除 = 训 + 验 + 测` 逐行闭合。

## 阶段三：深度特征提取、标准化与演示样本（2026-12-29 下午）

- **`src_py/extract_deep.py`**：ResNet18_Weights.IMAGENET1K_V1 冻结特征（去 fc 取 512 维），eval + no_grad；发现 RTX 5060 默认 TF32 导致在线单图与离线批量差 `9.292e-3`，关闭 `cudnn.allow_tf32` / `cuda.matmul.allow_tf32` 后降 200 倍至 `4.554e-5`。
- **`src_py/normalize.py`**：仅 `split=="train"`（1,720 张）拟合 mean/std，零方差维置 0；导出 RFEAT001 小端 float32 `.bin`（24 字节头）+ `deep_512_norm.json`，回读逐字节校验。
- **产物**（PR #3，`6021f51` → `2d2c6ea`）：`artifacts/features_deep_512.bin`（5,034,008 字节）、`artifacts/deep_512_norm.json`、`artifacts/feature_meta.json`、25 张 `artifacts/demo_samples/`（每类 5 张，512×512 JPEG）+ `demo_samples_index.csv`，`artifacts/` 合计约 6.1MB（< 8MB 红线）。

## 阶段四：组员复查后的近重复聚类整改（2026-12-29 下午，P2 详见 YB_P2_reflection.md）

- 组员指出 `dhash-thresh=0` 有隐患；实测 dHash 0 的 43 对图中位像素差 16.68（并非真重复），提高阈值到 2/4 会把最多 141/609 张链成一簇、拉歪比例。
- 改为 **64×64 灰度缩略图 NCC≥0.96 并查集聚类**：17 个多图簇、最大 8 张、跨类簇 1、跨集泄漏 0 对；得到 **train 1720 / val 247 / test 491**，五类 234/34/67、221/32/63、498/71/143、468/67/133、299/43/85，与总 Plan 参考表一致（PR #5，`74ba638` → `ef19ec1`）。
- 连带重跑 `normalize.py` 与 demo_samples，`sample_id`/`row_idx` 全部稳定（2,458 行 `sha256/rel_path` 一致，仅 771 行 split 变化）。

## 阶段五：传统 18 维特征与 v0.1-data Release（2026-12-29 15:40-15:52）

- 跑 `src_py/extract_trad.py` + `normalize.py` 生成 `artifacts/features_trad_18.bin`（177,000 字节，2458×18）与 `artifacts/norm_stats_trad_18.json`（`n_train: 1720`），PR #6（`a0bf9d2` → `97e3e59`）。
- **15:51 发布 GitHub Release `v0.1-data`**（附件 `v0.1-data.zip`，5,661,460 字节）：两套 `.bin`、两份标准化参数、清单与演示样本；通过总 Plan D3 硬门禁，解放 Windows 队友。

## 阶段六：在线/离线一致性门禁修复（2026-12-31 上午）

- **问题**：Plan 要求“单图在线 vs 离线缓存 `max|diff| < 1e-5`”；原 GPU 批量特征（batch=32）与单图 GPU 重提（batch=1）在原始特征空间差 1.1e-5~1.9e-5（归一化后 1.8e-5~3.5e-5），超阈值（cudnn 按 batch 尺寸选不同卷积算法/累加顺序）。
- **实验对比**：`cudnn.deterministic=True` + `benchmark=False` 无改善；CPU 上 batch=32 与 batch=1 差异精确 0.000e+00；进一步实测 **GPU 上离线也用 batch=1 时，与在线 `extract_one`（batch=1）逐位完全一致（4 张抽测 max|diff| = 0.000e+00，连续两次重提也是 0）**。
- **修改**：坚持独显直连方案（符合总 Plan“GPU 提完 ResNet18 512d”与 D1 CUDA 冒烟门禁），`extract_deep.py` 保持默认 CUDA，只把离线默认 `batch_size` 由 32 改为 1（与在线单图同 shape、同 cuDNN kernel）；GPU 重提 2,458 张（约 4 分 21 秒）；重跑 `normalize.py` 更新 `features_deep_512.bin`（仍 5,034,008 字节、`n_train 1720`）、`deep_512_norm.json`、`feature_meta.json`（`device_used: cuda`，RTX 5060）。
- **新增验证脚本** `src_py/verify_online_offline.py`：等距抽 25 张图，`extract_one` 重提 + 用 `deep_512_norm.json` 标准化，与 `.bin` 对应行比对；实测 **25/25 全部 max|diff| = 0.000e+00**（5.3 秒），输出 PASS（阈值 1e-5）。
