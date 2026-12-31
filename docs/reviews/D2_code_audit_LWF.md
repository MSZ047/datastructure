# D2 独立代码审计报告（LWF · 大根堆 / KNN 核心与接口）

| 项 | 内容 |
|---|---|
| 审计员 | code-auditor（独立只读） |
| 审计对象 | 分支 `feat/lwf-heap-knn`，HEAD `40a5707`；当前工作区快照（含 lead 刚接入的 `src_c/knn.c`、`tests/test_knn_lwf.c`、`CMakeLists.txt`、`.github/workflows/ci.yml` 改动） |
| 审计日期 | 2026-12-29 |
| 审计范围 | `src_c/common.h`、`src_c/max_heap.h`、`src_c/max_heap.c`、`src_c/knn.h`、`src_c/knn.c`、`tests/test_max_heap_lwf.c`、`tests/test_knn_lwf.c`、`CMakeLists.txt`、`.github/workflows/ci.yml`、`build.bat`、`docs/design/D2_LWF_interface_proposal.md`，必要时 `src_c/main.c`；并核对总 Plan 与任务书 |
| 方法 | 逐行阅读；w64devkit GCC 16.2.0 / CMake 4.4.3 / Ninja 1.13.2 重新构建并运行 CTest；临时差分、边界、并列与复现程序验证 |
| 约束 | 未修改源代码，未 commit/push；本报告是审计员唯一写入仓库的文件 |

> 审计开始（2026-12-29 14:16 左右）工作区干净、HEAD 为 `40a5707`。审计期间 lead 交付并接入 `knn.c` / `test_knn_lwf.c`，并更新了 `CMakeLists.txt` 与 CI。**本报告结论以文末所列当前快照为准**；这些文件目前仍未提交（见第 1 节），提交前请复核哈希。

## 0. 结论速览

- **D2 门禁：不通过（请求修改，修订后复审）。** 核心实现质量总体好于上轮快照，A–E、投票、K 截断、单元素、非法参数、trace on/off、双后端 17×4 一致性、select-k 基本路径都已实现并有测试且本地通过；但 Blocking 的等距比较器问题仍未处理，且有若干冻结前必须定的语义。
- **能否冻结：** `common.h` 既有字段、`KnnTrainSet/KnnResult/KnnKScore` 与函数签名方向可用；**不能按现状冻结语义**。冻结前至少需要：B-1 定案；把 `knn.h` 的前置条件/错误/容量/所有权/ID 约束写实（M-2）；定下 `K>n_train` 在 select-k 中的采用资格（M-3）；确认训练/验证子集与 `row_idx` 语义（M-4）；明确 trace/S2 粒度（M-5）。
- **能否合入：** 当前工作区若直接合入，B-1 会造成 `verify-equiv` 在最坏情况下不满足 100%，且 select-k 可能采用任务书不允许的 K。修复并提交 `knn.c`、两份测试、CMake 与 CI 改动后可合入 D2 核心；D3–D4 的 CLI 路由（`main.c` 仍是 scaffold）、`test_suite.c`、`test-ae`、`verify-equiv`、`predict-*`、`bench` 仍未完成，不能声称“核心与 CLI 跑通”。
- **问题计数：** Blocker 1、Major 5、Minor 5、Nit 3。

## 1. 审计对象、快照与集成状态

### 1.1 文件与哈希（当前工作区）

| 文件 | 状态 | SHA256（前 16 位） | 备注 |
|---|---|---|---|
| `src_c/knn.c` | 未跟踪（新交付） | `A3A02C70A57F90CF` | 399 行，13,994 B，mtime 14:24:35 |
| `tests/test_knn_lwf.c` | 未跟踪（新交付） | `E7028AB7A4623731` | 927 行，14 个测试函数，mtime 14:27:17 |
| `CMakeLists.txt` | 已修改（未提交） | `04424048894688B6` | 已加入 `knn.c`、`test_knn_lwf` 与 sanitizer/`m` |
| `.github/workflows/ci.yml` | 已修改（未提交） | `2C6CECB2C3D1CE05` | 已加入 release/debug/Windows 的 `ctest` |
| `tests/test_max_heap_lwf.c` | 未修改（内容同 40a5707） | `B8833A2EB7000B97` | 209 行 |
| `src_c/main.c` | 未修改 | `823048FC5959FEAB` | 仍是 D1 scaffold |
| `src_c/common.h` / `max_heap.h` / `max_heap.c` / `knn.h` / `docs/design/D2_LWF_interface_proposal.md` | 未修改 | 见 40a5707 | — |

### 1.2 构建与测试（本地实测）

- 当前来源用 CMake + Ninja + GCC 16.2.0 重新配置/构建：0 警告；`ctest --test-dir <build> --output-on-failure`：**2/2 通过**（`max_heap_lwf`、`knn_lwf`）。为规避本机 Ninja 对含中文源路径的 ANSI 路径问题，本次最终构建通过源路径的 8.3 短路径（`DATAST~1`）完成；源码未变。
- 额外严格警告与静态分析（对 `max_heap.c`、`knn.c`、两个测试文件）：`-Wall -Wextra -Wpedantic -Wvla -Wconversion -Wsign-conversion -Wshadow -Wcast-qual -Wstrict-prototypes -Wmissing-prototypes` 无告警；`-fanalyzer` 无报告。
- 当前 `CMakeLists.txt` 已把 sanitizer 应用到 `rose_engine`、`test_max_heap_lwf`、`test_knn_lwf`（20-25、38-43、51-56 行）；`m` 也链接到两个测试（60-63 行）。但本机 w64devkit 缺少 `libasan`/`libubsan`，`-DENABLE_SANITIZERS=ON` 仍在链接阶段失败：`cannot find -lasan` / `-lubsan`（见第 9 节）。因此 **ASan/UBSan 未在本机实际运行**；CI Ubuntu debug job 已配置为带 sanitizer 的构建并运行 ctest，理论上覆盖，但本次无法触发 GitHub Actions 实际验证。
- 当前 CI 已包含测试步骤：Ubuntu 的 Release/ASan 两次 `ctest`（ci.yml:18-25）、Windows 的 `ctest --test-dir build -C Release`（ci.yml:43-45）。**上轮“CI 只 build 不跑测试”的问题在当前快照已修复**；本机无法替换真实 runner，因此只能确认 YAML 与命令一致。
- `build.bat` 仍未运行 ctest，且第 22 行在 `--debug` 下也固定 `-DENABLE_SANITIZERS=OFF`；Windows 本地没有 sanitizer 覆盖，`build.bat` 也不在 CI 里被执行。CI Windows 只用 `cmake` 命令且不启用 sanitizer。这属于本地工具链/文档限制，不再是 CI 测试缺口（见 m-5）。
- 当前未提交改动：`M .github/workflows/ci.yml`、`M CMakeLists.txt`，未跟踪 `src_c/knn.c`、`tests/test_knn_lwf.c`、`docs/process_logs/LWF_P1-D2.md`、`docs/figures/`、`docs/reviews/`（本报告）。**这些文件必须先提交**，否则合入的 `40a5707` 不包含 `knn.c`、测试与 CI 改动。集成改动本身不是代码缺陷。

## 2. 已核实正确的部分（先给正面结论）

- **大根堆主体（在比较器构成严格弱序的前提下）正确。**
  - A–E、K=3、E=2.0：逐步堆数组与 Plan 表一致：`[A4] → [A4,B2] → [A4,B2,C1] → [B2,D1,C1]`；E 等距且 `E` > `B`，被丢弃；导出 `C,D,B`。
  - E=1.5、K=3：E 替换 B，堆为 `[E1.5,D1,C1]`；导出 `C,D,E`。
  - K=1：只保留 C；K=5：保留全部 5 个，导出 `C,D,B,E,A`。
  - `heap_export_sorted` 不修改原堆；空堆、`NULL` 堆、非法参数的基本行为符合头文件；`heap_free`/`heap_clear` 字段行为正确。
  - 临时差分程序：20,000 组随机数据（n 1..40、K 1..45、含等距），与 `qsort` + 同比较器的参考结果比较，0 失败；每一步还检查父节点不优于子节点的堆性质。堆自身的 `sift_up`、`sift_down`、满堆替换、导出未发现实现级错误。
  - 临时边界程序：`heap_init` 对 `SIZE_MAX/sizeof(NeighborItem)+1` 与 `SIZE_MAX` 返回 -1 且字段清零；`heap_free` 后 push 返回 -1；`ops=NULL` 的成功路径不崩溃。
