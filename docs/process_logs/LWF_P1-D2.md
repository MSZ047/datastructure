# LWF · P1-D2 过程记录：common.h 审阅、大根堆下沉与 KNN 投票草图

> 记录性质：本文件是 LWF 的 P1-D2 过程记录整理稿，依据仓库真实提交、真实文件内容和 2026-12-29 的实际命令输出整理；文末列出仍需 LWF 本人补充/核对的事项。两张草图由 Pillow 数字绘制，不是手绘扫描件，也不是终端截图。
>
> 时间边界：本记录第 1–9 节保留 2026-12-29 白天（D2 初稿）正文，并在相关位置就地补充了晚间状态标注；完整的晚间补记见第 10 节。D2 组内确认尚未完成，文中不把任何接口或口径写成“已冻结”。
>
> 代码基准：已提交 HEAD 仍为 `40a5707`（`bd9fe1a` 为接口提案基准）。晚间补记记录的是 2026-12-29 晚些时候工作区中的**未提交** KNN 实现与测试（`src_c/knn.c` 399 行、`tests/test_knn_lwf.c` 927 行 / 14 个测试、`CMakeLists.txt` 与 CI 改动）；这些文件仍未提交，不能当作 `40a5707` 的已提交成果。正文中“`40a5707` 中尚无 `knn.c` / 尚未程序实测”是白天时点的边界；KNN 实测见第 10 节，不追改历史提交事实。

## 1. 头部信息与本次目标

| 项目 | 内容 |
|---|---|
| 记录人 | LWF（Windows；C11 核心算法、大根堆、理论推导与核心 PR 总审） |
| 日期 | 2026-12-29（D2） |
| 分支 | `feat/lwf-heap-knn` |
| 实际提交（HEAD） | `40a5707`（完整哈希 `40a57070a710a3d73171d214cb7d415016730500`，`feat: implement max heap with A-E unit tests`） |
| 相关提交 | `bd9fe1a`（`docs: propose KNN interface and D2 design contract`，含 `src_c/knn.h` 与 `docs/design/D2_LWF_interface_proposal.md`） |
| 工作区状态（初稿写入前） | `git status --short --branch` 只有 `## feat/lwf-heap-knn`，无未提交改动 |
| 补记时状态（2026-12-29 晚些） | HEAD 仍为 `40a5707`；`src_c/knn.c`、`tests/test_knn_lwf.c`、`CMakeLists.txt`、`.github/workflows/ci.yml` 为未提交改动；`docs/reviews/`、`docs/analysis/` 等也尚未提交 |
| 本次目标 | 按个人 Plan 的 D1–D2 要求：审阅 `common.h` 签名与字段、提出统一计数口径；画出大根堆 `sift_down` 与 KNN 投票草图（P1-D2）；用真实单测输出留证；如实记录 D2 未决项 |

本次实际落点：个人 Plan 的 D1–D2 要求是审阅 `common.h` 签名并画出两张草图。仓库里真实存在的 D2 产出是接口提案 `bd9fe1a`、`max_heap` 实现与单测 `40a5707`。在 `40a5707` 中，`knn.c`、`test-ae`、`verify-equiv`、`select-k` 尚未纳入版本库；初稿第 5 节的投票、距离和与 K=1 预测来自任务书、Plan 与 D2 提案的手算基准。**晚间补记**已把未提交工作区的 KNN 实测与审计发现写入第 10 节；这些手算结论已得到该实测印证，但相关文件仍未提交，不能当作 `40a5707` 的成果。

## 2. Plan 要点摘录（D2 目标与交付）

- **LWF 个人 Plan §六**：`D1–D2：审阅冻结 common.h 签名，画出 max_heap 下沉与 knn 投票草图（P1-D2）。`
- **LWF 个人 Plan §三（核心逻辑死线）**：近邻优劣规则、堆顶永远最差、堆满仅当严格优于堆顶才替换并下沉、投票三级裁决、`dist_sum` 必须累加 `sqrt` 后的距离、`knn_predict_one` 不得出现 `rel_path` 或查询真标签。
- **LWF 个人 Plan §四（手算验收基准表）**：查询点 `(0,0)`，A→E 顺序输入，`K=3`；主例 E=2.0，变体 `--e-dist 1.5`。本记录第 4、5 节的数字全部取自该表与任务书第 3 页。
- **总 Plan §六 D2**：当日目标含 `全员留草图（P1-D2）`；D2 硬性门禁写的是“冻结 common.h”。**截至本记录，尚未看到该项的组内确认记录**（见第 7 节）。
- **D2 提案（`bd9fe1a`）**：`MaxHeap` 接口沿用总 Plan 契约；`KnnTrainSet / KnnResult / KnnKScore` 与两个函数签名是 LWF 的 D2 提案，状态为“待组内评审确认”。

本次 P1-D2 交付：

1. 本过程记录 `docs/process_logs/LWF_P1-D2.md`；
2. 两张数字草图：`docs/figures/D2_max_heap_sift_down.png`、`docs/figures/D2_knn_voting_flow.png`；
3. 正式进入下一阶段前，第 7 节列出的 5 个口径问题仍需组内确认。

## 3. common.h 审阅表

我审阅的是 `src_c/common.h`（48 行，`40a5707` 中的版本）。该文件在 `40a5707` 中未改动，仍是 D1 脚手架 `fbe1b3d` 引入的公共头。字段本身足够支撑大根堆和 KNN；需要组内统一的主要是 `OpsCounter` 的计数口径。

### 3.1 常量与工具函数

| 名称 | 实际定义 | 审阅意见 |
|---|---|---|
| `NUM_CLASSES` | `5` | 与任务书 0–4 五类一致；`votes[]`、`dist_sums[]` 用它定长 |
| `SAMPLE_ID_MAX` | `24` | 足够容纳 `R00000` 等编号；A–E 单测用 `"A"`~`"E"` |
| `REL_PATH_MAX` | `256` | 只给 `SampleRecord.rel_path` 用；不得进入预测接口 |
| `DIST_EPS` | `1e-12` | 近邻等距容差；提案也用于投票距离和比较 |
| `RFEAT_*` | 魔数 / 版本 / 头长度 / 类型 | 数据交换协议常量，与堆无冲突 |
| `ops_counter_reset` | `static inline` | 将四项清零；单测先调用它再断言 |

### 3.2 `OpsCounter`（`common.h:17-22`）

| 字段 | 类型 | `common.h` 注释 | D2 统一口径（提案） | 当前实现 / 验证 |
|---|---|---|---|---|
| `dist_calcs` | `uint64_t` | 欧氏距离计算次数 | 每计算一个训练样本到查询点的真实欧氏距离加 1；A–E 用预先给定的 `dist`，不重复计算 | `max_heap.c` 不计算距离、不写该字段；纯堆单测断言 `dist_calcs == 0`。晚间补记：经 `knn_predict_one` 的 A–E 实测对每个训练样本都计算距离，`dist_calcs == 5`，与提案“不重复计算”的措辞不一致（审计 M-1，待组内统一） |
| `comparisons` | `uint64_t` | 关键比较次数（排序/堆/哈希链遍历） | **只在调用 `neighbor_is_better()` 时加 1**；内部 `strcmp` 不拆成字符比较数 | `max_heap.c:22` 在 `neighbor_is_better` 入口计数；单测断言 6 次调用后 `comparisons == 6`；晚间 A–E heap 实测：K=3 E=2.0 为 7、K=1 为 4、K=3 E=1.5 为 9（均含导出） |
| `swaps_or_moves` | `uint64_t` | 元素交换或移动次数 | **一次元素交换加 1，一次元素拷贝/移动也加 1**；各模块在注释和报告中写明 | `max_heap.c:7-17`：`heap_swap` 每次交换计 1；插入/替换赋值各计 1 次移动；`heap_export_sorted` 的拷贝与堆排序交换也计；单测只断言 `> 0`。晚间 `knn.c` 另把 items 填充、merge 拷贝、top-K 输出拷贝各计 1；A–E K=3 heap 为 11、sort 为 32（审计 M-1：范围未冻结） |
| `extra_bytes` | `size_t` | 算法自身额外分配字节数（不含原始向量库） | **不含训练矩阵、查询向量、调用方输出缓冲区**；堆为 `capacity * sizeof(NeighborItem)`，归并为 `2 * n * sizeof(NeighborItem)` 加递归栈 | 提案口径，**仍待组内确认**；`max_heap.c` 不写该字段（`heap_init` 没有 `OpsCounter` 参数）。晚间 `knn.c` 已写入：sort 400 B、heap 120 B（K=3）/40 B（K=1），但不计递归栈，与提案“加递归栈”不一致（审计 M-1） |

