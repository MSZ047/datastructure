# -*- coding: utf-8 -*-
"""报告表格内容（C）：第 6–7 章、7.5 节（表 40–52）。"""
from __future__ import annotations

import report_helpers as H
from report_helpers import FIG_DIR, fill_data_row, fill_placeholder, fill_matrix, merge_stacked_table


def fill_tables_c(doc, T):
    # ------------------------------------------------------------------ TBL40 图 3 单图预测
    t = T[40]
    fill_placeholder(
        t.cell(0, 0),
        [
            ("image", FIG_DIR / "fig3_demo_S0184.png", 6.1),
            ("caption", "图 3　测试图 S0184 与单图预测运行记录（真实 0 黑斑病；深度特征 K=1/3/5 与传统特征 K=1/5 对照；K=5 时深度预测 0、传统预测 1）"),
            ("p", "**读图**：左为原始测试图 `Black_Sport (203).jpg`（3468×3468，md5 `239e9525…`，YB 测试集，原图位于原始 Train 目录）；右为 `python src/demo_single.py --sample S0184 --k 5` 的实际输出"
                  "（`results/demo_S0184_deep_k5.log`）。步骤 01 哈希表按编号定位：h(S0184)=1117，桶内链 S1387→S0184，probes=2，命中特征行 183。"
                  "步骤 04 容量 5 大根堆：比较 1,812 次、替换 28 次、交换 41 次、耗时 2.372 ms；5 个近邻为 S0043(17.7106，行 42，黑斑病)、S0482(18.0172，行 377，霜霉病)、"
                  "S0514(18.4778，行 396，霜霉病)、S0208(18.6976，行 182，黑斑病)、S0190(18.9135，行 172，黑斑病)；步骤 05 票数 [3,2,0,0,0]、类内距离和 [55.3217,36.4950,0,0,0] → 预测 0（黑斑病）。"
                  "步骤 06 切换完整归并排序：邻居序列一致、预测一致，但比较 1,812→16,210 次；步骤 07 查不存在的 S9999：桶 1781 为空，probes=0，found=False。", {"size": 8.9, "color": H.MUTED}),
            ("p", "**同图传统特征对照**（`results/demo_S0184_traditional_k5.log`）：K=1 最近邻 S0520(2.8061，霜霉病) → 预测 1 霜霉病（错误）；K=5 近邻为 S0520、S0522、S0463、S0411（霜霉病）与 S0205（黑斑病），"
                  "票数 [1,4,0,0,0]、类内距离和 [3.3343,12.2457,0,0,0] → 仍预测 1 霜霉病（错误）。深度特征 K=1/5 均正确、K=3 误判，说明同一张图对特征与 K 均敏感；最终模型采用验证集选出的深度特征 K=1。", {"size": 8.9, "color": H.MUTED}),
        ],
        size=9.6, line=1.10,
    )

    # ------------------------------------------------------------------ TBL41 现场修改
    t = T[41]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**现场修改 1（K 值）：S0184，深度特征，K=1 → 3 → 5（大根堆）**",
            ("bullet", "近邻数 1→3→5；关键字比较 1,719→1,761→1,812 次，堆顶替换 6→21→28 次，上浮/下沉交换 0→11→41 次。K=1 最近邻 S0043(17.7106，黑斑病) → 预测 0；"
                       "K=3 近邻 S0043、S0482、S0514（后两者霜霉病）→ 票数 [1,2,0,0,0] → 预测 1 霜霉病（误判）；K=5 再纳入 S0208、S0190（均黑斑病）→ 票数 [3,2,0,0,0] → 预测 0 黑斑病。"),
            ("bullet", "测试集整体（493 张，3 次重复只影响计时、不影响预测）：K=1 453 张/91.89%，K=3 452 张/91.68%，K=5 449 张/91.08%，K=7 450 张/91.28%；"
                       "相对 K=1，K=3 有 27 张改变预测（13 张错→对、14 张对→错），K=5 有 40 张改变（18 张错→对、22 张对→错），K=1 仍为验证集选出的最优 K。"),
            "**现场修改 2（检索方法）：S0184，深度特征 K=5，ROSE_METHOD_HEAP(1) → ROSE_METHOD_SORT(0)**",
            ("bullet", "同一标准化向量、同一训练集：完整归并排序得到完全相同的邻居序列 S0043、S0482、S0514、S0208、S0190（顺序与距离逐位一致）、票数 [3,2,0,0,0] 与预测 0；"
                       "关键字比较由堆的 1,812 次变为 16,210 次（约 8.9 倍），额外空间由 82,800 B 变为 165,120 B。493 个测试查询的邻居顺序与预测一致率均为 493/493（`results/experiments.json`）。"),
            "**现场修改 3（特征分支）：同一 S0184，改用传统 58 维特征**",
            ("bullet", "K=1 最近邻 S0520(2.8061，霜霉病) → 预测 1 霜霉病（错误）；K=5 票数 [1,4,0,0,0]、类内距离和 [3.3343,12.2457,0,0,0] → 仍预测 1 霜霉病（错误）。"
                       "同一张图从深度特征换成传统特征后由正确变为错误，说明特征表达是准确率差异的主因（测试集深度 91.89% 对传统 84.18%）。"),
            "**边界**：哈希表查不存在的 S9999 → 桶 1781 为空、probes=0、found=False，不抛异常；查 S0184 → 桶 1117、probes=2、row=183。",
        ],
        size=9.7, line=1.13,
    )

    # ------------------------------------------------------------------ TBL42 深度特征混淆矩阵
    t = T[42]
    cm = [
        ["真实／预测", "0", "1", "2", "3", "4", "行合计"],
        ["0 黑斑病", 63, 5, 0, 1, 0, 69],
        ["1 霜霉病", 11, 52, 0, 0, 0, 63],
        ["2 干叶", 0, 0, 142, 0, 0, 142],
        ["3 健康叶", 0, 0, 0, 132, 2, 134],
        ["4 虫孔", 4, 0, 0, 17, 64, 85],
        ["列合计", 78, 57, 142, 150, 66, 493],
    ]
    fill_matrix(t, cm, size=9.8)

    # ------------------------------------------------------------------ TBL43 误分案例（3 行）
    t = T[43]
    H.ensure_rows(t, 3)
    cases = {
        1: ["S0193", "0 黑斑病", "1 霜霉病\n（K=1、K=5）",
            "叶面深褐色小斑点分散、整叶仍偏绿，全局特征更接近霜霉病。最近邻 S0514 距离 17.2854（霜霉病），K=1 判为 1；K=5 近邻中 S0514、S0506、S0442、S0546 为霜霉病，"
            "S0052 为黑斑病，票数 [1,4,0,0,0] → 仍判 1；黑斑病→霜霉病共 5 张。"],
        2: ["S0481", "1 霜霉病", "0 黑斑病\n（K=1；K=5 改判 1）",
            "叶片明显黄化、边缘卷曲并伴右侧大块破损，青蓝背景。最近邻 S0163(25.0178，黑斑病) → K=1 判 0；K=5 近邻中 S0506(25.2018)、S0486(26.3224)、S0651(26.3817)、"
            "S0437(26.6409) 均为霜霉病，票数 [1,4,0,0,0] → K=5 改判 1 正确；霜霉病→黑斑病共 11 张，是第二大误分类对。"],
        3: ["S2247", "4 虫孔", "3 健康叶\n（K=1、K=5）",
            "叶偏黄绿、右下小孔透白不明显，颜色接近健康叶。最近邻 S1843 距离 19.0788（健康叶）；K=5 近邻中 S1843、S1438、S1382、S1538 也为健康叶，"
            "仅 S2092(19.8180) 为虫孔，票数 [0,0,0,4,1] → 预测 3；虫孔→健康叶 17 张，占深度误分 40 张的 42.5%。"],
    }
    for ri, vals in cases.items():
        fill_data_row(t, ri, vals, size=8.8, line=1.06, aligns=["center", "center", "center", "left"],
                      valigns=["center", "center", "center", "top"], fills=False,
                      bolds=[True, False, False, False])
        H.set_row_fill(t.rows[ri], H.ROW_FILL_A if ri % 2 == 1 else H.ROW_FILL_B)

    # ------------------------------------------------------------------ TBL44 误分讨论
    t = T[44]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**深度特征误分结构（40/493）**：虫孔→健康叶 17、霜霉病→黑斑病 11、黑斑病→霜霉病 5、虫孔→黑斑病 4、健康叶→虫孔 2、黑斑病→健康叶 1，干叶 0 误分。"
            "与 6.2 节逐项一致：召回率最低为虫孔 64/85=75.29%，黑斑病 63/69=91.30%，霜霉病 52/63=82.54%，健康叶 132/134=98.51%，干叶 142/142=100%；"
            "精确率最低为黑斑病 63/78=80.77%，健康叶 132/150=88.00%，霜霉病 52/57=91.23%，虫孔 64/66=96.97%，干叶 142/142=100%。口径：P=对角线÷列合计，R=对角线÷行合计，F1=2PR/(P+R)。",
            "**容易混淆的类别**：① 虫孔与健康叶（深度 17+2=19 张，传统 32+19=51 张）——浅色或黄绿色叶片上的细小虫孔经 224×224 中心裁剪后对比度很弱，"
            "ImageNet 预训练特征更关注叶色与全局纹理，容易把孔洞当作叶片纹理或把带孔叶片判为健康叶，S2247 即典型；② 霜霉病与黑斑病（深度 11+5=16 张，传统 8+3=11 张）——"
            "两者都表现为黄化与褐斑，病斑边缘与大小的差异在全局平均池化后被部分稀释，S0481 的 5 个近邻中 4 个霜霉病、1 个黑斑病，K=1 误判而 K=5 改判正确；"
            "③ 干叶与其他类差异显著，深度特征 142/142 全部正确。",
            "**两类特征对照**：传统 78 个误分中，健康叶与虫孔互混 51 个（3→4 19 个、4→3 32 个）、健康叶→黑斑病 6 个、黑斑病→健康叶 3 个；"
            "深度特征把这三项分别降到 19、0、1 个（健康叶→黑斑病清零），误分总数 78→40。类别不均衡（训练集干叶 499、霜霉病 222）"
            "未造成干叶漏检，但少数类虫孔、霜霉病被邻近类吸收的趋势仍在；K=1 对边界样本敏感（S0184 K=1 对、K=3 错、K=5 对；S0481 K=1 错、K=5 对），"
            "后续可尝试距离加权投票或类别均衡采样。",
        ],
        size=9.8, line=1.13,
    )

    # ------------------------------------------------------------------ TBL45 结论与反思
    t = T[45]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**分类结果**：深度 512 维特征 + 自编 KNN（K=1，大根堆）测试集 453/493=91.89%，比传统 58 维特征的 415/493=84.18% 高 7.71 个百分点；"
            "验证集 219/245=89.39%，两种特征选参均为 K=1。深度特征五类 F1 为 0.8477（虫孔）～1.000（干叶），宏平均 F1=0.9002；"
            "选择预训练 ResNet18 深度特征 + 自编分类器，解决的是“手工颜色/纹理特征对细小虫孔与早期病斑表达不足”的问题，且未微调模型、未做数据增强，训练与复现成本低。",
            "**结构效果**：在结果完全等价（493/493 邻居顺序与预测一致）的前提下，容量 K=5 的大根堆把仅近邻筛选阶段的中位数由 110.57 ms 降到 11.17 ms（约 9.90 倍），"
            "关键字比较由 7,985,908 次降到 916,895 次（约 8.71 倍），私有空间由 165,120 B 降到 82,800 B；全流程因距离计算占主导，"
            "只由 911.68 ms 降到 821.16 ms（约 9.9%）。哈希表查 2,458 个真实编号 ASL=1.3303（顺序扫描 1,229.5），耗时 2.544 ms 对 143.452 ms（约 56.4 倍）。",
            "**付出的代价**：深度特征离线提取 78.37 s（传统 44.8 s），维度 512（传统 58，存储约 8.8 倍）；测试集批量预测（K=1，493 张）深度 823.64 ms（1.671 ms/查询）、"
            "传统 53.97 ms（0.109 ms/查询），约 15.3 倍；结构实验 K=5 的深度全流程为 1.6656 ms/查询。哈希表只做“编号→行号”，不参与距离与投票，空间为 4,919 个桶指针 + 2,458 个结点。",
            "**调试问题与修正**：初版近重复阈值 `--near-dup 2` 把 dHash 汉明距离为 2 的 3 对原图误判为重复，有效样本降为 2,455（当时训练 1,718/验证 247/测试 490）；"
            "逐对查看原图并运行 `src/check_dhash.py` 统计全库两两距离（≤1 的对数为 0，最小值为 2 且恰为这 3 对，距离 3 有 14 对）后，把阈值收紧为 1，"
            "2,458 张全部保留；随后接入团队统一划分清单 `artifacts/split_manifest.csv`（YB，dHash 簇分组、阈值 0，训练 1,720/验证 245/测试 493），并重做特征缓存对齐、指标与全部图表。"
            "整理 P2 图时还发现文字“最小值=3”与统计不符，已修正为“最小值 2（3 对）、≤1 的对数为 0”。",
            "**不足与改进**：① 单一数据集、单一划分清单，统计稳定性仍需交叉验证复核；② 冻结特征 + KNN 要保存 1,720 个 512 维向量，单查询距离 O(nd) 占全流程约 98.6%；"
            "可先用 SIMD/OpenMP/向量化优化距离计算（直接作用于主耗时），更大规模时再引入 KD-tree、ball tree 或近似最近邻索引；③ 类别不均衡与虫孔→健康叶混淆，"
            "可尝试距离加权投票、类别权重或代价敏感学习；④ 可微调 ResNet18 最后一个残差阶段，在相同验证协议下与冻结特征比较；⑤ 增加复杂背景、多叶、多病害的真实场景测试以检验泛化。",
        ],
        size=9.7, line=1.13,
    )

    # ------------------------------------------------------------------ TBL46 分工（3 人）
    t = T[46]
    H.ensure_rows(t, 3)
    team = {
        1: ["姓名〔待填〕\n学号〔待填〕",
            "数据清点、去重阈值复核与团队统一 7∶1∶2 划分清单（YB）映射；传统 58 维与 ResNet18 512 维特征提取、缓存与标准化。",
            "`src/prepare_data.py`（scan_raw、apply_manifest_split）；`src/features.py`（traditional_features、extract_deep_features）；`src/scaler.py`",
            "data/split.csv、inventory.json、class_inventory.csv；features_*.npz 与 *_meta.json；图 P2 所示阈值修正"],
        2: ["姓名〔待填〕\n学号〔待填〕",
            "C11 容量 K 大根堆（上浮、替换堆顶、下沉、堆内排序）与链地址法哈希表（头插、查找、删除、统计）；ctypes 封装；结构测试与验收样例。",
            "`native/rose_core.c/.h`（heap_push、sort_small、rose_select、ht_hash、rose_ht_*、rose_vote）；`src/rose_core.py`；`src/check_acceptance.py`",
            "results/acceptance_tests.json、demo_heap_steps.json；图 S1/S2；表 A2；native/build/rose_core.dll"],
        3: ["姓名〔待填〕\n学号〔待填〕",
            "自编 KNN 选参与批量预测流程；实验一/二编排与 3 次重复计时；单图演示、误分分析、图表与报告生成。",
            "`src/run_pipeline.py`；`src/run_experiments.py`；`src/demo_single.py`；`src/make_figures.py`；`src/build_report.py`",
            "results/metrics.json、experiments.json、scaling_structure.csv、predictions_*.csv、demo_S0184_*.log；图 2–4、图 6-1"],
    }
    for ri, vals in team.items():
        fill_data_row(t, ri, vals, size=8.8, line=1.05, aligns=["center", "left", "left", "left"],
                      valigns=["center", "top", "top", "top"], fills=False)
        H.set_row_fill(t.rows[ri], H.ROW_FILL_A if ri % 2 == 1 else H.ROW_FILL_B)

    # ------------------------------------------------------------------ TBL47 个人总结
    t = T[47]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**成员一（姓名〔待填〕，负责数据与特征）**：实现数据清点、dHash 阈值复核、团队统一划分清单（YB）映射与两套特征提取，理解顺序表/数组行号与 `Standardizer` 训练集统计量的作用。"
            "可替代方法：传统 58 维特征可换 HOG/LBP 或其他颜色-纹理组合；深度特征可换 ResNet50、ViT 或对 ResNet18 微调。现场修改：`--near-dup` 由 2 改为 1 后 3 对全部保留"
            "（2,458 张，YB 统一划分 1,720/245/493），并重新对齐特征缓存；深度特征使测试准确率由 84.18% 提升到 91.89%（+7.71 个百分点）。",
            "**成员二（姓名〔待填〕，负责 C11 核心结构）**：实现容量 K 大根堆（`heap_push` 上浮/替换堆顶/下沉、`sort_small`）与链地址法哈希表（`rose_next_prime`、`ht_hash`、"
            "头插、覆盖、删除、probes 统计），并通过验收样例 A–E、500 组随机三方对拍与 100 组堆不变式验证。可替代方法：堆可用完整归并排序或快速选择；"
            "哈希表可用开放定址法、排序数组二分或顺序扫描（ASL 1,229.5）。现场修改：S0184 深度 K=5→3 后堆比较 1,812→1,761、替换 28→21、交换 41→11，预测由 0 变为 1（K=3 误判霜霉病）；"
            "K=5 切换为归并排序后邻居与预测完全一致，但比较 1,812→16,210。",
            "**成员三（姓名〔待填〕，负责分类流程、实验与演示）**：实现验证集选参、批量预测、结构对照实验、单图演示和图表/报告生成；组织 3 次重复计时取中位数与误分分析。"
            "可替代方法：K 可取 1/3/5/7，投票可改距离加权，检索可改线性扫描或索引结构。现场修改：K=1→3/5/7 时深度测试准确率 91.89%→91.68%→91.08%→91.28%，"
            "验证集选参仍为 K=1；切换 heap/full_sort 时邻居顺序与预测不变（493/493）。答辩重点：距离计算占全流程约 98.6%，堆只优化筛选阶段；哈希表只做“编号→行号”，不参与投票。",
        ],
        size=9.6, line=1.12,
    )

    # ------------------------------------------------------------------ TBL48 复现步骤
    t = T[48]
    rows = {
        1: ["环境与依赖",
            "Windows 11（代码同时适配 Linux）；Intel Core Ultra 7 255HX（20 逻辑核）；内存 15.36 GB；RTX 5060 8 GB（未使用，CPU 推理）。"
            "Python 3.13.4、torch 2.16.0+cpu、torchvision 0.29.2+cpu、numpy 2.5.5、Pillow 12.3.0、matplotlib 3.11.2、python-docx 1.2.0；"
            "C11 编译器 ziglang 0.17.1（`zig cc`）。安装与构建：`pip install -r requirements.txt`；`python native/build.py` → "
            "`native/build/rose_core.dll`（Linux 为 `librose_core.so`）。"],
        2: ["准备数据",
            "原始数据 `data/real/Original_Rose_leaf_Disease_Dataset/{Train,Test}/<5 类英文目录>/`（由 `F:\\选题3-数据集\\ros\\Original_Rose_leaf_Disease_Dataset.zip` 解压，仅 Original 2,458 张）。"
            "命令：`python src/prepare_data.py --raw data/real/Original_Rose_leaf_Disease_Dataset --out data --seed 42 --near-dup 1 --split-manifest artifacts/split_manifest.csv`。"
            "输出：`data/split.csv`（含 sample_id、label、split、path、md5、dhash、尺寸；`split` 按 `rel_path` 逐张映射团队清单 YB）、"
            "`data/inventory.json`、`data/class_inventory.csv`；校验：`PIL.Image.verify`、MD5 精确去重、dHash 汉明距离 ≤1，以及清单 2,458 行的路径/标签/数量一致性；"
            "复核脚本 `python src/check_dhash.py` → `results/dhash_pairs.txt`；结果 2,458 张（1,720/245/493），排除 0 张。"],
        3: ["运行分类器",
            "特征：`python src/features.py --which trad`（44.8 s）、`python src/features.py --which deep`（78.37 s，已有缓存则复用）→ `data/features_traditional.npz`、"
            "`data/features_deep.npz`。验证选参与测试评估：`python src/run_pipeline.py` → `results/metrics.json`、`results/predictions_traditional_test.csv`、"
            "`results/predictions_deep_test.csv`。单图：`python src/demo_single.py --sample S0184 --k 5 --feature deep --log results/demo_S0184_deep_k5.log`；"
            "传统特征分支加 `--feature traditional`；外部图片用 `--image <图片路径>`（只读像素）。"],
        4: ["复现实验",
            "验收与步进：`python src/check_acceptance.py` → `results/acceptance_tests.json`、`results/demo_heap_steps.json`。对照实验：`python src/run_experiments.py` → "
            "`results/experiments.json`、`results/scaling_structure.csv`（3 次重复取中位数，结构对照、哈希查找、规模扩展、K 敏感性）。图表：`python src/make_figures.py` → `report/figures/*.png`。"
            "报告：`python src/build_report.py` → `report/玫瑰花叶病虫害检测系统_课程设计报告.docx`（图 1–4、图 6-1 与全部表格）。"],
    }
    for ri, vals in rows.items():
        fill_data_row(t, ri, vals, size=8.8, line=1.07, aligns=["center", "left"],
                      valigns=["center", "top"], fills=False)
        H.set_row_fill(t.rows[ri], H.ROW_FILL_A if ri % 2 == 1 else H.ROW_FILL_B)

    # ------------------------------------------------------------------ TBL49 P1 阶段成果
    t = T[49]
    rows = {
        1: ["第 2 天\n12-28 上午",
            "选型与草图：确定方案三（ResNet18 深度特征 + 自编 KNN + 容量 K 大根堆 + 链地址法哈希表），画出离线/在线系统流程草图。",
            "表 1-1（TBL2）选型说明、图 1 系统流程图、表 S1/S2 草图",
            "原始 Train/Test 划分不可沿用 → 合并全部原图，采用团队统一清单（YB，dHash 簇分组后分层 7∶1∶2）；明确预测只允许使用图像内容。"],
        2: ["第 5 天\n12-28 15:26–15:35",
            "首次运行：完成数据清点、去重阈值复核、划分与两套特征首轮提取（传统 44.8 s、深度 78.37 s）。",
            "data/split.csv、data/inventory.json、data/features_traditional.npz、data/features_deep.npz；图 P2",
            "初版 `--near-dup 2` 误排 3 张有效原图（2,455 张）→ 逐对看图并统计 dHash 距离，把阈值收紧为 1。"],
        3: ["第 7 天\n12-28 15:29–15:39",
            "结构联调：编译 C11 核心；堆/哈希表与 KNN 流程联调；验收样例 A–E、等距、K>n、冲突链等测试。",
            "native/rose_core.c、native/build/rose_core.dll、results/acceptance_tests.json、results/demo_heap_steps.json、图 S1/S2、表 A2",
            "K=1 时堆 swaps=0（只替换堆顶不下沉）；E 与 B 等距但编号更大被丢弃；修正报告草稿中距离和口径，统一按 (距离,编号) 比较。"],
        4: ["第 9 天\n12-28 15:42",
            "对照验证：实验一（传统 vs 深度，K=1/3/5 选参）、实验二（堆 vs 归并排序、哈希 vs 扫描、规模扩展、K 敏感性），3 次重复取中位数。",
            "results/metrics.json、results/experiments.json、results/scaling_structure.csv、图 2、图 4-1",
            "全流程堆加速约 9.9%（911.68→821.16 ms）→ 定位到距离计算占主导；确认堆只优化筛选阶段并调整结论表述。"],
        5: ["第 10 天\n12-28 15:46 / 12-29",
            "现场复现：单图演示日志、误分案例与图表、报告生成与 PDF 检查。",
            "results/demo_S0184_deep_k5.log、results/demo_S0184_traditional_k5.log、report/figures/、本报告",
            "图 P2 初稿误写“dHash 最小值=3”，与统计脚本（最小值 2，3 对；≤1 为 0 对）不符 → 修正文字并重新生成图与报告。"],
    }
    for ri, vals in rows.items():
        fill_data_row(t, ri, vals, size=8.8, line=1.06, aligns=["center", "left", "left", "left"],
                      valigns=["center", "top", "top", "top"], fills=False)
        H.set_row_fill(t.rows[ri], H.ROW_FILL_A if ri % 2 == 1 else H.ROW_FILL_B)

    # ------------------------------------------------------------------ TBL50 图 P2（堆叠初版/复核）
    merge_stacked_table(
        T[50],
        "初版（上）→ 复核（下）　dHash 近重复阈值由 2 收紧为 1：3 对候选原图全部保留，有效样本 2,455 → 2,458",
        [
            ("figP2_initial.png", 2.95, "初版（上）：--near-dup 2，3 对被判近重复并排除，有效 2,455 张"),
            ("figP2_revised.png", 2.95, "复核（下）：--near-dup 1，有效 2,458 张（YB 统一划分 1,720 / 245 / 493）；全库两两 dHash 距离最小值 2（3 对），≤1 为 0 对"),
        ],
    )

    # ------------------------------------------------------------------ TBL51 P2 核验要点
    t = T[51]
    rows = {
        1: ["复现条件",
            "输入：Original 原图 2,458 张（`data/real`）；初版命令 `python src/prepare_data.py --raw data/real --out data --seed 42 --near-dup 2`（2026-12-28 15:20 前后）；"
            "初版输出与截图：`report/figures/figP2_initial.png`（有效 2,455，异常重复 3 对：Insect_Hole 24/79、Healthy_Leaf 224/269、Healthy_Leaf 277/278）。"],
        2: ["判断依据",
            "日志“近重复(dhash 汉明距离=2)：3 对”；逐对打开原图可见 3 对叶片的轮廓、孔洞位置与叶色明显不同，不是重复图。dHash 只比较 64 位相邻亮度大小关系，"
            "白底单叶图缩略后布局相近，距离 2 属偶然相近；真正重复应要求几乎完全相同的 64 位模式。定位到 `prepare_data.py` 的 `scan_raw()` 中 `hamming(dhash) <= near_dup_threshold` 判定。"],
        3: ["修改或验证",
            "把 `--near-dup` 由 2 改为 1；新增 `src/check_dhash.py` 统计全库两两距离（`results/dhash_pairs.txt`：≤1 的对数 0，最小 2 且恰为上述 3 对，距离 3 有 14 对）；"
            "随后接入团队统一划分清单 `artifacts/split_manifest.csv`（YB，dHash 簇分组、阈值 0），依次重跑 prepare_data、features、run_pipeline、run_experiments、make_figures、build_report。"
            "本人负责部分：〔待填〕（数据复核／特征重提／指标与图 P2 复核）。"],
        4: ["复测结论",
            "阈值 1 下有效样本 2,458（YB 统一划分 1,720/245/493），排除 0；MD5 精确去重仍生效；全库两两 dHash 距离最小值 2（3 对），≤1 为 0 对；第 2–6 章全部指标与图 P2 均在 2,458 张上重新生成。"
            "仍存在的限制：dHash 只适合筛除近似重复，不能替代人工看图复核，也不能用于不同类别间的语义去重；若原图分辨率或裁剪变化更大，需改用更稳健的感知哈希或特征相似度。"],
    }
    for ri, vals in rows.items():
        fill_data_row(t, ri, vals, size=8.9, line=1.08, aligns=["center", "left"],
                      valigns=["center", "top"], fills=False)
        H.set_row_fill(t.rows[ri], H.ROW_FILL_A if ri % 2 == 1 else H.ROW_FILL_B)

    # ------------------------------------------------------------------ TBL52 个人答辩准备
    t = T[52]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**换参数 K（S0184，深度特征，K=5 → 3）**：堆容量由 5 变 3；`rose_select` 的关键字比较 1,812→1,761 次、替换 28→21 次、上浮/下沉交换 41→11 次；"
            "近邻去掉 S0208、S0190，只剩 S0043、S0482、S0514；票数 [3,2,0,0,0]→[1,2,0,0,0]，预测由 0 黑斑病变为 1 霜霉病（K=3 误判）。保持不变：标准化向量、欧氏距离、关键字 `(距离,编号)` 的比较规则、"
            "堆顶为 K 个中最差者的性质，以及与完整归并排序的邻居顺序一致。复核位置：`native/rose_core.c` 的 `rose_select()`/`heap_push()`；`results/demo_S0184_deep_k5.log`；"
            "重跑 `python src/demo_single.py --sample S0184 --k 3`。",
            "**换输入 E 的距离（验收样例，K=3：E 的距离 2 → 1.5）**：A–E 其余不变。E 先与堆顶 B(2.0) 比较，因 1.5<2.0 被接受，替换堆顶并下沉（replacements 1→2，swaps 仍为 1）；"
            "堆由 [B:2, D:1, C:1] 变为 [E:1.5, D:1, C:1]，排序后近邻 C(1.0)、D(1.0)、E(1.5)；票数 [1,1,0,1,0]（E→0、D→1、C→3 各一票），"
            "类内距离和 [1.5,1.0,0,1.0,0]；1 类与 3 类同为 1.0，取类别编号小者 → 预测 1 霜霉病（与原结果相同）。总比较次数 6→8（E 这一步由 1 次变为 3 次），替换 1→2，交换 1→1。"
            "复核位置：`results/acceptance_tests.json`、`results/demo_heap_steps.json`、`src/check_acceptance.py`。",
            "**换方法（heap → full_sort）**：S0184、深度 K=5 下邻居序列、票数与预测都不变，只有比较次数 1,812→16,210、额外空间 82,800→165,120 B 变化；"
            "**换编号（S0184 → S9999）**：哈希桶 1781 为空，probes=0，found=False，不抛异常。答辩时应先说明“哪些量必须不变”（邻居顺序、预测、`heap[0]` 最差性质、哈希 size=2,458），"
            "再说明“哪些量会变”（比较/替换/交换次数、桶号与链长、耗时）。",
        ],
        size=9.8, line=1.14,
    )
