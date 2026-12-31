# 答辩必背与现场改参指南（D9 · 全员共用）

> 依据：`docs/analysis/A-E_reference.md`、`docs/design/D2_LWF_interface_proposal.md`、`docs/CONTRACTS_CHY.md`、`src_c/` 真实源码与 `outputs/` 真实运行产物。
> 文中的所有“实测输出”均来自 2026-12-31 在演示机（Arch Linux + GCC 16.2.1 + RTX 5060）上真实运行的结果。

---

## 第一部分：五人必背题与标准回答

### 一、YB（数据治理 / 深度特征 / 集成）

**1. 为什么不直接用 Augmented 的 12,991 张？**
增强文件名无法追溯同源原图：如果某张增强图跑进 test、而它的原图在 train，就是严重同源数据泄漏；任务书也明确规定增强总量不与原图相加。我们只用 Original 原图 2,458 张，再用 64×64 灰度 NCC≥0.96 做近重复聚类，保证同一簇不跨 train/val/test（实测跨集 NCC≥0.96 泄漏 0 对）。

**2. 为什么 `Test/Black Sport` 也能映射成功？**
Python 侧映射表与 C 的 `label_from_en`（`src_c/label_map.c`）都先忽略大小写，并额外兼容 `"black sport"` 别名 → 返回 0。未知名、空串、NULL 返回 -1，绝不按目录遍历顺序编号，也不猜默认类别。现场可看 `rose_engine test-ds` 的 label_map 段：
`[PASS] label_from_en("black sport") == 0（兼容错拼）`、`[PASS] label_from_en("BLACK SPORT") == 0（大小写+错拼）`、`[PASS] label_from_en("Black Sport ") == -1（多余空格不匹配）`。

**3. 怎么证明单图在线提取与离线缓存一致？**
两边共用同一个 `weights.transforms()` 与 `artifacts/deep_512_norm.json`（仅 train 1,720 条拟合）。关键在离线也用 **GPU batch_size=1**：离线行和在线 `extract_one` 在 cuDNN 里是同一 batch shape 和同一卷积 kernel，做到逐位一致。
实测：`python src_py/verify_online_offline.py` → 25 张等距抽样 `max|diff| = 0.000e+00`（阈值 1e-5）PASS；`query_deep.py --verify-row-idx 589` → `max_abs_diff_vs_cached_row = 0.000e+00`。
追问“为什么不用 batch 32”：GPU 上 batch 32 与 batch 1 的 cuDNN 算法选择不同，曾差 1.8e-5~3.5e-5 超过门禁；离线 batch=1 全量只多花约 4 分 21 秒，换来比特级一致与可复现。

**4. 没有 valgrind 怎么保证 C11 没内存泄漏？**
GCC 编译加 `-fsanitize=address,undefined -fno-omit-frame-pointer -g`（`./build.sh --debug`）：ASan 查越界/use-after-free，LeakSanitizer 在进程退出时查泄漏，UBSan 查未定义行为。全部单测、test-ae、全量 verify-equiv、predict-batch、bench 在 ASan 下均零报错（`outputs/formal_logs/ctest_final.log` 含 Release 与 ASan 两套 5/5 通过）。

**5. RFEAT001 协议与防越界？**
24 字节小端头：偏移 0..7 魔数 `RFEAT001`（8B）、8..11 `version=1`、12..15 `n_samples`、16..19 `dim`、20..23 `dtype=1`（float32），后面是行主序 float32。深度 `.bin` 5,034,008 B = 24 + 2458×512×4，传统 177,000 B = 24 + 2458×18×4。`load_features_bin`（`src_c/data_io.c`）逐项校验魔数/版本/dtype/行数/读取字节数，不合法直接失败。

**6. 数据划分里的 NCC 和 7:1:2 怎么来的？**
全库两两 64×64 灰度缩略图（去均值、L2 归一化）算 NCC；最大 NCC 仅 0.97752，≥0.96 共 30 对、≥0.97 仅 2 对，0.96 处断层清晰。并查集绑簇后 17 个多图簇（45 张）、最大簇 8 张、跨类簇 1 个；再按簇分层 7:1:2（seed=42）得 1,720 / 247 / 491。旧 dHash 阈值 0 会漏掉旋转重拍的同源对（跨集 dHash≤2 有 208 对），这是 P2 的整改起点。

---