### 3.3 `NeighborItem`（`common.h:24-29`）

| 字段 | 类型 | 含义与使用约束 |
|---|---|---|
| `row_idx` | `uint32_t` | 回指训练特征行号，对应 `features[row_idx * dim + col]`；堆只保留近邻信息，不持有训练矩阵 |
| `sample_id` | `char[24]` | 样本唯一编号，也是等距裁决键。生产数据按总 Plan 用 `R00000`~`R02457` 定长补零，使字典序等于数字序；A–E 验收直接用 `"A"`~`"E"` |
| `label_id` | `int` | 类别编号 0..4，用于投票和最终类别输出 |
| `dist` | `double` | 真实欧氏距离 `sqrt(sum((x-y)^2))`；大根堆比较时使用，堆内不重新计算 |

注意：`NeighborItem` 没有 `rel_path` 等路径字段，这是防泄漏设计的一部分。

### 3.4 `SampleRecord`（`common.h:31-37`）

| 字段 | 类型 | 含义与使用约束 |
|---|---|---|
| `row_idx` | `uint32_t` | 样本在特征矩阵中的行号 |
| `sample_id` | `char[24]` | 唯一编号；与 `NeighborItem.sample_id` 同一口径 |
| `split` | `char[8]` | `"train" \| "val" \| "test" \| "query"` |
| `label_id` | `int` | 真实类别 0..4；未知为 `-1` |
| `rel_path` | `char[256]` | **仅用于审计/展示，严禁传入 `knn_predict_one`** |

### 3.5 审阅结论与状态

- 我的审阅意见：`OpsCounter`、`NeighborItem`、`SampleRecord` 的现有字段能覆盖堆与 KNN 的需求，无需改动字段；`KnnTrainSet` 不携带 `rel_path`，`knn_predict_one` 只接收 `query` 特征，这与总 Plan 的防泄漏红线一致。
- 但截至本记录，D2 提案的状态原文是“待组内评审确认”（`docs/design/D2_LWF_interface_proposal.md:3`）；没有看到全组确认记录。因此这里只能写“我的审阅意见 + 提案口径”，不能写“已冻结”，也不能替组内决定。
- 就本表涉及的结构而言，`common.h` 用 `REL_PATH_MAX`（256）宏定长 `SampleRecord.rel_path`，与个人 Plan 中的 `char rel_path[256]` 语义等价；此外 `common.h` 还包含 `RFEAT_*` 数据交换常量（本次未展开审阅，与堆接口无冲突）。结构字段本身不需要改动。
- 计数口径里，`extra_bytes` 是否计入调用方输出缓冲区仍待确认。晚间补记：`knn.c` 已在未提交工作区写入 `extra_bytes`（A–E 实测 sort 400 B、heap 120 B / 40 B），但仍未按提案计入递归栈；审计 M-1 指出这些口径必须由组内统一，不能把当前实现直接当作冻结口径。

## 4. 大根堆下沉草图（A→E，K=3）

### 4.1 大根堆不变式与实际实现

不变式：`data[0]` 永远是当前已见近邻中**最差**的节点（距离更大；等距时 `sample_id` 字典序更大）。堆未满时尾插后 `sift_up`；堆满时仅当新元素**严格优于** `data[0]` 才替换并 `sift_down`。`sift_up`、`sift_down` 都是迭代实现，栈空间 O(1)。

按 `src_c/max_heap.c`（`40a5707`）整理出的实际逻辑：

```text
sift_up(idx):
  while idx > 0:
    parent = (idx - 1) / 2
    if not neighbor_is_better(data[parent], data[idx]): break   # 父不比子好：堆序满足
    swap(data[parent], data[idx]); idx = parent

sift_down(i):
  loop:
    left = 2*i + 1
    if left >= count: break
    worst = left
    if left + 1 < count and neighbor_is_better(data[left], data[right]):
      worst = right                                         # 左比右好 => 右更差
    if not neighbor_is_better(data[i], data[worst]): break    # 当前节点不比更差孩子好 => 停止
    swap(data[i], data[worst]); i = worst

heap_push_or_replace(item):
  if size < capacity: data[size] = item; size++; sift_up(size-1); return 1
  if not neighbor_is_better(item, data[0]): return 0           # 严格优于才替换
  data[0] = item; sift_down(0); return 1
```

### 4.2 A→E 逐步堆状态（K=3，E=2.0 主例）

查询点为 `(0,0)`。样本与给定距离：A=(4,0)，类 0，`dist=4.0`；B=(0,2)，类 1，`dist=2.0`；C=(1,0)，类 3，`dist=1.0`；D=(0,-1)，类 1，`dist=1.0`；E=(2,0)，类 0，`dist=2.0`。按 A→B→C→D→E 输入，K=3。

| 步骤 | 输入（dist，类） | 堆数组 `data[0..2]`（下标 0,1,2） | 操作与理由 | 导出（优→差） |
|---|---|---|---|---|
| 1 | A（4.0，0） | `[A:4.0, 空, 空]` | 堆未满：尾插 `data[0]`；`sift_up(0)` 无父节点，结束 | — |
| 2 | B（2.0，1） | `[A:4.0, B:2.0, 空]` | 堆未满：尾插 `data[1]`；`neighbor_is_better(A,B)` 为 0（4.0 不更优），不上浮 | — |
| 3 | C（1.0，3） | `[A:4.0, B:2.0, C:1.0]` | 堆未满：尾插 `data[2]`；`neighbor_is_better(A,C)` 为 0（4.0 不更优），不上浮 | `C, B, A`（单测断言） |
| 4 | D（1.0，1） | 替换后 `[D:1.0, B:2.0, C:1.0]` → 下沉后 `[B:2.0, D:1.0, C:1.0]` | 堆满且 `D` 严格优于堆顶 `A`：`data[0]=D`（移动 +1）；`sift_down(0)`：孩子 B(2.0) 与 C(1.0)，更差孩子为 B；`D` 优于 `B` → 交换 D 与 B（交换 +1）；D 到下标 1 后无孩子，停止 | `C, D, B`（单测断言） |
| 5 | E（2.0，0） | `[B:2.0, D:1.0, C:1.0]` | 堆满；E 与堆顶 B 等距（差 0 在 ±`DIST_EPS` 内），`strcmp("E","B") < 0` 为假 → E 不优于 B → 丢弃（返回 0），堆不变 | `C, D, B`（单测断言） |

说明：表中“移动 +1、交换 +1”是按 `max_heap.c` 的 `count_move` 口径对动作逐项说明；单测只断言两类计数均 `> 0`，没有断言这两个样例的总数。

### 4.3 D 的下沉路径（放大）

```text
插入 C 后：           [A:4.0, B:2.0, C:1.0]
                       | 左孩子 B(2.0)，右孩子 C(1.0) → 更差孩子 = B
D(1.0) 优于堆顶 A(4.0)
  → data[0] = D       [D:1.0, B:2.0, C:1.0]
D(1.0) 优于更差孩子 B(2.0)
  → 交换 D 与 B       [B:2.0, D:1.0, C:1.0]
  → D 到下标 1；left = 2*1+1 = 3 >= size(3) → 无孩子，停止
heap_export_sorted：  C(1.0) → D(1.0) → B(2.0)
```

```mermaid
flowchart TD
    A["插入 C 后<br/>[A:4.0, B:2.0, C:1.0]"] --> B["D(1.0) 严格优于堆顶 A(4.0)<br/>data[0] = D"]
    B --> C["[D:1.0, B:2.0, C:1.0]<br/>左孩子 B(2.0)，右孩子 C(1.0)"]
    C --> D{"更差孩子是谁？<br/>B(2.0) 比 C(1.0) 差"}
    D --> E["D(1.0) 严格优于 B(2.0)<br/>交换 D 与 B"]
    E --> F["[B:2.0, D:1.0, C:1.0]<br/>D 到下标 1，无孩子"]
    F --> G["导出：C(1.0) → D(1.0) → B(2.0)"]
```

