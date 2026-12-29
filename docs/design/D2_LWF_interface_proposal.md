# D2 · LWF 接口评审与冻结定案

> 状态：**D2 组内已定案（2026-12-29，经 LWF 协调确认）**。本文件记录实际冻结的接口与口径；实现见 `src_c/knn.h`、`src_c/max_heap.h`、`src_c/knn.c`、`src_c/max_heap.c`。
> 范围：C11 核心算法接口与口径，不包含 Python 特征提取、`main.c`/CHY 的 CLI 路由和 CSV 写入。
> 重要修订：原提案的“距离差 ≤ DIST_EPS 按编号”比较器在 D2 审计中被证明不满足传递性（B-1），已按组内定案改为**精确全序 `(double dist, sample_id)`**；`DIST_EPS` 仅保留给投票时同类距离和并列。

## 1. `common.h` 审阅结论

`OpsCounter`、`NeighborItem`、`SampleRecord` 与 `DIST_EPS` 字段无需改动；`common.h` 既有字段保持冻结。全组统一口径如下：

| 字段 | 定案口径 |
|---|---|
| `dist_calcs` | 每计算一个训练样本到查询点的真实欧氏距离加 1。经 `knn_predict_one` 的 A–E 为 5；纯 `heap_*` 单测使用预先给定的 `dist`，该字段为 0（不计算距离） |
| `comparisons` | 每次调用 `neighbor_is_better()` 加 1；`strcmp` 不拆成字符比较数；投票类别比较不计入 |
| `swaps_or_moves` | 一次 `heap_swap()` 计 1；一次结构体拷贝/赋值计 1；归并的临时写入/回写、top-K 输出复制、`heap_export_sorted` 的复制与堆排序交换均计入；`KnnResult.ops` **包含**导出阶段 |
| `extra_bytes` | 只计本次调用内部显式分配的数组：heap 后端 `k_used * sizeof(NeighborItem)`；sort 后端 `2 * n_train * sizeof(NeighborItem)`（`items[]` + 归并临时数组）。不计归并递归栈、调用方 `out_neighbors`、训练矩阵、查询向量；递归栈 `O(log n)` 在 5.3 节文字说明 |
| `DIST_EPS` | **不用于近邻排序/选择**；只用于投票时 `dist_sums` 的并列判定（差 > EPS 才算更小） |

`neighbor_is_better(a,b)`：先按 `double dist` 精确比较（小者优）；仅当距离按 double 完全相等时，按 `strcmp(sample_id)` 小于者优。该关系是全序（严格弱序），保证全排序与大根堆在任意输入下给出同一近邻结果。

## 2. 大根堆契约

接口见 `src_c/max_heap.h`（基础签名来自总 Plan）：

```c
int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops);
int heap_init(MaxHeap *h, size_t capacity);
void heap_free(MaxHeap *h);
void heap_clear(MaxHeap *h);
int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops);
int heap_push_or_replace_traced(MaxHeap *h, const NeighborItem *item, OpsCounter *ops, FILE *trace); /* D2 增加的 S2 可选轨迹入口，不改变原签名 */
void heap_export_sorted(const MaxHeap *h, NeighborItem *out, size_t *out_n, OpsCounter *ops);
```

- `data[0]` 永远是当前已见近邻中最差的节点（距离更大；距离精确相等时 `sample_id` 更大）。
- 堆未满：尾插后迭代 `sift_up`；堆满：仅当新元素严格优于 `data[0]` 才替换并迭代 `sift_down`；`sift_down` 选左右孩子中更差者交换。
- `heap_push_or_replace` 返回 1（插入/替换）、0（丢弃）、-1（参数错误）。
- `heap_export_sorted` 不修改原堆，按“最优→最差”写入调用方缓冲区；写入 `h->size` 项；调用方保证 `out` 至少能放 `h->size` 项且不与堆存储重叠；导出过程的比较/交换/复制计入 `ops`。
- `heap_*` 不写 `dist_calcs`、`extra_bytes`；这两个字段由 KNN 调用层按本文件口径填写。
- `heap_push_or_replace_traced`：仅当 `trace != NULL` 且堆满替换时输出 S2 所需的内部轨迹（`replace_root`、`choose_worst_child`、`swap`、`stop`）；插入/丢弃/上浮不输出。trace 不改变堆、返回值或 `ops`。

