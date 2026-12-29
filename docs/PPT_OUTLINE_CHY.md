# 玫瑰叶片病害检测系统（方案三 v2.0）10 页答辩 PPT 蓝图（CHY）

> 目标总时长：**8–10 分钟汇报 + 现场实机 Demo + 评委 Q&A**  
> 分工原则：五名成员（CHY / YB / XDH / LWF / HJC）均有独立主讲页与答辩对口板块；所有实测数据槽位均严格绑定 `outputs/` 真实文件（`{{BIND:...}}`），严禁在未跑完真实实验前手填虚假指标。

---

## 1. 10 页 PPT 逐页设计蓝图

| 页码 | 页面标题 | 主讲人 | 预计时长 | 核心内容要点 | 指定配图 / 表格 |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **Slide 1** | **封面与问题背景**：玫瑰叶片五类病害智能检测（方案三 v2.0） | CHY | 0.5 min | 课题痛点（5 类叶片病害识别：黑斑病/霜霉病/干叶/健康叶/虫孔）；项目定位：不止做分类准确率，更深挖底层数据结构效率与防泄露工程闭环；团队五人分工总览表 | 5 类病害示例缩略图（真实数据集抽样） |
| **Slide 2** | **系统整体架构与 `RFEAT001` 跨语言协议** | CHY | 1.0 min | Python 特征工程/演示层 + 纯 C11 `rose_engine` 推理引擎解耦设计；24 字节小端二进制协议 `RFEAT001`（零精度损失、跨 Windows/WSL 无 ABI 坑）；9 大 CLI 子命令与路径/标签物理隔离红线 | **`图 1`** (`outputs/figures/fig1_system_architecture.png`) |
| **Slide 3** | **数据集构建、防泄露划分与双路特征工程** | YB + CHY | 1.2 min | YB：`seed=42` 分层 7:1:2 划分、仅 `train` 集拟合 `norm_stats.json`、冻结 ResNet18 512 维深度特征；CHY：纯 `NumPy+Pillow` 传统 18 维病理视觉特征（`256×256`、暗像素占比/超绿指数/Sobel/拉普拉斯、单图与批量严格同源） | 18 维病理特征精简对照表 + 数据集切分表 |
| **Slide 4** | **核心数据结构（一）：底层二进制 I/O 与链地址哈希表** | XDH | 1.0 min | `RFEAT001` 零冗余读取与样本记录管理；链地址法（Separate Chaining）哈希表解决样本 ID 冲突、负载因子与 $O(1)$ 均摊检索；冲突链表插入与查找缺失键的真实轨迹剖析 | **`图 S1`** (`outputs/figures/figS1_hash_collision.png`) |
| **Slide 5** | **核心数据结构（二）：固定容量 $K$ 最大堆 Top-$K$ KNN** | LWF | 1.2 min | 为什么求最小 $K$ 个距离要用**最大堆**（堆顶即第 $K$ 近“门槛”，新距离更小则替换堆顶并下滤）；$O(N \log K)$ 时间 / $O(K)$ 额外空间 vs 全排序 $O(N \log N)$ / $O(N)$；三级确定性平票规则（票数 → 距离和 `1e-12` → 类别 ID）与 `verify-equiv` 零差异校验 | **`图 S2`** (`outputs/figures/figS2_maxheap_siftdown.png`) + **`图 A1`** (`outputs/figures/figA1_knn_heap_flowchart.png`) |
| **Slide 6** | **实验一：特征表达对照（传统 18 维 vs 深度 512 维）** | HJC + CHY | 1.0 min | 严格控制变量（同划分、同 C11 堆排 KNN、同最优 $K=$ `{{BIND:best_k}}` 〔待回填：outputs/select_k.csv〕）；对比测试集准确率 `{{BIND:trad_accuracy_pct}}` → `{{BIND:deep_accuracy_pct}}` 〔待回填：outputs/cm_deep.csv〕（`{{BIND:acc_gain_pp}}` 个百分点）及宏平均 F1；展示双 5×5 混淆矩阵热力图并解读各类召回率差异与翻盘清单 | **双混淆矩阵图** (`outputs/figures/cm_dual_comparison.png`) |
| **Slide 7** | **实验二：数据结构与算法实测性能剖析** | XDH + LWF | 1.0 min | 固定 512 维特征、`trials=` `{{BIND:bench_trials}}` 〔待回填：outputs/bench.json〕 取中位数 + 确定性 `OpsCounter`；Top-$K$ 最大堆加速 `{{BIND:knn_speedup}}`、比较次数下降 `{{BIND:knn_cmp_reduction}}` 〔待回填：outputs/bench.json〕；哈希表检索加速 `{{BIND:lookup_speedup}}` 〔待回填：outputs/bench.json〕 并客观披露建表耗时 `{{BIND:lookup_hash_build_ms}}` ms 与额外内存权衡 | **`图 2`** (`outputs/figures/fig2_bench_comparison.png`) |
| **Slide 8** | **单图在线识别演示复合图与误分案例剖析** | HJC + CHY | 0.8 min | CHY：展示单图在线预测复合图（查询原图 + 5 类投票与距离和 + Top-$K$ 近邻明细）；HJC：结合双混淆矩阵最大单向混淆对（传统 `{{BIND:cm_trad_top_err}}` vs 深度 `{{BIND:cm_deep_top_err}}` 〔待回填：outputs/cm_deep.csv〕）及 `plots.py --find-flips` 筛选的翻盘样本清单给出病理学误差解释 | **`图 3`** (`outputs/figures/fig3_single_predict_demo.png`) |
| **Slide 9** | **现场实机演示与防泄露自证（Live Demo）** | CHY 主控 + LWF 配合 | 1.5 min | 四连现场命令实证：① 单图预测（`heap` vs `sort` 结果全等 + 比较次数对比）；② 黑盒恶意改名防泄露测试（`0_fake_HealthyLeaf.jpg`）；③ 评委任意改参跑 `test-ae --e-dist 1.5 --trace` 现场追踪最大堆淘汰；④ D10 报告自动对账审计返回退出码 0 | 终端实时录屏/切屏演示（附备份截图） |
| **Slide 10** | **工程交付总结、团队贡献与 Q&A** | 全员（CHY 收尾） | 0.5 min | 复盘三大核心收获（算法效率可量化、防泄露可黑盒验证、交付质量可程序审计）；五人代码与文档独立贡献清单；局限性与后续演进（空间分块传统特征、常驻推理服务）；欢迎评委提问 | 团队模块贡献矩阵表 |