- **`knn.c` 功能已基本落地，A–E 端到端通过（本地实测，见第 5 节）。**
  - K=3：sort/heap 均预测 1，票数 `[0,2,0,1,0]`、距离和 `[0,3,0,1,0]`、近邻 `C,D,B`。K=1：均预测 3，近邻 C。E=1.5：均预测 1，票数 `[1,1,0,1,0]`，距离和 `[1.5,1,0,1,0]`，近邻 `C,D,E`。K=9（n_train=5）：均 k_used=5，近邻 `C,D,B,E,A`，预测 1。
  - 两个后端的 A–E 结果（含 `dist_sums`）在正常距离下逐 bit 一致；测试另加的单元素、非法参数、K=0/容量不足/空训练集/dim=0/非法标签测试均通过。
  - 14 个 `test_knn_lwf` 测试函数全部通过；`test_ae_k3` 起的 A–E 用例会逐项检查票数、距离和、预测、近邻 row_idx/label/dist。
- **投票/并列实现与总 Plan 一致（正常输入）：** 先票数、再同类邻居真实 sqrt 距离之和（差值需超过 `DIST_EPS` 才更新）、最后类别号小者；`test_tie_smaller_id`、`test_vote_distance_sum`、`test_vote_distance_sum_tie_class` 覆盖了等距、距离和、类别号三种并列。
- **K 截断：** `knn_predict_one` 对 K>n_train 取 `k_used=min(k,n_train)`，K=1..9 的单样本/小训练集测试通过；`out_capacity` 小于 `k_used` 返回 `KNN_ERR_ARG`。
- **参数与内存边界（代码审查）：** `validate_train_set` 检查空指针、n_train==0、dim==0、`n_train*dim` 溢出、labels 范围、`sample_ids[i]` 非空；`predict_full_sort` 检查 `n_train*2*sizeof` 溢出；`heap_init` 检查容量溢出；`knn_select_k` 检查容量、候选 0、n_val==0、`n_val*dim` 溢出；错误路径释放已分配内存。未发现泄漏/越界路径（ASan 未在本机运行）。
- **反泄漏接口：** `knn_predict_one` 的签名中没有 `rel_path`、查询样本真实标签或路径；`KnnTrainSet` 只含特征、标签、编号、维度；符合总 Plan 的防泄漏红线。
- **`strcmp` 等距裁决的前提：** 总 Plan 第 2.1 节规定真实 `sample_id` 为定长补零 `R00000..R02457`，因此字典序等于数字序；A–E 为单字母。该前提下代码符合任务书“等距时优先保留编号较小者”。但接口没有把“编号唯一、长度受限”写成前提（见 M-2/m-2）。
- **trace on/off：** `test_knn_lwf` 测试比较了 trace 开/关时的 `full_result_equal`（结果、votes、dist_sums、ops），并检查 A–E 的 start/step/summary 文本；本地通过。

## 3. Blocker

### B-1 [Blocker] `neighbor_is_better()` 的固定容差加字典序不满足严格弱序，破坏“堆顶最差”与 100% 等价保证

**位置：** `src_c/max_heap.c:19-27`（容差分支在第 24-26 行）；`docs/design/D2_LWF_interface_proposal.md:17`；`src_c/knn.c` 的 sort 与 heap 都依赖它；对照测试 `tests/test_max_heap_lwf.c:39-57`、`tests/test_knn_lwf.c:537-619`。

**证据（代码事实）：**

- 距离差 `< -DIST_EPS` 时按距离判 a 优，`> DIST_EPS` 时按距离判 a 劣；否则回退到 `strcmp(a->sample_id, b->sample_id) < 0`。
- 取 `Z@0.0`、`M@4e-13`、`A@1.3e-12`（均为合法 `NeighborItem`），得到：
  - `neighbor_is_better(Z,A) = 1`：`-1.3e-12 < -DIST_EPS`，按距离；
  - `neighbor_is_better(A,M) = 1`：差 `9e-13` 落在容差内，按 `A < M`；
  - `neighbor_is_better(M,Z) = 1`：差 `4e-13` 落在容差内，按 `M < Z`。
- 即 `Z > A > M > Z`（“优于”），形成环，不满足传递性。

**实际复现一：真实 `neighbor_is_better` + `MaxHeap` + 使用同一比较器的归并排序（K=2，3 个样本，临时程序）。**

```text
DIST_EPS=1e-12
cycle: better(Z@0, A@1.3e-12)=1, better(A@1.3e-12, M@4e-13)=1, better(M@4e-13, Z@0)=1
input Z M A | heap top2 M Z | mergesort top2 Z A
input Z A M | heap top2 Z A | mergesort top2 Z A
input M Z A | heap top2 M Z | mergesort top2 M Z
input M A Z | heap top2 A M | mergesort top2 M Z
input A Z M | heap top2 Z A | mergesort top2 A M
input A M Z | heap top2 A M | mergesort top2 A M
```

6 种输入顺序中 3 种堆与归并的 top-2 集合/顺序不一致。

**实际复现二：当前 `src_c/knn.c` 的两个后端（临时程序；3 个样本 2 维特征，距离 0、4e-13、1.3e-12；K=2；`src_c/knn.c` 快照 SHA256 见第 1 节）：**

```text
cycle Z,M,A K=2 sort: rc=0 k_used=2 predicted=0 votes=[2,0,0,0,0] dist_sums=[1.3e-12,0,0,0,0] nearest=Z:0(c0),A:1.30000004e-12(c0)
cycle Z,M,A K=2 heap: rc=0 k_used=2 predicted=0 votes=[1,1,0,0,0] dist_sums=[0,4e-13,0,0,0] nearest=M:3.99999993e-13(c1),Z:0(c0)
```

同一训练集、同一 K，两个后端返回不同邻居集合与不同票数/距离和；`verify-equiv` 会失败。根因在已提交的 `neighbor_is_better`，不是某个后端实现错误。

**影响：**

- “`data[0]` 永远是当前最差近邻”的不变式只在局部成立；出现环时 K 个近邻的选取可随输入顺序、堆操作路径和后端改变。
- `verify-equiv` 预定验收是邻居编号、顺序、距离、票数、预测类别 100% 一致；该保证在有近等距样本时不成立。真实 512/18 维特征中，同源图、重复图或数值接近的样本可能产生落在 `1e-12` 带内但成链的距离。
- A–E、17×4 parity 测试的距离间隔都远大于 EPS，不会触发；当前测试通过不能证明等价性。

**建议修法（须由组在 D2 决策，涉及偏离总 Plan 当前文字）：**

1. **推荐：** 检索排序改为严格全序 `(dist 精确值, sample_id 字典序)`；`DIST_EPS` 只用于“票数相同后比较同类距离和”的并列裁决（总 Plan 的投票口径已如此要求）。新规则仍满足任务书“等距时编号小者优先”（只要“等距”取 double 相等），且堆与归并都有确定的全序。
2. 若坚持“差 ≤EPS 即等距”的语义，必须先映射到固定量化键（例如 `round(dist / (2*DIST_EPS))` 或更粗网格），再按 `(量化键, id)` 比较；它才是严格弱序，但语义变成“同一桶”，不再等于原定义，需在接口注释/报告中明确。
3. 不应保留当前关系再声称 100% 等价；若只把 verify-equiv 改成带容差比较，就违背验收口径。
4. 增加对抗测试：上述三元素环、`diff` 恰等于/略大于 `DIST_EPS`、同距离不同 ID、同 ID 不同距离、以及两种后端逐样本差分（至少作为 D7 前的回归用例）。

## 4. Major

### M-1 [Major] OpsCounter / `extra_bytes` 口径与提案、header、报告仍未对账（实现已写入，但文档/测试边界不一致）

**位置：** `src_c/common.h:19-21`、`docs/design/D2_LWF_interface_proposal.md:12-15`、`src_c/knn.c:10-25, 142, 179`、`tests/test_knn_lwf.c:152-160, 195-201, 595-614`。

**事实：**