### 4.4 变体：E=1.5（K=3）

只把 E 到原点的距离由 2.0 改成 1.5（Plan 的 `--e-dist 1.5` 抽查变体），其余不变：

| 步骤 | 输入（dist，类） | 堆数组 `data[0..2]` | 操作与理由 | 导出（优→差） |
|---|---|---|---|---|
| 4 后 | 同主例 | `[B:2.0, D:1.0, C:1.0]` | 同主例第 4 步 | — |
| 5′ | E（1.5，0） | 替换后 `[E:1.5, D:1.0, C:1.0]` | 堆满且 E 严格优于堆顶 B(2.0) → `data[0]=E`（移动 +1）；`sift_down(0)`：孩子 D(1.0) 与 C(1.0) 等距，`strcmp("D","C") > 0` → D 是更差孩子；E(1.5) 不优于 D(1.0) → 不交换，E 留（停）在下标 0 | `C, D, E`（单测断言） |

Plan 第 2 页的原话是“E(1.5)<B(2) 替换 B，堆内变为 [E:1.5, D:1, C:1]（D 与 C 等距选更差孩子 D:1 仍小于 E:1.5，不再下沉）”。我的代码核对结果与此一致：E=1.5 虽优于 B，但比 D、C 都差，所以替换 B 后留在堆顶，不再下沉。

### 4.5 等距为什么看 `sample_id`

- `neighbor_is_better(a,b)` 在 `|a.dist - b.dist| <= DIST_EPS` 时改用 `strcmp(a.sample_id, b.sample_id) < 0`；**编号小者优，编号大者差**。
- 主例第 5 步：E(2.0) 与堆顶 B(2.0) 等距，`"E" > "B"`，E 比 B 差；堆里已有 K=3 个不差于 E 的近邻，所以 E 被丢弃。
- 变体第 5′ 步：D(1.0) 与 C(1.0) 等距，`"D" > "C"`，D 更差，因此 `sift_down` 选择 D 作为“更差孩子”（左孩子）；E(1.5) 不优于 D，无需交换。
- 导出排序：C(1.0) 与 D(1.0) 等距，`"C" < "D"`，所以 C 排在 D 前；主例和变体的导出都是 C 在 D 前（单测断言）。
- 这也是任务书“等距时优先保留编号较小者”的直接落点：堆顶存最差者，等距时编号大者为更差。

![D2 大根堆下沉与 A–E 状态数字草图](../figures/D2_max_heap_sift_down.png)

> 图 1 说明：`docs/figures/D2_max_heap_sift_down.png`，1800×1500，由 Pillow 数字绘制（中文使用 Microsoft YaHei）。图中数字取自任务书第 3 页、LWF 个人 Plan 第 2 页、`src_c/max_heap.c` 与 `tests/test_max_heap_lwf.c`（`40a5707`）；晚间补记的脚注已记录工作区 CTest 2/2 与审计 B-1 未修。不是手绘原图，也不是终端截图。

## 5. KNN 投票草图（E=1.5 变体）

### 5.1 从查询向量到预测类别

在 `40a5707` 中，与 KNN 相关的只有接口提案 `src_c/knn.h`（`bd9fe1a`）和 `docs/design/D2_LWF_interface_proposal.md`，`knn.c` 未纳入版本库。晚间补记：`knn.c` 已在未提交工作区实现（399 行），下面保留初稿的提案流程口径；实测结果见 §10.3，审计发现见 §10.4（口径与语义尚未冻结）。

1. **输入**：训练集 `KnnTrainSet = {features, labels, sample_ids, n_train, dim}`；查询只用 `const float *query`（`dim` 维特征）。`knn_predict_one` 的参数里没有路径、文件名或查询真标签。
2. **距离**：对每个训练样本 `i`，用 `double` 累加 `Σ(query[d] - features[i*dim+d])²` 后开方，得到真实欧氏距离；每算一个样本 `dist_calcs += 1`（提案口径）。A–E 验收直接用给定的 `dist`（纯堆单测；晚间经 `knn_predict_one` 的 A–E 实测 `dist_calcs=5`，审计 M-1 指出提案措辞需统一）。
3. **近邻筛选**：`KNN_BACKEND_SORT` 用手写归并排序（复用 `neighbor_is_better()`）；`KNN_BACKEND_HEAP` 用容量 K 的大根堆（`heap_push_or_replace`，堆满后严格优于堆顶才替换；`heap_export_sorted` 导出优→差，且不修改原堆）。两个后端共用比较函数和同一投票函数。
4. **近邻**：有效 `k_used = min(K, n_train)`；`K == 0`、空训练集或 `dim == 0` 返回参数错误；`K > n_train` 截断为 `n_train`。近邻按优→差写入调用方的 `out_neighbors`（容量至少 `min(K, n_train)`）。
5. **票数与距离和**：对每个近邻 `votes[neighbor.label_id]++`、`dist_sums[neighbor.label_id] += neighbor.dist`。**必须累加开方后的真实距离**，不能用平方和替代（`sqrt(a)+sqrt(b)` 与 `a+b` 非单调）。
6. **裁决**：① 票数最大 → ② 同类邻居距离和最小（相差 `> DIST_EPS`）→ ③ 类别编号最小。结果写入 `KnnResult`：`predicted_label`、`k_used`、`votes[5]`、`dist_sums[5]`、`OpsCounter ops`；`trace` 非空时写 A2/S2 逐步日志，不影响预测结果。

```mermaid
flowchart TD
    Q["const float *query[dim] + KnnTrainSet{features, labels, sample_ids, n_train, dim}"] --> D["对每个训练样本 i：double 累加平方差 → sqrt；dist_calcs += 1（提案）"]
    D --> B{"backend"}
    B -->|KNN_BACKEND_SORT| S["手写归并排序<br/>复用 neighbor_is_better()"]
    B -->|KNN_BACKEND_HEAP| H["容量 K 的大根堆<br/>heap_push_or_replace + heap_export_sorted"]
    S --> N["取 min(K, n_train) 个近邻（优→差）<br/>out_neighbors；k_used = min(K, n_train)"]
    H --> N
    N --> V["votes[label_id]++<br/>dist_sums[label_id] += neighbor.dist（真实 sqrt 距离）"]
    V --> T["裁决：票数最大 → 同类距离和最小（差 > DIST_EPS）→ 类别编号最小"]
    T --> P["KnnResult.predicted_label<br/>votes[5]、dist_sums[5]、ops；trace 可选"]
```

### 5.2 手算实例：E=1.5，K=3，查询点 (0,0)

任务书第 3 页给出的特征与类别：C=(1,0)、类 3；D=(0,-1)、类 1；E=(2,0)、类 0；A、B 同前。为复现 Plan 的抽查变体，E 的距离由 2.0 覆盖为 1.5（`--e-dist 1.5`），**不是**由 E 的特征 `(2,0)` 重新算出的欧氏距离；C、D 的距离均为 1.0。

排序后的近邻（优→差，K=3）：

| 序号 | 样本 | 类别编号 | 类别名 | 距离 |
|---|---|---|---|---|
| 1 | C | 3 | 健康叶 | 1.0 |
| 2 | D | 1 | 霜霉病 | 1.0 |
| 3 | E | 0 | 黑斑病 | 1.5 |

按 5 类统计投票与同类真实距离和：

| 类别 | 票数 | 距离和 | 说明 |
|---|---|---|---|
| 0 黑斑病 | 1 | 1.5 | 来自 E(0, 1.5) |
| 1 霜霉病 | 1 | 1.0 | 来自 D(1, 1.0) |
| 2 干叶 | 0 | 0.0（无票，不参与） | — |
| 3 健康叶 | 1 | 1.0 | 来自 C(3, 1.0) |
| 4 虫孔 | 0 | 0.0（无票，不参与） | — |

### 5.3 平局裁决过程

