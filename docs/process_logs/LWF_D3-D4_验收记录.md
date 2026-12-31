# LWF · D3–D4 CLI 验收记录（真实数据）

- **记录人**：LWF
- **日期**：2026-12-30（D3）
- **分支**：`feat/lwf-heap-knn`
- **相关提交**：`7173ebd`（max_heap.c / knn.c 中文注释，纯注释改动）、`49c4070`（真实 LWF CLI handler）
- **范围**：把 `test-ae` / `verify-equiv` / `select-k` 从 CHY 的 dev/test stub 换成真实实现并验证；不包含 XDH 的 `data_io`/hash_table 合并，也不包含 main 上的 PR 操作。
- **环境**：Windows，GCC 16.2.0（w64devkit），CMake 4.4.3，Ninja，Release 构建；`artifacts/split_manifest` 为 YB NCC 版（train/val/test = 1720/247/491）。

## 1. 改动摘要

- 新增 `src_c/test_suite.h` / `src_c/test_suite.c`：真实 `test-ae`、`verify-equiv`、`select-k` 实现；
- 新增 `src_c/cli_bridge.c`：把 CHY `cli_handlers.h` 中 LWF 的三个 handler 接到 `test_suite`；
- `CMakeLists.txt`：存在 `cli_bridge.c` + `test_suite.c` 时编入真实 LWF handler，并在 `tests/stub_handlers.c` 中用 `ROSE_LWF_REAL_CLI` 去掉 LWF 的旧测试桩；XDH/HJC 尚未合并的其它 handler 继续使用 CHY stub；
- `src_c/main.c`：`select-k` 的 `--ks` 默认值由 `{1,3,5,7,9}` 改为 `{1,3,5}`，与配置和 README 对齐；
- `tests/test_integration.py`：`test-ae` / `verify-equiv` / `select-k` 增加 `stub_mode:false` 断言、A–E 预测断言、`trace_steps` 非空断言以及 `select_k.csv` 存在性断言。

## 2. 验证结果

### 2.1 构建与已有测试

```text
cmake -S . -B <tmp> -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON
cmake --build <tmp>
ctest --test-dir <tmp> --output-on-failure
```

- 配置信息：`rose_engine: LWF handlers are real (cli_bridge.c + test_suite.c); other handlers still use dev/test stubs`；
- 构建成功；CTest **2/2** 通过（`max_heap_lwf`、`knn_lwf`）；
- `rose_engine test-ds`：HJC `label_map` + `confusion_matrix` 自测 **48/48** 通过（DS 的 XDH/LWF 部分仍由 CHY 测试桩提供，不在本次验收范围）；
- `python -m py_compile tests/test_integration.py` 通过；完整 `test_integration.py` 需要 `matplotlib`，当前测试环境未装，未整文件运行。

### 2.2 `test-ae`（真实堆/KNN）

- 命令：`rose_engine test-ae`
- 结果：`stub_mode:false`；K=3 → `predicted_label=1`（Downy Mildew），近邻 `C(3,1.0), D(1,1.0), B(1,2.0)`，票数 `[0,2,0,1,0]`、距离和 `[0,3,0,1,0]`；K=1 → `predicted_label=3`（Healthy Leaf），仅 C；
- 命令：`rose_engine test-ae --e-dist 1.5 --trace`
- 结果：`stub_mode:false`、`trace:true`；K=3 近邻 `C,D,E(0,1.5)`，三类票数各 1，类 1 与类 3 距离和均 1.0，取小类号 → 预测 1；JSON 内 `trace_steps` 含真实 `[KNN]` 与 `[HEAP]` 步骤（14 条），同时回显到 stderr；
- 对照：A–E 的堆状态、票数、距离和与 `docs/analysis/A-E_reference.md` 一致。

### 2.3 `verify-equiv`（真实数据全测试集）

```text
rose_engine verify-equiv --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --k 3
rose_engine verify-equiv --feat artifacts/features_trad_18.bin  --meta artifacts/samples_meta.csv --k 3
```

- deep 512：`n_train=1720`、`n_test=491`、`k_used=3`、`queries_checked=491`、`errors=0`，`prediction/neighbor/votes/dist_sums/k_used` 差异全部为 0，`equivalent:true`；
- trad 18：同样 **491/491** 查询，全部差异为 0，`equivalent:true`；
- 实现比较：两后端近邻逐项比较 `row_idx/sample_id/label_id/dist`（double 位级），并比较 `k_used`、`votes`、`dist_sums`；`ops` 因两算法复杂度不同不要求相等。

### 2.4 `select-k`（只用验证集）

```text
rose_engine select-k --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --out <csv>
rose_engine select-k --feat artifacts/features_trad_18.bin  --meta artifacts/samples_meta.csv --out <csv>
```

