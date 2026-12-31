# D2 复审报告 · LWF 修复复核（B-1 / 黄金 ops / select-k / S2 trace / 契约）

| 项 | 内容 |
|---|---|
| 审计员 | code-auditor（独立只读） |
| 复审对象 | 分支 `feat/lwf-heap-knn`，HEAD `40a5707`；当前工作区快照（lead 已交付 `src_c/knn.c`、`tests/test_knn_lwf.c`，并修改 `max_heap.h/.c`、`knn.h`、`test_max_heap_lwf.c`、`CMakeLists.txt`、`.github/workflows/ci.yml`、D2 提案） |
| 复审日期 | 2026-12-29 |
| 权威记录 | GitHub `main`：`configs/default.json` 的 `k_candidates=[1,3,5]`、`selection_rule=max_val_accuracy_then_larger_k`；`README.md` 明示“并列取较大 K”；`docs/CONTRACTS_CHY.md` 定义 `s2_trace.json` schema（main blob 见第 5 节） |
| 复审依据 | 上一轮报告 `docs/reviews/D2_code_audit_LWF.md` 与 lead 定案（select-k 并列改取较大有效 K；main 为准；本地特性分支待同步） |
| 方法 | 逐行阅读最新源码；短路径重新配置/构建；CTest；严格警告与 `-fanalyzer`；临时独立探针复现 B-1、A–E、select-k 与重复 ID 行为 |
| 约束 | 未修改源码、未 commit/push；本报告是本次唯一新增文件 |

## 0. 结论

- **代码级复审结论：通过。Blocker 0、Major 0、Minor 2、Nit 1。** 上一轮的 Blocker（B-1 非传递比较器）与 Major（OpsCounter 口径、`knn.h` 契约、select-k 资格、数据子集语义、S2 trace）均已按定案落地；A–E、黄金 ops、双后端一致性、投票、K>n、无合格候选、S2 trace on/off、ID/val_labels 校验都有测试并本地通过。
- **D2 冻结：可以冻结。** `max_heap.h` 的精确全序契约、`heap_push_or_replace_traced`、`knn.h` 的完整契约、提案的 D1–D6 决议与当前实现一致；本次在 `main` 为准的 select-k 较大有效 K 规则下复核通过。
- **D2 合入：可以有条件合入（核心）。** 合入前需提交当前工作区改动、触发 CI 并确认 Ubuntu（含 ASan/UBSan）与 Windows 的 CTest 2/2；本地特性分支落后于 main 的 `configs/default.json`/`README.md` 不在本分支手工覆盖，按 main 为准，rebase/同步后再合；CHY 的 CLI/menu 与 `s2_trace.json` 契约需随 rebase 接入（独立集成遗留项，见第 5 节）。
- **本地构建/测试：** GCC 16.2.0、CMake+Ninja 构建零警告；`ctest` **2/2 通过**（`max_heap_lwf`、`knn_lwf`）；两个测试二进制直接运行均 `all checks passed`；严格警告与 `-fanalyzer` 无报告。**ASan/UBSan 未在本机实际运行**（w64devkit 缺 `libasan/libubsan`；CI 的 Ubuntu debug job 已配置带 sanitizer 的 ctest）。
- **结论边界：** 本次复审的是 LWF 的 D2 核心与接口；本地 `main.c` 仍是 D1 scaffold，没有 CHY 的 CLI 路由和本地 `s2_trace.json` 契约；D3–D4 的完整核心+CLI 验收仍需 rebase 后另行验证。

## 1. 当前快照与验证环境

- 当前工作区：`HEAD=40a5707`；未提交改动包括 `M .github/workflows/ci.yml`、`M CMakeLists.txt`、`M docs/design/D2_LWF_interface_proposal.md`、`M src_c/knn.h`、`M src_c/max_heap.c`、`M src_c/max_heap.h`、`M tests/test_max_heap_lwf.c`；未跟踪 `src_c/knn.c`、`tests/test_knn_lwf.c`、`docs/analysis/`、`docs/figures/`、`docs/process_logs/LWF_P1-D2.md`、`docs/reviews/`。
- 关键文件/快照（SHA256）：
  - `src_c/max_heap.h` `C7372832F2F2E725…`
  - `src_c/max_heap.c` `DCD0A59D51D47243…`
  - `src_c/knn.h` `BF4D23AFD2A86A28…`
  - `src_c/knn.c` `190E87B32B4AB64C…`
  - `tests/test_max_heap_lwf.c` `64FDA207AEDEC1F4…`
  - `tests/test_knn_lwf.c` `E1C64BCA598C9B55…`
  - `docs/design/D2_LWF_interface_proposal.md` `E068AA03E7435711…`
  - `configs/default.json` `92EB3519095730E9…`（落后于 main，见第 5 节）；`README.md` `C31D00743EFAE3D0…`（落后于 main）
