# CHY 报告正文草稿（方案三 v2.0）

> 说明：本文件为成员 CHY 独立负责的报告正文模块（1.1 摘要、2.2.1 传统 18 维视觉特征工程、4.3 实验一与实验二对照设计、核心图注说明及答辩速查）。文中所有实测实验指标均通过 `{{BIND:...}}` 数据绑定令牌与 `〔待回填：outputs/...〕` 显式标记，待全队真实数据集实验落盘后由 `src_py/assemble_report.py` 自动校验回填，严禁手工捏造任何数值。

## 1.1 摘要

针对玫瑰叶片常见病害人工识别成本高、易受主观经验影响，以及传统课程实现中“特征表达能力”与“底层数据结构效率”常被割裂讨论的问题，本文设计并实现了一套基于跨语言解耦架构的玫瑰叶片五分类病害检测系统（覆盖黑斑病 `Black Spot`、霜霉病 `Downy Mildew`、干叶 `Dry Leaf`、健康叶 `Healthy Leaf` 与虫孔 `Insect Hole` 五类）。系统在工程上采用 **Python 离线/在线特征工程与可视化层** 协同 **纯 C11 高性能数据结构与推理引擎（`rose_engine`）** 的双层架构，二者通过固定 24 字节文件头的 IEEE-754 小端浮点二进制协议（`RFEAT001`）及 UTF-8 JSON 标准输出完成零歧义通信。

在数据治理与防泄露方面，系统在固定随机种子 `seed = 42` 下执行 `train:val:test = 7:1:2` 分层划分；特征标准化参数（均值与标准差）严格仅在训练集拟合，并在单图推理与批量推理链路中彻底隔离图像路径、文件名与真实标签。在算法与实验验证方面，本文围绕“特征表达能力”与“数据结构效率”设计了两项严格控制变量的对照实验：

1. **实验一（特征表达对照）**：在同一分层测试集（样本数 {{BIND:deep_total}} 〔待回填：outputs/cm_deep.csv〕）、同一 C11 KNN 推理核心、同一验证集选优超参数 $K = $ {{BIND:best_k}} 〔待回填：outputs/select_k.csv〕 及同一三级平票决胜规则下，对比纯 `NumPy + Pillow` 构造的传统 18 维病理视觉特征与冻结 ResNet18 提取的 512 维深度特征。实测表明，传统 18 维特征测试集准确率为 {{BIND:trad_accuracy_pct}} 〔待回填：outputs/cm_trad.csv〕（宏平均 F1 为 {{BIND:trad_macro_f1}} 〔待回填：outputs/cm_trad.csv〕），深度 512 维特征测试集准确率达到 {{BIND:deep_accuracy_pct}} 〔待回填：outputs/cm_deep.csv〕（宏平均 F1 为 {{BIND:deep_macro_f1}} 〔待回填：outputs/cm_deep.csv〕），较传统特征提升 {{BIND:acc_gain_pp}} 〔待回填：outputs/cm_deep.csv〕 个百分点。
2. **实验二（数据结构与算法效率对照）**：固定 512 维深度特征库（训练集 {{BIND:n_train}} 〔待回填：outputs/bench.json〕 条、测试集 {{BIND:n_test}} 〔待回填：outputs/bench.json〕 条），首先通过全量等价性校验（`verify-equiv`）证明全量归并排序与固定容量 $K$ 最大堆预测结果 100% 一致；随后在连续 {{BIND:bench_trials}} 〔待回填：outputs/bench.json〕 次重复计时取中位数条件下，定容最大堆将 KNN 检索中位耗时从全排序的 {{BIND:knn_sort_ms}} ms 降至 {{BIND:knn_heap_ms}} ms（加速比 {{BIND:knn_speedup}} 〔待回填：outputs/bench.json〕），关键比较次数由 {{BIND:knn_sort_cmp}} 降至 {{BIND:knn_heap_cmp}}（下降 {{BIND:knn_cmp_reduction}} 〔待回填：outputs/bench.json〕），算法额外内存由 {{BIND:knn_sort_bytes}} B 压缩至 {{BIND:knn_heap_bytes}} B；样本 ID 检索方面，链地址哈希表较顺序扫描实现 {{BIND:lookup_speedup}} 〔待回填：outputs/bench.json〕 加速，比较次数由 {{BIND:lookup_scan_cmp}} 降至 {{BIND:lookup_hash_cmp}} 〔待回填：outputs/bench.json〕。