## 3. KNN 接口契约（`src_c/knn.h` 为完整契约）

训练集只传 `features / labels / sample_ids / n_train / dim`；查询函数只接收 `const float *query`，**没有路径、文件名、查询真实标签**参数。

- `KnnTrainSet`：调用方按 split 预先筛出并压紧成连续行；`features[row*dim+col]` 行主序；`row_idx` 是**压缩后的训练行号**（0..n_train-1），原全量行号通过 `sample_id`/XDH 哈希查回。训练集只允许 train split，`select-k` 只允许 val split。
- 前置条件（由调用方保证，代码检测其中可低成本检查的部分）：`features/labels/sample_ids` 非空；`n_train>=1`、`dim>=1`；`labels` 在 0..4；`sample_id` 非空、长度 < `SAMPLE_ID_MAX`、在训练行内唯一；特征有限；`n_train<=UINT32_MAX`；输出缓冲不与输入重叠。实现会拒绝空指针、n_train/dim 为 0、溢出、标签越界、`sample_id` 过长/为空、`val_labels` 越界。
- `knn_predict_one`：`k>=1`；`K > n_train` 截断为 `k_used=n_train`（不是错误）；`out_neighbors` 非空且 `out_capacity >= k_used`；成功时输出 `k_used` 个最优→最差近邻并填满 `KnnResult`；任何错误且 `out_result` 非空时 `*out_result` 清零，输出缓冲内容不可消费。
- 距离：`double` 累加、固定列顺序、一次 `sqrt`；sort 后端手写递归归并排序，heap 后端使用容量 `k_used` 的 `MaxHeap`；两者共用同一比较器、同一距离函数和同一投票函数，邻居、顺序、距离、票数、预测逐项一致（在满足 `knn.h` 前置条件——`sample_id` 唯一、特征有限等——的任意输入下成立；B-1 修复后比较器已是严格全序）。
- 投票：票数优先；票数相同比同类邻居真实 `sqrt` 距离之和（差 > `DIST_EPS` 才算更小）；仍平局取类别号更小者。**不能累加平方和替代开方和**。
- trace：`FILE *` 由调用方选择流，`NULL` 沉默；不关闭/flush 调用方流；输出格式为 key=value（起始行、每训练样本一行 `step/sample_id/dist/label/action/heap`、heap 后端可选 `[HEAP]` 内部下沉事件、summary `nearest/votes/dist_sums/predicted`）；距离统一 `%.9g`；trace 不改变结果/近邻/`ops`。A2 用每步堆数组，S2 用 `[HEAP]` 内部事件。

## 4. `select-k` 定案

- 只在验证集上评估 `k_candidates`，绝不读取测试集标签；核心函数不写 CSV（CHY 的 CLI 层写）。
- **候选资格**：仅 `k_requested <= n_train` 的候选可被采用；`K > n_train` 的候选仍会评估并填写 `KnnKScore`（`k_used=min(K,n_train)`），但永不进入采用比较。
- **采用规则（以 main 分支记录为准）**：验证 `correct` 最大者胜（同一 `n_val`，等价于准确率最高）；并列取**较大**有效 K；仍并列按输入顺序保留前者。`out_best_k` 返回被采用候选的**请求 K**（对有资格者等于 `k_used`）。这与 main 的 `selection_rule=max_val_accuracy_then_larger_k` 及 README“并列取较大 K”一致。
- 若所有候选都 `> n_train`：仍填完所有 `knnkscore`，返回 `KNN_ERR_ARG`，`out_best_k` 不写入；其余错误不保证输出。
- 当前实际数据 `n_train=1720`（以 YB 最终 `split_summary.json` 为准，2026-12-29 NCC 版为 1720/247/491），候选按配置（当前 main 为 1/3/5）均不超过 n_train。