- `extra_bytes` 现在由 `knn.c` 写入：排序后端 `2*n_train*sizeof(NeighborItem)`（第 142 行），堆后端 `k_used*sizeof(NeighborItem)`（第 179 行）。A–E K=3 实测为 sort 400 B、heap 120 B（`sizeof(NeighborItem)=40`）；K=1 为 400/40；K=9（k_used=5）为 400/200。**这与提案第 15 行的前半一致，但提案还写了“加递归栈”；`knn.c:23-24` 明确递归栈不计，测试也按 2n 断言。** 必须统一。
- 提案第 12 行说“A–E 为预先给定的 dist，不重复计算”；当前 `knn_predict_one` 走真实 2 维特征会计算 5 次距离，测试第 152 行也断言 `dist_calcs==5`。若 `test-ae` 用 `knn_predict_one`（推荐，能验证投票），则 A–E 的 `dist_calcs` 是 5，不是 0；纯堆单测的 0 不能直接套到 test-ae 的表格。提案必须改为“纯堆单测预计算；test-ae 走 KNN 时计 5”或选定另一路径。
- `heap_export_sorted` 的复制与堆排序现在计入 `OpsCounter`（`max_heap.c:111-120`），`KnnResult.ops` 包含它。A–E K=3 纯堆选择阶段为 6 比较/5 移动，导出加 1 比较/6 移动，合计 7/11；当前 `knn.c` 的 heap 结果为 7/11、sort 为 7/32。`knn.c` 注释（第 18-20 行）说 moves 包含输出拷贝、merge、heap 等，但提案没有给出“`KnnResult.ops` 是否含导出/选择边界”的正式定义；报告表格若只写“比较次数 6”或“7”会与测试/bench 冲突。
- `knn.c:18-20` 对 `swaps_or_moves` 的“一次交换/一次拷贝”虽然已实现，但 `heap_swap` 实际做 3 次结构体赋值只计 1（`max_heap.c:8-17`）；提案没有把这一点写成统一口径；其他地方（如 `items[i] = train_neighbor(...)`）的计数也需要明确。
- 当前测试对 A–E 的 `extra_bytes`/`dist_calcs` 有断言，但对 `comparisons`/`swaps_or_moves` 仍只有 `>0`（`tests/test_knn_lwf.c:608-610`），没有黄金计数；因此计数漏记/多记仍不会被现有测试发现。

**影响：** D2/报告要求的操作数、额外空间与代码/日志无法逐项核对；bench 的 Sort vs Heap 对比若未说明是否含导出，可能产生误导；A–E 的 `dist_calcs` 在提案与实现间自相矛盾。

**建议修法：** 由组确认并写进 `knn.h`/`common.h` 注释、提案和测试的唯一口径，建议如下：
- `extra_bytes`：只统计本次调用内部 `malloc` 的字节，不含调用方 `out_neighbors`、训练矩阵、查询向量和递归栈；堆为 `k_used*sizeof(NeighborItem)`，排序为 `2*n_train*sizeof(NeighborItem)`（若坚持计栈，就改成迭代归并或给出确定的栈字节数）。
- `swaps_or_moves`：一次 `heap_swap` 调用计 1（不按内部 3 次赋值计），一次直接元素赋值计 1；归并的 tmp 写入/回写各计 1；`KnnResult.ops` 包含导出和结果拷贝（或明确排除，但 bench/报告必须与之一致）。
- `dist_calcs`：每次预测对每个训练样本加 1；A–E 若走 `knn_predict_one` 即 5；纯堆测试 0 仅代表“预计算距离的堆单测”。
- 给 A–E 两后端加黄金计数断言（至少 comparisons/swaps/dist_calcs/extra_bytes），并把 `test-ae` 采用哪种路径写进 test_suite 设计。

### M-2 [Major] `knn.h` 作为冻结契约仍不完整：前置条件、错误语义、输出数量、唯一性/长度约束未写入

**位置：** `src_c/knn.h:27`、`50-58`、`65-70`；`src_c/common.h:8, 25`；`docs/design/D2_LWF_interface_proposal.md:67-70`；当前实现的校验见 `src_c/knn.c:49-64, 277-319, 321-399`。

**事实：**

- 当前 `knn.c` 已经做了不少校验（null、n_train==0、dim==0、n_train*dim、labels 0..4、sample_ids[i] 非空、K==0、out_neighbors/out_capacity、K>n 截断），但 **`knn.h` 注释没有承诺这些规则**：提案第 67 行虽提到三条，header 没有；调用方和实现可能按不同假设处理。
- 未定义：`out_neighbors==NULL` 是否允许（当前必须非空，即使只要预测结果）；`out_result==NULL` 是否允许（当前不允许）；输出条数是否等于 `out_result->k_used`；失败时 `out_neighbors`/`out_result` 是否清零或保持未定义（当前 `out_result` 清零，邻居只保证成功路径）；`out_capacity` 不足时错误码（当前 ARG）。
- 未定义：`sample_ids[i]` 最大长度与唯一性。`knn.c` 用 `snprintf` 复制到 24 字节缓冲（74-75 行）会静默截断；若两个长 ID 前 23 字符相同，或故意传重复 ID，`strcmp` 会把不同记录视为等价。实测两行都叫 `X`、距离均为 1.0、标签 0/1、K=2：sort 返回 `X(row0,c0), X(row1,c1)`，heap 返回 `X(row1,c1), X(row0,c0)`，近邻顺序不一致（票数相同）。任务书要求唯一编号，但接口没有写死“唯一、非空、≤23 字符”。
- 未定义：`features` 只含有限值（NaN/Inf 距离会让 `neighbor_is_better` 的两个距离比较均为假并退回 ID；`dist_sums` 也变 NaN）；`n_train <= UINT32_MAX`（`row_idx` 为 uint32_t）；距离累加的固定列顺序（提案第 68 行有，header 没有）。
- 未定义 `knn_select_k` 的错误/容量/部分输出语义：容量不足、候选 0、n_val==0、val_labels 范围、重复候选、失败时 `out_scores` 是否部分写入（当前先校验大部分，但 `val_labels` 不校验，且调用 `knn_predict_one` 失败时已写入前面候选的 scores）。
- **风险：** 如果其他实现按 header 而不看当前实现的 `validate_train_set`，直接 `votes[labels[i]]++` 会对非法标签越界；当前实现避免了，但冻结契约必须让所有实现都避免。

**建议修法：** 把 `knn.c` 当前选择的规则提升为 `knn.h` 的正式契约，并补上唯一性/长度/有限值约束；具体包括：成功/失败返回码；所有必填指针；`n_train>0, dim>0, k>0`；labels 0..4；sample_id 非空、唯一、NUL 结尾且长度 < `SAMPLE_ID_MAX`；features 有限；`out_neighbors` 必填且 `out_capacity>=k_used`、条数=`k_used`；失败时 `out_result` 清零且不得使用邻居（或统一规定）；`n_train<=UINT32_MAX`；distance 用 double、固定列顺序、最后 sqrt；`knn_select_k` 的容量/候选/val_labels 规则。若决定允许 `out_neighbors==NULL` 以便 batch/bench，需现在写入并保证 ops 不随输出请求变化。

### M-3 [Major] K>n_train 在 `select-k` 中的采用资格与 `out_best_k` 语义未定，当前实现/测试与任务书“只采用不超过训练样本数的 K 值”冲突

**位置：** `docs/design/D2_LWF_interface_proposal.md:67, 84-87`、`configs/default.json:4`、`src_c/knn.c:350-356, 362-375, 390-397`、`tests/test_knn_lwf.c:726-813`；任务书第 3 页。

**事实：**

- 提案规定 `knn_predict_one` 对 K>n_train 截断并记录 `k_used`，当前实现与测试都如此（K=7/n=5 等）；这对单次预测是清晰的。
- 但 `knn_select_k` 把 `k_requested > n_train` 的候选截断后仍作为有资格候选参与比较，并可能被选中。实测训练集 n=5、候选 `{7,9}`：`rc=0, best_k=5`，两个候选 `k_requested` 分别为 7/9、`k_used` 均为 5；`out_best_k` 只返回有效 K=5，丢失请求 K。当前测试 `tests/test_knn_lwf.c:797-810` 把“{5,7} 都截断为 5、取第一个”和 `best==5` 固化为期望。
- 任务书明确“在验证集上比较 K＝1、3、5，只采用不超过训练样本数的 K 值”。按字面，`select-k` 不应当让请求 7/9 的候选被采用；至少应把它们标为不合格。若组认为“截断后的有效 K 合法、保留 7/9 作为扩展”，需要在报告/接口中明确说明，否则验收风险。
- `out_best_k` 只有一个值，没有定义是请求 K 还是有效 K；当前返回有效 K。对于合法候选（k<=n_train）两者相同；对于截断候选不同。`KnnKScore` 有 `k_requested/k_used`，但 `out_best_k` 本身无法追溯。
- `configs/default.json` 的候选为 1,3,5,7,9，任务书要求至少比较 1,3,5；当前测试没有覆盖“1,3,5 均纳入且 7,9 只是扩展”的报告口径。

**影响：** 小训练集或现场演示（A–E n=5）时，select-k 可能把 7/9 截断成 5 并报告最优 5，违反任务书的 K 约束；CLI 无法知道采用的请求 K；报告可能被质疑。