此外，系统通过黑盒改名防泄露测试（将非健康叶样本恶意重命名为 `0_fake_HealthyLeaf.jpg` 验证特征与预测零差异）与自动化 D10 报告数据对账审计器，保障了实验结论的可复现性与工程交付质量。

**关键词**：玫瑰叶片病害检测；数据结构与算法；定容最大堆；链地址哈希表；K 近邻分类；跨语言二进制协议

## 2.2.1 传统 18 维视觉特征工程（CHY）

为建立可解释、低开销的传统视觉基线并检验深度表征的真实增益，本模块在 `src_py/extract_trad.py` 中完全基于 `NumPy` 与 `Pillow`（不引入 OpenCV 二进制依赖）实现了 18 维玫瑰叶片病理视觉特征提取器。其核心设计目标为：**物理含义与叶片病理先验一一对应、跨 Windows 与 WSL Linux 平台数值确定、单图推理与批量建库严格共享同一计算函数、全程杜绝路径或标签泄露**。

### 2.2.1.1 尺度统一与数值精度规范

原始数据集图像由不同采集环境获取，分辨率与长宽比存在差异。若直接在原图尺度统计梯度幅值与像素占比，高分辨率图像会引入额外的高频噪声与像素计数偏移。本模块在特征计算前，统一将解码后的 RGB 图像通过双线性插值（`PIL.Image.Resampling.BILINEAR`）缩放至固定尺寸 $256 \times 256$（计 $65{,}536$ 像素），并将三通道像素值线性归一化至 $[0.0, 1.0]$ 的 `float64` 数组中。选择 $256 \times 256$ 兼顾了三方面工程权衡：

1. **病理微纹理保留**：足以清晰保留黑斑病初期坏死斑点、虫孔锐利穿孔边缘及霜霉病局部色斑分布；
2. **数值稳定性**：统一 $65{,}536$ 像素预算并在内部采用 `float64` 累积均值与方差，避免大规模求和产生的浮点舍入漂移；
3. **在线推理低延迟**：单张图像特征提取在纯 CPU 环境下仅需毫秒级开销，满足现场单图交互演示要求。

全部 18 维特征计算完毕后，最终统一转换为 IEEE-754 小端单精度浮点 `float32`，并写入符合 `RFEAT001` 24 字节头协议（魔数 `"RFEAT001"`、`version = 1`、`n_samples`、`dim = 18`、`dtype = 1`）的二进制文件。

### 2.2.1.2 18 维特征完整定义与病理学含义

令缩放并归一化后的 RGB 图像为 $(R, G, B) \in [0, 1]^{256 \times 256 \times 3}$，采用 ITU-R BT.601 标准计算灰度亮度图：

$$Y = 0.299 R + 0.587 G + 0.114 B$$

对 $Y$ 施加标准 $3 \times 3$ Sobel 算子得到水平与垂直梯度 $(G_x, G_y)$ 及梯度幅值 $M = \sqrt{G_x^2 + G_y^2}$，施加 4 邻域离散拉普拉斯算子 $\Delta Y(u, v) = Y(u-1,v) + Y(u+1,v) + Y(u,v-1) + Y(u,v+1) - 4Y(u,v)$。全部 18 维特征的严格顺序（冻结于 `docs/CONTRACTS_CHY.md` §2 与 `configs/default.json`）如下表所示：