| 特征 | 候选 | 各 K 正确数（val=247） | 选出 K | 说明 |
|---|---|---|---:|---|
| deep 512 | 1,3,5 | 226, 222, 224 | **1** | K=1 最高，91.50% |
| trad 18 | 1,3,5 | 208, 209, 208 | **3** | K=3 最高，84.62% |

- 输出 `stub_mode:false`；`--out` 生成 CSV，列为 `k_requested,k_used,correct,total,accuracy,selected`；
- 只使用 meta 中 `split==val` 的 247 行，未读取测试集标签；
- `--ks` 默认值已改为 `1,3,5`，避免此前 CLI 默认 `{1,3,5,7,9}` 时 trad_18 选出 K=7 的口径冲突。

### 2.5 合成夹具（无 row_idx、列顺序不同）

- 用 20 行（10 train / 5 val / 5 test）、18 维的 RFEAT001 + 无 `row_idx`、列顺序为 `sample_id,rel_path,label_id,label_en,split` 的 meta 测试；
- `verify-equiv`：5 个 test 查询，0 差异；`select-k --ks 1,3,5` 成功选出 best_k 并输出 scores；
- 说明最小 meta 读取兼容 CHY 集成夹具，不只适用于正式 `samples_meta.csv`。

## 3. 尚未完成 / 需协调

1. **合入 main**：当前 `49c4070` 仅在 `feat/lwf-heap-knn`，main 仍为 `2a23469`（不含本次 CLI 修复）；需要 PR 和 Review。
2. **XDH 模块**：`feat/xdh-hash-bench`（`e3b3233`）的 `data_io`/hash_table/benchmark 尚未合并；`test_suite.c` 目前自带最小 RFEAT001/meta 读取，合并后应改为调用 `data_io`；`cli_bridge.c` 当前只接 LWF 三个 handler，其余 6 个仍来自 CHY stubs。
3. **数据/报告口径**：main README 数字、旧 `data/` 缓存（旧 split、58 维传统特征）与 `artifacts/`（NCC split、18 维）仍不一致，需要 HJC/CHY/YB 统一重算；在解决前不要引用旧 README 数字。
4. **完整集成测试**：需要安装 `matplotlib` 等 Python 依赖后运行 `tests/test_integration.py`；本次仅做 `py_compile` 与等价手工 CLI 测试。
5. **main PR**：由 LWF 手动发起；不得直接推 main。

## 3.1 第二次测试报告 P2 修复补记（2026-12-30 晚）

- 第二轮独立测试发现：Windows 下 `select-k --out` 包含中文路径时，stdout JSON 中 `out_csv` 字段是 CP936/GBK 字节，严格 UTF-8 解析失败；CSV 本身能写出。
- 修复：在 `src_c/test_suite.c` 增加 `ts_json_opt_path()`，仅在 JSON 展示时用 Windows API 将 ANSI 代码页的 argv 路径转为 UTF-8；实际写文件仍使用原始路径。`main.c` 未改。
- 回归：`tests/test_integration.py` 新增 `test_select_k_non_ascii_out_path_keeps_utf8_json`（中文 `--out` 文件名、严格 UTF-8 decode、字段断言）；手工用 `subprocess` 捕获字节验证 `rc=0`、JSON 可解析、CSV 存在。
- 构建/CTest：CTest 2/2 通过；`py_compile` 通过；完整 23 项集成测试需装 `matplotlib` 后复跑。
- 提交：见 `git log` 中 `fix(cli): keep select-k JSON UTF-8 for non-ASCII --out paths`。

## 3.2 D4 合入 main 后复验与 LWF 补修（2026-12-31）

- 远端 main 已合并 PR #11（`feat/lwf-engine-test` → `4909d17`）与 PR #12（`feat/lwf-heap-knn` → `a18cf34`）；P2 修复与 23 项集成测试已随 PR #11 进入 main，PR #12 相对 `4909d17` 无净树差异。验证期间 main 又合并 PR #13（CHY 真引擎集成验证 → `e1de5a0`），本修复分支已变基到该提交并复验。
- 本地切到 main（先 `a18cf34`，后同步 PR #13 的 `e1de5a0`），删除旧 `build-debug`（`rose_engine 0.1.0`，会干扰集成测试的引擎发现），重新做 Release 构建。
- 验证结果（当时 main，先 `a18cf34`、后 `e1de5a0`）：
  - CTest **5/5**：`max_heap_lwf`、`knn_lwf`、`xdh_core_suite`、`benchmark_smoke`、`confusion_graph_suite`；
  - `rose_engine test-ds`：HJC 48/48，DS selftest **37 passed, 0 failed**，`stub_mode=false`；
  - `tests/test_integration.py`：`a18cf34` 上初验 **23/23**；本轮补修新增 2 项回归后 25/25；同步 PR #13（`e1de5a0`）后 **26/26** 通过（含 CHY 新增的真实 artifacts 测试，需安装 `matplotlib` 等 Python 依赖）；
  - `test-ae`：`stub_mode:false`，默认 K=3 预测 1、K=1 预测 3；`--e-dist 1.5 --trace` 含真实 `trace_steps`；
  - `verify-equiv`：deep 512 / trad 18 各 491 个 test 查询，`equivalent:true`、所有 mismatch 为 0；
  - `select-k` 在 main 当时的默认候选 `{1,3,5}` 下：deep `226/222/224 → K=1`，trad `208/209/208 → K=3`；中文 `--out` 路径下 JSON 严格 UTF-8、CSV 正常写出（正式交付口径随后冻结为 K=7，见 §3.3）。