- 最终构建方式：由于本机 Ninja 对含中文源路径的 ANSI 路径问题，使用源路径的 8.3 短路径 `C:/Users/18364/Desktop/实践周/DATAST~1` 重新 configure/build；源码未改。构建命令与结果见第 4 节。
- 本地 w64devkit 的 GCC 为 16.2.0；`-DENABLE_SANITIZERS=ON` 在链接阶段因缺 `-lasan`/`-lubsan` 失败，故 sanitizer 只核对到 CMake/CI 配置层。

## 2. 逐项复核结果

### 2.1 B-1：精确全序与 Z/M/A 环回归 — 通过

- `src_c/max_heap.c:36-41` 的 `neighbor_is_better` 已改为精确比较：`a->dist < b->dist` 为优、`a->dist > b->dist` 为劣；只有 double 完全相等才 `strcmp(sample_id) < 0`。`DIST_EPS` 不再出现在比较器/堆/排序路径中；仅保留在 `knn.c:253` 的投票距离和并列判定。
- `max_heap.h:22-33` 明确这是严格全序，并要求 `sample_id` NUL 结尾且在训练行内唯一；`knn.h:61-65` 与提案第 5、19 行同步说明。
- **原环输入复测（独立临时探针，调用当前 `max_heap.c`）：** `Z@0`、`M@4e-13`、`A@1.3e-12` 现在 `better(Z,A)=1`、`better(A,M)=0`、`better(M,Z)=0`，不再成环；6 种输入顺序下 heap 与同比较器归并排序的 top-2 都是 `Z,M`。
- **当前 knn 两后端复测：** 同一 3 样本环输入、K=2 时 sort 与 heap 都返回 `Z,M`、预测 0、票数 `[1,1,0,0,0]`、距离和 `[0,4e-13,0,0,0]`；两侧完全一致。注意票数 1:1 时距离和差 4e-13 ≤ `DIST_EPS`，按投票规则取小类号 0，这与旧环失败无关，属于预期的投票容差。
- **回归测试：** `tests/test_max_heap_lwf.c:75-122` 覆盖精确比较、旧 EPS 带反向用例、环的三条边与无环反向边；`:317-353` 对 6 种顺序、K=1/2 验证 `Z,M`；`tests/test_knn_lwf.c:704-768` 对两个后端、6 种顺序、K=1/2 验证一致/排序/预测。CTest 通过。
- **堆实现差分回归：** 临时 fuzz 20,000 组随机数据（含等距，与 `qsort` 同比较器对拍）0 失败；说明精确全序下堆算法本身仍正确。

### 2.2 A–E 与黄金 ops — 与旧值一致

独立临时程序与 `tests/test_knn_lwf.c` 的黄金断言一致：

| 场景 | heap comparisons/moves | heap extra_bytes | sort comparisons/moves | sort extra_bytes | dist_calcs | 近邻/预测 |
|---|---|---|---|---|---|---|
| A–E K=3（E=2.0） | 7 / 11 | 120 | 7 / 32 | 400 | 5 | C,D,B；票数 class1=2、class3=1；预测 1 |
| A–E K=1 | 4 / 4 | 40 | 7 / 30 | 400 | 5 | C；预测 3 |
| E=1.5 K=3 | 9 / 12 | 120 | 6 / 32 | 400 | 5 | C,D,E；三类各 1 票；预测 1 |
| E=1.5 K=1 | 4 / 4 | 40 | 6 / 30 | 400 | 5 | C；预测 3 |
| K=7>n_train（n=5） | 11 / 18 | 200 | 7 / 34 | 400 | 5 | k_used=5；C,D,B,E,A；预测 1 |