| 维索引 | 特征名称 | 数学定义 | 值域范围 | 玫瑰叶片病理学物理意义 |
| :---: | :--- | :--- | :---: | :--- |
| 0 | `rgb_r_mean` | $\mu(R) = \frac{1}{HW}\sum R$ | $[0, 1]$ | 红色通道整体亮度；干叶褐化/枯黄时红通道相对抬升 |
| 1 | `rgb_g_mean` | $\mu(G) = \frac{1}{HW}\sum G$ | $[0, 1]$ | 绿色通道整体亮度；健康叶叶绿素丰富，均值显著较高 |
| 2 | `rgb_b_mean` | $\mu(B) = \frac{1}{HW}\sum B$ | $[0, 1]$ | 蓝色通道整体亮度；辅助区分灰白霜霉斑与暗褐坏死斑 |
| 3 | `rgb_r_std` | $\sigma(R) = \sqrt{\text{Var}(R)}$ | $[0, 0.5]$ | 红色通道离散度；反映病斑与健康叶面间的红光反差 |
| 4 | `rgb_g_std` | $\sigma(G) = \sqrt{\text{Var}(G)}$ | $[0, 0.5]$ | 绿色通道离散度；斑块化失绿（霜霉、黑斑）会推高该值 |
| 5 | `rgb_b_std` | $\sigma(B) = \sqrt{\text{Var}(B)}$ | $[0, 0.5]$ | 蓝色通道离散度；刻画背景透光（虫孔）与叶面反光波动 |
| 6 | `hsv_h_mean` | $\mu(H)$（标准 HSV 色相归一化至 $[0,1]$） | $[0, 1]$ | 主导色相；健康叶集中于绿色区间，干叶/黑斑向黄褐偏移 |
| 7 | `hsv_s_mean` | $\mu(S)$（标准 HSV 饱和度） | $[0, 1]$ | 色彩饱和度均值；霜霉病白粉霉层与干叶褪色会导致饱和度下降 |
| 8 | `hsv_v_mean` | $\mu(V) = \mu(\max(R,G,B))$ | $[0, 1]$ | 明度均值；黑斑病大面积坏死降低明度，霜霉白斑提高局部明度 |
| 9 | `hsv_h_std` | $\sigma(H)$ | $[0, 0.5]$ | 色相离散度；多色病斑混杂（绿叶+黄晕+黑核）时色相分布更宽 |
| 10 | `hsv_s_std` | $\sigma(S)$ | $[0, 0.5]$ | 饱和度离散度；区分均匀枯黄（干叶）与局部褪绿斑块（霜霉） |
| 11 | `hsv_v_std` | $\sigma(V)$ | $[0, 0.5]$ | 明度离散度；高对比度黑斑或虫孔背景穿孔会显著增大明度方差 |
| 12 | `sobel_mag_mean` | $\mu(M) = \mu(\sqrt{G_x^2 + G_y^2})$ | $[0, +\infty)$ | 平均边缘梯度强度；刻画叶脉、焦边干裂与穿孔边界的整体锐度 |
| 13 | `sobel_mag_std` | $\sigma(M)$ | $[0, +\infty)$ | 梯度幅值标准差；局部强边界（如虫孔锐利缺口）会拉高梯度离散度 |
| 14 | `laplacian_var` | $\text{Var}(\Delta Y)$（4 邻域离散拉普拉斯方差） | $[0, +\infty)$ | 高频细节与纹理粗糙度指标；区分锐利虫孔/干裂与柔焦粉状霜霉层 |
| 15 | `edge_density` | $\frac{1}{HW}\sum \mathbb{I}(M > 0.15)$ | $[0, 1]$ | 强边缘像素占比（阈值 `edge_grad_threshold = 0.15`）；量化病斑与孔洞轮廓密度 |
| 16 | `dark_pixel_ratio` | $\frac{1}{HW}\sum \mathbb{I}(Y < 0.20)$ | $[0, 1]$ | 暗像素占比（阈值 `dark_gray_threshold = 0.20`）；黑斑病深褐色/黑色坏死斑的核心判别线索 |
| 17 | `exg_mean` | $\mu(2G - R - B)$ | $[-2, 2]$ | 超绿指数（Excess Green Index）均值；经典农业遥感绿度指标，强区分健康叶与失绿/枯黄病叶 |