**建议修法：** 冻结前明确：`knn_predict_one` 仍截断并返回 `k_used`；`knn_select_k` 仅把 `k_requested <= n_train` 的候选视为有资格（可在 `scores` 中展示被截断候选的 `k_used`，但不允许它们成为 `out_best_k`；全部不合格时返回 `KNN_ERR_ARG`）。`out_best_k` 返回被选中的请求 K（对有资格候选等于有效 K）；并列规则建议“正确数高 → 有效 K 小 → 请求 K 小（或明确输入顺序）”。用整数 `correct` 比较。若坚持截断候选可被采用，请让报告/测试与任务书对齐，并在 CLI 输出中同时字段 `k_requested/k_used`。

### M-4 [Major] `KnnTrainSet` 假设连续训练行，但“全量特征矩阵 + split 元数据”的 CLI 路由与 `row_idx` 语义尚未定义

**位置：** `src_c/knn.h:18-25`（只有 `n_train` 与连续 `features`）、`src_c/common.h:25`（`row_idx` 无注释）、总 Plan 第 2.1 节（`features_*.bin` 仅声明 `n_samples/dim`，`samples_meta.csv` 才带 `split`）、第 4 节 CLI `--feat --meta`；当前 `knn.c:72` 把 `row_idx` 设为训练集内部行号。

**事实：**

- 接口只能表示从 `features` 指针开始连续 `n_train` 行，没有行索引数组、stride 或原始 `row_idx` 数组。
- 若 YB 的特征缓存是“一份全量矩阵 + split 在 meta 中”（总 Plan 2.1 未写按 split 拆文件），训练/验证/测试行通常交错；CHY 必须先按 split 压缩拷贝（特征 + labels + sample_id 指针/字符串）并建立映射。否则把全矩阵传给 n_train 会错行，甚至把验证/测试样本送进训练，造成选参/评测泄漏。
- 当前 `NeighborItem.row_idx` 是压缩后的训练行号（`knn.c:72`）；XDH 哈希表按 `sample_id` 查的是全量矩阵行号。这两个语义不同，JSON/CSV/审计需要明确取哪一个；`NeighborItem`/`knn.h` 未定义。
- 压缩拷贝的内存/时间属于预处理还是单次查询的 `extra_bytes`/计时也未定义；按总 Plan“训练向量库不计入”，应单列并排除在 `KnnResult.ops.extra_bytes` 之外，但必须写明。

**影响：** 这是 D3–D4 CLI 能否正确运行的关键接口缺口；若冻结后才发现，需要改 `KnnTrainSet` 或在多个 CLI 子命令里重复压缩；最坏情况是测试集混入训练。

**建议修法：** D2 与 CHY/XDH 确认数据形态后二选一并写进 `knn.h`：
1. **推荐（改动小）：** 明确“调用方按 split 压缩成连续数组；`row_idx` = 压缩后训练行号；原全量行号仅通过 `sample_id`/XDH 哈希查回”；在 data_io/CLI 提供一次性压缩与映射，建索引时间单列。
2. 若不能压缩，`KnnTrainSet` 增加如 `const uint32_t *row_indices`（或 stride/n_rows），knn 内部通过索引取行；同时定义输出 `row_idx` 是原始行还是训练行。
并把“train 只含训练 split、val 只含验证 split”作为接口使用前提写入注释。

### M-5 [Major] trace 机制已实现并有测试，但 S2 所需内部下沉路径不可观察；格式/精度/S2 口径尚未冻结

**位置：** `src_c/knn.h:50-58`、`docs/design/D2_LWF_interface_proposal.md:63, 93`、`src_c/max_heap.h`（无 trace 入口）、`src_c/knn.c:147-153, 198-210, 250-275`、`tests/test_knn_lwf.c:620-689`。

**事实：**

- 当前 trace 通过 `FILE *` 实现：sort 每个训练样本一行，heap 每个 push 后打印 `action` 与堆数组，最后 summary（start/nearest/votes/dist_sums/predicted）；trace on/off 的结果和 ops 一致，A–E 文本测试通过。**A2 所需的“逐步堆数组”已可用。**
- 但堆的内部下沉路径（选择了左/右孩子、比较/交换了哪些节点）仍不可从 `heap_push_or_replace` 返回值或日志获得；当前 heap trace 只有 push 后数组。S2 图若要求展示“D 替换 A 后与更差孩子 B 交换下沉”的内部步骤，当前日志不足。`tests/test_knn_lwf.c:622-624` 的 “S2 replace and sift-down” 断言实际只检查替换后的数组，并非下沉路径。
- 格式、字段、精度未冻结：当前 `%.6f` 对 A–E 足够，但报告的距离和/真实特征值可能需要更高精度；`FILE *` 的流选择（stdout/stderr/文件）、locale、是否应提供机器可读输出（CSV/JSON）未写。
- `test-ae` 若想通过 `knn_predict_one` 验证预测/票数（推荐），S2 又需要内部路径，需明确是否允许用另一种调试入口，或 S2 只基于 push 前后数组。

**影响：** D5 要求的 A2/S2 图与日志可能无法由真实生产路径生成；若 test_suite 自行复制下沉逻辑，报告图与生产代码可能不一致。

**建议修法：** 保留 `FILE *trace`，但冻结前定义：`NULL` 关闭；trace 不改变结果和 `OpsCounter`；稳定的前缀/字段/精度（建议至少 `%.9g`，或另给机器可读输出）；A2 用每步 action/堆数组，S2 若需内部下沉，增加一个不改变既有签名的可选入口（如 `heap_push_or_replace_traced(..., FILE*)` 或回调 hook），或在文档中明确“S2 只基于 push 前后数组”，测试名称与报告说法同步更正。`test-ae` 应通过 `knn_predict_one` 验证最终预测与票数，避免复制投票逻辑。

## 5. `src_c/knn.c` 专项审计结论

> 第 5 节按 lead 指定的重点单列：双后端一致性、投票/并列、K>n 截断、select-k、trace、OpsCounter/extra_bytes、参数与内存边界、与 `knn.h`/提案的一致性。行号对应第 1 节所列 `knn.c` 快照（SHA256 `A3A02C70A57F90CF...`）。

### 5.1 实现概览与构建状态

- `knn.c`（399 行）实现了：共享距离函数（37-46）、训练集校验（49-64）、逐样本邻记录（67-80）、递归归并排序（88-123）、full-sort 后端（126-164）、max-heap 后端（171-218）、投票（225-248）、trace summary（250-275）、`knn_predict_one`（277-319）、`knn_select_k`（321-399）。
- 结构上，两个后端都通过 `train_neighbor()` 计算同一个 double 距离，都复用 `neighbor_is_better()`；排序/导出后都从**同一份 best-to-worst 邻居数组**投票，所以正常输入下 votes/dist_sums 的累加顺序也一致（这是 `dist_sums` 逐 bit 一致的关键）。
- 当前 CMake 已将 `knn.c` 加入 `rose_engine` 源，并新增 `test_knn_lwf` 与两个 `m` 链接；`ctest` 本地 2/2 通过。源文件仍有未提交状态（第 1 节）；这不影响实现审计，但影响“可合入”的完整性。
- GCC 16.2.0 的严格警告/`-fanalyzer` 对 `knn.c` 无报告；`test_knn_lwf.c` 14 个测试函数通过。

### 5.2 双后端一致性（sort vs heap）

**已通过：**

- A–E K=3/K=1/E=1.5：两个后端预测、票数、距离和、近邻 row_idx/ID/label/dist 均一致（验证程序与 `tests/test_knn_lwf.c:117-241`）。
- 17×4 的 parity 数据、K=1,2,3,5,8,17,25、9 个查询：`outcome_equal`（预测/k_used/票数/dist_sums 逐 bit）+ `neighbors_equal`（ID、row_idx、label、dist 逐 bit）+ 排序性检查全部通过（`test_backend_parity_and_ops`，537-619 行）。这说明在距离键形成严格全序时，两个后端的实现一致。

**未通过/未证明：**

- **B-1 的环输入**：当前 `knn.c` 的 sort 与 heap 对 Z/M/A（0、4e-13、1.3e-12）K=2 返回不同邻居与票数（第 3 节实测）。这不是双后端各自实现的 bug，而是共享比较器的传递性缺陷；但 `test_knn_lwf.c` 的 parity 数据没有近等距链，因此测试全绿掩盖了它。**结论：正常数据下双后端一致，100% 等价保证不成立。**
- **重复 sample_id 的等价键：** 两行 `X`、等距 1.0、K=2 时 sort 返回 row0,row1，heap 返回 row1,row0；K=2 票数相同但邻居顺序不等，K 选择若跨等价类可能进一步影响 votes。任务书/真实数据保证唯一编号，但 header 未规定；见 M-2/m-2。
- 两个后端的 `OpsCounter` 本来就不应相同（sort O(n log n)、heap O(n log K)+K log K），不能把“ops 不同”当 bug；报告需按 M-1 的口径区分。