- 纯堆选择/导出拆分为：K=3 E=2.0 选择 6/5 + 导出 1/6 = 7/11；E=1.5 9/12；K=1 4/4；K=5 11/18；与上一轮冻结的旧值完全一致。
- `dist_calcs` 经 `knn_predict_one` 为 5；纯堆单测为 0。`extra_bytes` 与提案第 16/65-70 行一致（sort `2*n*sizeof`，heap `k_used*sizeof`，不含递归栈/调用方缓冲）。
- 测试：`test_max_heap_lwf.c:270-314` 的 `test_ae_golden_ops`、`test_knn_lwf.c:117-288` 的 A–E K=3/K=1/E=1.5/K=1 全部精确断言；CTest 通过。

### 2.3 select-k：资格、较大有效 K、out_best_k、无合格候选 — 通过（按 main 定案）

- `knn.c:386` 仅 `k_requested <= n_train` 的候选 `eligible`；不满足者仍计算并填 `KnnKScore`（`k_used=min(K,n_train)`），但不进入采用比较（404-421 行）。
- 采用规则：`correct` 最大；并列时 `k_used > best_k_used`（较大有效 K）；有效 K 相同保留输入顺序（`knn.c:414-421`）。`out_best_k = best_requested`（425 行）；对有资格候选，请求 K 等于有效 K。
- 无合格候选：循环仍填完所有 `out_scores`，`found_best` 为 0 时 `knn.c:424` 返回 `KNN_ERR_ARG`，且不写 `out_best_k`；`knn.h:182-183`、`191-198` 与提案第 56-58 行一致。
- **独立探针：** 训练集 n=5、候选 `{3,1,5,9}`（同训练集作验证的 API 用例）→ `rc=0, best=3`（K=3 与 K=1 都 5/5，取较大有效 K=3）；候选 `{7,9}` → `rc=-1`，`out_best_k` 保持调用前值（没有写入）。这验证了“较大 K”新定案与无合格候选语义。
- **测试：** `tests/test_knn_lwf.c:976-1008` 验证最高正确数；`:1010-1142` 验证 `{3,1}` 并列取 3、`{9,3,1}` 中不合格 K=9 不被采用、合格 K=3 胜出、`{5,7}` 中 K=7 因 >n 不合格、`{9,1}` 中不合格 K=9 即使精度更高也不采用、`{6,9}` 无合格候选返回 ARG 且 out_best_k 未写；`:1144-1245` 验证非法 val_labels、容量、候选 0 等。CTest 通过。
- 该规则与 GitHub main 的 `configs/default.json`（`selection_rule=max_val_accuracy_then_larger_k`、`k_candidates=[1,3,5]`）及 README“并列取较大 K”一致；**本地分支的 config/README 仍是旧版**，按 lead 指示不手工覆盖，列入第 5 节集成遗留项。

### 2.4 `knn.h` 契约与实现一致性 — 通过（仅一处提案措辞偏宽）

| 契约项 | 实现复核 |
|---|---|
| `KnnTrainSet` 前置条件/所有权 | `knn.h:18-51`；实现检查空指针、n_train/dim、溢出、labels 0..4、`sample_ids[i]` 非空/长度、`n_train<=UINT32_MAX`（`knn.c:52-69`）；features 有限、ID 唯一、输出不重叠为调用方前置条件，与注释一致 |
| `knn_predict_one` 必填参数/容量/计数 | 代码检查 train/query/out_result/out_neighbors、backend、k、out_capacity；成功时 k_used=min(k,n_train)（`knn.c:295-306`）；输出条数 = k_used；`out_result` 成功全量填充（`knn.c:308-330`） |
| 错误语义 | 任何错误且 out_result 非空时先清零（`knn.c:295-296`）；未成功不写 `*out_result`；out_neighbors/trace 在错误时按注释不保证 |
| 距离/排序/投票 | 共用 `euclidean_distance`、`neighbor_is_better`、`vote_neighbors`；精确近邻排序 + `DIST_EPS` 仅投票距离和（`knn.c:40-49, 93-128, 236-259`） |
| `select-k` 契约 | 资格、较大有效 K、输入顺序 tie、out_best_k 请求 K、无合格候选 ARG 且不写 best、val_labels 校验；与 `knn.h:156-205` 逐条一致 |
| trace 契约 | `FILE*`、NULL 关闭、不关闭/flush、格式/精度 `%.9g`、不改变结果/ops；`knn.c:152-158, 192-222, 261-286, 328` |
| `extra_bytes`/ops | 与 `knn.h:123-134`、提案第 13-17 行一致 |

