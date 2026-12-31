# HJC 个人 Plan 执行记录（基础 C 模块 / 台账核算 / 误分看图）
## 1. 使用已构建的 rose_engine：F:\RoseLeafCourseDesign\build\rose_engine.exe
## 2. 统一测试：rose_engine test-ds
$ rose_engine.exe test-ds -> rc=0，PASS=48，FAIL=0
  ==== 自测汇总：48 / 48 通过 ====
  ALL TESTS PASSED

## 2. 2.1 样本清点核算表
核算表（实收 − 排除 = 训练 + 验证 + 测试）：
  | 0 | Black Spot | 黑斑病 | 335 | 0 | 234 | 34 | 67 | 335 − 0 = 335 = 234 + 34 + 67 | 通过 |
  | 1 | Downy Mildew | 霜霉病 | 316 | 0 | 221 | 32 | 63 | 316 − 0 = 316 = 221 + 32 + 63 | 通过 |
  | 2 | Dry Leaf | 干叶 | 712 | 0 | 498 | 71 | 143 | 712 − 0 = 712 = 498 + 71 + 143 | 通过 |
  | 3 | Healthy Leaf | 健康叶 | 668 | 0 | 468 | 67 | 133 | 668 − 0 = 668 = 468 + 67 + 133 | 通过 |
  | 4 | Insect Hole | 虫孔 | 427 | 0 | 299 | 43 | 85 | 427 − 0 = 427 = 299 + 43 + 85 | 通过 |
  | 合计 | 全部类别 | 5 类 | 2458 | 0 | 1720 | 247 | 491 | 2458 − 0 = 2458 = 1720 + 247 + 491 | 通过 |
逐类与合计全部通过：是
Precessed 合计 2445 张（比 Original 少 13 张）：
  - Black Spot（黑斑病）：Original 335 张 vs Precessed 335 张，差 +0；明细 Original Train/Test=268/67，Precessed Train/Test=267/68
  - Dry Leaf（干叶）：Original 712 张 vs Precessed 702 张，差 -10；明细 Original Train/Test=571/141，Precessed Train/Test=561/141
  - Insect Hole（虫孔）：Original 427 张 vs Precessed 424 张，差 -3；明细 Original Train/Test=342/85，Precessed Train/Test=339/85
Augmented 合计 12991 张（Train 增强 12500 张 + Test 491 张；Train 各目录：Black Spot_augmented=2500, Downy Mildew_augmented=2500, Dry Leaf_augmented=2500, Healthy Leaf_augmented=2500, Insect Hole_augmented=2500）；未使用，不能与 2,458 相加。

### 真实测试集 deep 特征：491 张预测 -> C 程序 rc=0
  [cm_from_csv] 输入 F:\RoseLeafCourseDesign\outputs\pred_deep_test_for_cm.csv：合法 491 行，非法/越界 0 行
  正确数（对角线之和）= 443，总张数 = 491，准确率 = 90.22%（误分 48 张）
  [导出] 混淆矩阵 -> F:\RoseLeafCourseDesign\outputs\cm_test.csv
  [导出] 误分清单 -> F:\RoseLeafCourseDesign\outputs\misclassified.csv（48 行）
  [筛选] true=0(黑斑病) -> pred=2(干叶)：
  [筛选] 共 0 张（2 格计数=0）
  [cm_from_csv] 完成：正确 443 / 总数 491 = 90.22%
  验证：
    [PASS] CM 与 metrics.json 逐格一致
    [PASS] 行合计 = 测试集逐张统计
    [PASS] 行合计 = [67, 63, 143, 133, 85]（第 2 章测试数）
    [PASS] 列合计 = 逐格纵向求和
    [PASS] 总数 = 491（metrics n_test）
    [PASS] 对角线之和 = 443（metrics）
    [PASS] 误分清单与预测 CSV 完全一致（48 张）
    [PASS] 误分 CSV 行数 = 误分数
    [PASS] 准确率 = 对角线之和 ÷ 总数 × 100% = 90.22%
  C 矩阵（deep）: [[62, 4, 0, 1, 0], [8, 54, 0, 1, 0], [0, 0, 143, 0, 0], [0, 0, 0, 131, 2], [1, 0, 0, 31, 53]]