1. **票数**：类 0、类 1、类 3 各 1 票 → `1 : 1 : 1`，并列；类 2、类 4 为 0 票，不参与。
2. **同类距离和**：类 0 为 `1.5`，类 1 为 `1.0`，类 3 为 `1.0`。类 0 因距离和最大被排除；类 1 与类 3 的距离和都是 `1.0`，差为 0，在 `DIST_EPS` 内仍并列。
3. **类别编号**：`1 < 3`，取类别编号较小者 → **预测类别 1（霜霉病）**。

这与个人 Plan 第 2 页的抽查结论一致：“三类各 1 票 → 距离和 0 类 1.5、1 类 1.0、3 类 1.0 → 1 与 3 平局取小类别号 → 输出 1 霜霉病”。

2026-12-29 晚间工作区实测（未提交）：heap 与 sort 两个后端均为 `predicted=1`、`votes=[1,1,0,1,0]`、`dist_sums=[1.5,1,0,1,0]`；heap ops 9/12、sort ops 6/32，详见 §10.3。

### 5.4 主例与 K=1：手算预期与工作区实测

- 主例 E=2.0、K=3：近邻 `C(3, 1.0)`、`D(1, 1.0)`、`B(1, 2.0)`；类 1 得 2 票、类 3 得 1 票 → 票数最大的类 1 胜出，输出类别 1 霜霉病。票数已经分出胜负，不再比较距离和（同类距离和类 1 为 3.0、类 3 为 1.0）。晚间实测（§10.3）：`votes=[0,2,0,1,0]`、`dist_sums=[0,3,0,1,0]`、heap ops 7/11，`pred=1`。
- K=1：近邻仅 `C(3, 1.0)` → 类别 3 健康叶。晚间实测：`pred=3`、近邻仅 C、heap ops 4/4。
- 这两条是任务书第 3 页与个人 Plan 第 2 页的手算标准结果。**在 `40a5707` 中尚无 `knn.c` 与 `test-ae`**；晚间未提交工作区已由临时 harness 与 `test_knn_lwf.c` 实测印证（§10.3），但 `test-ae` CLI 与 `verify-equiv` 仍未实现，CLI 级验收仍待 D3–D4，且审计 B-1 未修（§10.4）。

![D2 KNN 投票与平局裁决数字草图](../figures/D2_knn_voting_flow.png)

> 图 2 说明：`docs/figures/D2_knn_voting_flow.png`，1800×1500，Pillow 数字绘制（Microsoft YaHei）。左侧流程按 `knn.h`、D2 提案与当前实现口径；右侧手算按任务书第 3 页与 LWF 个人 Plan 第 2 页，并已与工作区 heap 实测核对。图中脚注已注明：`knn.c` 实测为未提交工作区结果，审计 B-1 未修，不能宣称任意近等距输入下 sort/heap 100% 等价。

## 6. 实际验证证据

### 6.1 Git 证据

这台机器的 PowerShell 没有把 `git` 加入 PATH，我使用完整路径 `C:\Program Files\Git\cmd\git.exe` 执行。以下为 2026-12-29 核对时的真实输出（仅摘录与本记录相关的行）：

```text
PS> & 'C:\Program Files\Git\cmd\git.exe' status --short --branch
## feat/lwf-heap-knn

PS> & 'C:\Program Files\Git\cmd\git.exe' rev-parse HEAD
40a57070a710a3d73171d214cb7d415016730500

PS> & 'C:\Program Files\Git\cmd\git.exe' log --date=iso --pretty=format:'%h %ad %an %s' -5
40a5707 2026-12-29 10:27:40 +0800 LWF feat: implement max heap with A-E unit tests
bd9fe1a 2026-12-29 10:27:39 +0800 LWF docs: propose KNN interface and D2 design contract
2ce76e8 2026-12-29 10:27:39 +0800 LWF fix: make Windows build script work with Ninja
fbe1b3d 2026-12-29 10:11:11 +0800 MP-2810 chore: add D1 scaffold, CI, and initial common.h
3a9c697 2026-12-29 09:52:11 +0800 qinqin030744 Initial commit
```

`40a5707` 涉及 4 个文件：`CMakeLists.txt`、`src_c/max_heap.c`（122 行）、`src_c/max_heap.h`（39 行）、`tests/test_max_heap_lwf.c`（209 行）；`bd9fe1a` 涉及 `docs/design/D2_LWF_interface_proposal.md`（100 行）与 `src_c/knn.h`（76 行）。这两个提交合计 559 行新增。

### 6.2 单测命令与真实输出

工作目录：`C:\Users\18364\Desktop\实践周\datastructure`。我没有重新编译，直接运行现有的 `build-debug\test_max_heap_lwf.exe`（该产物由 CMake 配置生成）以及 `ctest`：

```text
PS> & '.\build-debug\test_max_heap_lwf.exe'; Write-Output ('EXIT=' + $LASTEXITCODE)
max_heap LWF tests: all checks passed
EXIT=0
```

```text
PS> ctest --test-dir build-debug --output-on-failure; Write-Output ('EXIT=' + $LASTEXITCODE)
Test project C:/Users/18364/Desktop/实践周/datastructure/build-debug
    Start 1: max_heap_lwf
1/1 Test #1: max_heap_lwf .....................   Passed    0.02 sec

100% tests passed out of 1

Total Test time (real) =   0.03 sec
EXIT=0
```

说明：`ctest` 输出中的 `0.02 sec`、`0.03 sec` 是当次框架内耗时，仅为运行记录，不作为实验二的性能数据或结论；本记录没有编造或改动任何输出。

现有产物信息（来自文件系统与 `build-debug/CMakeCache.txt`，不是从别处抄写）：`build-debug` 为 Debug、Ninja 生成器，编译器 `C:/w64devkit/bin/cc.exe`（GNU 16.2.0）。`test_max_heap_lwf.exe` 的时间戳为 2026-12-29 10:26:47，晚于 `src_c/max_heap.c`（10:26:01）和 `tests/test_max_heap_lwf.c`（10:26:35）。本次没有重建，因此不能声称该 exe 与 `40a5707` 逐字节一致，只能确认现有源码与产物时间上相符且运行通过。

晚间补记：2026-12-29 晚些时候在临时目录重新配置/重建后，CTest 为 2/2（`max_heap_lwf`、`knn_lwf`），见 §10.2；`knn.c` 已在未提交工作区实现。

### 6.3 单测实际覆盖的断言

`tests/test_max_heap_lwf.c` 共 5 个测试函数；源码中共 64 处 `CHECK(...)` 调用点（不含第 9 行的宏定义），辅助函数 `expect_sorted()` 与 `test_k1_and_underfilled()` 的循环会重复执行，所以实际执行的检查次数更多。测试只在 `failures != 0` 时打印失败信息；本次输出 `max_heap LWF tests: all checks passed` 且退出码 0。以上只覆盖 `max_heap` 单测；晚间新增的 `tests/test_knn_lwf.c` 14 个测试与 CTest 2/2 见 §10.2。

| 测试函数（行号） | 覆盖的断言（摘自实际测试代码） |
|---|---|
| `test_comparator`（39–57） | 距离小者胜、距离大者败；等距时 `sample_id` 小者胜、大者败；距离差 `< DIST_EPS` 的 `A` 与 `C` 按编号判；距离差 `> DIST_EPS` 按距离判；6 次调用后 `comparisons == 6`；`dist_calcs == 0` |
| `test_taskbook_ae_k3`（59–91） | K=3 初始化；A、B、C 依次返回 1；C 后导出 `[C, B, A]`；D 返回 1；`h.size == 3`；D 后 `data[0]=B`、`data[1]=D`、`data[2]=C`；导出 `[C, D, B]`；E(2.0) 返回 0；size 仍为 3；E 后导出 `[C, D, B]`；`comparisons > 0`、`swaps_or_moves > 0`、`dist_calcs == 0`；`heap_free` 后 `data==NULL`、`size==0`、`capacity==0` |
| `test_taskbook_ae_variant`（93–115） | A→D 依次推入（均返回 1）；E(1.5) 返回 1；`data[0]=E`、`data[1]=D`、`data[2]=C`；导出 `[C, D, E]` |
| `test_k1_and_underfilled`（117–173） | K=1：A/B/C 返回 1，D/E 返回 0，导出仅 `[C]`；K=5：A–E 全部保留并导出 `[C, D, B, E, A]`；`heap_clear` 保留 capacity=5；清空后重用（A、B、C 后导出 `[C, B, A]`）；导出不改变原堆（`size==3`、`data[0]==A`），两次导出顺序与距离一致 |
| `test_invalid_arguments`（175–194） | `heap_init(NULL,3) == -1`；`heap_init(&h,0) == -1` 且失败后 `data==NULL`、`size==0`；合法 init 后 `heap_push_or_replace(NULL,&item,NULL) == -1`、`heap_push_or_replace(&h,NULL,NULL) == -1`；空堆和 NULL 堆导出 `out_n == 0`；`heap_free(NULL)`、`heap_clear(NULL)` 被调用且未崩溃（无对应 CHECK 断言） |