### 2.2.1.3 同源一致性、训练集标准化与零泄露证明

1. **单图与批量严格共享计算函数**：离线建库（`extract_trad.py --manifest <split_manifest.csv> --dataset-root <dir> --out-bin <features_trad_18_raw.bin>`）与在线单图推理（`demo_cli.py` / `extract_trad.py --image <path>`）均通过 `extract_trad_single()` 统一调用同一纯像素核心函数 `extract_trad_from_rgb_array(rgb_u8: np.ndarray) -> np.ndarray`，禁止在两个入口维护两套独立公式，确保在线查询向量与离线特征库零分布漂移（`max|diff| < 1e-5`）。
2. **仅训练集拟合标准化与零方差防除零保护**：标准化参数文件 `norm_stats.json`（含 `dim = 18`、长度 18 的 `mean` 与 `std` 数组及 `eps = 1e-12`）严格仅基于 `train` 子集拟合生成，在验证集、测试集与单图推理阶段只读加载。对任意维度 $j$，若 $\sigma_j \le \varepsilon$（$\varepsilon = 10^{-12}$，冻结于 `configs/default.json` 的 `zero_std_eps`），则强制将标准化结果置为 `0.0`，从根源消除除零导致的 `NaN`/`Inf` 污染欧氏距离与最大堆比较。
3. **零路径/文件名泄露结构性证明**：特征提取核心函数的输入仅为解码后的 RGB 像素矩阵，函数签名不接收 `rel_path`、文件名字符串或 `label_id`；单图推理写入给 C11 引擎 `rose_engine predict-one` 的查询文件仅为 `n_samples = 1` 的纯浮点二进制 `RFEAT001` 文件，不附带任何文本元数据。因此，预测结果在信息论意义上完全是图像像素的确定性函数。

## 4.3 实验一与实验二对照设计（CHY）

为避免“同时更换特征与算法导致归因混乱”，本系统将核心评测拆分为两组严格控制变量的对照实验，并配套自动化黑盒防泄露验证协议。

### 4.3.1 统一控制变量基线

实验一与实验二均冻结以下基础条件（对应 `configs/default.json` 与 `src_c/common.h`）：

- **数据划分冻结**：全局随机种子 `seed = 42`，严格分层划分 `train:val:test = 7:1:2`（训练集 {{BIND:n_train}} 〔待回填：outputs/bench.json〕 条，测试集 {{BIND:n_test}} 〔待回填：outputs/bench.json〕 条），全实验过程禁止测试集参与任何统计量拟合或超参数调优。
- **推理引擎与距离度量冻结**：全部评测均由纯 C11 编译的 `rose_engine` 执行，距离统一采用真实欧氏距离 $d(\mathbf{x}, \mathbf{y}) = \sqrt{\sum_{j=0}^{D-1}(x_j - y_j)^2}$。
- **超参数 $K$ 与三级平票规则冻结**：$K$ 值仅在验证集候选集合 $\{1, 3, 5, 7, 9\}$ 上通过 `rose_engine select-k` 选定为最优值 $K = $ {{BIND:best_k}} 〔待回填：outputs/select_k.csv〕；KNN 分类严格遵循冻结的三级平票决胜规则：① 得票数最高者胜出；② 若最高票数并列，则比较并列类别在 Top-$K$ 邻居中到查询样本的距离之和，较小者胜出（浮点比较容差 `DIST_EPS = 1e-12`）；③ 若距离之和仍在 `DIST_EPS` 内相等，则取类别 ID（`0..4`）最小者。

### 4.3.2 实验一：特征表达能力对照（传统 18 维 vs 深度 ResNet18 512 维）