### 真实测试集 traditional 特征：491 张预测 -> C 程序 rc=0
  [cm_from_csv] 输入 F:\RoseLeafCourseDesign\outputs\pred_traditional_test_for_cm.csv：合法 491 行，非法/越界 0 行
  正确数（对角线之和）= 426，总张数 = 491，准确率 = 86.76%（误分 65 张）
  [导出] 混淆矩阵 -> F:\RoseLeafCourseDesign\outputs\cm_test_traditional.csv
  [导出] 误分清单 -> F:\RoseLeafCourseDesign\outputs\misclassified_traditional.csv（65 行）
  [筛选] true=0(黑斑病) -> pred=2(干叶)：
  [筛选] 共 0 张（2 格计数=0）
  [cm_from_csv] 完成：正确 426 / 总数 491 = 86.76%
  验证：
    [PASS] CM 与 metrics.json 逐格一致
    [PASS] 行合计 = 测试集逐张统计
    [PASS] 行合计 = [67, 63, 143, 133, 85]（第 2 章测试数）
    [PASS] 列合计 = 逐格纵向求和
    [PASS] 总数 = 491（metrics n_test）
    [PASS] 对角线之和 = 426（metrics）
    [PASS] 误分清单与预测 CSV 完全一致（65 张）
    [PASS] 误分 CSV 行数 = 误分数
    [PASS] 准确率 = 对角线之和 ÷ 总数 × 100% = 86.76%
  C 矩阵（traditional）: [[59, 7, 0, 1, 0], [2, 58, 2, 0, 1], [0, 1, 142, 0, 0], [5, 0, 0, 123, 5], [1, 1, 0, 39, 44]]
  易混类对（deep，仅列非零误分）：
    4 虫孔 → 3 健康叶 : 31 张
    1 霜霉病 → 0 黑斑病 : 8 张
    0 黑斑病 → 1 霜霉病 : 4 张
    3 健康叶 → 4 虫孔 : 2 张
    0 黑斑病 → 3 健康叶 : 1 张
    1 霜霉病 → 3 健康叶 : 1 张
    4 虫孔 → 0 黑斑病 : 1 张
  易混类对（traditional，仅列非零误分）：
    4 虫孔 → 3 健康叶 : 39 张
    0 黑斑病 → 1 霜霉病 : 7 张
    3 健康叶 → 0 黑斑病 : 5 张
    3 健康叶 → 4 虫孔 : 5 张
    1 霜霉病 → 0 黑斑病 : 2 张
    1 霜霉病 → 2 干叶 : 2 张
    0 黑斑病 → 3 健康叶 : 1 张
    1 霜霉病 → 4 虫孔 : 1 张
    2 干叶 → 1 霜霉病 : 1 张
    4 虫孔 → 0 黑斑病 : 1 张
    4 虫孔 → 1 霜霉病 : 1 张

## 3. 误分清单与看图素材
  err_test.csv：48 行（误分 + K=1 最近邻）；误分样本原图所在目录：原始 Train 目录=48
  误分看图画廊 -> F:\RoseLeafCourseDesign\outputs\hjc_error_gallery.png（7 张：S0265, S0331, S0512, S0638, S1704, S2254, S2246）

## 4. 汇总
  台账核算全部通过：True；rose_engine test-ds 自测通过：True（48 项）；C 混淆矩阵对拍（deep）：True；C 混淆矩阵对拍（traditional）：True
  deep：443/491 = 90.22%，误分 48 张；traditional：426/491 = 86.76%，误分 65 张
  OVERALL: PASS

## 输出文件

| 文件 | 说明 |
|---|---|
| `src_c/label_map.h` / `.c` | 类别编号 ↔ 中英文名、`label_from_en`（大小写不敏感、兼容 `Black Sport`、越界安全） |
| `src_c/confusion_matrix.h` / `.c` | 5×5 混淆矩阵、准确率、误分导出、易混类筛选（零 malloc/零链表/纯数组） |
| `src_c/test_cm.c` / `test_cm.h` | 自测实现（label_map 边界 + 5 张假样本手算比对 + `cm_add_sample` 原子失败 + 明细表满保护），由 `rose_engine test-ds` 调用（`results/hjc_c_selftest.txt`） |
| `src_c/cm_from_csv.c` / `cm_from_csv.h` | 读逐图预测 CSV → 混淆矩阵/误分 CSV + 终端矩阵，由 `rose_engine cm-from-csv` 调用（`results/hjc_c_deep_run.txt`） |
| `CMakeLists.txt` / `src_c/main.c` / `.github/workflows/ci.yml` | 根 CMake 统一编译 label_map + confusion_matrix 进 `rose_engine`；`test-ds` 子命令统一测试并纳入 CI |
| `outputs/ledger_2_1.md` / `.csv` | 2.1 节核算表与发现（Black Sport、Precessed −13、Augmented 12,991） |
| `outputs/split_manifest.csv` / `excluded_samples.csv` | 2,458 行划分清单 / 最终排除 0 行（仅表头） |
| `outputs/cm_test.csv` | 深度特征测试集 C 程序混淆矩阵（与 `metrics.json` 逐格一致，443/491=90.22%） |
| `outputs/misclassified.csv` | 深度特征 48 张误分（C 程序导出，7 列带中英文名） |
| `outputs/cm_test_traditional.csv` / `misclassified_traditional.csv` | 传统特征对照（426/491=86.76%，65 张误分） |
| `outputs/err_test.csv` | 48 张误分 + 原图路径 + K=1 最近邻编号/距离/是否同类 |
| `outputs/confusable_pairs.csv` / `confusable_pairs_traditional.csv` | 非零易混类对计数 |
| `outputs/hjc_error_gallery.png` | 6 个误分类对各 1 张的误分原图拼图（供 6.3 看图分析） |
| `outputs/hjc_error_analysis.md` | 6 张代表误分叶片的肉眼观察与原因分析（覆盖全部 6 个误分类对） |
| `outputs/HJC_Plan执行记录.md` | 本文件（执行日志 + D1–D10 对照） |