## 5. D2 决议记录（2026-12-29 确认）

| 编号 | 问题 | 定案 | 落地 |
|---|---|---|---|
| D1 / B-1 | 比较器的等距规则 | 检索排序改精确全序 `(double dist, sample_id)`；`DIST_EPS` 仅用于投票距离和 | `max_heap.c`、`max_heap.h`、A–E/环回归测试、`knn.h` |
| D2 | 是否冻结 `knn.h` 结构与签名 | 冻结；按 `knn.h` 注释契约执行，`KnnTrainSet` 保持连续行，`row_idx` = 压缩后训练行号 | `src_c/knn.h`（契约注释） |
| D3 | `select-k` 并列规则与资格 | 正确数高→**较大**有效 K→输入顺序（main 记录）；`K>n_train` 候选无采用资格；`out_best_k` 返回请求 K | `knn.c`、`test_knn_lwf.c` |
| D4 | trace 方式与 S2 粒度 | 保留 `FILE*`；增加可选 `heap_push_or_replace_traced` 记录内部下沉；精度 `%.9g` | `max_heap.h/.c`、`knn.c`、测试 |
| D5 | `swaps_or_moves` 口径 | 交换 1、拷贝/赋值 1；`KnnResult.ops` 含导出与 top-K 复制；A–E 黄金计数固定 | `knn.c` 注释、测试 |
| D6 | `extra_bytes` 范围 | 仅本次调用内部显式分配的数组；`heap k_used*sizeof`，`sort 2*n_train*sizeof`；不含栈/调用方输出/训练矩阵/查询 | `knn.c`、测试、5.3 节说明 |

D2 审计的其余建议（`knn.h` 前置条件/错误/所有权、ID 与数据子集约定、测试与 CI 执行、S2 内部轨迹）已按上表落实；复审见 `docs/reviews/D2_followup_audit_LWF.md`（由独立审计员出具，非本文件替代；结论：代码级 0 Blocker / 0 Major / 2 Minor / 1 Nit，D2 核心可冻结）。

## 6. 手算验收对照（不变）

K=3、原点、A—E 距离 4/2/1/1/2：近邻顺序 `C,D,B`，票数类别 1 = 2、类别 3 = 1，预测 1 霜霉病；heap 总 ops 7 比较 / 11 移动（选择 6/5 + 导出 1/6），sort 7/32，`dist_calcs=5`。
K=1：仅 C，预测 3 健康叶；heap 4/4，sort 7/30。
E 改为 1.5、K=3：E 替换 B，堆 `[E,D,C]`（不再下沉）；近邻 `C,D,E`，三类各 1 票，类别 1 与 3 距离和均 1.0（差在 EPS 内），取小类别号 1，预测 1 霜霉病；heap 9/12，sort 6/32。
E 改为 1.5、K=1：仅 C，预测 3 健康叶；heap 4/4，sort 6/30。

独立手算与随机差分见 `docs/analysis/A-E_reference.md`；与实测一致。

## 7. 复审 Minor 处理记录（2026-12-29）

- **Minor 1（提案措辞）**：§3 已把“B-1 修复后对任意有限输入成立”改为“在满足 `knn.h` 前置条件（`sample_id` 唯一、特征有限等）的任意输入下成立”；`knn.h` 已明确这些是调用方前置条件。已处理。
- **Minor 2（`DIST_EPS` 双重维护）**：C 代码只读 `src_c/common.h` 的编译期宏；`configs/default.json` 的 `dist_eps` 在 main 上没有被任何代码读取。本分支已从该配置移除 `dist_eps`，由 `common.h` 作为唯一来源；rebase 到 main 时需保留该删除（或由 YB/CHY 在 main 上同步移除）。已处理。
- **Nit（`knn.h` 引用 main 的 `selection_rule` / README）**：本地分支 `configs/default.json` 与 `README.md` 落后于 main，不手工覆盖；rebase 后自然对齐。