### 二、XDH（哈希索引 / 顺序表 / 数据 IO / 基准）

**1. 为什么桶数取素数 4,999、哈希函数用 FNV-1a？**
素数桶配合取模让散列值对整数因子的周期不敏感、减少规律性聚集；2,458 键对 4,999 桶的负载因子 α ≈ 0.4917，低于常规 0.75 上限，兼顾链长与内存。64 位 FNV-1a：offset basis `14695981039346656037`、prime `1099511628211`，逐字节异或再乘，结果 `% bucket_count`，确定性好、短字符串雪崩分布好、无外部依赖。实测（`test-ds` 的 HT-STATS）：`collision_inserts=1123 max_chain_len=7 size=2458 load_factor=0.491698`。

**2. 负载因子过高会怎样？额外空间怎么算？**
α = n/m（键数/桶数）。α 升高链变长，平均查找趋向 O(1+α)，最坏退化单链 O(n)；链地址法允许 α>1，我们 ≈0.49。额外空间 = `bucket_count × sizeof(HashNode*) + size × sizeof(HashNode)` = 4,999×8 + 2,458×40 = 39,992 + 98,320 = **138,312 B**（与 `bench.json` 的 `lookup.hash.extra_bytes` 一致；只算索引自身，不含共享的特征矩阵）。

**3. 为什么计时取 3 次中位数，而不是最小值或平均值？**
操作系统调度、中断、缓存冷热会造成单次抖动；最小值挑到最幸运一次偏乐观，平均值被一次极端慢值拉高，中位数抗极值、更能代表典型耗时。并且 `benchmark.c` 在计时前先做等价预核验（Sort==Heap 491/491、Scan==Hash 2458/2458），计时后校验各轮预测一致、OpsCounter 一致才输出 JSON。

**4. sample_id 本来连续（R00000..），为什么还用哈希表？（任务书 5.1 核验提示）**
① 系统按字符串 ID 提供索引接口，支持任意非连续编号与动态插入删除，不依赖“值就是数组下标”的隐含约定；② 本项目中 KNN 主搜索按特征向量距离筛选近邻，哈希索引负责按编号快速定位特征向量、元数据（`dump-vec`、`bench` 索引辅实验）；③ 我们也如实展示代价：顺序扫描 vs 哈希比较次数 3,022,111 → 4,055、中位 8.965 → 0.079 ms，但哈希需要建表 **0.101 ms** 与 **138,312 B** 内存，不是处处最优。
现场构造冲突：注入常值 `hash_fn`（`ds_const_bucket3_hash`）把 R10001/R10002/R10003 三键都映射到桶 3，链为 `R10003→R10002→R10001`（test-ds 实测）；或用默认 FNV-1a 在 7 桶下自然哈希到桶 3 的 `R00007` 与 `R00012`（`outputs/s1_trace.json`）。查不存在键：`./build/rose_engine dump-vec ... --sample-id R99999` → found=false、退出码 0、stderr 给出中文提示。

---

### 三、LWF（大根堆 / KNN / 验收）

**1. 等距时谁优先？为什么近邻比较不用 DIST_EPS 了？**
距离按 `double` 精确比较，完全相等时 `strcmp(sample_id)` 小者优。旧版“|d1−d2|≤1e-12 就按编号”的比较器**不满足传递性**：审计 B-1 取 Z@0.0、M@4e-13、A@1.3e-12，得 Z 优于 A（差 1.3e-12 > EPS，按距离）、A 优于 M（差 9e-13 ≤ EPS，按编号 A<M）、M 优于 Z（差 4e-13 ≤ EPS，按编号 M<Z），形成 `Z > A > M > Z` 的环，导致堆与归并结果依赖输入顺序。改成精确全序 `(double dist, sample_id)` 后是严格弱序，任意输入下两后端一致；`DIST_EPS=1e-12` 只保留在投票阶段判断两类 `dist_sums` 并列（差 >1e-12 才算更小）。见 `src_c/max_heap.c` 的 `neighbor_is_better` 与 `docs/design/D2_LWF_interface_proposal.md`。

