# -*- coding: utf-8 -*-
"""生成方案三课程设计报告：读取模板 → 填表/改段落/插图 → 保存 DOCX。

用法（项目根目录）：
    python src/build_report.py
输出：
    report/玫瑰花叶病虫害检测系统_课程设计报告.docx
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph
from docx.table import Table

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
sys.path.insert(0, str(SRC))

import report_helpers as H  # noqa: E402
from report_helpers import FIG_DIR  # noqa: E402
from report_content_a import fill_tables_a  # noqa: E402
from report_content_b import fill_tables_b  # noqa: E402
from report_content_c import fill_tables_c  # noqa: E402

TEMPLATE = ROOT / "report" / "template" / "report_template.docx"
OUTPUT = ROOT / "report" / "玫瑰花叶病虫害检测系统_课程设计报告.docx"


def set_simple(par: Paragraph, text: str):
    """保留首个 run 的字符格式，整段替换为 text（仅用于单 run 段落）。"""
    runs = par.runs
    if not runs:
        return par.add_run(text)
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    return runs[0]


def rewrite_checkbox_line(par: Paragraph, checked: bool, text: str, size: float = 12.0):
    H.clear_para_runs(par)
    mark = "☑" if checked else "□"
    r = par.add_run(mark)
    H.set_run(r, size=size, color=None, ascii_font=H.SYMBOL_FONT, east_asia=H.SYMBOL_FONT)
    r = par.add_run(text)
    H.set_run(r, size=size, color=None, ascii_font=H.BODY_FONT, east_asia=H.BODY_FONT)


def rewrite_checklist(par: Paragraph):
    """7.4 提交核对清单：把 □ 换成 ☑（宋体缺少 ☑，单独用 Segoe UI Symbol）。"""
    lines = [
        ["源码及运行说明", "样本划分清单", "特征文件或提取程序", "模型或训练参数"],
        ["逐图预测表", "实验记录与混淆矩阵", "课程设计报告及个人分工"],
    ]
    H.clear_para_runs(par)
    for li, items in enumerate(lines):
        if li > 0:
            br = par.add_run()
            br.add_break()
            H.set_run(br, size=10.5, color=H.MUTED)
        for ii, item in enumerate(items):
            r = par.add_run("☑")
            H.set_run(r, size=10.5, color=H.MUTED, ascii_font=H.SYMBOL_FONT, east_asia=H.SYMBOL_FONT)
            r = par.add_run(" " + item)
            H.set_run(r, size=10.5, color=H.MUTED)
            if ii < len(items) - 1:
                r = par.add_run("　")
                H.set_run(r, size=10.5, color=H.MUTED)


def edit_paragraphs(doc, els, P):
    # ---- 封面：方案三勾选
    rewrite_checkbox_line(P[10], True, "　方案三　深度视觉特征提取与数据结构优化（创新型）", size=12.0)

    # ---- 第 1 章
    set_simple(P[16], "关键词　玫瑰花叶病虫害；图像分类；ResNet18 深度特征；K 近邻（KNN）；容量 K 大根堆；链地址法哈希表")

    # ---- 第 2 章
    set_simple(P[25], "数据集　Rose Leaf Disease Dataset（Kaggle，Original 原图版）　　　实际版本或下载日期　2026-12-28（本地包 Original_Rose_leaf_Disease_Dataset.zip，2,458 张原图）")

    # ---- 第 3 章
    set_simple(P[37], "本组按方案三自编两种数据结构：容量为 K 的大根堆（KNN 近邻筛选）与链地址法哈希表（特征库“编号→行号”索引），核心代码均为 C11（native/rose_core.c），经 ctypes 由 Python 调用；数组与顺序表只作辅助存储，不计入这两种结构。")
    set_simple(P[38], "3.1　结构一　容量为 K 的大根堆（近邻筛选）")
    set_simple(P[43], "3.2　结构二　链地址法哈希表（特征库编号索引）")
    set_simple(P[53], "读图示例　大根堆替换与下沉（对应图 S1）")
    set_simple(P[55], "结点标记为“样本编号：距离”，下方为层序数组。D 的距离 1 小于堆顶 A 的 4，D 替换堆顶后暂时破坏堆序（D 比孩子 B 更优）；D 与较大的孩子 B 交换，堆顶变为 B(2)。请结合图 S1 与第 3.3 节验收记录核对。")
    set_simple(P[56], "图 S1　容量为 K 的大根堆　　操作：插入 D(d=1) 替换堆顶并下沉　　记录人〔填写〕")
    set_simple(P[59], "输入与关键步骤：容量 K=3 的堆 [A:4, B:2, C:1]（层序）；插入 D(1)，先与堆顶 A(4) 比较并替换（replacements=1），再与较大的孩子 B(2) 比较后交换（swaps=1），与 C(1) 比较后停止，堆变为 [B:2, D:1, C:1]；D 这一步 3 次比较，A–E 全流程共 6 次比较、替换 1 次、交换 1 次。　　源文件及函数：native/rose_core.c · heap_push() · rose_select(…, ROSE_METHOD_HEAP, …)")
    set_simple(P[60], "必须保持的性质：对任意 i>0，父结点 (i-1)/2 的关键字不优于结点 i（距离不小于，或距离相等且编号不小于），即 heap[0] 是 K 个中距离最大（同距时编号最大）的最差者，且 size≤K。实际改变：heap[0] 由 A(4) 变为 D(1) 再变为 B(2)，heap[1] 由 B(2) 变为 D(1)，heap[2] 仍为 C(1)，size 仍为 3；统计 replacements=1、swaps=1。验证：check_acceptance.py 输出 heap_after_levels=[[B:2],[D:1,C:1]]、heap_ok=true；100 组随机堆不变式 0 违反。")
    set_simple(P[61], "图 S2　链地址法哈希表（容量 4,919）　　操作：插入 S2407（桶 2581 头插冲突）　　记录人〔填写〕")
    set_simple(P[64], "输入与关键步骤：容量 4,919、基数 131；桶 2581 原链 S1204→S0001（S0001 先插、S1204 后插）；插入 S2407 时 h(S2407)=2581 发生冲突，头插到链首，链变为 S2407→S1204→S0001（链长 3）；查 S2407/S1204/S0001 的 probes 为 1/2/3，行号 value 为 2406/1203/0。　　源文件及函数：native/rose_core.c · ht_hash() · rose_ht_insert() · rose_ht_search_ex()")
    set_simple(P[65], "必须保持的性质：键唯一、同桶结点在同一单链表中、桶号 h(key) 由基数 131 滚动哈希对 capacity 取模；size=2,458、nonempty=1,668、max_chain=3、装填因子 0.4997。实际改变：buckets[2581] 指向新结点 S2407，其 next 指向原链首 S1204；size+1、collisions+1。验证：acceptance_tests.json 的哈希基本操作、构造冲突、覆盖、删除全部通过；2,458 个真实编号全部命中且行号与 split.csv 一致（ASL=1.3303，总探测 3,270）；S9999 桶 1781 为空，probes=0、found=False。")

    # ---- 第 4 章（方案三）
    set_simple(P[100], "深度视觉特征提取与数据结构优化（创新型）")
    set_simple(P[110], "另一组特征的混淆矩阵　所用特征：传统 58 维特征（RGB/HSV 统计量、直方图、GLCM 纹理、颜色区域占比、边缘密度）+ 自编 KNN（K=1，训练集 1,720 张）。与第 6 章深度特征逐类对照：干叶均为 142/142；误分数由 78 降到 40，健康叶→虫孔 19→2、虫孔→健康叶 32→17、健康叶→黑斑病 6→0 下降最明显，黑斑病→霜霉病 8→5 也有所下降；但霜霉病→黑斑病由 3 增至 11，成为深度特征的第二大误分（此外新增虫孔→黑斑病 4、黑斑病→健康叶 1，传统中 1→2、1→3、2→3、4→2 等误分在深度特征中降为 0）。")
    set_simple(P[114], "本组选择方案三，以测试集样本 S0184（真实 0 黑斑病，深度 512 维特征）为例，按 01 哈希定位 → 02 取特征并标准化 → 03 计算距离 → 04 大根堆筛选（K=5）→ 05 排序与投票 → 06 切换归并排序核对 → 07 查缺失编号 S9999，串联图 A1、表 A2 与图 A3。")
    set_simple(P[116], "图 A1　自编 K 近邻单图预测流程（方案三，S0184 深度特征）　　作者〔填写〕　　日期 2026-12-28")
    set_simple(P[119], "表 A2　同一输入的手算与程序跟踪（S0184，深度特征，K=5）")
    set_simple(P[120], "样本／输入　S0184（YB 测试集，真实 0 黑斑病，3468×3468）　　参数　深度 512 维，K=5，欧氏距离，ROSE_METHOD_HEAP　　代码版本或文件日期　native/rose_core.c，2026-12-28（zig cc 0.17.1 编译）")

    # ---- 第 5 章
    set_simple(P[126], "本组选择方案三，完成实验二：固定深度 512 维特征、训练集 1,720 张、查询集 493 张测试图与 K=5，只把近邻筛选由完整归并排序换为容量 K 的大根堆，比较结果等价性、3 次重复计时中位数、关键字比较/交换/替换次数与额外空间；并补充哈希表查找与顺序扫描、规模扩展及 K 敏感性实验。以下均记录本组实测值（results/experiments.json、results/scaling_structure.csv）。")

    # ---- 第 6 章
    set_simple(P[148], "最终模型及特征　深度 ResNet18 512 维特征 + 自编 KNN（K=1，大根堆检索，训练集 1,720 张）　　逐图预测 CSV 路径　results/predictions_deep_test.csv")
    set_simple(P[152], "正确数（对角线之和）453 张 ÷ 参评总数 493 张 × 100% ＝ 91.89%。")

    # ---- 第 7 章：资料与提交核对
    set_simple(P[171], "[2] He K, Zhang X, Ren S, Sun J. Deep Residual Learning for Image Recognition[C]// Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition (CVPR). 2016: 770–778.")
    rewrite_checklist(P[172])

    # ---- 7.5 个人过程记录（姓名/学号保留占位）
    set_simple(P[175], "姓名〔填写〕　　　　学号〔填写〕　　　　负责模块〔填写：数据与特征／C11 结构与测试／实验与演示〕")
    set_simple(P[179], "选取一个真实问题：dHash 近重复阈值 2 误伤 3 张有效原图，逐对复核后收紧为 1。记录人〔填写〕")

    # ---- 在 [2] 之后插入 [3]–[5]
    refs = [
        "[3] TorchVision. ResNet18_Weights.IMAGENET1K_V1（resnet18-f37072fd.pth）[CP/OL]. PyTorch 2.16.0+cpu / torchvision 0.29.2+cpu, 2026. https://download.pytorch.org/models/resnet18-f37072fd.pth.",
        "[4] 严蔚敏, 吴伟民. 数据结构（C语言版）[M]. 北京: 清华大学出版社, 1997：堆与优先级队列、链地址法哈希表章节.",
        "[5] Krawetz N. Kind of Like That: dHash (Difference Hash)[EB/OL]. The Hacker Factor Blog, 2013. http://www.hackerfactor.com/blog/index.php?/archives/529-Kind-of-Like-That.html.",
    ]
    anchor = P[171]
    for txt in refs:
        anchor = H.insert_para_after(doc, anchor, txt, like_par=P[171], size=12.0, color=None)


def main():
    t0 = time.time()
    doc = docx.Document(str(TEMPLATE))
    body = doc.element.body
    els = list(body.iterchildren())
    P = {i: Paragraph(els[i], doc) for i in range(len(els)) if els[i].tag.endswith("}p")}
    T = list(doc.tables)
    assert len(T) == 59, f"模板顶层表格数应为 59，实际 {len(T)}"

    # 1) 段落文字与勾选
    edit_paragraphs(doc, els, P)

    # 2) 表格内容（A/B/C 三个模块）
    fill_tables_a(doc, T)
    fill_tables_b(doc, T)
    fill_tables_c(doc, T)
    # 数据行不允许在分页处被从中间拆开（整行移到下一页，表头由 tblHeader 重复）
    for ti in (11, 12, 13, 32, 36, 37, 41, 43, 44, 47, 48, 51):
        H.no_split_rows(T[ti], start_row=1)

    # 3) 额外插图：实验一图（TBL28 之后）、混淆矩阵对比图（正确数公式之后）
    H.insert_figure_after(
        doc, els[108], FIG_DIR / "fig_exp1_features.png", 6.2,
        "图 4-1　实验一：(a) 验证集 245 张选参与准确率；(b) 测试集 493 张准确率；(c) 各类别 F1（传统 58 维 vs 深度 512 维，自编 KNN，K=1）",
    )
    H.insert_figure_after(
        doc, els[152], FIG_DIR / "fig4_confusion.png", 6.2,
        "图 6-1　测试集五分类混淆矩阵对比（K=1，自编 KNN）：(a) 深度 512 维特征 453/493=91.89%；(b) 传统 58 维特征 415/493=84.18%",
    )

    # 4) 分页：图 S1 / 图 S2 / 图 A1 / 表 A2 / 图 A3 / 图 P2
    for i in (56, 61, 116, 119, 122, 178):
        P[i].paragraph_format.page_break_before = True

    # 5) 删除填写说明（11）与方案一/二专页（66–98）；只保留方案三专页
    for i in [11] + list(range(66, 99)):
        el = els[i]
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)

    # 6) 保存
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUTPUT))
    print(f"[报告] 已生成 {OUTPUT}（{OUTPUT.stat().st_size / 1024:.0f} KB，用时 {time.time() - t0:.1f}s）")

    # 7) 自检
    validate(OUTPUT)


def validate(path: Path):
    d = docx.Document(str(path))
    body = d.element.body
    kids = list(body.iterchildren())
    paras = [Paragraph(k, d) for k in kids if k.tag.endswith("}p")]
    tables = d.tables
    print(f"[校验] 正文块 {len(kids)} 个（段落 {len(paras)}，表格 {len(tables)}），内嵌图片 {len(d.inline_shapes)} 张")
    # 残留占位符检查
    leftover = []
    for i, p in enumerate(paras):
        if "〔" in p.text or "□" in p.text:
            leftover.append(("P", i, p.text[:60]))
    for ti, t in enumerate(tables):
        seen = set()
        for ri, row in enumerate(t.rows):
            for ci, c in enumerate(row.cells):
                key = id(c._tc)
                if key in seen:
                    continue
                seen.add(key)
                if "〔" in c.text or "□" in c.text:
                    leftover.append((f"T{ti}", f"R{ri}C{ci}", c.text.replace("\n", " ")[:60]))
    print(f"[校验] 含〔或□的位置 {len(leftover)} 处（允许：封面/教师附录/个人信息/7.5 记录人）：")
    for item in leftover:
        print("   ", item)
    # 空单元格检查（排除附录 TBL53–58 与未填的评分栏）
    empty = []
    for ti, t in enumerate(tables):
        if ti >= 53:
            continue
        for ri, row in enumerate(t.rows):
            for ci, c in enumerate(row.cells):
                if not c.text.strip():
                    empty.append((ti, ri, ci))
    print(f"[校验] 正文表格（TBL0–52）空单元格 {len(empty)} 个：{empty[:20]}")
    # 关键数字出现检查
    full = "\n".join(p.text for p in paras) + "\n" + "\n".join(
        c.text for t in tables for row in t.rows for c in row.cells)
    for token in ["91.89%", "84.18%", "7,985,908", "916,895", "1.3303", "453", "493", "2,458", "1,720", "245"]:
        print(f"[校验] 含 {token}: {'是' if token in full else '否'}")


if __name__ == "__main__":
    main()