## Windows“第一小白用户”验收卡点（P2 素材）

1. **没有 gcc / MinGW**：本机 `Get-Command gcc, cl` 均无结果，只有 `git.exe`；`python -m ziglang cc` 可用（clang 22.1.8，target `x86_64-unknown-windows-gnu`）。现在统一由根 `CMakeLists.txt` 编译 `rose_engine`（CI 使用 GCC / MSVC），不再单独编译 `test_cm.exe`、`cm_from_csv.exe`。
2. **构建入口统一**：已删除 `src_c/build.bat` / `build.sh` 和 `--skip-build`；`label_map` / `confusion_matrix` 直接编入 `rose_engine`，测试统一走 `rose_engine test-ds`，混淆矩阵导出走 `rose_engine cm-from-csv`，CI 同步执行 `test-ds`。
3. **控制台中文乱码**：`rose_engine` 子命令直接 `printf` UTF-8 中文在 GBK 控制台会显示乱码；在 `main` 开头调用 `SetConsoleOutputCP(65001)`（`#ifdef _WIN32`）解决，Linux 不受影响。
4. **PowerShell 重定向二次转码**：`python ... | Out-File -Encoding UTF8` 会把 Python 的 UTF-8 字节按 GBK 误解码再存，日志出现“锛?/鍋?”；改用 `cmd /c "set PYTHONIOENCODING=utf-8&& python -X utf8 ... > file 2>&1"` 直接重定向，`results/hjc_c_*.txt` 为干净 UTF-8。
5. **路径问题**：数据集根目录含中文（`F:\选题3-数据集`）只出现在 Python 代码里（`pathlib` 读取，正常）；C 命令行程序统一由 `rose_engine` 接收输出路径参数，相对路径与 UTF-8 中文路径均可正常工作。

## D1–D10 打卡清单对照