对应的关键源码位置：`neighbor_is_better`（`src_c/max_heap.c:19-27`）、`sift_up`（29–38）、`sift_down`（40–56）、`heap_push_or_replace`（82–99）、`heap_export_sorted`（101–122）；测试目标注册在 `CMakeLists.txt:33-43`。

### 6.4 本次没有验证的内容与边界

> 晚间状态更新：以下“没有 `knn.c` / 尚未程序实测 / `extra_bytes` 未赋值”等边界是初稿时点（`40a5707`）的判断。2026-12-29 晚些时候工作区新增未提交的 `knn.c`、`test_knn_lwf.c` 与 CMake/CI 改动，A–E 已实测、CTest 2/2；同时审计 B-1 未修。详见第 10 节。

- 在 `40a5707` 中，`src_c/` 下只有 `common.h`、`knn.h`、`main.c`、`max_heap.h`、`max_heap.c` 五个受版本控制的文件；`knn.h` 是提案声明，未实现。（核对时工作区出现的未提交并行文件见开头“代码基准”说明，不属于该提交，也未进入本记录证据。）
- 在 `40a5707` 中没有 `test-ae`、`verify-equiv`、`select-k`、`test-ds`、`predict-one`、`predict-batch`、`bench`；`src_c/main.c` 仍是 D1 脚手架（第 40 行对未实现子命令报错）。所以第 5 节投票、距离和、预测类别以及 K=1 结果在初稿时点为手算预期，**当时尚未得到程序实测**（晚间补记见 §10.3）。
- 没有重新编译，没有运行 ASan/UBSan，没有做题面重命名防泄漏测试，也没有做性能计时或全测试集等价核验。
- 单测没有断言 A–E 场景下 `comparisons`、`swaps_or_moves` 的具体总数，只分别断言 `> 0`；`extra_bytes` 在 `max_heap.c` 中从未被赋值（晚间 `knn.c` 已写入，见 §10.5）；`dist_calcs` 在纯堆单测中保持 0。
- `heap_export_sorted` 的“不修改原堆”由 `test_k1_and_underfilled` 中的断言覆盖；但没有专门测试 `heap_export_sorted` 在 capacity 大于当前 size 时的所有边界。以上只说明当前覆盖范围，不据此宣称实现已完全无缺陷。

### 6.5 核对中发现的不一致、缺口与风险（如实记录）

1. **“冻结 common.h”尚未发生**：总 Plan 的 D2 硬门禁写“冻结 common.h”，但 D2 提案第 3 行写“待组内评审确认”，仓库里没有确认记录。本记录不写“已冻结”。晚间审计报告 `docs/reviews/D2_code_audit_LWF.md` 的总体结论为 **D2 门禁不通过（Request changes）**，不能按现状冻结语义。
2. **D2 提案 §5 的编号数量**：提案原文用 4 条编号列出待确认事项，其中第 4 条包含“`swaps_or_moves` 计数口径”和“`extra_bytes` 是否计入调用方输出缓冲区”两个问题。本记录按问题拆成 5 项（第 7 节）；建议组内在确认时把编号和结论补齐，避免报告与过程材料口径不一。
3. **`extra_bytes` 初稿时未落地；晚间有实现但口径未统一**：提案给出了堆与归并排序的额外空间口径，但 `heap_init` 没有 `OpsCounter` 参数，`max_heap.c` 从未写 `extra_bytes`。晚间 `knn.c` 已写入（A–E：sort 400 B、heap 120 B / 40 B），但未计入递归栈；审计 M-1 要求组内统一口径，不能把当前实现直接当作冻结口径。
4. **KNN 初稿时无程序证据；晚间已有未提交实测**：在 `40a5707` 中，`knn.c`、`test-ae`、`verify-equiv` 均未纳入版本库，`main.c` 仍是脚手架。晚间未提交工作区的 `knn.c` 与 `test_knn_lwf.c` 已实测 A–E（§10.3），但文件未提交、`test-ae`/`verify-equiv` 未实现，且审计 B-1 未修，仍不能写成“已完成 D2 验收”。
5. **验收工具落点待定**：个人 Plan §二写的是 `src_c/test_suite.h/.c` 承载算法核验（test-ae、verify-equiv），当前单测落在 `tests/test_max_heap_lwf.c`（CMake 独立目标）。两者不矛盾，但 D3–D4 需要明确 test-ae / verify-equiv 的最终文件位置，避免同组重复或路径不一致。
6. **现有通过结果的范围**：初稿只覆盖 `max_heap` 单元测试且使用已有 `build-debug` 产物；晚间临时重建的 CTest 2/2 也只覆盖 `max_heap_lwf` 与 `knn_lwf`（未提交），不含 CLI、真实数据与 `verify-equiv`，不能外推为“全项目/全量等价通过”。

## 7. 待组内确认项（D2 提案）

> 提案状态原文：“待组内评审确认”（`docs/design/D2_LWF_interface_proposal.md:3`）。以下 5 项来自该提案 §5；提案以 4 条编号列出，其中第 4 条含两个问题，这里按问题拆成 5 项。**本记录不写“已冻结”，也不替组内作决定。**
>
> 2026-12-29 晚间补记：审计报告 `docs/reviews/D2_code_audit_LWF.md` 的总体结论为 **D2 门禁不通过（Request changes）**（Blocker 1、Major 5、Minor 5、Nit 3）；除上表五项外新增 Blocker B-1（比较器非传递，未修）。截至补记仍未见组内确认记录，五项均未冻结；审计对五项的意见是“有条件冻结/需先定案”，不是确认记录。B-1 见 §10.4。

| # | 待确认问题 | 提案建议 / 当前状态 | 为什么需要确认 |
|---|---|---|---|
| 1 | 是否按 `src_c/knn.h` 冻结 `KnnTrainSet / KnnResult / KnnKScore` 以及 `knn_predict_one`、`knn_select_k` 的函数签名（包括 `out_neighbors` 顺序、`out_capacity`、错误码）？ | 提案：按 `knn.h` 冻结；`MaxHeap` 接口沿用总 Plan 契约 | `knn.c`、`test-ae`、`verify-equiv`、CHY 的 CLI 都依赖这些类型和签名；确认前不宜按提案直接固化实现 |
| 2 | `select-k` 在验证准确率并列时是否取有效 K 更小者？ | 提案：准确率最高 → 有效 K 更小；总 Plan 未写明 | 影响验证集选参结果与报告表述 |
| 3 | `trace` 通过 `FILE *` 传入是否满足 CHY 的 CLI/JSON 需求？若要改为日志回调或字符串缓冲，应在 D2 改完 | 提案：`FILE *trace`，NULL 关闭 | 影响 A2/S2 逐步日志与 CLI 集成方式 |
| 4 | `swaps_or_moves` 计数口径是否全组统一为“一次交换计 1、一次拷贝/移动计 1”？导出/堆排序中的交换是否也计入？ | 提案：按此口径，各模块在注释和报告中写明；`max_heap.c` 按此实现 | 影响 Sort/Heap 操作次数可比性与报告第 4.4/5.3 节 |
| 5 | `extra_bytes` 的范围：是否不计入训练矩阵、查询向量和调用方输出缓冲区？堆是否按 `capacity * sizeof(NeighborItem)` 计、归并是否另计 `2n` 项加递归栈？ | 提案：不计入上述三项；堆按 capacity 计；**仍待确认** | 影响实验二额外空间口径；晚间 `knn.c` 已写入（sort 400 B、heap 120/40 B）但不计递归栈，审计 M-1 仍待统一 |