**实验目的**：在完全相同的底层数据结构（定容最大堆 KNN）与相同划分下，定量检验深度卷积表征相对手工病理特征在玫瑰叶片五分类任务上的判别力提升，并定位二者的类别级混淆差异。

| 实验要素 | 对照组 A（传统视觉基线） | 实验组 B（深度视觉特征） |
| :--- | :--- | :--- |
| 特征文件与维度 | `artifacts/features_trad_18.bin`（18 维） | `artifacts/features_deep_512.bin`（512 维） |
| 特征提取方式 | 纯 `NumPy + Pillow`（RGB/HSV/梯度/暗斑/超绿） | 冻结预训练 ResNet18 全局平均池化特征 |
| 标准化策略 | 仅 `train` 集拟合 `norm_stats.json`（$\varepsilon = 10^{-12}$） | 仅 `train` 集拟合 `norm_stats.json`（$\varepsilon = 10^{-12}$） |
| 推理核心与参数 | `rose_engine predict-batch --backend heap --k` {{BIND:best_k}} 〔待回填：outputs/select_k.csv〕 | 同左（完全控制变量） |
| 评测输出产物 | `outputs/cm_trad.csv`、`outputs/pred_trad.csv` | `outputs/cm_deep.csv`、`outputs/pred_deep.csv` |

**实验一实测结果汇总表（全部由 `outputs/cm_trad.csv` 与 `outputs/cm_deep.csv` 自动对账回填）**：

| 指标 | 传统 18 维特征（Trad-18d） | 深度 ResNet18 特征（Deep-512d） | 变化量（Deep − Trad） |
| :--- | :---: | :---: | :---: |
| 测试集样本总数 | {{BIND:trad_total}} 〔待回填：outputs/cm_trad.csv〕 | {{BIND:deep_total}} 〔待回填：outputs/cm_deep.csv〕 | 0（同一测试集） |
| 预测正确样本数 | {{BIND:trad_correct}} 〔待回填：outputs/cm_trad.csv〕 | {{BIND:deep_correct}} 〔待回填：outputs/cm_deep.csv〕 | — |
| 测试集总体准确率 | {{BIND:trad_accuracy_pct}} 〔待回填：outputs/cm_trad.csv〕 | {{BIND:deep_accuracy_pct}} 〔待回填：outputs/cm_deep.csv〕 | {{BIND:acc_gain_pp}} 〔待回填：outputs/cm_deep.csv〕 个百分点 |
| 宏平均 F1（Macro-F1） | {{BIND:trad_macro_f1}} 〔待回填：outputs/cm_trad.csv〕 | {{BIND:deep_macro_f1}} 〔待回填：outputs/cm_deep.csv〕 | — |
| 最大单向混淆对 | {{BIND:cm_trad_top_err}} 〔待回填：outputs/cm_trad.csv〕 | {{BIND:cm_deep_top_err}} 〔待回填：outputs/cm_deep.csv〕 | — |

### 4.3.3 实验二：数据结构与算法效率对照（全排序 vs 定容最大堆；顺序扫描 vs 链地址哈希表）

**实验目的**：固定更具高维工程代表性的 ResNet18 512 维特征库（$D = $ {{BIND:bench_dim}} 〔待回填：outputs/bench.json〕），定量剖析核心数据结构优化带来的时间复杂度、关键比较次数与额外内存收益。

**前置等价性约束**：在任何性能计时前，必须先通过 `rose_engine verify-equiv` 验证全量归并排序（`--backend sort`）与固定容量 $K$ 最大堆（`--backend heap`）在全部测试样本上的预测标签与 Top-$K$ 邻居集合 100% 严格等价，杜绝“以牺牲正确性换速度”的伪优化。

