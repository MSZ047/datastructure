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