### 5.3 投票与并列裁决

- `vote_neighbors()`（225-248 行）在累加前再次检查 label 0..4；投票从 0 类向 4 类扫描，票数优先；票数相同用 `dist_sums[c] < dist_sums[best] - DIST_EPS`；仍并列保持更小类号。与总 Plan 及提案 §3 一致。
- 距离和累加的是**开方后的 `dist`**，不是平方和；A–E K=3 的 class1=3.0、class3=1.0，E=1.5 的 class0=1.5、class1=1.0、class3=1.0，测试逐项断言（142-148、234-237 行）。
- 测试覆盖：等距小 ID（`test_tie_smaller_id` 427 行）、等票距离和决定（463 行）、等票等距离和取小类号（500 行）。A–E K=3 和 K=1 的投票/预测均与任务书一致。**未发现投票逻辑缺陷。**
- 唯一相关保留：`DIST_EPS` 在“排序容差”（B-1）与“票数距离和容差”两处语义不同；若 B-1 改为精确排序，投票仍保留 EPS 是合理的（总 Plan 明确要求距离和差 > EPS）。

### 5.4 K>n_train 截断

- `knn_predict_one`：`k_used = (k < n_train) ? k : n_train`（293 行）；`out_capacity < k_used` 返回 ARG；测试覆盖 K=7/n=5（`test_k_truncation` 243-294 行）、单样本 K=3/n=1（296-345 行）、A–E K=9（本审计临时程序）。两个后端均返回 k_used=n_train、全部训练样本与正确预测。**单次预测的截断语义正确。**
- `knn_select_k` 也使用同样的 `k_used`；问题不在预测，而在“请求 K>n_train 的候选是否有资格被选为最优 K”，见 M-3。

### 5.5 select-k

**已通过：**

- 容量检查（`out_capacity < n_candidates` 返回 ARG）、null 检查、候选 0 检查、n_val==0、dim/n_train 校验；错误时释放内部数组；`out_scores` 填写正确。
- accuracy 用整数 `correct` 累积；并列时 `correct==best_correct && k_used < best_k_used` 才替换（390-394 行），即先取较小有效 K；A–E 的 `test_select_k_accuracy`（692 行）验证 K=1 为 1/2、K=3 为 2/2、选 3；`test_select_k_ties_and_truncation`（726 行）验证 K=3 与 K=1 都 1/1 时选 1。
- 只把 `val_features/val_labels` 传入；接口不提供测试集参数；CLI 层必须保证传入的是验证集（实现无法验证 split）。

**未决/缺陷：**

- **K>n_train 候选采用资格**：`{7,9}`、n_train=5 实测返回 `rc=0, best_k=5`；`tests/test_knn_lwf.c:797-810` 把 `{5,7}` 截断后选第一个固化。与任务书冲突，见 M-3。
- **`out_best_k` 是有效 K**：`*out_best_k = best_k_used`（397 行）；n_train 较小时与请求 K 不同，调用方无法还原；见 M-3。
- **`val_labels` 未校验范围**：不导致越界（只做相等比较），但越界标签会让 accuracy 无意义；建议校验。
- **失败时部分写入**：候选循环中若 `knn_predict_one` 返回错误，前面的 `out_scores` 已写、`out_best_k` 未写；header 应说明或先完成全部校验/临时缓冲后再提交输出。
- **性能/一致性：** 每个候选、每个验证样本都调用一次 `knn_predict_one`，每次都会 `validate_train_set`（O(n_train)）并重新计算全部距离；结果正确，但 select-k 的 O(n_val × n_candidates × n_train × dim) 与额外 O(n_train) 校验是预期的。若 bench 要单独报告，需说明这一开销；不是正确性缺陷。
- 没有 trace 参数（提案只要求 predict-one）；若 select-k 需要过程日志，当前接口不支持。

### 5.6 trace

- 当前实现：sort 后端在每个训练样本评估后打印 `[KNN][sort] step=... sample_id=... dist=... label=... action=eval`；heap 后端在每次 `heap_push_or_replace` 后打印 `action=insert/replace/discard` 与 push 后的堆数组；最后打印 `[KNN] summary ... nearest/votes/dist_sums/predicted`；不改变结果/ops（`tests/test_knn_lwf.c:620-689` 验证）。
- **A2 可用**：heap 的每步 action + 数组与 Plan 表可一一对应；A–E 的 trace 文本测试通过。
- **S2 不足**：内部 `sift_down` 选择哪个孩子、交换几次没有记录；`tests/test_knn_lwf.c:622-624` 名为 “S2 replace and sift-down”，实际只断言替换后的数组。需要按 M-5 决定增加可选 heap trace 入口，或明确 S2 只基于前后数组。
- **格式/精度未冻结**：`%.6f` 对 A–E 足够，但用于真实特征/报告可能不够；`FILE *` 的流选择、locale、机器可读输出未规定。
- `knn_predict_one` 在 `out_result` 清零后、校验失败时不打印 summary；trace 开/关的失败路径未定义。

### 5.7 OpsCounter 与 `extra_bytes`

- `dist_calcs`：两个后端都经 `train_neighbor()` 对每个训练样本加 1，A–E K=3 为 5；test 152/195/276 行断言。符合“每个训练样本真实距离”的口径；但与提案第 12 行“A–E 预计算不重复计数”的旧描述冲突（M-1）。
- `comparisons`：仅 `neighbor_is_better()` 内加 1；knn.c 不直接加。A–E K=3：heap 7（选择 6 + 导出 1）、sort 7；K=1：heap 4、sort 7。与代码一致，但测试只查 >0。
- `swaps_or_moves`：knn.c 对 `items[]` 填充、merge 的临时写入/回写、top-K 输出复制各计 1，另加 `heap_*` 内部计数；A–E K=3：sort 32、heap 11。定义未在 header/提案冻结（M-1）。
- `extra_bytes`：sort `2*n*sizeof(NeighborItem)`（A–E n=5 → 400）、heap `k_used*sizeof`（K=3 → 120）；实现已写；提案仍写“+递归栈”，且 `heap_init` 无 ops 参数、纯堆测试看不到该值；测试按 2n/k_used 断言但注明 provisional。需按 M-1 统一。
- **结论：** 计数实现没有发现漏记/重复记的明显错误（在已定义口径内，A–E 手算与实测一致）；但口径文档与报告尚未对账，且缺少黄金计数测试。

### 5.8 参数与内存边界

- 已实现且测试覆盖：null train/query/out_result/out_neighbors、null features/labels/sample_ids/entry、n_train=0、dim=0、label <0/≥5、K=0、未知 backend、out_capacity < k_used、候选 0、n_val=0、候选 null、scores 容量、select-k 各 null。
- 溢出检查：`n_train*dim`（56 行）、`n_val*dim`（348 行）、full sort 的 `2*n*sizeof(NeighborItem)`（134 行）、`max_used*sizeof(NeighborItem)`（358 行）、`heap_init` 容量溢出；`knn_select_k` 只在成功时写 `out_best_k`；`predict_full_sort`/`select_k` 失败路径释放内存。
- 当前实现的一个细节：`validate_train_set` 每次预测都执行 O(n_train)，包括 select-k 的每个候选每个验证样本；正确性无影响，性能上可接受，但应在文档中提醒或提供一次性验证接口（可选）。
- `sample_id`：`snprintf` 截断、未校验唯一性/长度（m-2）；`row_idx` 用 `(uint32_t)row`，n_train>UINT32_MAX 未校验（非现实规模）；features 非有限值（NaN/Inf）未校验（m-2）。
- 未发现内存泄漏/越界路径（静态审查）；**本机无法运行 ASan/UBSan**（缺少 libasan/libubsan），CI 的 sanitizer 覆盖留待真实 runner 验证。

### 5.9 与 `knn.h` / 提案的一致性