**计时与操作计数协议**：调用 `rose_engine bench` 连续执行 `trials = ` {{BIND:bench_trials}} 〔待回填：outputs/bench.json〕 轮完整测试，取中位耗时 `median_ms` 消除操作系统调度抖动，同时输出硬件无关的确定性操作计数器 `OpsCounter`（`dist_calcs`、`comparisons`、`swaps_or_moves`、`extra_bytes`）。对于哈希表对照，除查询耗时外亦如实披露一次性建表耗时 `build_ms` 与桶/节点额外内存 `extra_bytes`，体现客观工程权衡。

**实验二实测性能对照表（全部由 `outputs/bench.json` 自动绑定回填）**：

| 对照子实验 | 算法/数据结构实现 | 理论时间复杂度 | 理论额外空间 | 中位耗时 (ms) | 关键比较次数 | 额外内存 (Bytes) | 实测加速比 / 比较降幅 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 2A：Top-$K$ KNN | 全量归并排序 (`sort`) | $O(N \log N)$ | $O(N)$ | {{BIND:knn_sort_ms}} 〔待回填：outputs/bench.json〕 | {{BIND:knn_sort_cmp}} 〔待回填：outputs/bench.json〕 | {{BIND:knn_sort_bytes}} 〔待回填：outputs/bench.json〕 | 基线 (1.00x) |
| 2A：Top-$K$ KNN | 固定容量 $K$ 最大堆 (`heap`) | $O(N \log K)$ | $O(K)$ | {{BIND:knn_heap_ms}} 〔待回填：outputs/bench.json〕 | {{BIND:knn_heap_cmp}} 〔待回填：outputs/bench.json〕 | {{BIND:knn_heap_bytes}} 〔待回填：outputs/bench.json〕 | {{BIND:knn_speedup}} / 降 {{BIND:knn_cmp_reduction}} 〔待回填：outputs/bench.json〕 |
| 2B：样本 ID 检索 | 顺序表线性扫描 (`scan`) | $O(N)$ | $O(1)$ | {{BIND:lookup_scan_ms}} 〔待回填：outputs/bench.json〕 | {{BIND:lookup_scan_cmp}} 〔待回填：outputs/bench.json〕 | 0 | 基线 (1.00x) |
| 2B：样本 ID 检索 | 链地址哈希表 (`hash`) | $O(1)$ 均摊 | $O(N + B)$ | {{BIND:lookup_hash_ms}} 〔待回填：outputs/bench.json〕 | {{BIND:lookup_hash_cmp}} 〔待回填：outputs/bench.json〕 | {{BIND:lookup_hash_bytes}} 〔待回填：outputs/bench.json〕 | {{BIND:lookup_speedup}} / 降 {{BIND:lookup_cmp_reduction}} 〔待回填：outputs/bench.json〕 |

> 注：链地址哈希表一次性建表耗时为 {{BIND:lookup_hash_build_ms}} 〔待回填：outputs/bench.json〕 ms；实验 2A 中两种后端的欧氏距离计算总次数完全一致，均为 {{BIND:knn_dist_calcs}} 〔待回填：outputs/bench.json〕 次，表明加速收益纯来源于 Top-$K$ 维护阶段比较次数与内存搬运的显著压缩。

### 4.3.4 黑盒防泄露改名测试协议（Anti-Leakage Black-Box Rename Test）

为以不可辩驳的黑盒实验证明推理链路不存在“读取路径/文件名作弊”，本系统在 `src_py/demo_cli.py --anti-leak-test` 中内置了自动化改名对照测试协议：

1. **对抗样本构造**：选取一张真实标签为非健康叶（如 `Black Spot` 黑斑病）的测试集原图，将其完整文件字节原样复制至临时目录，并恶意重命名为包含错误类别编号与错误类别英文名的误导文件名 `0_fake_HealthyLeaf.jpg`；
2. **双路端到端执行**：分别以原图路径与 `0_fake_HealthyLeaf.jpg` 作为输入，依次走完图像解码 → 18 维特征提取 → 训练集 `norm_stats.json` 标准化 → 生成单向量 `RFEAT001` 查询文件 → 调用 `rose_engine predict-one` 输出 JSON 预测结果；
3. **严格等价断言**：程序自动校验两路输出的 18 维特征向量满足 $\|\mathbf{v}_{\text{orig}} - \mathbf{v}_{\text{fake}}\|_2 = 0.0$，且 `pred_label_id`、`votes`、`dist_sums` 与 Top-$K$ `neighbors` 列表逐项完全一致。只要任意字段出现偏差即判定测试失败并返回非零退出码。