- **一处文档措辞（Minor）：** 提案 §3 第 49 行写“B-1 修复后对任意有限输入成立”，但唯一 sample_id 与有限特征是 `knn.h` 的调用方前置条件。当前实现不校验重复 ID/NaN；重复 ID 的等距记录在 K=2 时仍会出现 sort `row0,row1` / heap `row1,row0` 的邻居顺序差异（实测），但这是调用方违反明文前置条件，不是当前契约内的失败。建议把提案该句改为“满足 `knn.h` 契约（唯一 ID、有限值）的输入”。

### 2.5 S2 内部 trace 与 trace on/off — 通过

- `max_heap.h:60-77` 声明 `heap_push_or_replace_traced`：仅 `trace != NULL` 且满堆替换时输出内部下沉事件；插入/丢弃/上浮静默；trace 不改变堆、返回值或 `OpsCounter`。`max_heap.c:140-169` 实现；`heap_push_or_replace` 直接委托 `_traced(..., NULL)`，不存在第二套逻辑。
- `sift_down`（`max_heap.c:60-114`）在 trace 非空时输出 `replace_root`、`choose_worst_child`（含左右孩子与更差者）、`swap`、`stop`（`no_children`/`not_better_than_worst`）；trace 分支不额外调用 `neighbor_is_better` 或 `count_move`。
- **测试：** `tests/test_max_heap_lwf.c:355-564` 验证 `_traced(NULL)` 与普通入口的返回值/ops/堆数组/导出完全一致；D 替换的 4 个事件（根替换、选更差孩子 B、交换、叶子停止）与 E=1.5 无交换 3 个事件、K=1 无孩子 2 个事件、discard 无输出、insert 无输出、右孩子为更差者等；`tests/test_knn_lwf.c:770-974` 验证 knn 的 trace on/off 结果、neighbors、ops 完全一致，并检查 A–E 的 `[HEAP]` 事件文本、`%.9g` 格式。CTest 通过。
- `knn.c` 在 `trace != NULL` 时调用 `_traced`，否则调用普通入口（192-197 行）；A2 每步 line 与 S2 内部事件均可生成。当前内部事件先于 `[KNN][heap] step=` 行输出（因为先完成 push 再打印 step 行）；不是错误，但 CHY 若按事件顺序拼接 A2/S2 JSON 需知悉。

### 2.6 sample_id 长度、val_labels 与其他参数校验 — 通过

- `knn.c:60` 拒绝 `n_train > UINT32_MAX`；`knn.c:63` 拒绝 `strlen(sample_id) >= SAMPLE_ID_MAX`；`tests/test_knn_lwf.c:398-508` 验证空 entry、长度 23 接受、长度 24 拒绝、n_train 超限、labels 越界、out_result 清零等。
- `knn.c:363-367` 在 select-k 开始前校验每个 `val_labels[i]` 在 0..4；`:398-425` 的其余参数（n_val、n_candidates、容量、候选 0）也与 `knn.h:161-198` 一致；`tests/test_knn_lwf.c:1144-1245` 覆盖低/高于范围、空验证集、零候选、无合格候选等。
- 唯一 ID、features 有限、输出缓冲不重叠仍是已写入 `knn.h:29-43` 的调用方前置条件，不在实现中重复校验；符合本次契约设计。

### 2.7 构建、CTest、警告与 sanitizer 状态

- 最终 Release 构建：0 警告；`ctest --test-dir build-final --output-on-failure`：**2/2 通过**；直接运行两个测试二进制均 `all checks passed`。
- 严格编译选项（`-Wconversion -Wsign-conversion -Wshadow -Wcast-qual -Wstrict-prototypes -Wmissing-prototypes`）与 `-fanalyzer` 对 `max_heap.c`、`knn.c` 与两份测试均无报告。
- 当前 `CMakeLists.txt` 已对 `rose_engine`、`test_max_heap_lwf`、`test_knn_lwf` 加 sanitizer 选项并给测试链接 `m`；当前 CI 在 Ubuntu Release/debug 与 Windows release 均执行 `ctest`。本机 w64devkit 缺 sanitizer 运行时，`ENABLE_SANITIZERS=ON` 链接失败，因此 **ASan/UBSan 仅核对配置，未在本机运行**；真实 runner 运行结果仍需在提交后确认。