- 本轮 LWF 补修：
  - `select-k` 的 CSV `selected` 列改为只标记第一个被选中的候选行，避免 `--ks` 重复值（如 `3,3`）导致多行 `selected=1`；
  - 先打开 `--out` 输出文件，再打印成功 JSON；输出路径不可写时直接报错退出，不再先打印“成功形状”的 JSON；
  - 更新 `src_c/test_suite.c`、`src_c/cli_bridge.c` 中合并后的过时说明；
  - `tests/test_integration.py` 新增重复 `--ks` 与不可写 `--out` 两项回归测试。
- 已知边界：Windows 上 `main(argc, argv)` 的路径是 ANSI 代码页字节，`CP_ACP` 无法表示的字符（如 emoji）仍不能作为路径；完全支持需改为宽字符入口与文件 API，本轮未改。
- 技术债：`test_suite.c` 仍保留轻量 RFEAT001/meta 读取以兼容无 `row_idx`、列序不同的最小夹具，尚未收敛到 XDH `data_io`。
- CI：main `e1de5a0` 的 GitHub Actions 结论为成功（此前 `a18cf34` 也已逐项确认 Ubuntu Release + ASan/UBSan、Windows Release 全通过），但 CI 暂未运行 Python 集成测试。

## 3.3 正式交付口径：K=7（2026-12-31 下午）

- 按 GitHub 正式交付分支 `feat/yb-formal-deliverables`（HEAD `a4d41b8`）与团队最新口径：正式实验**保留 K=7**，候选集 `{3,5,7,9}`，K=1 仅作退化参考、不参与采纳；该分支的 `configs/default.json`、README、正式实验脚本与报告一致。
- LWF 在本地引擎上独立复核（显式传 `--ks 3,5,7,9` / `--k 7`）：
  - `select-k` 验证集 247 张：deep `K=3/5/7/9 = 222/224/225/222`，trad `209/208/210/207`，两组均选出 **K=7**；K=1 参考值为 deep 226、trad 208；
  - `verify-equiv --k 7`：deep / trad 各 491/491 查询，`equivalent:true`，全部 mismatch 为 0；
  - `predict-batch --split test --k 7`：deep **449/491 = 91.45%**，trad **424/491 = 86.35%**，与正式产物及报告一致；
  - 正式 `outputs/bench.json`：heap 比较 943,818 次、额外空间 280 B、中位耗时 270.16 ms；sort 比较 7,932,412 次、额外空间 137,600 B、中位耗时 351.72 ms，与报告一致。
- 口径差异跟踪：记录当时 main 的 `src_c/main.c` 中 `select-k --ks` 默认值与帮助文本仍为 `{1,3,5}`；正式交付分支在 `7e2f6fd` 同步 main 后曾改为 `1,3,5,7,9`，默认运行会选出 deep K=1（trad K=7），与“保留 K=7”冲突。LWF 已提交 PR #17（`fix/lwf-k7-default`）将默认采纳候选改回 `{3,5,7,9}`；K=1 仅在显式 `--ks 1,3,5,7,9` 时作参考。最终以正式交付分支合入 main 后的口径为准；本 LWF 修复分支（#15）不改默认值或 config。

## 4. 复现命令（核心）

```powershell
cmake -S . -B $env:TEMP\rose_d3 -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON
cmake --build $env:TEMP\rose_d3
ctest --test-dir $env:TEMP\rose_d3 --output-on-failure
$e = "$env:TEMP\rose_d3\rose_engine.exe"
& $e test-ae --e-dist 1.5 --trace
& $e verify-equiv --feat artifacts\features_deep_512.bin --meta artifacts\samples_meta.csv --k 3
& $e select-k --feat artifacts\features_trad_18.bin --meta artifacts\samples_meta.csv --out "$env:TEMP\select_k.csv"
```