## 图 1 / 图 2 / 图 3 图注说明

以下为本报告核心配图的统一编号、文件绑定路径及标准学术图注（全部配图均以 300 DPI PNG 输出至 `outputs/figures/`，由 `src_py/assemble_report.py` 自动嵌入）：

{{FIG:outputs/figures/fig1_system_architecture.png|图 1 玫瑰叶片病害检测系统跨语言解耦架构与 RFEAT001 数据流图（CHY 绘制）}}

- **图 1 说明**：展示 Python 特征工程与演示层（传统 18 维纯 NumPy+Pillow 提取器、冻结 ResNet18 512 维提取器、仅训练集拟合的 `norm_stats.json`）如何经由固定 24 字节头 `RFEAT001` 小端二进制协议对接纯 C11 `rose_engine` 推理核心（链地址哈希表、定容最大堆 KNN、混淆矩阵与错误图分析），并标注离线/在线分界与路径/文件名隔离边界。

{{FIG:outputs/figures/cm_dual_comparison.png|图 1B 实验一双 5×5 混淆矩阵热力图对比：传统 18 维特征 vs ResNet18 512 维深度特征（CHY 绘制，数据源 outputs/cm_trad.csv 与 outputs/cm_deep.csv）}}

- **双混淆矩阵说明**：并列展示实验一两组特征在相同测试集与固定 $K$ 下的 5×5 预测分布，单元格标注样本计数与行召回率，右侧单列“行合计 (Row Sum)”用于与第 2.1 节测试集数量逐类对账。

{{FIG:outputs/figures/fig2_bench_comparison.png|图 2 实验二数据结构与算法实测性能对比图：Top-K KNN（全排序 vs 定容最大堆）与样本检索（顺序扫描 vs 链地址哈希表）中位耗时及关键比较次数（CHY 绘制，数据源 outputs/bench.json）}}

- **图 2 说明**：上方子图对比全量归并排序与定容最大堆在 512 维特征检索下的中位耗时、关键比较次数与额外字节数；下方子图对比顺序扫描与链地址哈希表的检索耗时与比较次数差异，并单列披露哈希表建表耗时。

{{FIG:outputs/figures/fig3_single_predict_demo.png|图 3 单张玫瑰叶片病害在线识别演示复合图：查询原图、5 类投票柱状图与距离和及 Top-K 近邻明细（CHY 绘制，数据源 outputs/predict_one.json）}}

- **图 3 说明**：展示 `demo_cli.py` 调用纯 C11 `rose_engine predict-one` 完成单图端到端推理的真实输出，并列呈现输入叶片原图、5 类得票与同类真实欧氏距离和 $\sum d$、Top-$K$ 最近邻样本编号及距离明细；配合 `plots.py --find-flips` 从 `outputs/pred_trad.csv` 与 `outputs/pred_deep.csv` 自动筛选的实验一翻盘清单交由 HJC/LWF 进行误差剖析。

> 配套结构图与算法流程图编号约定（与 `docs/CONTRACTS_CHY.md` §8 严格一致）：`图 S1` 链地址哈希表冲突插入前后状态对照图（`outputs/figures/figS1_hash_collision.png`，读 XDH `outputs/s1_trace.json`）、`图 S2` 固定容量 $K$ 大根堆替换下沉前后对照图（`outputs/figures/figS2_maxheap_siftdown.png`，读 LWF `outputs/s2_trace.json`）、`图 A1` KNN / 大根堆带分支条件流程图（`outputs/figures/figA1_knn_heap_flowchart.png`，配合 LWF 步骤号 `01~04`）。

