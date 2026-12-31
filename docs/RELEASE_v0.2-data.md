# v0.2-data 统一特征与划分资产包（GPU batch=1 深度特征，与 main 一致）

本 Release 是《数据结构》实践周选题 3（方案三）的**唯一正式数据资产包**，替代此前的 `v0.1-data` 与 `v0.1-data-lastest`。

- Tag：`v0.2-data`
- 目标分支：`main`
- 对应提交：`740bf96054b016852c184446a98b629d4ca0208a`（`Merge pull request #9 from MSZ047/feat/yb-consistency`）
- 附件：`v0.2-data.zip`（5,661,883 B，SHA256 `1c120511c9f96579f73ccad25fb2722ffaf50bbfd00c195e723eb54715ad9149`）

## 这个包用来做什么

Windows 队友不必下载 13GB 原图，拉下这个包就能直接编译引擎、跑单测、做批量预测与复现实验数字。

包内是统一口径的：

- 统一划分：NCC≥0.96 近重复聚类分层 7:1:2（seed 42），train 1720 / val 247 / test 491，共 2,458 张（Original 唯一正式数据源）。
- 深度特征：ResNet18 冻结 512 维（`IMAGENET1K_V1`，去 fc），GPU `batch_size=1` 提取，与在线 `extract_one` 逐位一致，实测 `max|diff| = 0 < 1e-5`。
- 传统特征：18 维（RGB/HSV 均值标准差、Sobel、Laplacian、边缘密度、暗像素比例、超绿指数）。
- 标准化：仅用 `split == "train"` 的 1,720 条拟合 mean/std，配套 `deep_512_norm.json`、`norm_stats_trad_18.json`。
- 演示图片：25 张 test 集样本原图（`artifacts/demo_samples/`）与索引表。

## 与旧版区别

- 替代 `v0.1-data`（12-29 的 GPU `batch_size=32` 深度特征，与在线单图存在 1.8e-5~3.5e-5 标准化后误差，已过时）。
- 替代 `v0.1-data-lastest`（tag 名拼写错误，且包内路径缺少 `artifacts/` 前缀）。
- 深度特征已按 GPU `batch_size=1` 重新提取，在线单图与离线 `.bin` 误差为 0。

## 包内文件清单（精确字节数）

| 路径 | 字节数 |
|---|---:|
| `artifacts/features_deep_512.bin` | 5,034,008 |
| `artifacts/features_trad_18.bin` | 177,000 |
| `artifacts/deep_512_norm.json` | 24,882 |
| `artifacts/norm_stats_trad_18.json` | 1,162 |
| `artifacts/feature_meta.json` | 758 |
| `artifacts/split_manifest.csv` | 437,010 |
| `artifacts/excluded_samples.csv` | 52 |
| `artifacts/samples_meta.csv` | 169,383 |
| `artifacts/demo_samples_index.csv` | 1,973 |
| `artifacts/demo_samples/*.jpg`（25 张） | 见 zip 内文件列表 |

`artifacts/samples_meta.csv` 与 `artifacts/split_manifest.csv` 均含表头共 2,459 行。

## 解压方法（关键：包内已带 `artifacts/` 前缀，解压到仓库根目录）

Windows PowerShell：

```powershell
cd D:\你的仓库路径\datastructure
Expand-Archive -Path "$env:USERPROFILE\Downloads\v0.2-data.zip" -DestinationPath . -Force
```

Linux / Git Bash：

```bash
cd ~/Documents/PracticeWeek/datastructure
unzip -o ~/Downloads/v0.2-data.zip -d .
```

## 解压后自检（Linux / macOS）

```bash
ls -l artifacts/features_deep_512.bin artifacts/features_trad_18.bin   # 5034008 与 177000
head -c 8 artifacts/features_deep_512.bin                              # RFEAT001
wc -l artifacts/samples_meta.csv artifacts/split_manifest.csv          # 均为 2459
```

## 关键口径提醒

- `sample_id` 为 `R00000`～`R02457`（定长 5 位补零，字典序即数值序），`row_idx` 即 `.bin` 行号。
- 特征已按 train（1,720 条）标准化；单图在线预测也必须用同一个 `*_norm.json` 做标准化（传统 `demo_cli.py` 要传 `--norm-stats artifacts/norm_stats_trad_18.json`）。
- 不要再用旧 `data/split.csv`、`results/` 里的旧口径数字。