---

## 2. Slide 9 现场实机演示命令清单（Live Demo Checklist）

答辩前 15 分钟务必按以下顺序完整预演一次，并在终端保留清晰大号字体（建议 16pt+，浅色或高对比度主题）：

### Demo 1：单图端到端推理与双后端等价性对比（CHY）
```bash
# 1) 使用固定容量 K 最大堆后端进行单图预测
python3 src_py/demo_cli.py \
  --image <REAL_TEST_IMAGE_PATH> \
  --feat artifacts/features_trad_18.bin \
  --meta artifacts/samples_meta.csv \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --k 3 --backend heap --lookup hash

# 2) 切换为全量归并排序后端预测同一张图（现场对比 pred_label / neighbors 全等，但 ops.comparisons 显著不同）
python3 src_py/demo_cli.py \
  --image <REAL_TEST_IMAGE_PATH> \
  --feat artifacts/features_trad_18.bin \
  --meta artifacts/samples_meta.csv \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --k 3 --backend sort --lookup hash
```
- **现场讲点**：指出输出 JSON 中的 `stub_mode: false`、`pred_label_zh`、`neighbors` Top-3 真实欧氏距离，以及 `heap` 与 `sort` 预测完全一致而 `ops.comparisons` 显著下降的实时数字。

### Demo 2：黑盒防泄露恶意改名测试（CHY）
```bash
# 将真实黑斑病叶片原样复制并重命名为极具误导性的 0_fake_HealthyLeaf.jpg 进行双路对比
python3 src_py/demo_cli.py \
  --image <REAL_BLACK_SPOT_IMAGE_PATH> \
  --feat artifacts/features_trad_18.bin \
  --meta artifacts/samples_meta.csv \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --anti-leak-test
```
- **现场讲点**：展示终端断言输出 `L2_diff = 0.0` 且 `pred_label_id`、`votes`、`neighbors` 逐字一致，直接粉碎“读文件名作弊”质疑。

