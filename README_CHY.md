# CHY 模块交付说明（玫瑰花叶病虫害检测系统 · 方案三 v2.0）

> 对应个人分支：`feat/chy-trad-viz-docs`  
> 严格遵守总 Plan 红线：**零路径/文件名/标签泄露、零虚构实验数据、不越界代写 LWF/XDH/HJC 核心模块或队友 P1/P2**。

---

## 一、CHY 专属产出清单

| 文件路径 | 职责与验收亮点 |
| :--- | :--- |
| `src_c/common.h` | 总 Plan §3.1 冻结的公共结构体与常量（`OpsCounter`、`NeighborItem`、`SampleRecord`、`RFEAT001` 协议头） |
| `src_c/cli_handlers.h` | 9 个 CLI 子命令的强类型参数契约（与队友 C 模块解耦的唯一对接面） |
| `src_c/main.c` | 纯 C11 零依赖 CLI 分发器（全部 9 个子命令严格解析校验 + `_WIN32` `SetConsoleOutputCP(CP_UTF8)`） |
| `tests/stub_handlers.c` | **仅限开发/测试联调桩**（不含任何堆/KNN/哈希表/混淆矩阵正式实现，固定输出 `"stub_mode": true`） |
| `CMakeLists.txt` / `build.sh` / `build.bat` | 复用 YB 跨平台构建与双平台 CI（Linux/WSL GCC `-std=c11 -Wall -Wextra -Wpedantic -Wvla` + ASan/UBSan；Windows MinGW/MSVC） |
| `src_py/extract_trad.py` | 纯 `NumPy + Pillow` 18 维传统特征提取器（`256×256` 统一缩放、单图与批量共享纯像素函数、`RFEAT001` 读写、训练集 `norm_stats` 零方差保护） |
| `src_py/demo_cli.py` | 跨平台 `subprocess.run` 桥接层（单图预测、实时切 `--k`/`--backend sort\|heap`/`--lookup scan\|hash`、内置 `0_fake_HealthyLeaf.jpg` 防泄露改名自测与 `L2_diff=0.0` 断言） |
| `src_py/plots.py` | 300 DPI 出版级自动出图（Windows/WSL/Linux 中文字体自动解析零方块、全部 7 张图 + 实验一翻转案例筛选 `--find-flips` + 防伪造预览水印守卫） |
| `tests/test_integration.py` | 全链路集成测试（兼容 `pytest` 与 `unittest`，覆盖 CLI 9 子命令、18 维一致性、改名防泄露、`demo_samples/`、7 张 300 DPI 图、报告严格发布门禁与 D10 审计） |
| `src_py/assemble_report.py` | 报告 `.docx` 自动合稿与 D10 终审审计器（自动剔除方案一/二专页、保留公共 §4.4、硬性发布门禁、混淆矩阵行和与准确率 $10^{-9}$ 对账） |
| `docs/CONTRACTS_CHY.md` | 跨语言二进制协议、JSON/CSV Schema 与 7 张配图唯一标准路径冻结文档 |
| `docs/report_drafts/CHY_sections.md` | CHY 主责章节（1.1 摘要、2.2.1 传统 18 维特征、4.3 实验对照设计、图 1/2/3 图注、答辩速查） |
| `docs/PPT_OUTLINE_CHY.md` | 10 页五人答辩 PPT 蓝图、Slide 9 现场四连实机演示命令与实测数据绑定表 |
| `docs/process_logs/CHY_P1_log.md` / `CHY_P2_reflection.md` | CHY 个人真实开发过程记录与技术反思（不含任何队友内容） |
| `outputs/figures/fig1_system_architecture.png` & `figA1_knn_heap_flowchart.png` | 已生成的两张非实验数值类 300 DPI 架构与算法流程图（`outputs/` 中零伪造实验数据） |

---

## 二、快速构建与测试命令（Linux/WSL & Windows）

### 1. WSL / Linux 环境
```bash
# 编译 Release 与 Debug(ASan/UBSan) 双版本（与 GitHub Actions CI 完全一致）
./build.sh
./build.sh --debug

# 运行全套端到端集成测试（兼容 pytest 与 unittest，自动遍历 artifacts/demo_samples/ 25 张真实样本）
python3 tests/test_integration.py -v
# 若已安装 pytest：pytest tests/test_integration.py -v

# 查看 18 维传统特征完整定义表
python3 -m src_py.extract_trad --describe

# 批量提取传统 18 维特征（--out-npy 直接对接 YB 的 src_py/normalize.py --raw）
python3 -m src_py.extract_trad \
  --manifest artifacts/split_manifest.csv \
  --dataset-root /path/to/Original_Rose_leaf_Disease_Dataset \
  --out-npy artifacts/features_trad_18_raw.npy \
  --out-bin artifacts/features_trad_18_raw.bin \
  --verify-consistency 16

# 交 YB 仅训练集拟合标准化并导出正式 features_trad_18.bin
python3 src_py/normalize.py \
  --raw artifacts/features_trad_18_raw.npy \
  --meta artifacts/samples_meta.csv \
  --bin-out artifacts/features_trad_18.bin \
  --norm-out artifacts/trad_18_norm.json

# 单图在线预测与防泄露改名测试（待接入真实特征库与队友 C 模块）
python3 -m src_py.demo_cli \
  --image <test_leaf.jpg> \
  --feat artifacts/features_trad_18.bin \
  --meta artifacts/samples_meta.csv \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --k 3 --backend heap --lookup hash --anti-leak-test

# 基于真实 outputs/ 一键重出全部 300 DPI 高清图
python3 src_py/plots.py --all-from-outputs --outputs-dir outputs

# D10 正式合稿与终审审计
python3 src_py/assemble_report.py --meta artifacts/samples_meta.csv --out outputs/Rose_Leaf_Disease_Report_Plan3.docx
python3 src_py/assemble_report.py --audit-docx outputs/Rose_Leaf_Disease_Report_Plan3.docx --audit-data --outputs-dir outputs --meta artifacts/samples_meta.csv
```

### 2. Windows 环境（PowerShell / CMD + MinGW）
```bat
REM 编译 build\rose_engine.exe（复用 YB 的 build.bat）
build.bat

REM 运行集成测试（确保使用已安装 requirements-core.txt 的 Python）
python tests\test_integration.py -v
```

---

## 三、队友 C 模块无缝接入说明（零改动 `src_c/main.c`）

`CMakeLists.txt` 已内置自动模式切换：
1. 当前无 `src_c/cli_bridge.c` 时，自动编译 `src_c/main.c + tests/stub_handlers.c`（开发/联调桩模式）。
2. 当 XDH（`data_io.c`、`hash_table.c`、`seq_list.c`、`benchmark.c`、`confusion_graph.c`）、LWF（`max_heap.c`、`knn.c`、`test_suite.c`）、HJC（`label_map.c`、`confusion_matrix.c`）合入各自模块并添加薄桥接 `src_c/cli_bridge.c` 实现 `src_c/cli_handlers.h` 的 9 个入口后，重新运行 `./build.sh` 或 `build.bat` 即可自动切换为正式生产引擎，无需修改 `src_c/main.c`。