与 D2 状态相关、但不属于提案 §5 新问题的两件事：

- 总 Plan 的 D2 门禁为“冻结 common.h”，仓库中还没有看到组内确认记录。请组内确认 `common.h` 是否冻结，以及确认人和日期；本记录不代替该确认。
- 若组内采纳提案，需要把提案状态行从“待组内评审确认”更新为确认后的状态，并同步到报告；在收到确认前，本过程记录保持“待确认”。

## 8. 下一步（与个人 Plan 对齐）

> 晚间更新（2026-12-29）：`knn.c` 与 `test_knn_lwf.c` 已在未提交工作区实现，CTest 2/2 通过（§10.2）；但 `test-ae`、`verify-equiv` CLI 仍未实现，`main.c` 仍是 D1 脚手架；审计 B-1 未修、D2 门禁结论为不通过（§10.4）。以下计划保留，D3–D4 的“代码落地”已有工作区版本，仍需决策/修复审计问题、提交并做 CLI 验收。

- **D3–D4（2026-12-30～12-31）**：按个人 Plan 完成 `knn.h/.c` 与 `test-ae`，并过 YB 的 GCC/ASan 编译与测试。晚间现状：`knn.c`（399 行）与 14 个测试已在未提交工作区实现，CTest 2/2；仍需组内决策/处理审计 B-1 与 M-1..M-5、提交代码，并补 `test-ae` CLI（`--e-dist`）与 `verify-equiv`。`verify-equiv` 的逐样本等价核验以 `knn.c` 为前提；个人 Plan 把正式运行/门禁排在 D6–D7（总 Plan D7：Sort==Heap 全测试集 100% 一致），但在 B-1 修复前该 100% 承诺不能成立。
- **D5（2027-01-01，元旦缓冲）**：定稿图 A1 流程图与表 A2 手算-实测跟踪表（统一编号 01/02/03/04 关联源码与日志，P1-D5）；按总 Plan 跑通单图预测并留存可复现日志。把本记录第 5 节的手算基准与 `test-ae` 实际输出逐项对照，替换“待实测”标注（工作区临时 harness 实测已见 §10.3，CLI 级输出仍待补）。
- **D6–D7（2027-01-04～01-05）**：跑 `select-k`（1/3/5/7/9）与 `verify-equiv`；导出图 S2 的真实替换下沉记录；补图 A3 条件分支截图（P1-D7）；审完 XDH/HJC/CHY 的核心 PR。
- **D8–D9（2027-01-06～01-07）**：审核实验一/二数据与结论合理性，撰写 5.3 节复杂度；D9 主持 40 分钟模拟答辩（尤其帮 HJC 把混淆矩阵与标签映射练熟，抽查 YB/XDH/CHY）。
- **D10（2027-01-08）**：终检报告技术事实无笔误，完成答辩（P1-D10）。
- **D2 收尾的立即动作**：先拿到第 7 节 5 项口径与 `common.h` 冻结状态的组内确认；当前审计结论为 D2 门禁不通过，必须先就 Blocker B-1 作组内决策（审计建议修法 A、或选量化桶修法 B；截至补记未定），并按审计 M-1..M-5 逐项处理，不能把未修复 B-1 的工作区直接当作 D2 完成态。

## 9. 待 LWF 本人补充 / 核对

- [ ] **手绘原图（如需要）**：**截至补记仍待 LWF 本人确认/补充**。本次两张 PNG 是 Pillow 数字草图（1800×1500，Microsoft YaHei）；如课程/报告要求手绘或签名版，请 LWF 本人补手绘原图，或说明本数字草图即为 P1-D2 留存件。
- [ ] **终端截图**：**仍待补**。第 6 节与第 10 节已记录 2026-12-29 在 Windows PowerShell 实际执行的命令与文字输出（含退出码/当次耗时），未附截图；如需截图，请 LWF 本人重新运行并核对提交、路径与时间后补入。
- [ ] **个人反思**：**仍待补**。本记录没有代写反思句；请 LWF 本人补一句真实的 D2 收获或反思。
- [ ] **组内确认记录**：**仍待补，且比初稿更紧**。截至补记仍无确认记录；审计报告（未提交）的总体结论为 D2 门禁不通过（Request changes）。需确认第 7 节 5 项（特别是 `select-k` 并列规则、`trace` 接口、`swaps_or_moves` 口径、`extra_bytes` 范围）与 `common.h` 冻结的确认人/日期，并先对 B-1 与 M-1..M-5 作组内决策/处理；确认后补记，并更新 D2 提案状态。
- [ ] **KNN 实测补证**：**部分完成（工作区未提交）**。`knn.c` / `test_knn_lwf.c` 已在工作区实现，CTest 2/2；A–E 主例、K=1、E=1.5 已由临时 harness 与单测实测（§10.3）；仍缺 `test-ae` CLI、`verify-equiv`、全量真实数据核验，且 B-1 未修。修复/提交后请更新哈希并重跑。
- [ ] **文件落点与提交核对**：**仍待补**。`src_c/test_suite.h/.c` 与 `tests/test_knn_lwf.c`、`tests/test_max_heap_lwf.c` 的关系待确认；`src_c/knn.c`、`tests/test_knn_lwf.c`、`CMakeLists.txt`、`.github/workflows/ci.yml` 尚未提交；提交后请核对哈希并更新本记录对 `40a5707` / `bd9fe1a` 的引用。

## 10. D2 晚间补记（2026-12-29，未提交工作区）

> 补记说明：本节记录 2026-12-29 晚些时候工作区中的未提交进展，不改变第 1–9 节对已提交 `40a5707` 的记录。补记时 HEAD 仍为 `40a5707`；`src_c/knn.c`、`tests/test_knn_lwf.c`、`CMakeLists.txt`、`.github/workflows/ci.yml` 均未提交。以下命令与输出均为本次实际执行所得；未编造截图或时间。

### 10.1 新增实现与接入状态

| 文件 | 补记时状态 | 实际内容 |
|---|---|---|
| `src_c/knn.c` | 未跟踪（未提交） | 399 行；实现欧氏距离、手写归并排序、MaxHeap 后端、投票与平局裁决、K 截断、`trace` 可选日志、`knn_select_k` 等 |
| `tests/test_knn_lwf.c` | 未跟踪（未提交） | 927 行；14 个测试函数：`test_ae_k3`、`test_ae_k1`、`test_ae_e_variant`、`test_k_truncation`、`test_single_sample_dim_one`、`test_invalid_args`、`test_tie_smaller_id`、`test_vote_distance_sum`、`test_vote_distance_sum_tie_class`、`test_backend_parity_and_ops`、`test_trace_parity`、`test_select_k_accuracy`、`test_select_k_ties_and_truncation`、`test_select_k_invalid` |
| `CMakeLists.txt` | 已修改（未提交） | 把 `src_c/knn.c` 加入 `rose_engine`；新增 `test_knn_lwf` 目标并把 sanitizer / `m` 链接应用到测试；注册 CTest `knn_lwf` |
| `.github/workflows/ci.yml` | 已修改（未提交） | Ubuntu Release/ASan 与 Windows 构建加入 `ctest` 步骤（本机未触发 GitHub Actions） |

边界：`src_c/main.c` 仍是 D1 脚手架，`test-ae`、`verify-equiv`、`predict-*`、`bench` 等 CLI 子命令仍未实现。当前可运行的是测试目标与临时 harness，不是完整的 `rose_engine` CLI。

### 10.2 临时重建与 CTest 2/2（实际输出）

为规避本机 Ninja 对含中文源路径的处理问题，我用同一份源码的 8.3 短路径在临时目录重建（未修改源码）：

```powershell
cmake -S 'C:\Users\18364\Desktop\实践周\DATAST~1' -B 'C:\Users\18364\AppData\Local\Temp\d2_log_writer_build' -G Ninja -DCMAKE_BUILD_TYPE=Debug -DCMAKE_C_COMPILER=C:/w64devkit/bin/cc.exe
cmake --build 'C:\Users\18364\AppData\Local\Temp\d2_log_writer_build'
ctest --test-dir 'C:\Users\18364\AppData\Local\Temp\d2_log_writer_build' --output-on-failure
```