**2. 现场把 E 的距离从 2.0 改成 1.5，结果是什么？（必须按正确距离和口径）**
默认 K=3：近邻 `C(3,1), D(1,1), B(1,2)`，票数 `[0,2,0,1,0]`，类 1 两票 → 预测 **1 霜霉病**；K=1：仅 C → 预测 3 健康叶。
`--e-dist 1.5`：E(1.5) < 堆顶 B(2.0) 而替换，最终近邻 `C(3,1.0), D(1,1.0), E(0,1.5)`，votes `[1,1,0,1,0]`，dist_sums `[1.5, 1.0, 0, 1.0, 0]`。0/1/3 三类各 1 票；**类 0 距离和 1.5 出局；类 1 与类 3 距离和均为 1.0 平局**，按小类号取 1 → 仍预测 **1 霜霉病**。（注意：1.5 是 0 类 E 的距离和，不是 1 类的——LWF 小 Plan 原文这里写错了，报告与答辩以正确口径为准。）
命令：`./build/rose_engine test-ae --e-dist 1.5 --trace`。

**3. 同票距离和裁决为什么不能用平方和？**
因为 `sqrt` 非线性，平方和大小顺序 ≠ 真实距离和顺序。反例：A 组两邻居距离 (9, 1)：距离和 10、平方和 82；B 组 (5.1, 5.1)：距离和 10.2、平方和 52.02。真实距离和 A < B（A 应胜），但平方和 A > B（会错判 B 胜）。所以 `dist_sums` 累加的是开方后的真实 `dist`。

**4. 复杂度 O(n log K) vs O(n log n) 与空间推导？**
n=1,720、d=512、K=7。两后端都要 O(n·d) 算距离（实测 dist_calcs 都是 844,520）。归并全排序：O(n·d + n log n)，额外空间 `2n·sizeof(NeighborItem)` = 137,600 B（候选数组 + 临时数组，另 O(log n) 递归栈）；大根堆：O(n·d + n log K)，额外空间 `K·sizeof(NeighborItem)` = 280 B（迭代 sift，栈 O(1)）。这解释了为什么比较次数降 88.1% 而墙钟只从 351.7 → 270.2 ms（1.30×）：O(n·d) 距离计算是共同大头。

**5. 堆数组布局与近邻顺序的区别（读图 S2 必问）？**
`data[0]` 是堆内最差候选，堆数组下标顺序**不是**近邻从近到远顺序；`heap_export_sorted` 输出前会复制并堆排序。S2 例：推入 D(1.0) 替换 A(4.0) 并下沉后数组为 `[B:2, D:1, C:1]`，导出后才是 `C, D, B`。现场可用 `outputs/s2_trace.json` 的 `before_heap`/`after_heap` 解释。

---

### 四、CHY（契约 / CLI / 传统 18 维 / 演示与对账）

**1. 传统特征为什么挑这 18 维？**
全部在 256×256 RGB 上图手写纯 NumPy/Pillow 计算（无 OpenCV）：
- RGB 均值/标准差 6 维：整体明暗与偏色（干叶黄褐、健康叶鲜绿）；
- HSV 均值/标准差 6 维：色相饱和度区分干叶黄褐、健康叶鲜绿、霜霉灰白；
- Sobel 梯度幅值均值/std 2 维 + Laplacian 方差 1 + 边缘密度（阈值 0.15）1 维：抓虫孔边缘与叶脉纹理突变；
- 暗像素比例（亮度<0.20）1 维：抓黑斑暗斑；
- 超绿指数 `2G−R−B` 均值 1 维：抓绿叶占比与病斑失绿。
`extract_trad_batch` 逐张调 `extract_trad_single`（同一 `extract_trad_from_rgb_array`），tests/test_integration.py 断言单图 vs 批量 `max_diff == 0.0`。

**2. 怎么证明没有偷看文件名 / 路径 / 标签？**
双重保险：① C 层 `knn_predict_one` 签名只有 `KnnTrainSet` 与查询特征指针，没有路径/文件名/标签参数，`SampleRecord.rel_path` 注释写明“仅审计/展示，严禁传入预测”；② 黑盒改名：把原图字节复制到 `<tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg` 再预测，两次 JSON 全字段完全相同，传统 `demo_cli.py --anti-leak-test --json` 与深度 `query_deep.py --anti-leak` 均 `passed: true`（`outputs/anti_leak_report.json` 的 `all_passed: true`）。

