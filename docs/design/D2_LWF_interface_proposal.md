# D2 · LWF 接口评审与冻结提案

> 状态：待组内评审确认。`MaxHeap` 接口来自总 Plan 已明确契约；`KnnTrainSet / KnnResult / KnnKScore` 及两个函数签名是 LWF 的 D2 提案。
> 范围：只讨论 C11 核心算法接口，不包含 Python 特征提取、`main.c` 路由和 CSV 写入。

## 1. `common.h` 审阅结论

现有 `OpsCounter`、`NeighborItem`、`SampleRecord` 和 `DIST_EPS` 足够支持堆与 KNN，无需改动已冻结字段。建议全组统一以下口径：

| 字段 | 统一口径（提案） |
|---|---|
| `dist_calcs` | 每计算一个训练样本到查询点的真实欧氏距离，加 1；A–E 为预先给定的 `dist`，不重复计算 |
| `comparisons` | 每次调用 `neighbor_is_better()` 加 1；内部 `strcmp` 不另行拆成字符比较数 |
| `swaps_or_moves` | 一次元素交换加 1，一次元素拷贝/移动也加 1；由各模块在注释和报告中写明 |
| `extra_bytes` | 不含训练矩阵、查询向量和调用方输出缓冲区；堆为 `capacity * sizeof(NeighborItem)`，归并排序为 `2 * n * sizeof(NeighborItem)` 加递归栈 |

`neighbor_is_better(a,b)`：距离差在 `±DIST_EPS` 之外按距离，落在容差内按 `sample_id` 字典序更小者优。

## 2. 大根堆契约

接口见 `src_c/max_heap.h`：

```c
int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops);
int heap_init(MaxHeap *h, size_t capacity);
void heap_free(MaxHeap *h);
void heap_clear(MaxHeap *h);
int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops);
void heap_export_sorted(const MaxHeap *h, NeighborItem *out, size_t *out_n, OpsCounter *ops);
```

实现约定：

- `data[0]` 永远是当前最差近邻（距离更大；等距时编号更大）。
- 堆未满：尾插后 `sift_up`；堆满：仅当新元素严格优于堆顶时替换并 `sift_down`。
- `sift_down` 在左右孩子中选择更差者；当前节点比该孩子更优时交换，否则停止。
- 上浮和下沉都是迭代实现，栈空间 O(1)。
- `heap_export_sorted` 不修改原堆，把结果按“最优到最差”写入调用方缓冲区；缓冲区至少能放 `capacity` 项。
- `heap_push_or_replace` 返回 1 表示插入/替换，0 表示被丢弃，-1 表示参数错误。

```text
push_or_replace(item):
  if size < capacity:  data[size] = item; sift_up(size); return 1
  if better(item, data[0]): data[0] = item; sift_down(0); return 1
  return 0

sift_down(i):
  w = 左右孩子中更差者
  if better(data[i], data[w]): swap(i, w); continue at w
  else stop
```

## 3. KNN 接口提案

接口草案见 `src_c/knn.h`。训练集只传 `features / labels / sample_ids / n_train / dim`；查询函数只接收 `const float *query`，**没有路径、文件名、查询真实标签**参数。

主要类型：

- `KnnTrainSet`：训练特征按行主序打包，`features[row * dim + col]`；不携带 `rel_path`。
- `KnnBackend`：`KNN_BACKEND_SORT` 与 `KNN_BACKEND_HEAP` 两个等价后端。
- `KnnResult`：`predicted_label`、`k_used`、5 类票数 `votes[]`、按真实距离求和的 `dist_sums[]`、`OpsCounter ops`。
- `out_neighbors`：调用方提供，输出按“最优到最差”排序的 K 个近邻。
- `FILE *trace`：传 `NULL` 关闭；非空时输出 A2/S2 逐步日志。日志写入由调用方选定的流，不影响预测结果与 stdout JSON。

处理规则：

1. `K == 0`、空训练集或维度为零均返回参数错误；`K > n_train` 时有效 K 截断为 `n_train` 并在 `k_used` 记录。
2. 距离使用 `double` 累加后 `sqrt`；投票平局先比票数，再比同类邻居 `dist` 之和（必须累加开方后的真实距离），最后取类别编号更小者。
3. `sort` 后端使用手写归并排序，`heap` 后端使用 `MaxHeap`，两端共用 `neighbor_is_better()` 与同一投票函数。
4. 输出近邻顺序一致是等价性验收的一部分；`verify-equiv` 需逐样本比较邻居编号、顺序、距离、票数与预测类别。

```text
vote(neighbors):
  for each neighbor: votes[label]++; dist_sums[label] += dist
  best = 0
  for c in 1..4:
    if votes[c] > votes[best]: best = c
    else if votes[c] == votes[best] and dist_sums[c] < dist_sums[best] - EPS: best = c
    (still tied => smaller class id already wins)
```

## 4. `select-k` 提案

- 只在验证集上评估 `k_candidates`，绝不读取测试集标签。
- 候选 `K = 1,3,5,7,9`（来自 `configs/default.json`）；返回每个候选的 `k_requested/k_used/correct/total/accuracy`。
- **并列规则提案：验证准确率最高；仍并列取有效 K 更小者。** 这条总 Plan 未写明，需要组内确认后写进报告。
- 核心函数不写 CSV，由 CHY 的 CLI 层负责输出，保持算法与 I/O 解耦。

## 5. 需要全体确认的决定

1. 是否按上述 `knn.h` 冻结 `KnnTrainSet / KnnResult / KnnKScore` 与函数签名。
2. `select-k` 并列时采用较小 K（或组内另定规则）。
3. `trace` 通过 `FILE *` 传入是否满足 CHY 的 CLI/JSON 需求；若要改为日志回调或字符串缓冲，应在 D2 改完。
4. `swaps_or_moves` 的计数口径及 `extra_bytes` 是否计入调用方输出缓冲区（本提案：不计）。

## 6. 手算验收对照

K=3、原点、A—E 距离 4/2/1/1/2：近邻顺序 `C,D,B`，票数类别 1 = 2、类别 3 = 1，预测 1 霜霉病。
K=1：仅 C，预测 3 健康叶。E 与 B 等距且 `"E" > "B"`，E 不替换堆顶 B。
E 改为 1.5、K=3：近邻 `C,D,E`，三类各 1 票；类别 1 与 3 距离和均 1.0，取小类别号，预测 1 霜霉病。