构建输出为 11 个编译/链接步骤，全部成功且无警告（CMake 4.4.3、Ninja 1.13.2、GCC 16.2.0、Debug）。CTest 实际输出关键部分：

```text
Test project C:/Users/18364/AppData/Local/Temp/d2_log_writer_build
    Start 1: max_heap_lwf
1/2 Test #1: max_heap_lwf .....................   Passed    0.10 sec
    Start 2: knn_lwf
2/2 Test #2: knn_lwf ..........................   Passed    0.07 sec

100% tests passed out of 2

Total Test time (real) =   0.18 sec
```

另直接运行 `test_knn_lwf.exe`，输出 `knn LWF tests: all checks passed`，退出码 0。这里的 0.10 / 0.07 / 0.18 秒只是当次运行耗时，不作为实验二性能数据。测试通过只说明现有 14 个测试通过；审计指出现有测试没有覆盖 B-1 的近等距环（§10.4）。

### 10.3 A–E 工作区实测（未提交；heap 后端与临时 harness）

在临时目录用当前工作区的 `knn.c` / `max_heap.c` 目标文件编译临时 harness，调用 `knn_predict_one`（查询点 (0,0)，A→E 输入，2 维 float 特征；E=1.5 用特征 (1.5,0) 实现），并同时跑 sort 与 heap 两个后端。实际结果：

| 场景 | K | heap 预测 | 近邻（优→差） | votes（类 0..4） | dist_sums（类 0..4） | heap ops cmp/mov | dist_calcs | heap extra_bytes | sort ops cmp/mov |
|---|---:|---:|---|---|---|---:|---:|---:|---:|
| K=3, E=2.0 | 3 | **1** | C(1.0, 类3), D(1.0, 类1), B(2.0, 类1) | [0,2,0,1,0] | [0,3,0,1,0] | **7 / 11** | 5 | 120 B | 7 / 32 |
| K=1, E=2.0 | 1 | **3** | C(1.0, 类3) | [0,0,0,1,0] | [0,0,0,1,0] | **4 / 4** | 5 | 40 B | 7 / 30 |
| K=3, E=1.5 | 3 | **1** | C(1.0, 类3), D(1.0, 类1), E(1.5, 类0) | [1,1,0,1,0] | [1.5,1,0,1,0] | **9 / 12** | 5 | 120 B | 6 / 32 |
| K=1, E=1.5 | 1 | **3** | C(1.0, 类3) | [0,0,0,1,0] | [0,0,0,1,0] | **4 / 4** | 5 | 40 B | 6 / 30 |

补充：sort 后端的 `extra_bytes` 均为 400 B；四种情形两后端近邻、票数、距离和、预测一致。heap 的 `ops` 已包含 `heap_export_sorted` 的导出；sort 与 heap 的计数范围不同，不能直接当作同口径性能对比。以上与 `docs/analysis/A-E_reference.md` §7.4、§8 和 `A-E_summary.csv` 一致。

实际 heap trace 原文（K=3，E=2.0）：

```text
[KNN] start backend=heap n_train=5 dim=2 k_requested=3 k_used=3
[KNN][heap] step=1 sample_id=A dist=4.000000 label=0 action=insert heap=[A:4.000000]
[KNN][heap] step=2 sample_id=B dist=2.000000 label=1 action=insert heap=[A:4.000000,B:2.000000]
[KNN][heap] step=3 sample_id=C dist=1.000000 label=3 action=insert heap=[A:4.000000,B:2.000000,C:1.000000]
[KNN][heap] step=4 sample_id=D dist=1.000000 label=1 action=replace heap=[B:2.000000,D:1.000000,C:1.000000]
[KNN][heap] step=5 sample_id=E dist=2.000000 label=0 action=discard heap=[B:2.000000,D:1.000000,C:1.000000]
[KNN] summary backend=heap k_requested=3 k_used=3 nearest=[C:1.000000,D:1.000000,B:2.000000] votes=[0:0,1:2,2:0,3:1,4:0] dist_sums=[0:0.000000,1:3.000000,2:0.000000,3:1.000000,4:0.000000] predicted=1
```

K=3、E=1.5 的第 5 步与 summary（第 1–4 步、start 行同 E=2.0）：

```text
[KNN][heap] step=5 sample_id=E dist=1.500000 label=0 action=replace heap=[E:1.500000,D:1.000000,C:1.000000]
[KNN] summary backend=heap k_requested=3 k_used=3 nearest=[C:1.000000,D:1.000000,E:1.500000] votes=[0:1,1:1,2:0,3:1,4:0] dist_sums=[0:1.500000,1:1.000000,2:0.000000,3:1.000000,4:0.000000] predicted=1
```

K=1（E=2.0 与 E=1.5 结果相同）：pred=3、近邻仅 C、`votes=[0,0,0,1,0]`、`dist_sums=[0,0,0,1,0]`、heap ops 4/4（sort 在 E=2.0 为 7/30、E=1.5 为 6/30）。

### 10.4 审计 Blocker B-1：DIST_EPS + strcmp 非传递（未修，待组内决策）

完整审计报告（未提交）：[docs/reviews/D2_code_audit_LWF.md](../reviews/D2_code_audit_LWF.md)；独立手算与复核（未提交）：[docs/analysis/A-E_reference.md](../analysis/A-E_reference.md) §9 及 `A-E_reference.csv` / `A-E_summary.csv`。

审计报告（2026-12-29，审计员 code-auditor）指出：`neighbor_is_better()` 的 `DIST_EPS` 容差分支 + `strcmp` 不满足传递性。**当前 `src_c/max_heap.c:19-27` 没有被修改，B-1 未修。** 取三个合法 `NeighborItem`：`Z@0.0`、`M@4e-13`、`A@1.3e-12`，本次临时 harness 实测：

```text
better(Z,A)=1 better(A,M)=1 better(M,Z)=1
```

三对分别走 `-1.3e-12 < -DIST_EPS`（按距离）与两条容差内的 `strcmp` 分支（`A<M`、`M<Z`），形成 `Z > A > M > Z`（`>` 表示“优于”）的环。随后用当前工作区 `knn.c` 跑同一 3 样本、K=2、查询 0 的 sort / heap 两后端，实际输出：

```text
sort: nearest=Z:0(c0), A:1.3000000381735433e-12(c0), votes=[2,0,0,0,0], sums=[0.000000,0.000000,0.000000,0.000000,0.000000], pred=0
heap: nearest=M:3.9999999298066802e-13(c1), Z:0(c0), votes=[1,1,0,0,0], sums=[0.000000,0.000000,0.000000,0.000000,0.000000], pred=0
```

同一训练集、同一 K，sort 取 `Z,A`、heap 取 `M,Z`，票数不同；按预定验收口径，`verify-equiv` 在这类近等距输入上会失败（该工具尚未实现）。审计第 3 节与独立复核 §9 给出同样结论（6 种输入顺序中 3 种堆/归并 top-2 不一致）。这不是某一个后端实现错误，而是共享比较器不满足严格弱序；A–E 的距离为精确值、间隔远大于 EPS，不受影响，所以 §10.3 的 A–E 结果仍成立。

审计给出的方向是：修法 A（检索排序改为严格全序 `(double dist, sample_id)`，`DIST_EPS` 只用于投票距离和）或修法 B（固定量化桶，语义变成“同桶等距”）；两者都偏离现行 D2 提案的文字，**须由组内决策**。审计报告总体结论：**D2 门禁不通过（Request changes）**，问题计数 Blocker 1、Major 5、Minor 5、Nit 3；除 B-1 外，与 D2 冻结直接相关的还有 M-1（`OpsCounter` / `extra_bytes` 口径与提案不一致）、M-2（接口前置条件/错误/ID 约束未写全）、M-3（`select-k` 对 `K>n_train` 的采用资格与任务书冲突）、M-4（训练/验证子集与 `row_idx` 语义）、M-5（trace 不输出逐步下沉、格式/精度未冻结）。审计认为堆结构体/函数签名、`common.h` 既有字段、`KnnTrainSet/KnnResult/KnnKScore` 与两个函数签名方向可用，但冻结文档必须同步 B-1 与 M-1 等语义，不能把当前提案原文当作冻结后的验收依据。