### Demo 3：评委现场改参验证最大堆动态淘汰与平票规则（LWF 配合）
```bash
# 评委可任意指定 --e-dist（如 1.5），现场打印最大堆淘汰与下滤步骤追踪
./build/rose_engine test-ae --e-dist 1.5 --trace
```
- **现场讲点**：由 LWF 逐行讲解堆顶淘汰条件（`1.5 < 2.0` 触发替换堆顶 `C` 并下滤维护最大堆性质）及后续投票平票判定。

### Demo 4：全量等价性与 D10 报告数学对账审计（CHY 收尾）
```bash
# 一键审计终稿 Word 文档（零占位符/零方案一二残页）并核对 outputs/ 真实混淆矩阵与 bench.json
python3 src_py/assemble_report.py \
  --audit-docx outputs/Rose_Leaf_Disease_Report_Plan3.docx \
  --audit-data \
  --outputs-dir outputs \
  --meta <REAL_SAMPLES_META_CSV>
```
- **现场讲点**：展示退出码 `0` 与 `[AUDIT PASS]` 输出，证明报告中每一个表格数字均与真实实验输出文件精确到 $10^{-9}$ 一致。

---

## 3. PPT 实测数据绑定清单（严禁手工估算）

在真实实验全部落盘后，逐项从 `outputs/` 对应文件提取并核对（需与 `outputs/Rose_Leaf_Disease_Report_Plan3.docx` 逐位一致）：

| 所在幻灯片 | 数据绑定令牌 | 真实数据源文件 | 核对要求 |
| :---: | :--- | :--- | :--- |
| Slide 6 | `{{BIND:best_k}}` | `outputs/select_k.csv` / `outputs/bench.json` | 必须来自验证集选优，非测试集 |
| Slide 6 | `{{BIND:trad_accuracy_pct}}` / `{{BIND:trad_macro_f1}}` | `outputs/cm_trad.csv` | 满足 `sum(diag)/sum(all)` 精确对账 |
| Slide 6 | `{{BIND:deep_accuracy_pct}}` / `{{BIND:deep_macro_f1}}` | `outputs/cm_deep.csv` | 满足 `sum(diag)/sum(all)` 精确对账 |
| Slide 6 | `{{BIND:acc_gain_pp}}` | `outputs/cm_trad.csv` + `outputs/cm_deep.csv` | 精确等于 `(deep_acc - trad_acc) * 100` |
| Slide 7 | `{{BIND:n_train}}` / `{{BIND:n_test}}` / `{{BIND:bench_trials}}` | `outputs/bench.json` | `n_test` 必须等于 `cm_deep.csv` 总和 |
| Slide 7 | `{{BIND:knn_sort_ms}}` / `{{BIND:knn_heap_ms}}` / `{{BIND:knn_speedup}}` | `outputs/bench.json` | 中位耗时比值与 `图 2` 标注一致 |
| Slide 7 | `{{BIND:knn_sort_cmp}}` / `{{BIND:knn_heap_cmp}}` / `{{BIND:knn_cmp_reduction}}` | `outputs/bench.json` | 硬件无关确定性比较计数 |
| Slide 7 | `{{BIND:lookup_scan_ms}}` / `{{BIND:lookup_hash_ms}}` / `{{BIND:lookup_speedup}}` | `outputs/bench.json` | 同页附注 `{{BIND:lookup_hash_build_ms}}` ms |
| Slide 8 | `{{BIND:cm_trad_top_err}}` / `{{BIND:cm_deep_top_err}}` | `outputs/cm_trad.csv` / `outputs/cm_deep.csv` | 与 `cm_dual_comparison.png` 最大误判格一致 |

---

## 4. 防意外预案（答辩日备份检查表）
1. 提前将 Demo 1–4 真实终端运行录屏或高分辨率截图放入隐藏备用页，仅在教室电脑环境故障时启用；
2. 确认 Windows 终端已执行 `chcp 65001` 与 `set PYTHONUTF8=1`（WSL Linux 默认 UTF-8），防止中文类别名乱码；
3. 携带 `outputs/Rose_Leaf_Disease_Report_Plan3.docx` 与 PDF 导出双版本，以及 300 DPI `outputs/figures/*.png` 原始图片文件夹以备评委放大细节核查。