| 提案/header 条款 | 当前 `knn.c` | 结论 |
|---|---|---|
| 防泄漏：无 rel_path/查询真实标签参数 | 签名与实现均无 | 符合 |
| K==0、空训练集、dim==0 返回参数错误 | 已实现并测试 | 符合；header 未写（M-2） |
| K>n_train 截断、记录 k_used | predict_one 已实现并测试 | 符合；select-k 资格见 M-3 |
| double 累加、sqrt、固定列顺序 | 37-46 行 | 符合 |
| 投票：票数→同类距离和（EPS）→小类号 | 225-248 行 | 符合；测试覆盖 |
| sort 用手写归并、heap 用 MaxHeap、共用比较器/投票 | 88-218、225-248 行 | 结构符合；比较器 B-1 |
| 邻居顺序一致 | 17×4 数据通过；近等距环不一致 | **不满足 100%**（B-1） |
| trace 通过 FILE*，NULL 关闭，不影响结果 | 已实现并测试 | 机制符合；S2 粒度未满足（M-5） |
| `KnnResult` 字段/长度 | 已实现 | 符合 |
| `out_neighbors` 容量 ≥ min(k,n_train) | 已检查并测试 | 符合；header 仍需写清 |
| `extra_bytes`：堆 K*sizeof，排序 2n*sizeof + 递归栈 | 堆/排序值已写；栈不计 | 堆/排序数组一致；栈文字不一致（M-1） |
| A–E 预计算 dist、不重复计数 | 走 KNN 时 dist_calcs=5 | 提案旧文字不一致（M-1） |
| select-k 只在验证集、并列取小有效 K | 实现；`out_best_k`=有效 K；>n 候选仍参与 | 并列符合；>n/返回值见 M-3 |
| `KnnTrainSet` 行主序连续 | 实现假设如此；`row_idx`=训练行号 | 数据子集/映射未定义（M-4） |

### 5.10 `knn.c` 结论

- **实现质量：** 核心 KNN（距离、归并、堆、投票、K 截断、参数校验、trace、select-k 基本路径）已完成，结构清晰；在正常距离分布、唯一编号的数据上，A–E 与 17×4 后端一致性通过，未发现投票/截断/内存边界的实现错误。
- **不能验收的部分：** B-1 的近等距环可让两后端结果不一致；select-k 的 K>n 资格/`out_best_k` 与任务书冲突；`extra_bytes`/dist_calcs/ops 与提案文档未对齐；trace 不足以支撑 S2 内部步骤；接口契约（M-2）与数据子集/行号（M-4）未冻结。
- **建议：** 修复 B-1 并补 golden/对抗测试后，`knn.c` 可作为 D3 核心合入；select-k 与数据路由必须在 D2 冻结前定案。

## 6. Minor / Nit

### Minor

- **m-1 [Minor] `heap_export_sorted` 只有前置条件、没有运行时可校验的容量参数，错误信号含糊。** 位置：`src_c/max_heap.h:29-33`、`src_c/max_heap.c:101-121`。头文件要求 `out` 至少能放 `h->capacity` 项（实际只写 `h->size` 项），但签名没有 `out_capacity`；若 knn 层错误地只分配 `k_used` 或更小会写越界（当前 knn 用 `out_capacity>=k_used` 且实际缓冲 ≥k_used，安全）。`out==NULL` 且堆非空仅把 `out_n` 置 0，调用方无法区分“空堆”与“参数错误”；`out_n==NULL` 静默无操作；`out` 与堆缓冲区重叠会破坏“不修改原堆”，头文件未禁止。建议把容量/非别名作为显式前置条件写入，knn 层集中保证，并测试恰好容量与别名误用；若允许改签名，加 `out_capacity` 更稳妥。
- **m-2 [Minor] `sample_id` 长度/唯一性与非有限值未受保护。** `src_c/knn.c:74-75` 用 `snprintf` 复制到 24 字节数组，`validate_train_set`（49-64 行）只检查非空；两个长 ID 前 23 字符相同会被截成同一 ID。重复 ID/等距时 sort 与 heap 的近邻顺序实测不一致（K=2：sort `row0,row1`，heap `row1,row0`；票数相同但顺序不等）。`neighbor_is_better` 对 NaN 距离两个比较都为假、退回 ID；`dist_sums` 变 NaN。建议契约要求 sample_id 非空、唯一、长度 < `SAMPLE_ID_MAX`，features/dist 只含有限值，并在校验中拒绝；真实数据唯一但接口不应依赖默契。
- **m-3 [Minor] `DIST_EPS` 在 C 头文件与 JSON 配置中重复定义，代码不读取配置。** 位置：`src_c/common.h:10`、`configs/default.json:5`。当前两者均为 `1e-12`，但 `knn.h`/`max_heap.c` 只用编译期宏；若以后只改 JSON，程序行为不会同步。建议二选一：C 端从配置读取并传入（需改接口，D2 决定），或从配置删除/注释 `dist_eps`、由核对脚本断言两者一致。
- **m-4 [Minor] `knn_select_k` 未校验 `val_labels` 范围，错误路径可能部分写 `out_scores`。** `val_labels[i]` 越界不会越界访问（只做相等比较），但 accuracy 会无意义；若某候选的 `knn_predict_one` 返回错误，前面候选的 scores 已写、`out_best_k` 未写。建议先校验 val_labels（0..4），并在文档中说明失败时输出是否有效，或暂存后再一次性提交。
- **m-5 [Minor，集成/工具有限] Windows 本地 sanitizer 与测试入口未闭环，且当前 CMake/CI/新增源文件尚未提交。** `build.bat:22` 在 debug 下也 `-DENABLE_SANITIZERS=OFF`，`build.bat` 也不运行 ctest；CI Windows job 不使用 `build.bat`、不启用 sanitizer。当前 CMake+CI 已在 Ubuntu/Windows 运行测试，CI Ubuntu debug 也覆盖 sanitizer，这是当前最大的正面变化；但本机 w64devkit 无 `libasan/libubsan`，`ENABLE_SANITIZERS=ON` 链接失败（第 9 节），本地 Windows 无法复现 sanitizer 结果。另：`CMakeLists.txt`/`ci.yml` 为已修改未提交、`knn.c`/`test_knn_lwf.c` 为未跟踪，合入前必须提交；`main.c` 仍未接 CLI 路由。建议在 README/构建说明中写明“sanitizer 在 Ubuntu CI/支持的工具链运行”，并考虑让 `build.bat --debug` 执行 ctest 或输出明确提示。

### Nit

- **n-1 [Nit] 测试名称/注释有误导：** `tests/test_max_heap_lwf.c:149` 的“K>n keeps all five items”实际是 K==n（K=5、5 个样本）；第 53 行“epsilon ties use id”用例是 A(1.0) 对 C(1.0+5e-13)，距离和 ID 都偏向 A，无法区分是否真的走了容差回退。`tests/test_knn_lwf.c` 多处 `extra_bytes` 断言标着 `(provisional)`，说明冻结口径尚未回写；这些应在新口径定稿后更新。
- **n-2 [Nit] 小型可读性/健壮性细节：** `max_heap.c:1` 的 `<stdint.h>` 未使用；`tests/test_max_heap_lwf.c:26` 的 `out[16]` 是固定容量，未来 K>16 会静默超出；`max_heap.h:31` 说至少 capacity 项而实际只写 size 项，建议写完整“最小 out 容量为 capacity、实际写入 size 项”；`trace` 的 `%.6f` 精度建议统一说明。
- **n-3 [Nit] D2 提案与当前实现/评审计数不一致：** 提案 §5 现列 4 条编号（第 4 条合并两个计数口径），与组长所称“五个待确认问题”计数不一致；提案第 12/15 行关于 A–E 预计算与递归栈的文字与当前 `knn.c` 不同（M-1）。建议同步更新提案，否则评审记录与代码/测试会继续出现“以哪个为准”的歧义。

## 7. 测试缺口（单列）

当前本地测试状态：`ctest` 2/2 通过；`tests/test_knn_lwf.c` 的 14 个测试函数全部通过（A–E K=3/K=1/E=1.5、K 截断、单元素、非法参数、等距小 ID、等票距离和/类号、17×4 双后端 parity、trace on/off、select-k accuracy/tie/非法参数）。以下是**仍然缺失或未验证**的部分，不重复已覆盖项：

