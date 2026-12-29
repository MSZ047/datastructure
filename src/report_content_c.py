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
            ("image", FIG_DIR / "fig3_demo_S0170.png", 6.1),
            ("caption", "图 3　测试图 S0170 与单图预测运行记录（真实 0 黑斑病；深度特征 K=1/3/5 与传统特征 K=1/5 对照；深度 K=1/3/5 均正确，传统 K=1 正确、K=5 误判霜霉病）"),
            ("p", "**读图**：左为原始测试图 `Black_Sport (191).jpg`（3468×3468，md5 `6c6e54b3…`，YB 测试集，原图位于原始 Train 目录）；右为 `python src/demo_single.py --sample S0170 --k 5` 的实际输出"
                  "（`results/demo_S0170_deep_k5.log`）。步骤 01 哈希表按编号定位：h(S0170)=982，桶内链 S1373→S0170，probes=2，命中特征行 169。"
                  "步骤 04 容量 5 大根堆：比较 1,806 次、替换 27 次、交换 36 次、耗时 1.750 ms；5 个近邻为 S0159(17.8939，行 158，黑斑病)、S0162(18.5412，行 161，黑斑病)、"
                  "S0221(18.7531，行 192，黑斑病)、S0175(18.8933，行 169，黑斑病)、S0160(19.5733，行 159，黑斑病)；步骤 05 票数 [5,0,0,0,0]、类内距离和 [93.6548,0,0,0,0] → 预测 0（黑斑病）。"
                  "步骤 06 切换完整归并排序：邻居序列一致、预测一致，但比较 1,806→16,288 次；步骤 07 查不存在的 S9999：桶 1781 为空，probes=0，found=False。", {"size": 8.9, "color": H.MUTED}),
            ("p", "**同图传统特征对照**（`results/demo_S0170_traditional_k1.log`、`demo_S0170_traditional_k5.log`）：K=1 最近邻 S0149(5.0345，黑斑病) → 预测 0 黑斑病（正确）；K=5（验证选参，最终）近邻为 S0149、S0515、S0451、S0139、S0521，"
                  "票数 [2,3,0,0,0]、类内距离和 [10.6809,16.6593,0,0,0] → 预测 1 霜霉病（错误）。深度特征 K=1/3/5 均正确；验证集最终选择深度 K=1、传统 K=5，同一张图在传统特征 + K=5 下仍被个别近邻带偏。", {"size": 8.9, "color": H.MUTED}),
        ],
        size=9.6, line=1.10,
    )

    # ------------------------------------------------------------------ TBL41 现场修改
    t = T[41]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**现场修改 1（K 值）：S0170，深度特征，K=1 → 3 → 5（大根堆）**",
            ("bullet", "近邻数 1→3→5；关键字比较 1,719→1,761→1,806 次，堆顶替换 5→21→27 次，上浮/下沉交换 0→12→36 次。K=1 最近邻 S0159(17.8939，黑斑病) → 预测 0；"
                       "K=3 近邻 S0159、S0162、S0221（均黑斑病）→ 票数 [3,0,0,0,0] → 预测 0；K=5 再纳入 S0175、S0160（均黑斑病）→ 票数 [5,0,0,0,0] → 预测 0 黑斑病；K=1/3/5 均正确。"),
            ("bullet", "测试集整体（491 张，3 次重复只影响计时、不影响预测）：深度 K=1 443 张/90.22%，K=3 444 张/90.43%，K=5 443 张/90.22%，K=7 444 张/90.43%；"
                       "相对 K=1，K=3 有 25 张改变预测（13 张错→对、12 张对→错），K=5 有 24 张改变（12 张错→对、12 张对→错），K=7 有 29 张改变（15 张错→对、14 张对→错），K=1 仍为验证集选出的最优 K。"
                       "传统特征最终 K=5：K=1 424 张/86.35%，K=3 428 张/87.17%，K=5 426 张/86.76%，K=7 419 张/85.34%；K 由验证集 85.43% 选出（K=5），测试集只评估一次。"),
            "**现场修改 2（检索方法）：S0170，深度特征 K=5，ROSE_METHOD_HEAP(1) → ROSE_METHOD_SORT(0)**",
            ("bullet", "同一标准化向量、同一训练集：完整归并排序得到完全相同的邻居序列 S0159、S0162、S0221、S0175、S0160（顺序与距离逐位一致）、票数 [5,0,0,0,0] 与预测 0；"
                       "关键字比较由堆的 1,806 次变为 16,288 次（约 9.0 倍），额外空间由 82,800 B 变为 165,120 B。491 个测试查询的邻居顺序与预测一致率均为 491/491（`results/experiments.json`）。"),
            "**现场修改 3（特征分支）：同一 S0170，改用传统 58 维特征**",
            ("bullet", "K=1 最近邻 S0149(5.0345，黑斑病) → 预测 0 黑斑病（正确）；K=5（验证选参，最终）票数 [2,3,0,0,0]、类内距离和 [10.6809,16.6593,0,0,0] → 预测 1 霜霉病（错误）。"
                       "同一张图在传统特征 + K=5 下被霜霉病近邻带偏，说明特征表达与 K 都会影响边界样本（测试集深度 90.22% 对传统 86.76%）。"),
            "**边界**：哈希表查不存在的 S9999 → 桶 1781 为空、probes=0、found=False，不抛异常；查 S0170 → 桶 982、probes=2、row=169。",
        ],
        size=9.7, line=1.13,
    )

    # ------------------------------------------------------------------ TBL42 深度特征混淆矩阵
    t = T[42]
    cm = [
        ["真实／预测", "0", "1", "2", "3", "4", "行合计"],
        ["0 黑斑病", 62, 4, 0, 1, 0, 67],
        ["1 霜霉病", 8, 54, 0, 1, 0, 63],
        ["2 干叶", 0, 0, 143, 0, 0, 143],
        ["3 健康叶", 0, 0, 0, 131, 2, 133],
        ["4 虫孔", 1, 0, 0, 31, 53, 85],
        ["列合计", 71, 58, 143, 164, 55, 491],
    ]
    fill_matrix(t, cm, size=9.8)

    # ------------------------------------------------------------------ TBL43 误分案例（3 行）
    t = T[43]
    H.ensure_rows(t, 3)
    cases = {
        1: ["S0265", "0 黑斑病", "1 霜霉病\n（K=1；K=5 改判 0）",
            "叶色偏浅，右侧叶缘大块褐色至深褐坏死斑，叶面中部多处扩散状褐斑；最近邻 S0339 距离 20.0674（霜霉病），K=1 判为 1；K=5 近邻中 S0339 为霜霉病，"
            "S0014、S0051、S0053、S0134 为黑斑病，票数 [4,1,0,0,0] → K=5 改判 0 正确；黑斑病→霜霉病共 4 张。"],
        2: ["S0512", "1 霜霉病", "0 黑斑病\n（K=1；K=5 改判 1）",
            "整叶金黄，叶面密布大小不一的褐色至黑色斑点，叶缘局部发褐；最近邻 S0284(19.5243，黑斑病) → K=1 判 0；K=5 近邻中 S0345(19.5697)、S0389(19.9968)、"
            "S0341(20.0827) 为霜霉病，S0284、S0260 为黑斑病，票数 [2,3,0,0,0] → K=5 改判 1 正确；霜霉病→黑斑病共 8 张。"],
        3: ["S2246", "4 虫孔", "3 健康叶\n（K=1、K=5）",
            "紫红至灰粉色干枯叶片，叶面大块不规则破洞和边缘缺刻，叶肉薄而透光。最近邻 S1484 距离 30.5847（健康叶）；K=5 近邻中 S1484、S1529、S1463 为健康叶，"
            "仅 S2173、S2244 为虫孔，票数 [0,0,0,3,2] → 预测 3；虫孔→健康叶 31 张，占深度误分 48 张的 64.6%。"],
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
            "**深度特征误分结构（48/491）**：虫孔→健康叶 31、霜霉病→黑斑病 8、黑斑病→霜霉病 4、健康叶→虫孔 2、黑斑病→健康叶 1、霜霉病→健康叶 1、虫孔→黑斑病 1，干叶 0 误分。"
            "与 6.2 节逐项一致：召回率最低为虫孔 53/85=62.35%，霜霉病 54/63=85.71%，黑斑病 62/67=92.54%，健康叶 131/133=98.50%，干叶 143/143=100%；"
            "精确率最低为健康叶 131/164=79.88%，黑斑病 62/71=87.32%，霜霉病 54/58=93.10%，虫孔 53/55=96.36%，干叶 143/143=100%。口径：P=对角线÷列合计，R=对角线÷行合计，F1=2PR/(P+R)。",
            "**容易混淆的类别**：① 虫孔与健康叶（深度 31+2=33 张，传统 39+5=44 张）——浅色或黄绿色叶片上的细小虫孔经 224×224 中心裁剪后对比度很弱，"
            "ImageNet 预训练特征更关注叶色与全局纹理，容易把带孔叶片判为健康叶，S2246 即典型；② 霜霉病与黑斑病（深度 8+4=12 张，传统 2+7=9 张）——"
            "两者都表现为黄化与褐斑，病斑边缘与大小的差异在全局平均池化后被部分稀释，S0265 与 S0512 的 5 个近邻中均为 4:1 或 3:2 的接近投票，K=1 误判而 K=5 改判正确；"
            "③ 干叶与其他类差异显著，深度特征 143/143 全部正确。",
            "**两类特征对照**：传统 65 个误分中，健康叶与虫孔互混 44 个（3→4 5 个、4→3 39 个）、健康叶→黑斑病 5 个、黑斑病→健康叶 1 个；"
            "深度特征把这三项分别降到 33、0、1 个（健康叶→黑斑病清零），误分总数 65→48。类别不均衡（训练集干叶 498、霜霉病 221）"
            "未造成干叶漏检，但少数类虫孔被健康叶吸收的趋势仍在；K=1 对边界样本敏感（S0265、S0512 均 K=1 错、K=5 对；S0170 深度 K=1/3/5 均对，而传统 K=1 对、K=5 错），"
            "后续可尝试距离加权投票或类别均衡采样。",
        ],
        size=9.8, line=1.13,
    )

    # ------------------------------------------------------------------ TBL45 结论与反思
    t = T[45]
    fill_placeholder(
        t.cell(0, 0),
        [
            "**分类结果**：深度 512 维特征 + 自编 KNN（K=1，大根堆）测试集 443/491=90.22%，比传统 58 维特征（K=5）的 426/491=86.76% 高 3.46 个百分点；"
            "验证集深度 225/247=91.09%、传统 211/247=85.43%，验证集分别选出深度 K=1、传统 K=5。深度特征五类 F1 为 0.7571（虫孔）～1.000（干叶），宏平均 F1=0.8861；"
            "选择预训练 ResNet18 深度特征 + 自编分类器，解决的是“手工颜色/纹理特征对细小虫孔与早期病斑表达不足”的问题，且未微调模型、未做数据增强，训练与复现成本低。",
            "**结构效果**：在结果完全等价（491/491 邻居顺序与预测一致）的前提下，容量 K=5 的大根堆把仅近邻筛选阶段的中位数由 108.12 ms 降到 10.50 ms（约 10.30 倍），"
            "关键字比较由 7,959,488 次降到 912,889 次（约 8.72 倍），私有空间由 165,120 B 降到 82,800 B；全流程因距离计算占主导，"
            "只由 902.22 ms 降到 815.52 ms（约 9.6%）。哈希表查 2,458 个真实编号 ASL=1.3303（顺序扫描 1,229.5），耗时 2.670 ms 对 136.790 ms（约 51.2 倍）。",
            "**付出的代价**：深度特征离线提取 78.37 s（传统 44.8 s），维度 512（传统 58，存储约 8.8 倍）；测试集批量预测（491 张）深度 805.07 ms（K=1，1.640 ms/查询）、"
            "传统 55.39 ms（K=5，0.113 ms/查询），约 14.5 倍；结构实验 K=5 的深度全流程为 1.6609 ms/查询。哈希表只做“编号→行号”，不参与距离与投票，空间为 4,919 个桶指针 + 2,458 个结点。",
            "**调试问题与修正**：初版近重复阈值 `--near-dup 2` 把 dHash 汉明距离为 2 的 3 对原图误判为重复，有效样本降为 2,455（当时训练 1,718/验证 247/测试 490）；"
            "逐对查看原图并运行 `src/check_dhash.py` 统计全库两两距离（≤1 的对数为 0，最小值为 2 且恰为这 3 对，距离 3 有 14 对）后，把阈值收紧为 1，"
            "2,458 张全部保留；随后接入团队最新统一划分清单 `artifacts/split_manifest.csv`（YB PR #5，64×64 灰度 NCC≥0.96 近重复聚类后分层，训练 1,720/验证 247/测试 491；仅 1 个跨类簇 G00575 且落在训练集，跨 split 重复对 0），并重做特征缓存对齐、指标与全部图表。"
            "整理 P2 图时还发现文字“最小值=3”与统计不符，已修正为“最小值 2（3 对）、≤1 的对数为 0”。",
            "**不足与改进**：① 单一数据集、单一划分清单，统计稳定性仍需交叉验证复核；② 冻结特征 + KNN 要保存 1,720 个 512 维向量，单查询距离 O(nd) 占全流程约 98.7%；"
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
            "results/metrics.json、experiments.json、scaling_structure.csv、predictions_*.csv、demo_S0170_*.log；图 2–4、图 6-1"],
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
            "（2,458 张，YB 统一划分 1,720/247/491），并重新对齐特征缓存；深度特征使测试准确率由 86.76% 提升到 90.22%（+3.46 个百分点）。",
            "**成员二（姓名〔待填〕，负责 C11 核心结构）**：实现容量 K 大根堆（`heap_push` 上浮/替换堆顶/下沉、`sort_small`）与链地址法哈希表（`rose_next_prime`、`ht_hash`、"
            "头插、覆盖、删除、probes 统计），并通过验收样例 A–E、500 组随机三方对拍与 100 组堆不变式验证。可替代方法：堆可用完整归并排序或快速选择；"
            "哈希表可用开放定址法、排序数组二分或顺序扫描（ASL 1,229.5）。现场修改：S0170 深度 K=5→3 后堆比较 1,806→1,761、替换 27→21、交换 36→12，预测仍为 0 黑斑病（K=1/3/5 均正确）；"
            "K=5 切换为归并排序后邻居与预测完全一致，但比较 1,806→16,288。",
            "**成员三（姓名〔待填〕，负责分类流程、实验与演示）**：实现验证集选参、批量预测、结构对照实验、单图演示和图表/报告生成；组织 3 次重复计时取中位数与误分分析。"
            "可替代方法：K 可取 1/3/5/7，投票可改距离加权，检索可改线性扫描或索引结构。现场修改：深层 K=1→3/5/7 时测试准确率 90.22%→90.43%→90.22%→90.43%（深度验证集选参仍为 K=1，传统为 K=5）；"
            "传统特征验证集选出 K=5（K=1/3/5/7 测试 86.35%→87.17%→86.76%→85.34%）；切换 heap/full_sort 时邻居顺序与预测不变（491/491）。答辩重点：距离计算占全流程约 98.7%，堆只优化筛选阶段；哈希表只做“编号→行号”，不参与投票。",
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
            "复核脚本 `python src/check_dhash.py` → `results/dhash_pairs.txt`；结果 2,458 张（1,720/247/491），排除 0 张。"],
        3: ["运行分类器",
            "特征：`python src/features.py --which trad`（44.8 s）、`python src/features.py --which deep`（78.37 s，已有缓存则复用）→ `data/features_traditional.npz`、"
            "`data/features_deep.npz`。验证选参与测试评估：`python src/run_pipeline.py` → `results/metrics.json`、`results/predictions_traditional_test.csv`、"
            "`results/predictions_deep_test.csv`。单图：`python src/demo_single.py --sample S0170 --k 5 --feature deep --log results/demo_S0170_deep_k5.log`；"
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
        1: ["12-28 下午",
            "选型与草图：确定方案三（ResNet18 深度特征 + 自编 KNN + 容量 K 大根堆 + 链地址法哈希表），画出离线/在线系统流程草图。",
            "表 1-1（TBL2）选型说明、图 1 系统流程图、表 S1/S2 草图",
            "原始 Train/Test 划分不可沿用 → 合并全部原图，采用团队统一清单（YB，NCC≥0.96 近重复聚类后分层 7∶1∶2）；明确预测只允许使用图像内容。"],
        2: ["12-28\n15:26–15:35",
            "首次运行：完成数据清点、去重阈值复核、划分与两套特征首轮提取（传统 44.8 s、深度 78.37 s）。",
            "data/split.csv、data/inventory.json、data/features_traditional.npz、data/features_deep.npz；图 P2",
            "初版 `--near-dup 2` 误排 3 张有效原图（2,455 张）→ 逐对看图并统计 dHash 距离，把阈值收紧为 1。"],
        3: ["12-28\n15:29–15:39",
            "结构联调：编译 C11 核心；堆/哈希表与 KNN 流程联调；验收样例 A–E、等距、K>n、冲突链等测试。",
            "native/rose_core.c、native/build/rose_core.dll、results/acceptance_tests.json、results/demo_heap_steps.json、图 S1/S2、表 A2",
            "K=1 时堆 swaps=0（只替换堆顶不下沉）；E 与 B 等距但编号更大被丢弃；修正报告草稿中距离和口径，统一按 (距离,编号) 比较。"],
        4: ["12-28 15:42",
            "对照验证：实验一（传统 vs 深度，K=1/3/5 选参）、实验二（堆 vs 归并排序、哈希 vs 扫描、规模扩展、K 敏感性），3 次重复取中位数。",
            "results/metrics.json、results/experiments.json、results/scaling_structure.csv、图 2、图 4-1",
            "全流程堆加速约 9.6%（902.22→815.52 ms）→ 定位到距离计算占主导；确认堆只优化筛选阶段并调整结论表述。"],
        5: ["12-28 15:46\n12-29 16:00–16:25",
            "现场复现：按 YB 最新 NCC 划分重新清点、重算指标与 HJC 台账，更新单图演示日志（S0170）、误分案例、图表与报告。",
            "results/demo_S0170_deep_k5.log、results/demo_S0170_traditional_k1.log、results/demo_S0170_traditional_k5.log、outputs/ledger_2_1.md、report/figures/、本报告",
            "YB PR #5 将 dHash 改为 64×64 灰度 NCC≥0.96 近重复聚类，划分更新为 1,720/247/491 → 按新清单重跑全链路并同步报告；图 P2 的 dHash 2→1 复核记录保留为个人过程素材。"],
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
            ("figP2_revised.png", 2.95, "复核（下）：--near-dup 1，有效 2,458 张（YB 统一划分 1,720 / 247 / 491）；全库两两 dHash 距离最小值 2（3 对），≤1 为 0 对"),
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
            "随后接入团队最新统一划分清单 `artifacts/split_manifest.csv`（YB PR #5，64×64 灰度 NCC≥0.96 近重复聚类），依次重跑 prepare_data、features、run_pipeline、run_experiments、make_figures、build_report。"
            "本人负责部分：〔待填〕（数据复核／特征重提／指标与图 P2 复核）。"],
        4: ["复测结论",
            "阈值 1 下有效样本 2,458（YB 统一划分 1,720/247/491），排除 0；MD5 精确去重仍生效；全库两两 dHash 距离最小值 2（3 对），≤1 为 0 对；第 2–6 章全部指标与图 P2 均在 2,458 张上重新生成。"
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
            "**换参数 K（S0170，深度特征，K=5 → 3）**：堆容量由 5 变 3；`rose_select` 的关键字比较 1,806→1,761 次、替换 27→21 次、上浮/下沉交换 36→12 次；"
            "近邻去掉 S0175、S0160，只剩 S0159、S0162、S0221；票数 [5,0,0,0,0]→[3,0,0,0,0]，预测仍为 0 黑斑病（K=1/3/5 均正确）。保持不变：标准化向量、欧氏距离、关键字 `(距离,编号)` 的比较规则、"
            "堆顶为 K 个中最差者的性质，以及与完整归并排序的邻居顺序一致。复核位置：`native/rose_core.c` 的 `rose_select()`/`heap_push()`；`results/demo_S0170_deep_k5.log`；"
            "重跑 `python src/demo_single.py --sample S0170 --k 3`。",
            "**换输入 E 的距离（验收样例，K=3：E 的距离 2 → 1.5）**：A–E 其余不变。E 先与堆顶 B(2.0) 比较，因 1.5<2.0 被接受，替换堆顶并下沉（replacements 1→2，swaps 仍为 1）；"
            "堆由 [B:2, D:1, C:1] 变为 [E:1.5, D:1, C:1]，排序后近邻 C(1.0)、D(1.0)、E(1.5)；票数 [1,1,0,1,0]（E→0、D→1、C→3 各一票），"
            "类内距离和 [1.5,1.0,0,1.0,0]；1 类与 3 类同为 1.0，取类别编号小者 → 预测 1 霜霉病（与原结果相同）。总比较次数 6→8（E 这一步由 1 次变为 3 次），替换 1→2，交换 1→1。"
            "复核位置：`results/acceptance_tests.json`、`results/demo_heap_steps.json`、`src/check_acceptance.py`。",
            "**换方法（heap → full_sort）**：S0170、深度 K=5 下邻居序列、票数与预测都不变，只有比较次数 1,806→16,288、额外空间 82,800→165,120 B 变化；"
            "**换编号（S0170 → S9999）**：哈希桶 1781 为空，probes=0，found=False，不抛异常。答辩时应先说明“哪些量必须不变”（邻居顺序、预测、`heap[0]` 最差性质、哈希 size=2,458），"
            "再说明“哪些量会变”（比较/替换/交换次数、桶号与链长、耗时）。",
        ],
        size=9.8, line=1.14,
    )