**3. 现场切 K / 切 sort-heap / 切 scan-hash 预期什么变化？**
固定 K 和查询向量切 backend（heap↔sort）或 lookup（hash↔scan）：预测标签、近邻编号顺序、距离、票数、距离和 **100% 不变**，变的只有 `ops.comparisons`、`swaps_or_moves`、`extra_bytes` 和耗时。以演示样本 R00607（K=7）为例（`outputs/param_change_demo.json`）：heap comparisons=1,875 → sort comparisons=16,135；lookup scan 与 hash 的 `ops.comparisons` 都是 1,875。改 K 才会改变候选邻居集合：例如测试样本 R00718，K=7 时 votes `[6,1,0,0,0]` → 预测 0 黑斑病，K=1 时 votes `[0,1,0,0,0]` → 预测 1 霜霉病（真实 0 黑斑病，属 K 改小后翻转）。

---

### 五、HJC（混淆矩阵 / 标签映射 / 现场筛选）

**1. 混淆矩阵行和列是什么？准确率怎么算？**
行=真实类别，列=预测类别，`cm[r][c]` = 真实为 r 被判成 c 的张数；准确率 = 对角线 5 个数之和 ÷ 全部 25 格之和（=491）×100%。
正式深度主模型 `outputs/cm_deep.csv`：对角线 `67, 54, 143, 131, 54`，正确数 449，总 491，准确率 **91.45%**（=449/491×100%）。传统 18 维：对角线 `60, 54, 139, 121, 50`，正确 424，**86.35%**。

**2. 为什么不能按文件夹遍历顺序给类别编号 0～4？**
不同 OS/文件系统遍历顺序不保证一致，而且原始 Test 目录黑斑病误拼为 `Black Sport`。必须按英文类名映射表 `label_from_en` 编号，兼容 `"black sport"`，未识别返回 -1，绝不猜默认类别（例如乱归健康叶）。

**3. 现场只打印“黑斑病被误判成干叶”（true=0, pred=2）的样本，怎么弄？**
两种方式都提前练熟：
- **不重编译（优先）**：`./build/rose_engine cm-from-csv outputs/pred_deep.csv build/hjc_filter_cm.csv build/hjc_filter_mis.csv 0 2`。真实输出末尾为 `[筛选] true=0(黑斑病) -> pred=2(干叶)：` 与 `[筛选] 共 0 张（2 格计数=0）`（最终深度模型该格为 0）。如果老师改口问别的对，只改最后两个数字。当前最大误分对是 4→3（虫孔→健康叶）：`... 4 3` → `[筛选] 共 30 张（23 格计数=30）`，会逐行打印 `R02247, R02251, ...` 等 30 个编号。
- **若老师明确要求改 C 代码重编译**：改 `src_c/cm_from_csv.c` 开头的默认筛选参数 `filter_t = 0, filter_p = 2`（用 `grep -n "filter_t =" src_c/cm_from_csv.c` 看当前行号），把默认值改成老师要求的编号，`cmake --build build -j` 后跑不带最后两参的 `cm-from-csv outputs/pred_deep.csv build/a.csv build/b.csv`。**不要动 `src_c/test_cm.c` 里 `cm_filter_print(&m, 0, 2)` 那一行**——下面紧跟 `check(... == 1, ...)` 断言必须恰好筛出 1 张，改了会让 test-ds 的 48 项自测 FAIL。演示后 `git checkout -- src_c/cm_from_csv.c && cmake --build build -j` 恢复。

**4. 哈希表里两个不同键算到同一个桶怎么办？**
链地址法（Separate Chaining）：同一桶下标 `buckets[b]` 后挂一条单向链表，冲突的新节点**头插**到链首（`node->next = buckets[idx]`）；查找先算哈希桶下标再沿链逐个 `strcmp`，找不到走到 NULL 返回 -1，不会覆盖旧节点丢数据。插入已存在的相同 key 只更新 `row_idx` 不新增节点。

---

## 第二部分：“换一个输入，先预测再运行”实测训练表（22 题）

> 每一行的“实测程序输出”都由 `src_py/gen_live_drill_table.py` 现场调用 `./build/rose_engine` 后从 JSON 提取（生成时间 2026-12-31，输出文件 `docs/process_logs/live_drill_table.md`）。
> **训练方法**：先让一位队友只看“老师现场怎么改”，口头说出预测，再揭开“实测程序输出”核对；答错的回看“为什么是这个结果”。