| 缺口 | 严重性关联 | 建议用例 |
|---|---|---|
| 近等距环（B-1） | Blocker | 用第 3 节的 Z/M/A 数据跑两后端，断言邻居/票数/预测一致；加入 `diff==DIST_EPS` 边界 |
| 重复 sample_id / 等价键 | M-2、m-2 | 两行同 ID 等距、K=1/K=2，断言后端顺序一致；或明确拒绝重复 ID 的测试 |
| 比较器无效用例方向 | B-1、n-1 | 距离更小但 ID 更大且差在 EPS 内（当前 `test_comparator` 的 A/C 用例两种规则同向，无法验证回退） |
| A–E 精确 ops 黄金值 | M-1 | 固定两后端的 comparisons/swaps_or_moves/dist_calcs/extra_bytes，断言精确数而非 >0；把 A–E K=3/K=1/E=1.5 与 K>n 都列入 |
| 导出不改堆的完整字段 | m-1 | 导出前后逐元素比较 sample_id/row_idx/label_id/dist；用恰好 k_used 的缓冲区；别名误用应属非法或明确拒绝 |
| select-k 采用资格与返回值 | M-3 | n_train=5 的候选 {7,9}、{5,7}、{9,3,1}：明确期望 `out_best_k`、是否允许 >n；候选全部 >n；val_labels 越界 |
| select-k 失败时的部分输出 | m-4 | OOM/非法参数中途失败时断言 out_scores/out_best_k 不被使用（或明确约定） |
| trace 内部下沉路径/S2 | M-5 | 若 S2 要求内部步骤，为 heap 增加 traced 入口并测试每层比较/交换；否则改测试名并明确 A2-only |
| 真实 512/18 维、全测试集 verify-equiv | M-4、D7 | 用真实特征/划分跑 100% 一致；包括重复/同源样本；输出 ops/时间/额外空间 |
| `knn_select_k` 不读测试集 | M-3 | 仅靠接口无法证明；CLI/integration 测试需验证传入的是 val split；报告写明审计边界 |
| `main.c` CLI 路由/`test_suite.c` | D3–D4 | 目前 `main.c` 仍为 scaffold；test-ae/verify-equiv/select-k/predict-*/bench 无 CLI 测试 |
| sanitizer 实际运行 | M-2/m-5 | 本机无可用的 ASan/UBSan 运行时；CI 的 Ubuntu debug 已配置 ctest，需在真实 runner 上确认 2/2 通过 |
| `build.bat` | m-5 | 当前 CI 不调用 `build.bat`；Windows 本地 `--debug` 无 sanitizer/无 ctest；若有条件应补一次 Windows/ MinGW 构建测试 |

**结论：** 测试较上轮快照大幅补齐；A–E、K 截断、投票并列、非法参数、trace、select-k 主路径均有本地通过证据。但 **B-1 的等价性风险没有任何测试覆盖**，且 select-k 的 K>n 采用资格是以测试形式固化的未决决策，必须在 D2 定稿前处理。

## 8. 对 D2 五个待确认问题的建议

> 说明：提案 §5 目前列了 4 条编号，其中第 4 条把 `swaps_or_moves` 与 `extra_bytes` 合并。以下按五个问题回答：1) `knn.h` 冻结；2) select-k 并列；3) trace；4) `swaps_or_moves`；5) `extra_bytes`。`K>n_train` 是提案 §3 处理规则 1 的未决点，并入第 1、2 条；建议另立一条。

### Q1. 是否按提案冻结 `KnnTrainSet / KnnResult / KnnKScore` 与两个函数签名？

**建议：有条件冻结，不在现状直接宣布冻结。** 当前 `knn.c` 已证明这些结构/签名足以支撑 A–E、select-k、trace；但冻结前至少要把 M-2/M-3/M-4 的契约写进 `knn.h`，并与实现核对：

- 明确各函数的前置条件、错误码触发条件、`out_result`/`out_neighbors` 是否可空、`out_capacity` 不足行为、失败时输出是否清零/不得使用、输出条数 = `out_result->k_used`。
- 明确 labels 在 0..4、sample_ids 非空/唯一/长度 < `SAMPLE_ID_MAX`、features 有限、距离用 double 与固定列顺序；当前实现部分已做，header 未写。
- 明确 `KnnTrainSet` 的行选择语义（M-4）：调用方按 split 压缩，还是接口支持行索引；若后者，必须在冻结前改结构体。
- 明确 `knn_predict_one` 的 K>n_train 截断（保留 k_used），以及 `select-k` 对 >n_train 候选的采用资格（Q2）。
- 明确所有权/生命周期：所有指针为借用；输出缓冲区由调用方提供；`FILE *trace` 由调用方关闭。
- 防泄漏部分已合格：不要增加 `rel_path`/查询真实标签参数，也不要把 `SampleRecord` 引入 `KnnTrainSet`。

满足以上后，函数签名和结构体本身可以冻结；`common.h` 既有字段无需改。若采纳 M-4 方案 2（行索引），`KnnTrainSet` 需在冻结前加字段。

### Q2. select-k 并列规则

**建议：同意“验证集正确数最高；仍并列取有效 K 更小者”，并补齐以下决定。**

- 当前实现已经按有效 K 更小者并列，且用整数 `correct` 比较（390-394 行）；这一点建议保留并写入 header。
- 有效 K 相同（K>n_train 截断后可能出现）时，当前保留输入顺序第一个；测试 `tests/test_knn_lwf.c:797-810` 已固化。建议在契约中明确“输入顺序”作为最终 tie-break，或改为“请求 K 更小者”并同时改测试。
- 对 `k_requested > n_train` 的候选：任务书要求只采用不超过 n_train 的 K。**建议 `select-k` 不把这些候选视为有资格**（scores 中可展示 `k_requested/k_used`，但 `out_best_k` 不得指向它们；全部不合格返回 `KNN_ERR_ARG`）。若组决定保留截断后参与，必须明确报告，并把“采用 K=5（请求 9）”与任务书解释清楚；当前实现返回 `best_k=5`，会丢失请求值。
- 所有候选 `total` 相同；避免用 `accuracy` double 相等；`val_labels` 先校验 0..4；候选重复/0 的规则要写明。
- 候选列表 1,3,5,7,9 中至少 1,3,5 必须纳入报告；7,9 作为扩展时也要遵守 K≤n_train 的采用限制。

### Q3. trace 通过 `FILE *` 传入是否满足 CHY 的 CLI/JSON 需求？

**建议：机制接受，A2 已基本满足，S2 还需定口径。**

- `FILE *trace` 由调用方选流（stderr/独立文件），不默认写 stdout；`NULL` 关闭；trace 不应改变结果/ops。当前实现与测试已证明这一点。
- 格式/精度建议冻结：start、每步 `sample_id/dist/label/action`、heap 每步数组、summary（k_requested/k_used/nearest/votes/dist_sums/predicted）；精度建议至少 `%.9g` 或另给 CSV/JSON；注意 locale。
- A2 用当前 heap 日志足够；S2 需要内部下沉路径，当前没有。二选一：(a) 给 `max_heap` 增加不改变既有签名的可选 trace 入口；(b) 明确 S2 只基于 push 前后堆数组，不声称逐步内部交换。`tests/test_knn_lwf.c:622-624` 的 “S2 replace and sift-down” 名称应改，避免报告图与真实证据不符。
- `test-ae` 应通过 `knn_predict_one` 验证最终预测/票数（当前实现已支持），不要为 trace 复制投票逻辑；若另行使用 heap 直接演示，需交叉核对结果。

### Q4. `swaps_or_moves` 的计数口径

**建议：同意“一次交换算 1、一次元素拷贝算 1”，并把 `heap_swap` 的“一次交换”明确为 1 次而不是 3 次赋值，统一导出计入范围。**

- 当前 `heap_swap` 做 3 次 `NeighborItem` 赋值但只 `count_move` 一次（`max_heap.c:8-17`）；`knn.c:18-20` 已按此实现。请在 `common.h`/`knn.h` 写死：`swaps_or_moves = heap_swap() 调用次数 + 直接元素赋值次数`；归并的 tmp 写入/回写各 1；不按字节/字段拆。
- `KnnResult.ops` 是否包含 `heap_export_sorted` 的复制+heapsort 交换，当前实现是包含；必须写入契约。建议包含，因为预测结果需要排序后的近邻，且这样不依赖调用方是否只要结果，bench 才可复现。
- 报告 A–E 的精确值（本审计实测，见第 9 节）：K=3 E=2.0 纯堆选择 6/5，含导出 7/11；sort 7/32；K=1 heap 4/4、sort 7/30；K=9 heap 11/18、sort 7/34；E=1.5 heap 9/12、sort 6/32。把这些作为黄金计数写进测试，而不是只查 >0。
- `comparisons` 只统计 `neighbor_is_better()` 调用；`dist_calcs` 每评估一个训练样本加 1（不因满堆/丢弃少计）。当前实现符合，建议在 `common.h` 注释中逐项确认。

### Q5. `extra_bytes` 的口径及是否计入调用方输出缓冲区

**建议：不计调用方输出、训练矩阵、查询向量和递归栈；只计本次调用内部 `malloc` 的字节。采用当前 `knn.c` 的公式，并修订提案文字。**