<!-- INTERNAL_DEFENSE_NOTES_START -->
## 答辩必背题速查（CHY 专属，合稿时自动剔除，不进入正式 Word 报告）

### Q1：为什么采用 Python + C11 跨语言解耦并通过 CLI 子进程 + `RFEAT001` 二进制协议通信，而不用 `ctypes` 或全 Python 实现？
- **答**：第一，**课程定位与性能本质**：核心数据结构（定容最大堆、链地址哈希表、归并排序、混淆图）用严格 C11 实现，能够精确测量无解释器干扰的 `OpsCounter`（比较次数、交换次数、额外字节数）与毫秒级真实延迟，同时可直接启用 `-fsanitize=address,undefined` 杜绝内存泄漏与越界。
- 第二，**为什么选 CLI + 24 字节小端 `RFEAT001` 而非 `ctypes`**：① 避免 Windows（MSVC/MinGW）与 WSL Linux 下动态库 ABI、结构体字节对齐与 DLL 路径兼容性地狱；② 进程边界天然隔离故障，C11 可执行文件 `rose_engine` 可脱离 Python 单独验收、单独跑 ASan/UBSan；③ `RFEAT001` 协议仅 24 字节头 + 连续 `float32` 载荷，比 CSV 文本解析快一个数量级且零浮点字符串精度损失。

### Q2：传统 18 维特征为什么不用 OpenCV？这些特征如何对应玫瑰叶片病理，又如何保证单图推理与批量建库不漂移？
- **答**：① **减法优先**：纯 `NumPy + Pillow` 即可精确实现 RGB/HSV 统计、ITU-R BT.601 亮度、3×3 Sobel 梯度、4 邻域拉普拉斯方差、暗像素占比与超绿指数 `ExG = 2G - R - B`，省去 OpenCV 跨平台二进制冲突与 BGR/RGB 隐式通道坑。② **病理可解释**：例如 `dark_pixel_ratio`（$Y < 0.20$）直指黑斑病坏死斑，`exg_mean` 刻画健康叶叶绿素显著度，`laplacian_var` 与 `edge_density` 区分虫孔锐利边缘与霜霉病柔焦霉层。③ **零漂移与防泄露**：批量建库（`extract_trad_batch`）与单图查询（`extract_trad_single`）强制复用同一纯像素核 `extract_trad_from_rgb_array(rgb_u8)`，统一 `256×256` 双线性缩放与 `float64` 内部计算，且只读复用仅由 `train` 集拟合的 `norm_stats.json`（含 `std <= 1e-12` 归零保护）。

### Q3：如果评委现场修改测试图片文件名（例如改成 `0_fake_HealthyLeaf.jpg`）或质疑报告里的混淆矩阵与准确率对不上，你如何现场自证？
- **答**：分两步当场命令实证：① 运行 `python3 src_py/demo_cli.py --image <黑斑病图> --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv --norm-stats artifacts/norm_stats_trad_18.json --anti-leak-test`，程序自动复制字节并恶意改名为 `0_fake_HealthyLeaf.jpg`，对比两路输出的 18 维特征向量 `L2_diff`（严格 `0.0`）与 `rose_engine predict-one` JSON 结果（`pred_label_id`、`votes`、`neighbors` 逐字一致），证明引擎只看像素向量、绝不读文件名。② 运行 `python3 src_py/assemble_report.py --audit-docx <终稿.docx> --audit-data --outputs-dir outputs --meta <samples_meta.csv>`，程序现场对 Word 终稿所有段落/表格进行零占位符扫描，并对 `cm_trad.csv`、`cm_deep.csv`、`bench.json` 与 `samples_meta.csv` 测试集每类样本数执行 $10^{-9}$ 精度自动对账，退出码 `0` 即 100% 一致。
<!-- INTERNAL_DEFENSE_NOTES_END -->