| 节点 | Plan 要求 | 当前状态 | 证据 / 说明 |
|---|---|---|---|
| D1（12-28） | 装好 Git/Python/MinGW；克隆仓库、建分支 `feat/hjc-base-qa` | 已完成（后补） | Windows 11、Python 3.13.4、torch/torchvision 可用；本机无 gcc/MinGW，用 `python -m ziglang cc` 替代；项目已迁入团队仓库并建 `feat/hjc-base-qa`，合入 main 的 YB 划分与 PR #2 |
| D2（12-29） | 用 `split_manifest.csv` 逐类核算 2.1 表，拍手算草稿照 | 程序核算完成，手写草稿照待拍 | `outputs/ledger_2_1.md`、`outputs/ledger_2_1.csv`、`outputs/split_manifest.csv`、`outputs/excluded_samples.csv`；5 类 + 合计等式全部通过 |
| D3（12-30） | 写 `label_map.h/.c` 与 `confusion_matrix.h/.c`，逐行中文注释 | 已完成 | `src_c/` 四个文件，零 malloc/零链表/纯数组；`NUM_CLASSES`、`SAMPLE_ID_MAX` 统一取自 `common.h` |
| D4（12-31） | 5 张假数据（对 4 错 1）手算 `cm[5][5]` 与程序比对 100% 一致 | 已完成 | `rose_engine test-ds` 自测 48/48 通过；假数据 S0005 为 0 黑斑病→2 干叶，`4/5=80.00%`，25 格逐格一致；越界 -1/5/99 全拒绝，`cm_add_sample` 失败不脏矩阵 |
| D5（01-01） | 照 README 在 Windows 跑通 1 次单图预测并截图 | 已完成 | `python src/demo_single.py --sample S0170 --k 5` → `results/demo_S0170_deep_k5.log`（演示样本 S0170，深度 K=5 预测 0 黑斑病，与真实一致；传统 K=1 正确、K=5 误判霜霉病）；README 已补全 |
| D6（01-04） | 填 3.3 节测试表（输入/预期/实际/通过） | 可复跑，数据就绪 | `rose_engine test-ds` 48 项自测（CMake/CI 统一入口）；`results/acceptance_tests.json`（堆/哈希表验收 A–E、等距、K>n、冲突链）；3.3 表已在报告中填写 |
| D7（01-05） | 复查 `label_map` 越界与 `Black Sport` | 已完成 | `label_en(-1/5/99)="UNKNOWN"`、`label_cn(-1/5/99)="未知"`；`label_from_en("black sport")=0`、`"BLACK SPORT"=0`；多余空格/`"Rose"`/空串/NULL 均返回 -1 |
| D8（01-06） | 核验 `cm_test.csv`、`err_test.csv`；写 3～5 张误分原因 | 已完成 | `outputs/cm_test.csv` 与 `metrics.json` 逐格一致；行合计 67/63/143/133/85=491；对角线和 443÷491=90.22%；`outputs/err_test.csv` 48 行；`outputs/hjc_error_analysis.md` 分析 6 张代表 + 6 张拼图 `outputs/hjc_error_gallery.png` |
| D9（01-07） | 找 LWF 模拟抽查 4 问 | 待口头演练 | 4 问参考答案（已换成组内真实数字）见下节 |
| D10（01-08） | 7.5 节 P1/P2 贴真实截图、签名；核对提交清单 | 待本人填名/签名 | 报告已生成 `report/玫瑰花叶病虫害检测系统_课程设计报告.docx`；姓名/学号/记录人/作者仍为 `〔填写〕` 占位；P2 图（dHash 阈值 2→1）已入报告 |

## 答辩必背 4 问（结合本组真实数字）

1. **混淆矩阵的行和列分别代表什么？怎么算准确率？** 行 = 真实类别，列 = 预测类别，`cm[r][c]` = 真实为 r 被判成 c 的张数。本组深度特征测试集行合计 67/63/143/133/85，列合计 71/58/143/164/55；准确率 = 对角线 5 个数之和 ÷ 25 格总数 × 100% = (62+54+143+131+53) ÷ 491 × 100% = 443/491 = 90.22%。
2. **为什么不能按文件夹遍历顺序给类别编号 0～4？** 不同操作系统/解压工具遍历顺序可能不同，而且原始 `Test` 里黑斑病错拼成 `Black Sport`（67 张），`Train` 里才是 `Black Spot`（268 张）。必须按英文类别名映射，未识别就报错（`label_from_en` 返回 -1，不猜默认类）；本组用别名兼容后合并为 335 张。
3. **现场只打印“黑斑病被误判成干叶”的样本，改哪儿？** `src_c/confusion_matrix.c` 的 `cm_filter_print(&m, 0, 2)`（或误分筛选函数里加 `if (t == 0 && p == 2)`）即可按 `sample_id` 打印。本组真实测试集（深度 K=1）0→2 为 0 张（打印空表）；改参数可演示 4→3（31 张，如 S2246）、1→0（8 张，如 S0512）、0→1（4 张，如 S0265）、3→4（2 张，如 S1704）、0→3（1 张，如 S0331）、1→3（1 张，如 S0638）、4→0（1 张，如 S2254），`cm_filter_print` 同时校验参数在 0..4 内。
4. **哈希表里两个不同的键算到同一个桶里怎么办？** 本组 C11 核心用链地址法：同一桶下标挂一条单链表，新结点头插；查找时先算桶下标再沿链逐个比 key。真实库容量 4,919、2,458 个编号，冲突 790、非空桶 1,668、最大链长 3，成功查找 ASL=1.3303（理论 1.2498），顺序扫描 ASL=1,229.5；例如桶 2581 中 S0001 与 S1204 冲突（链长 3）。

## 复现命令

```bat
cd /d F:\RoseLeafCourseDesign
build.bat
python -X utf8 src\run_hjc_plan.py
```

Linux/macOS 对应执行 `./build.sh` 后再运行 `python -X utf8 src/run_hjc_plan.py`；也可用 `--engine <rose_engine 路径>` 指定已构建产物。