- 当前实现：heap = `k_used*sizeof(NeighborItem)`；sort = `2*n_train*sizeof(NeighborItem)`（items+tmp）；A–E K=3 为 120 / 400 字节（`sizeof(NeighborItem)=40`）；K=1 为 40 / 400；K=9（k_used=5）为 200 / 400。调用方 `out_neighbors`/`KnnTrainSet`/query 不计。
- 提案第 15 行的“加递归栈”与整数 `extra_bytes` 不可对账；当前 `knn.c:23-24` 明确不计栈。请二选一并同步：把归并改为迭代（真正无递归栈），或正式写“仅算 malloc 字节，递归栈 O(log n) 在报告文字另述”。当前实现是后者。
- `heap_init` 没有 `OpsCounter` 参数；纯堆层无法写这 120 字节，实际由 knn 层在 `heap_init` 成功后设置。该责任方需写进 `knn.h`/提案，否则纯堆测试显示 0 与提案矛盾。
- 失败调用建议 `extra_bytes` 清零（当前 `knn_predict_one` 先 `memset(out_result)`）；trace 开关不应改变它；测试用精确值断言。当前测试已对 A–E 断言 `extra_bytes`，但标着 provisional，请在冻结后去掉。

## 9. 复现命令与输出摘要（临时目录，可删除）

临时目录：`$T = "$env:TEMP/lwf_audit"`（本审计中为 `C:/Users/18364/AppData/Local/Temp/lwf_audit`）。以下命令在仓库根目录执行，未写入仓库源码。

```powershell
# 1) 当前树的标准构建 + CTest（本机因 Ninja 中文路径问题，最终用源 8.3 短路径构建；源码未改）
cmake -S "C:/Users/18364/Desktop/实践周/DATAST~1" -B "$T/build-short" -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build "$T/build-short"
ctest --test-dir "$T/build-short" --output-on-failure
# -> 100% tests passed out of 2: max_heap_lwf, knn_lwf

# 2) 带 sanitizer 的构建（本机 w64devkit 缺 libasan/libubsan；CI Ubuntu 才有）
cmake -S . -B "$T/build-dbg2" -G Ninja -DCMAKE_BUILD_TYPE=Debug -DENABLE_SANITIZERS=ON
cmake --build "$T/build-dbg2"
# -> C:/w64devkit/bin/ld.exe: cannot find -lasan / -lubsan
#    CMakeLists 已对 rose_engine、test_max_heap_lwf、test_knn_lwf 加 -fsanitize；build.ninja 可见

# 3) A–E 堆逐步计数 + knn 两后端端到端（临时程序）
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/trace_ae.c" src_c/max_heap.c -o "$T/trace_ae.exe"
& "$T/trace_ae.exe"
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/test_knn_wip.c" src_c/knn.c src_c/max_heap.c -o "$T/test_knn_wip.exe" -lm
& "$T/test_knn_wip.exe"

# 4) 比较器非传递 / 双后端不一致复现
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/nontransitive.c" src_c/max_heap.c -o "$T/nontransitive.exe"
& "$T/nontransitive.exe"

# 5) 重复 sample_id 的顺序一致性探针
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/test_knn_dup.c" src_c/knn.c src_c/max_heap.c -o "$T/test_knn_dup.exe" -lm
& "$T/test_knn_dup.exe"

# 6) 堆差分 fuzz（20,000 组，0 失败）
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/fuzz_heap.c" src_c/max_heap.c -o "$T/fuzz_heap.exe"
& "$T/fuzz_heap.exe"
```

关键输出摘录：

- CTest：`1/2 max_heap_lwf Passed`、`2/2 knn_lwf Passed`。
- A–E 纯堆：K=3 E=2.0 选择 6 比较/5 移动、导出 1/6，合计 7/11；E=1.5 合计 9/12；K=1 合计 4/4；K=5 合计 11/18；`dist_calcs=0`、`extra_bytes=0`。
- knn A–E K=3：sort/heap 预测 1，票数 `[0,2,0,1,0]`，距离和 `[0,3,0,1,0]`；K=1 预测 3；E=1.5 预测 1；K=9 截断 5；K=0/容量不足/空训练集/dim=0/label=5 返回 -1。
- 非传递：三元素环；6 种输入顺序中 3 种堆/归并 top-2 不一致（第 3 节）。
- 当前 knn 环输入：sort 返回 `Z,A`（票数 `[2,0,0,0,0]`），heap 返回 `M,Z`（票数 `[1,1,0,0,0]`）。
- 重复 ID K=2：sort `X(row0,c0), X(row1,c1)`，heap `X(row1,c1), X(row0,c0)`。
- `test_knn_lwf` 的 14 个测试函数通过；CMake 构建无警告；`-fanalyzer` 无报告。

## 10. 局限与未审计项

- **ASan/UBSan 未在本机实际运行**：w64devkit 缺 `libasan/libubsan`；当前 CI 已配置 Ubuntu debug ctest（带 sanitizer），但本次无法触发 GitHub Actions 实际执行。
- 未在 Ubuntu、MSVC 或真实 512/18 维数据上运行；A–E、17×4 parity 都是小规模合成数据。
- 没有真实全量 `verify-equiv` 运行证据，因为 `test_suite.c` / `verify-equiv` / CLI 尚未实现；`main.c` 仍是 D1 scaffold（除 `--version/--help` 外全部返回 1）。D3–D4 的 `test-ae`、`predict-*`、`bench` 也没有 CLI 级测试。
- 当前 `CMakeLists.txt`、`.github/workflows/ci.yml` 为未提交修改，`src_c/knn.c`、`tests/test_knn_lwf.c` 为未跟踪；本报告对当前快照负责，合入前需提交并重新跑 CI。
- 未审计 XDH/HJC 模块（`hash_table`、`data_io`、`label_map`、`confusion_matrix` 等）——本分支上也不存在；`KnnTrainSet` 与 XDH 哈希/数据 IO 的对接只能从接口层判断（M-4）。
- 未检查 `docs/figures/`、`docs/process_logs/LWF_P1-D2.md` 的内容；它们不是本次代码审计范围。
- 未运行 MSVC `/W4`；本机 GCC 16.2.0 在严格警告下无告警。

## 11. 总体结论

- **D2 门禁：不通过（Request changes）。** 核心实现与测试已明显补强，但 Blocking 比较器问题仍未解决，且 D2 冻结前必须定下的 select-k K>n 采用资格、接口契约、训练/验证子集语义、trace S2 口径都还没有正式写死。
- **允许冻结的部分：** 大根堆结构体与函数签名、`common.h` 既有字段、`KnnTrainSet/KnnResult/KnnKScore` 及两个函数签名本身；但冻结文档必须同步 B-1 的比较器语义与 M-1 的计数口径，不能把当前 D2 提案原文当作冻结后的验收依据。
- **必须完成（按优先级）：**
  1. **B-1：** 组内决定比较器（推荐严格全序 + `DIST_EPS` 只用于票数距离和），修 `neighbor_is_better`/提案/测试；加入 Z/M/A 环回归；之后重跑两后端 parity。
  2. **M-3：** 明确 select-k 对 `k_requested > n_train` 的资格与 `out_best_k` 语义；按任务书“只采用不超过 n_train 的 K”收紧当前实现/测试，或取得明确的组内变更决定并写进报告。
  3. **M-2/M-4：** 把接口契约与数据子集/`row_idx` 语义写进 `knn.h`，与 CHY/XDH 确认压缩/映射；必要时在冻结前调整 `KnnTrainSet`。
  4. **M-1：** 统一定义 `extra_bytes`、`swaps_or_moves`、导出是否计入、A–E 的 `dist_calcs`；更新提案与 provisional 注释，补 A–E 黄金计数测试。
  5. **M-5：** 明确 trace 格式/精度与 S2 内部下沉的取证方式，避免报告图与生产日志脱节。
  6. 提交当前 `knn.c`、两份测试、CMake 与 CI 改动，实际触发 GitHub Actions 双平台 CI，确认 Ubuntu sanitizer 的 2/2 与 Windows 的 2/2 通过；补 `main.c` CLI 路由与 `test_suite.c` 后再做 D4 验收。
- **合入建议：** 不要以当前未修复 B-1 的状态把 `feat/lwf-heap-knn` 合入 `main` 作为 D2 完成态。修复 B-1 并处理 M-1..M-5 后，堆与 KNN 核心可合入；D3–D4 的 CLI/测试套件完成并实际跑通后，才可声明“核心与 CLI 跑通”。
- **若直接合入的现实风险：** ① 真实数据出现近等距样本时 `verify-equiv` 不满足 100%，A–E 与 17×4 parity 测试仍会绿；② select-k 在小训练集上把请求 7/9 截断成 5 并当作采用 K；③ 报告中的比较次数/额外空间与提案、测试对不上；④ trace 无法支撑 S2 声称的逐步下沉证据。