## 3. 问题分级

### Blocker

无。上一轮 B-1 已关闭，未发现新的阻断问题。

### Major

无（LWF D2 核心代码级）。

### Minor

1. **[Minor · 文档] 提案对“任意有限输入”的表述偏宽。** `docs/design/D2_LWF_interface_proposal.md:49` 写“B-1 修复后对任意有限输入成立”，但唯一 sample_id 与有限特征是 `knn.h:29-43` 的调用方前置条件；重复 ID 的等距记录仍可能让两后端的邻居顺序不同（本次 `test_knn_dup` 旧探针在当前代码上仍可复现：K=2 时 sort `X(row0),X(row1)`，heap `X(row1),X(row0)`；K=1 预测相同）。这不是契约内失败（前置条件已写明），建议把提案改称“满足契约的输入”。
2. **[Minor · 口径重复] `DIST_EPS` 仍由 `src_c/common.h:10` 与 `configs/default.json:5` 双重维护，C 代码只读宏。** 目前均为 1e-12；若配置变化，核心行为不会同步。上一轮已列，现仍未处理；非本次定案范围，可作为后续配置统一项。

### Nit

1. **[Nit · 集成引用] `src_c/knn.h:177-179` 引用 `configs/default.json` 的 `selection_rule` 与 README 的“并列取较大 K”。** 当前本地分支的这两个文件落后于 main，尚不含这些内容；rebase 后自然一致。按 lead 指示不手工覆盖，列入第 5 节。

## 4. 独立验证命令与关键输出

临时目录：`$T = "$env:TEMP/lwf_audit2"`。本次未写仓库源码。

```powershell
# 最终构建 + CTest（本机用源 8.3 短路径规避 Ninja 中文路径问题）
cmake -S "C:/Users/18364/Desktop/实践周/DATAST~1" -B "$T/build-final" -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build "$T/build-final"
ctest --test-dir "$T/build-final" --output-on-failure
# -> 100% tests passed out of 2: max_heap_lwf, knn_lwf

# 严格警告/静态分析（无输出）
gcc -std=c11 -Wall -Wextra -Wpedantic -Wvla -Wconversion -Wsign-conversion -Wshadow -Wcast-qual -Wstrict-prototypes -Wmissing-prototypes -c src_c\knn.c -o "$T/knn.o" -I src_c
gcc -std=c11 -fanalyzer -Wall -Wextra -c src_c\knn.c -o "$T/knn_an.o" -I src_c

# 独立 B-1/环、A–E、select-k 探针（临时程序）
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/../lwf_audit/nontransitive.c" src_c\max_heap.c -o "$T/nontransitive.exe"
& "$T/nontransitive.exe"
gcc -std=c11 -Wall -Wextra -Wpedantic -O2 -I src_c "$T/../lwf_audit/test_knn_wip.c" src_c\knn.c src_c\max_heap.c -o "$T/test_knn_wip.exe" -lm
& "$T/test_knn_wip.exe"
```

关键输出：

- 环探针：`better(Z,A)=1, better(A,M)=0, better(M,Z)=0`；6 个输入顺序下 heap 与 mergesort 的 top-2 全部 `Z M`。
- 当前 knn 环：sort/heap 均 `Z,M`、K=2、预测 0、票数 `[1,1,0,0,0]`、距离和 `[0,4e-13,0,0,0]`。
- A–E：见第 2.2 节表格（与旧值完全一致）；`select-k {3,1,5,9}` → `rc=0,best=3`；`{7,9}` → `rc=-1` 且 `out_best_k` 保持调用前值。
- 堆 fuzz：`differential fuzz: 20000 trials, 0 failures`。

## 5. 集成遗留项（按 lead 指示单列，不计为本次 LWF 核心代码缺陷）