**本次补记没有修改任何源码、测试、设计文档、CMake 或 CI 文件，也没有把 B-1 写成已修复。** 在组内决策并修复、重跑两后端 parity 之前，不能宣称 sort/heap 在任意输入下 100% 等价。

### 10.5 对初稿相关表述的更新

- 初稿 §3.2/§5.1 按 D2 提案写“A–E 用预先给定 `dist`、不重复计算”；纯堆单测仍如此（`dist_calcs=0`），但经 `knn_predict_one` 的 A–E 实测 `dist_calcs=5`。审计 M-1 指出提案必须改写，当前未改。
- 初稿 §3.2/§6.4 写 `extra_bytes` 未落地；晚间 `knn.c` 已写入（sort 400 B、heap 120/40 B），但不计递归栈，与提案“加递归栈”不一致；审计 M-1 要求统一。
- 初稿 §5.4 的 K=3、K=1、E=1.5 预测已由工作区实测印证（§10.3）；然而 `test-ae` CLI、`verify-equiv` 仍未实现，且 B-1 未修，不能写成“验收完成”。
- 初稿 §6.4 的“没有重新编译 / 没有 knn.c / 尚未程序实测”是 `40a5707` 时点的边界；晚间已在临时目录重建并完成 CTest 2/2 与 A–E 实测，但代码仍未提交。
- 初稿 §7 五项口径仍未冻结；审计补充 B-1 等阻断项，见 §10.4。

### 10.6 补记时的证据文件与快照哈希

- 审计报告（未提交，464 行）：[docs/reviews/D2_code_audit_LWF.md](../reviews/D2_code_audit_LWF.md)
- 独立手算/复核（未提交）：[docs/analysis/A-E_reference.md](../analysis/A-E_reference.md)、[A-E_reference.csv](../analysis/A-E_reference.csv)、[A-E_summary.csv](../analysis/A-E_summary.csv)
- 临时构建目录：`C:/Users/18364/AppData/Local/Temp/d2_log_writer_build`；临时 harness：`C:/Users/18364/AppData/Local/Temp/d2_log_figures/verify_ae.c`（均未入库；复现时请以提交后的源码为准重跑）

补记时工作区快照 SHA256（未提交，提交后请重新核对）：

```text
a3a02c70a57f90cf9761c00c42b43d2fb5b34709d95ec558842b7251792bfbfd  src_c/knn.c (399 行)
e7028ab7a462373196018454f6d1984782618e86f71a5168a0e854d4ab451de7  tests/test_knn_lwf.c (927 行)
357e2a9c0fd36a0b535974912a5b32cc2902e82eeaf122ee37b3ab0ad93c9ce3  src_c/max_heap.c (与审计报告一致，未修改)
04424048894688b6e5900ce264b2477e9de3080a4a0c181745f9ea821e6d2271  CMakeLists.txt (未提交)
2c6cecb2c3d1ce05a3c4c81d9c8d81c352a2a52b909ee457fd8f2e061bf66af6  .github/workflows/ci.yml (未提交)
```

---

记录结束。第 1–9 节保留初稿时点的记录，第 10 节为 2026-12-29 晚上未提交工作区的补记；所有未提交结果、临时构建/临时 harness 与未修 B-1 均已标注。

## 11. D2 最终定案与修复补记（2026-12-29 晚，追加）

> 第 7 节“待确认”、第 9 节“待补”、第 10.4 节“B-1 未修、D2 门禁不通过”是当时状态；**最终状态以本节为准**。

### 11.1 组内定案（经 LWF 协调）

1. **数据版本**：接受 YB 在 GitHub main（PR #5，`74ba638`）的 **64×64 NCC≥0.96** 近重复方法；不再使用 dHash 阈值 4 的说法（main 已无 dHash 字段）。
2. **新 split**：沿用新划分，唯一实际数字为 **train/val/test = 1720/247/491**；分类别见 `docs/analysis/D2_data_snapshot.md`。旧版 1720/245/493 废弃。
3. **跨类近重复簇**：保留，不剔除。新 NCC 版只有 1 个跨类簇（G00575：R00577 黑斑病 / R02033 健康叶，pair NCC=0.96159），整簇同 split，无跨 split 泄漏。
4. **B-1 比较器**：采用修法 A——近邻排序改为精确全序 `(double dist, sample_id)`；`DIST_EPS` 只用于投票时同类距离和并列。
5. **接口口径**：`knn.h` 按契约冻结；`select-k` 仅 `K<=n_train` 候选有采用资格，`out_best_k` 返回请求 K，无合格候选返回 `KNN_ERR_ARG`；**并列规则以 main 记录为准：取较大有效 K**（config `selection_rule=max_val_accuracy_then_larger_k`、README“并列取较大 K”）；trace 用 `FILE*` 并新增可选 `heap_push_or_replace_traced` 输出 S2 内部下沉路径，精度 `%.9g`；`swaps_or_moves` 按交换1/拷贝1且 `KnnResult.ops` 包含导出；`extra_bytes` 只计显式数组（heap `k_used*sizeof`，sort `2n*sizeof`），不计栈/调用方缓冲。

### 11.2 代码与验证状态

- `src_c/max_heap.c` 已改为精确全序并新增 Z/M/A 环回归（6 种输入顺序 × K=1/2 × 双后端）；`src_c/knn.c` 已实现 select-k 资格/较大 K、`sample_id` 长度与 `val_labels` 校验；`src_c/knn.h` 已补齐前置条件/错误/所有权/`row_idx` 语义；`src_c/max_heap.h` 新增 `heap_push_or_replace_traced`。
- 测试：`tests/test_knn_lwf.c` 现有 16 个测试函数、`test_max_heap_lwf.c` 6 个测试函数；lead 独立重建 CTest 2/2 通过；A–E 黄金 ops 保持（K=3/E=2.0 heap 7/11、sort 7/32；E=1.5 heap 9/12、sort 6/32）。
- 独立复审：`docs/reviews/D2_followup_audit_LWF.md`，代码级 **0 Blocker / 0 Major / 2 Minor / 1 Nit**，D2 核心可冻结、可有条件合入；前一轮报告保留为审计历史。
- **本地已提交**：代码/测试/CMake/CI/配置修复为本地 commit `6aef7cf`（2026-12-29，feat/lwf-heap-knn；已 rebase 到 origin/main `97e3e59`，未 push）；本过程记录与分析/复审文档随后一并提交。
- 仍未完成/待同步：本地分支落后于 main（缺 CHY 的 `src_c/main.c` CLI、`cli_handlers.h`、`s2_trace.json` 契约），需 rebase 后接入；本地 `configs/default.json` 与 `README.md` 仍是旧内容（按 main 为准，不手工覆盖；仅移除了无代码读取的重复 `dist_eps` 字段）；两份旧报告中的行号/哈希以历史为准；本机 w64devkit 缺 libasan/libubsan，ASan/UBSan 需在 Ubuntu CI 或支持的工具链跑。
- 个人材料仍待 LWF 本人补：终端截图、个人反思一句；手绘草图如老师要求。
- 复审 Minor 处理：① 提案“任意有限输入”措辞已改为“满足 `knn.h` 前置条件的输入”；② 移除 `configs/default.json` 中无代码读取的 `dist_eps` 重复字段，`src_c/common.h` 为 `DIST_EPS` 单一来源（rebase 时保留该删除）。

### 11.3 证据文件

- 数据口径：[docs/analysis/D2_data_snapshot.md](../analysis/D2_data_snapshot.md)
- 定案提案：[docs/design/D2_LWF_interface_proposal.md](../design/D2_LWF_interface_proposal.md)
- 复审：[docs/reviews/D2_followup_audit_LWF.md](../reviews/D2_followup_audit_LWF.md)
- 独立手算：[docs/analysis/A-E_reference.md](../analysis/A-E_reference.md)（第 11 节已追加最终状态）