| 编号 | 老师现场怎么改 | 你先口头预测（队友先填再看答案） | 运行命令 | 实测程序输出（真实摘要） | 为什么是这个结果 |
|---|---|---|---|---|---|
| E1-0 | `test-ae --e-dist 0`（K=3） | ____（先猜） | `./build/rose_engine test-ae --e-dist 0` | 近邻 E(0,0), C(3,1), D(1,1)；votes=[1,1,0,1,0]，dist_sums=[0,1,0,1,0]；predicted_label=0（黑斑病）；K=1→0 | E 落在查询点（d=0），成为最近邻（label 0）；三类各 1 票，类 0 距离和 0 最小 → 预测 0（黑斑病）；K=1 也选 E→0 |
| E1-0.5 | `test-ae --e-dist 0.5`（K=3） | ____（先猜） | `./build/rose_engine test-ae --e-dist 0.5` | 近邻 E(0,0.5), C(3,1), D(1,1)；votes=[1,1,0,1,0]，dist_sums=[0.5,1,0,1,0]；predicted_label=0（黑斑病）；K=1→0 | E 仍最近（0.5<1.0）；三类各 1 票，类 0 距离和 0.5 最小 → 预测 0；K=1 选 E→0 |
| E1-1.0 | `test-ae --e-dist 1.0`（K=3） | ____（先猜） | `./build/rose_engine test-ae --e-dist 1.0` | 近邻 C(3,1), D(1,1), E(0,1)；votes=[1,1,0,1,0]，dist_sums=[1,1,0,1,0]；predicted_label=0（黑斑病）；K=1→3 | E=C=D=1.0，同距按 sample_id 排序 C<D<E；三类各 1 票且距离和均为 1.0（平局），取小类号 0 → 预测 0 |
| E1-1.5 | `test-ae --e-dist 1.5`（K=3） | ____（先猜） | `./build/rose_engine test-ae --e-dist 1.5` | 近邻 C(3,1), D(1,1), E(0,1.5)；votes=[1,1,0,1,0]，dist_sums=[1.5,1,0,1,0]；predicted_label=1（霜霉病）；K=1→3 | E=1.5 替换 B；三类各 1 票；类 0 距离和 1.5 出局；类 1 与类 3 距离和均 1.0 平局，取小类号 1 → 预测 1（霜霉病） |
| E1-2.0 | `test-ae --e-dist 2.0`（K=3） | ____（先猜） | `./build/rose_engine test-ae --e-dist 2.0` | 近邻 C(3,1), D(1,1), B(1,2)；votes=[0,2,0,1,0]，dist_sums=[0,3,0,1,0]；predicted_label=1（霜霉病）；K=1→3 | E 与堆顶 B 等距（2.0），"E">"B"，不严格优于堆顶被丢弃；近邻 C,D,B → 类 1 两票 → 预测 1 |
| E1-3.0 | `test-ae --e-dist 3.0`（K=3） | ____（先猜） | `./build/rose_engine test-ae --e-dist 3.0` | 近邻 C(3,1), D(1,1), B(1,2)；votes=[0,2,0,1,0]，dist_sums=[0,3,0,1,0]；predicted_label=1（霜霉病）；K=1→3 | E=3.0 > B=2.0，同样被丢弃；结果与 E=2.0 相同（近邻 C,D,B，预测 1） |
| K-2 | A–E 五样本上 `predict-one --k 2`（K 可大于 n=5） | ____（先猜） | `./build/rose_engine predict-one --feat <A–E 5 行 2 维 .bin> --meta <meta> --query <(0,0)> --k 2 --backend heap --lookup hash` | k=2, k_used=2；近邻 C(3,1), D(1,1)；votes=[0,1,0,1,0]；predicted_label=1（霜霉病） | K=2：最近邻 C(1)、D(1)（同距 C<D）；票数 1 与 3 各 1，距离和均为 1.0 平局取小类号 1 → 预测 1 |
| K-3 | A–E 五样本上 `predict-one --k 3`（K 可大于 n=5） | ____（先猜） | `./build/rose_engine predict-one --feat <A–E 5 行 2 维 .bin> --meta <meta> --query <(0,0)> --k 3 --backend heap --lookup hash` | k=3, k_used=3；近邻 C(3,1), D(1,1), B(1,2)；votes=[0,2,0,1,0]；predicted_label=1（霜霉病） | K=3：C、D、B；类 1 两票 → 预测 1 |
| K-4 | A–E 五样本上 `predict-one --k 4`（K 可大于 n=5） | ____（先猜） | `./build/rose_engine predict-one --feat <A–E 5 行 2 维 .bin> --meta <meta> --query <(0,0)> --k 4 --backend heap --lookup hash` | k=4, k_used=4；近邻 C(3,1), D(1,1), B(1,2), E(0,2)；votes=[1,2,0,1,0]；predicted_label=1（霜霉病） | K=4：C、D、B、E(2.0)；类 1 票数 2（D、B）仍最多 → 预测 1 |
| K-5 | A–E 五样本上 `predict-one --k 5`（K 可大于 n=5） | ____（先猜） | `./build/rose_engine predict-one --feat <A–E 5 行 2 维 .bin> --meta <meta> --query <(0,0)> --k 5 --backend heap --lookup hash` | k=5, k_used=5；近邻 C(3,1), D(1,1), B(1,2), E(0,2), A(0,4)；votes=[2,2,0,1,0]；predicted_label=1（霜霉病） | K=5：全部 5 个样本入选；类 0（A、E）2 票、类 1（B、D）2 票；类 0 距离和 6.0 > 类 1 距离和 3.0 → 预测 1 |
| K-10 | A–E 五样本上 `predict-one --k 10`（K 可大于 n=5） | ____（先猜） | `./build/rose_engine predict-one --feat <A–E 5 行 2 维 .bin> --meta <meta> --query <(0,0)> --k 10 --backend heap --lookup hash` | k=10, k_used=5；近邻 C(3,1), D(1,1), B(1,2), E(0,2), A(0,4)；votes=[2,2,0,1,0]；predicted_label=1（霜霉病） | K=10 > n_train=5：截断为 k_used=5，结果与 K=5 相同 → 预测 1（绝不报错、不越界） |
| B-3 | 深度 test 样本 R00589 固定 K=3，切 `--backend heap` / `sort` | ____（先猜） | `./build/rose_engine predict-one --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --query <R00589 行> --k 3 --backend heap\|sort --lookup hash` | heap: pred=0(黑斑病), votes=[3, 0, 0, 0, 0], comparisons=1768；sort: pred=0(黑斑病), votes=[3, 0, 0, 0, 0], comparisons=16158；近邻相同=是 | 两后端共用同一比较器与欧氏距离，结果严格等价；变化的是 ops.comparisons（sort 走全排序更多）与 swaps/extra_bytes |
| B-7 | 深度 test 样本 R00589 固定 K=7，切 `--backend heap` / `sort` | ____（先猜） | `./build/rose_engine predict-one --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --query <R00589 行> --k 7 --backend heap\|sort --lookup hash` | heap: pred=0(黑斑病), votes=[7, 0, 0, 0, 0], comparisons=1868；sort: pred=0(黑斑病), votes=[7, 0, 0, 0, 0], comparisons=16158；近邻相同=是 | 两后端共用同一比较器与欧氏距离，结果严格等价；变化的是 ops.comparisons（sort 走全排序更多）与 swaps/extra_bytes |
| D-R00001-hash | `dump-vec --sample-id R00001 --lookup hash` | ____（先猜） | `./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R00001 --lookup hash --head 4` | found=true, row_idx=1, comparisons=2 | 哈希按 FNV-1a 定位桶后沿链比较（通常 1~几次）；顺序扫描从头逐条 strcmp，R00001 约 2 次、R02457 约 2,458 次 |
| D-R00001-scan | `dump-vec --sample-id R00001 --lookup scan` | ____（先猜） | `./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R00001 --lookup scan --head 4` | found=true, row_idx=1, comparisons=2 | 哈希按 FNV-1a 定位桶后沿链比较（通常 1~几次）；顺序扫描从头逐条 strcmp，R00001 约 2 次、R02457 约 2,458 次 |
| D-R02457-hash | `dump-vec --sample-id R02457 --lookup hash` | ____（先猜） | `./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R02457 --lookup hash --head 4` | found=true, row_idx=2457, comparisons=1 | 哈希按 FNV-1a 定位桶后沿链比较（通常 1~几次）；顺序扫描从头逐条 strcmp，R00001 约 2 次、R02457 约 2,458 次 |
| D-R02457-scan | `dump-vec --sample-id R02457 --lookup scan` | ____（先猜） | `./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R02457 --lookup scan --head 4` | found=true, row_idx=2457, comparisons=2458 | 哈希按 FNV-1a 定位桶后沿链比较（通常 1~几次）；顺序扫描从头逐条 strcmp，R00001 约 2 次、R02457 约 2,458 次 |
| D-miss | `dump-vec --sample-id R99999 --lookup hash`（不存在的编号） | ____（先猜） | `./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R99999 --lookup hash` | found=false, comparisons=1，stderr 打印中文未找到提示，退出码 0 | 不存在键不是程序崩溃：返回 found=false 且退出码 0（哈希到空桶时比较 0 次） |
| L-1 | label_from_en("BLACK SPORT") | ____（先猜） | `./build/rose_engine test-ds`（HJC 48 项 label_map 段） | [PASS] label_from_en("BLACK SPORT") == 0 | 按英文类名映射，忽略大小写并兼容 black sport；多余空格/未知名/空串返回 -1，绝不猜默认类别 |
| L-2 | label_from_en("black sport") | ____（先猜） | `./build/rose_engine test-ds`（HJC 48 项 label_map 段） | [PASS] label_from_en("black sport") == 0 | 按英文类名映射，忽略大小写并兼容 black sport；多余空格/未知名/空串返回 -1，绝不猜默认类别 |
| L-3 | label_from_en("Black Sport ")（尾空格） | ____（先猜） | `./build/rose_engine test-ds`（HJC 48 项 label_map 段） | [PASS] label_from_en("Black Sport ") == -1 | 按英文类名映射，忽略大小写并兼容 black sport；多余空格/未知名/空串返回 -1，绝不猜默认类别 |
| L-4 | label_en(-1) / label_cn(5) | ____（先猜） | `./build/rose_engine test-ds`（HJC 48 项 label_map 段） | [PASS] label_en(-1) == "UNKNOWN"（越界保护） | 按英文类名映射，忽略大小写并兼容 black sport；多余空格/未知名/空串返回 -1，绝不猜默认类别 |