1. **本地特性分支的 `configs/default.json` / `README.md` 落后于 main，按 main 为准，不在本分支手工覆盖。** GitHub main 的 `configs/default.json`（blob `00db0fbe…`）为 `k_candidates=[1,3,5]`、`selection_rule=max_val_accuracy_then_larger_k`；main `README.md`（blob `13f99e1e…`）明确“并列取较大 K”。当前本地 config 仍是 `[1,3,5,7,9]` 且无 `selection_rule`，README 仍只有两行旧内容；`knn.h:177-179` 对这两个文件的引用在 rebase 后成立。
2. **本地分支缺 CHY 的 `main.c`/CLI 与 `s2_trace.json` 契约，需 rebase 后接入。** 本地 `src_c/main.c` 仍为 1,360 B 的 D1 scaffold（版本 0.1.0）；本地没有 `src_c/cli_handlers.h`、`src_c/test_cm.h`、`src_c/cm_from_csv.h`、`docs/CONTRACTS_CHY.md` 与 `outputs/s2_trace.json`。main 的 `src_c/main.c` 已是 31,844 B 的完整 CLI（`cli_handlers.h`、`rose_engine 2.0.0`），main `docs/CONTRACTS_CHY.md:100-102` 定义了 `s2_trace.json` 的 JSON schema（含 `incoming/evicted/before_heap/after_heap/comparisons/swaps`）。rebase 后需把 CHY 的 CLI 路由与 S2 JSON 生成接入，并确认当前人类可读的 `[HEAP]` trace 能转换为该 schema，或补充结构化输出接口；本次复审不覆盖 CHY 的 CLI/s2_trace 实现。
3. **提交与 CI 状态：** 当前 `knn.c`、`tests/test_knn_lwf.c` 未跟踪，`CMakeLists.txt`、`ci.yml` 等为已修改未提交；本报告未触发 GitHub Actions。合入前需提交全部改动，确认 Ubuntu release/debug（含 sanitizer）与 Windows release 的 CTest 均 2/2。本机 w64devkit 无 sanitizer 运行时；`build.bat` 仍不运行 ctest 且 debug 硬编码 `-DENABLE_SANITIZERS=OFF`，属本地 Windows 开发入口限制（CI 已覆盖测试）。

## 6. 测试缺口与后续建议

- 已补：B-1 精确全序/环/6 种输入顺序两后端回归；A–E 与 K>n 的黄金 ops/extra_bytes；select-k 资格、较大有效 K、`out_best_k`、无合格候选；S2 内部事件与 trace on/off；sample_id 长度、n_train 上限、val_labels 越界。
- 仍缺（不阻塞 D2 核心）：
  - 真实 512/18 维、全测试集 `verify-equiv`（需要 CHY CLI 与真实特征；当前仅 17×4 合成 parity 与 A–E/环小样例）。
  - `s2_trace.json` 生成与 schema 校验（需 main 的 CHY 契约接入）。
  - sanitizer 在真实 Ubuntu CI runner 上的实际结果（本机无法运行 ASan/UBSan）。
  - 唯一 sample_id / 有限 features 的对抗测试：由于已作为调用方前置条件，不强制要求；若组内希望实现也校验，需评估 O(n) 唯一性检查与 NaN 扫描的成本后另立决定。
- 后续动作：先提交/触发 CI，再 rebase/sync main，接入 CHY CLI 与 `s2_trace.json`，最后对真实数据跑 A–E、verify-equiv、select-k 与 bench；届时再更新 `docs/reviews/D2_followup_audit_LWF.md` 或出具最终验收记录。

## 7. 最终结论

- **B-1 / A–E 黄金 ops / select-k（含较大有效 K、无合格候选）/ knn.h 契约 / S2 内部 trace / sample_id 长度与 val_labels 校验：全部复核通过。**
- **D2 核心代码：可以冻结、可以有条件合入。** 代码级无 Blocker、无 Major；仅两项文案/口径 Minor（提案“任意有限输入”措辞、`dist_eps` 配置重复）与一项 Nit（knn.h 对 main 配置/README 的引用待 rebase 对齐）。
- **合入条件：** 提交当前改动并实际跑通 CI；rebase/sync main 的 config/README；接入 CHY 的 main.c/CLI 与 `s2_trace.json` 契约后完成 D3–D4 的真实数据验收。在此之前不应把本地分支的 `main.c` 当作 CLI 已交付。
- 曾在前一轮报告中列为 Blocker 的 B-1 与 Major 的 OpsCounter/knn.h/select-k/数据子集/S2 trace 均已在当前快照关闭；上一轮报告保留作审计历史。