**答题口诀**：先看清改的是“距离/特征/K”（会改变排序与近邻，可能翻转预测）还是“等价检索结构 backend/lookup”（结果不变，只改 ops 与耗时）；再按三级投票规则一步步推：票数 → 同类真实距离和（差 >1e-12）→ 类别编号小者。等距看 `sample_id` 字典序。

---

## 第三部分：40 分钟模拟答辩流程单（D9，LWF 主考）

| 时间 | 内容 | 负责人 |
|---|---|---|
| 0–10 min | 主讲汇报 PPT Slide 1～3（CHY 主讲，YB 补充 Slide 3 数据治理） | CHY / YB |
| 10–20 min | Slide 4～5（XDH、LWF）+ 实验二 Slide 7 | XDH / LWF |
| 20–25 min | 实验一 Slide 6 与误分 Slide 8 | HJC / CHY |
| 25–33 min | 全员 Live Demo：`bash scripts/demo_all.sh --pause` 四幕 + 评委即兴改 `e-dist` / K / 筛选 (t,p) | 全员 |
| 33–40 min | LWF 点名抽问：每人 2 道必背题 + 1 道“先预测再运行”，记录卡壳点 | LWF 主考 |

**模拟答辩记录表模板（实际发生后由记录人填写，未发生前保持空白）**

| 成员 | 抽到题目 | 回答要点（卡壳点） | 需补练内容 | 下次复核日期 |
|---|---|---|---|---|
| YB |  |  |  |  |
| XDH |  |  |  |  |
| LWF |  |  |  |  |
| CHY |  |  |  |  |
| HJC |  |  |  |  |

**常见扣分预警项**
- 把 E=1.5 的“距离和 1.0 平局”说成类 1 与类 0（应说类 1 与类 3；1.5 是类 0 的距离和）。
- 说“近邻比较用 1e-12 容差”——错误，近邻比较是精确全序，1e-12 只在投票距离和判定。
- 把 `bench.json` 的 `n_test` 说成 2,458（它是 491 条测试查询；索引辅实验才是 2,458 键）。
- 混淆 `data/`、`src/`（Line A 旧原型）与 `src_py/`、`src_c/`（Line B 正式主线）。
- HJC 现场改代码时误改 `test_cm.c` 的断言行，导致 test-ds 失败。
- 演示前忘记 `cd ~/Documents/PracticeWeek/datastructure` 或未先 `./build.sh`。
- 说出“90.22% / 86.76%”等旧 Line A 数字（正式报告口径是 **91.45% / 86.35%**，K=7）。
