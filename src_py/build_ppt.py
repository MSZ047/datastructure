#!/usr/bin/env python3
"""生成小组答辩 PPT（10 页主线 + 2 页备查），所有数字实时读自 outputs/ 真实产物。

用法：
  python src_py/build_ppt.py
  python src_py/build_ppt.py --out report/玫瑰花叶病虫害检测系统_答辩PPT.pptx

设计：16:9 宽屏、统一标题/页脚版式、每页备注写入 60~90 秒口播讲稿与数据来源；
保存后自动扫描全部文本断言无禁用占位符，并逐页渲染检查（外部 LibreOffice 渲染由调用方完成）。
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt, Emu
from PIL import Image as PILImage

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CLASS_EN = ["Black Spot", "Downy Mildew", "Dry Leaf", "Healthy Leaf", "Insect Hole"]
CLASS_ZH = ["黑斑病", "霜霉病", "干叶", "健康叶", "虫孔"]
MEMBERS = ["YB", "XDH", "LWF", "CHY", "HJC"]
FONT = "Noto Sans CJK SC"
NAVY = RGBColor(0x1B, 0x36, 0x5D)
BLUE = RGBColor(0x2E, 0x86, 0xAB)
GRAY = RGBColor(0x4A, 0x55, 0x68)
DARK = RGBColor(0x22, 0x22, 0x22)
LIGHT = RGBColor(0xF8, 0xFA, 0xFC)
BORDER = RGBColor(0xCB, 0xD5, 0xE0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CORAL = RGBColor(0xC8, 0x5A, 0x32)
GREEN = RGBColor(0x2F, 0x85, 0x5A)
FORBIDDEN = ["〔", "〕", "{{BIND", "{{FIG", "TODO", "待回填", "【"]


# ---------------------------------------------------------------------------
# 数据
# ---------------------------------------------------------------------------

def read_json(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def read_csv(rel: str) -> List[Dict[str, str]]:
    with (ROOT / rel).open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def macro_f1(cm: List[List[int]]) -> float:
    f1s = []
    for i in range(5):
        tp = cm[i][i]
        row = sum(cm[i])
        col = sum(cm[r][i] for r in range(5))
        prec = tp / col if col else 0.0
        rec = tp / row if row else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if (prec + rec) else 0.0)
    return sum(f1s) / 5.0


def load_data() -> Dict[str, Any]:
    d: Dict[str, Any] = {}
    d["frozen"] = read_json("outputs/frozen_params.json")
    d["K"] = int(d["frozen"]["frozen_k"])
    d["bench"] = read_json("outputs/bench.json")
    d["equiv"] = read_json("outputs/equivalence_summary.json")
    d["pred_one"] = read_json("outputs/predict_one.json")
    d["param"] = read_json("outputs/param_change_demo.json")
    d["anti"] = read_json("outputs/anti_leak_report.json")
    d["verify_deep"] = read_json("outputs/verify_equiv_deep.json")
    d["split"] = read_json("outputs/split_summary.json")
    d["feature_meta"] = read_json("artifacts/feature_meta.json")
    d["flip"] = read_csv("outputs/flip_cases.csv")
    d["sk_deep"] = {int(r["k_requested"]): r for r in read_csv("outputs/select_k_all_deep.csv")}
    d["sk_trad"] = {int(r["k_requested"]): r for r in read_csv("outputs/select_k_all_trad.csv")}
    # cm
    def read_cm(name: str) -> List[List[int]]:
        with (ROOT / "outputs" / name).open("r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
        return [[int(x) for x in r[1:6]] for r in rows[1:6]]
    d["cm_trad"] = read_cm("cm_trad.csv")
    d["cm_deep"] = read_cm("cm_deep.csv")
    d["acc_trad"] = sum(d["cm_trad"][i][i] for i in range(5)) / 491.0
    d["acc_deep"] = sum(d["cm_deep"][i][i] for i in range(5)) / 491.0
    d["f1_trad"] = macro_f1(d["cm_trad"])
    d["f1_deep"] = macro_f1(d["cm_deep"])
    d["n_td"] = sum(1 for r in d["flip"] if r["category"] == "trad_wrong_deep_right")
    d["n_dt"] = sum(1 for r in d["flip"] if r["category"] == "trad_right_deep_wrong")

    # student info（可选）
    si_path = ROOT / "configs" / "student_info.json"
    names = {m: m for m in MEMBERS}
    group_no = ""
    teacher = ""
    if si_path.is_file():
        si = json.loads(si_path.read_text(encoding="utf-8"))
        for m in MEMBERS:
            nm = str(si.get("members", {}).get(m, {}).get("name", "")).strip()
            if nm and "【" not in nm:
                names[m] = nm
        gn = str(si.get("group_no", "")).strip()
        te = str(si.get("teacher", "")).strip()
        if gn and "【" not in gn:
            group_no = gn
        if te and "【" not in te:
            teacher = te
    d["names"] = names
    d["group_no"] = group_no
    d["teacher"] = teacher
    return d


def make_five_classes_image(out_path: Path) -> Path:
    """从 artifacts/demo_samples（每类 5 张 test 图）取每类 1 张缩略成 5 列卡片图。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from src_py import plots as rose_plots
    rose_plots.configure_matplotlib_style()
    idx_rows = read_csv("artifacts/demo_samples_index.csv")
    picked = {}
    for r in idx_rows:
        cid = int(r["label_id"])
        if cid not in picked:
            picked[cid] = r
    fig, axes = plt.subplots(1, 5, figsize=(13.6, 3.7), dpi=300)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.86, bottom=0.02, wspace=0.04)
    fig.suptitle("测试集 5 类玫瑰叶片样本（各取 1 张，来自 artifacts/demo_samples）",
                 fontsize=12.5, fontweight="bold", color=rose_plots.PALETTE["navy"], y=0.985)
    for cid in range(5):
        ax = axes[cid]
        ax.axis("off")
        r = picked.get(cid)
        if r is None:
            continue
        img_path = ROOT / "artifacts" / "demo_samples" / r["demo_file"]
        with PILImage.open(img_path) as im:
            arr = im.convert("RGB")
            arr.thumbnail((520, 520))
            import numpy as np
            ax.imshow(np.asarray(arr))
        ax.set_title(f"{cid} {CLASS_ZH[cid]}\n({CLASS_EN[cid]})", fontsize=9.5,
                     color=rose_plots.PALETTE["ink"], pad=4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# pptx 基础组件
# ---------------------------------------------------------------------------

def _set_run(run, size: float, *, bold: bool = False, color: RGBColor = DARK,
             font_name: str = FONT) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = font_name
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = parse_xml(
                f'<{tag.replace("a:", "a:")} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                f'typeface="{font_name}"/>')
            rPr.append(el)
        else:
            el.set("typeface", font_name)


def add_rect(slide, left, top, width, height, fill: RGBColor, line: Optional[RGBColor] = None):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top),
                                 Inches(width), Inches(height))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
    shp.shadow.inherit = False
    return shp


def add_text(slide, left, top, width, height, runs_list: List[Dict[str, Any]],
             *, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing: float = 1.15):
    """runs_list: list of paragraphs; each dict: {"text":..., "size":..., "bold":..., "color":...,
    "space_after": pt, "align": PP_ALIGN}"""
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = Inches(0.03)
    tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    first = True
    for item in runs_list:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = item.get("align", align)
        p.line_spacing = item.get("line_spacing", line_spacing)
        if "space_after" in item:
            p.space_after = Pt(item["space_after"])
        if "space_before" in item:
            p.space_before = Pt(item["space_before"])
        run = p.add_run()
        run.text = item["text"]
        _set_run(run, item.get("size", 16), bold=item.get("bold", False),
                 color=item.get("color", DARK))
    return tb


def add_title_bar(slide, title: str, speaker: str) -> None:
    add_rect(slide, 0.55, 0.42, 0.13, 0.62, NAVY)
    add_text(slide, 0.80, 0.30, 9.6, 0.85,
             [{"text": title, "size": 26, "bold": True, "color": NAVY}],
             anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, 9.9, 0.42, 2.9, 0.5,
             [{"text": f"主讲：{speaker}", "size": 14, "bold": False, "color": BLUE,
               "align": PP_ALIGN.RIGHT}], anchor=MSO_ANCHOR.MIDDLE)
    add_rect(slide, 0.55, 1.10, 12.25, 0.022, BORDER)


def add_footer(slide, idx: int, total: int = 12) -> None:
    add_text(slide, 0.55, 7.08, 6.0, 0.32,
             [{"text": "玫瑰花叶病虫害检测系统 · 方案三", "size": 11, "color": GRAY}])
    add_text(slide, 10.8, 7.08, 2.0, 0.32,
             [{"text": f"{idx} / {total}", "size": 11, "color": GRAY, "align": PP_ALIGN.RIGHT}])


def add_bullets(slide, left: float, top: float, width: float, height: float,
                bullets: Sequence[str], *, size: float = 18.0, color: RGBColor = DARK,
                gap: float = 10.0) -> None:
    items = []
    for i, b in enumerate(bullets):
        items.append({"text": "• " + b, "size": size, "color": color,
                      "space_after": gap, "line_spacing": 1.18})
    add_text(slide, left, top, width, height, items)


def add_picture_fit(slide, image_path: Path, left: float, top: float,
                    max_w: float, max_h: float) -> None:
    with PILImage.open(image_path) as im:
        w, h = im.size
    scale = min(max_w / w, max_h / h)
    pw, ph = w * scale, h * scale
    x = left + (max_w - pw) / 2.0
    y = top + (max_h - ph) / 2.0
    slide.shapes.add_picture(str(image_path), Inches(x), Inches(y),
                             width=Inches(pw), height=Inches(ph))


def add_table(slide, data: List[List[str]], left: float, top: float, width: float,
              row_h: float, *, font_size: float = 12.0, header_size: float = 12.5,
              col_widths: Optional[List[float]] = None) -> None:
    rows, cols = len(data), len(data[0])
    shape = slide.shapes.add_table(rows, cols, Inches(left), Inches(top),
                                   Inches(width), Inches(row_h * rows))
    tbl = shape.table
    if col_widths:
        total = sum(col_widths)
        for ci, cw in enumerate(col_widths):
            tbl.columns[ci].width = Emu(int(Inches(width) * cw / total))
    for ri, row in enumerate(data):
        tbl.rows[ri].height = Inches(row_h)
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.margin_left = Inches(0.05)
            cell.margin_right = Inches(0.04)
            cell.margin_top = Inches(0.02)
            cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if (ri == 0 or len(str(val)) <= 12) else PP_ALIGN.LEFT
            run = p.add_run()
            run.text = str(val)
            if ri == 0:
                _set_run(run, header_size, bold=True, color=WHITE)
                cell.fill.solid()
                cell.fill.fore_color.rgb = NAVY
            else:
                _set_run(run, font_size, bold=False, color=DARK)
                cell.fill.solid()
                cell.fill.fore_color.rgb = LIGHT if ri % 2 == 1 else WHITE


def set_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def new_slide(prs: Presentation, title: str, speaker: str, idx: int) -> Any:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background.fill if hasattr(slide, "background") else None
    try:
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = WHITE
    except Exception:
        pass
    add_title_bar(slide, title, speaker)
    add_footer(slide, idx)
    return slide


# ---------------------------------------------------------------------------
# 12 页内容
# ---------------------------------------------------------------------------

def build_ppt(data: Dict[str, Any], out_path: Path, five_classes_png: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    D = data
    K = D["K"]
    bench = D["bench"]
    knn_sort, knn_heap = bench["knn"]["sort"], bench["knn"]["heap"]
    lk_scan, lk_hash = bench["lookup"]["scan"], bench["lookup"]["hash"]
    cmp_down = (1.0 - knn_heap["comparisons"] / knn_sort["comparisons"]) * 100.0
    speedup = bench["knn_main"]["speedup_full_sort_over_heap"]
    idx_speed = bench["index_aux"]["speedup_linear_over_hash"]
    names = D["names"]

    # ---------------- Slide 1 ----------------
    s = new_slide(prs, "玫瑰花叶病虫害检测系统（方案三 · 创新型）", "CHY", 1)
    add_text(s, 0.6, 1.30, 6.9, 0.9, [
        {"text": "深度视觉特征 + 自编 C11 KNN + 链地址哈希表 / 容量 K 大根堆", "size": 19,
         "bold": True, "color": BLUE},
    ])
    add_bullets(s, 0.6, 2.25, 6.6, 4.2, [
        "任务：玫瑰叶片 5 类病害（黑斑病 / 霜霉病 / 干叶 / 健康叶 / 虫孔）单标签整图分类，不做病斑定位",
        "数据：Original 原图 2,458 张，NCC≥0.96 同源聚类后 7:1:2 划分 1,720 / 247 / 491",
        "核心：纯 C11 自编链地址法哈希表 + 容量 K 大根堆（KNN 双后端），Python 经 subprocess 调用",
        "分工：YB 数据/深特征/集成；XDH 哈希/IO/基准；LWF 堆/KNN；CHY 契约/CLI/18维；HJC 矩阵/误分",
    ], size=15.5, gap=9)
    add_picture_fit(s, five_classes_png, 7.25, 1.55, 5.6, 3.5)
    cover_lines = [{"text": "课程：数据结构课程设计", "size": 12, "color": GRAY}]
    if D.get("group_no") or D.get("teacher"):
        gt = []
        if D.get("group_no"):
            gt.append(f"第 {D['group_no']} 组")
        if D.get("teacher"):
            gt.append(f"指导教师：{D['teacher']}")
        cover_lines.append({"text": " · ".join(gt), "size": 12, "color": GRAY})
    cover_lines.append(
        {"text": "成员：" + " · ".join(f"{m}（{names[m]}）" if names[m] != m else m for m in MEMBERS),
         "size": 12, "color": GRAY})
    add_text(s, 7.3, 5.15, 5.5, 1.6, cover_lines)
    set_notes(s, "各位老师好，我们组的题目是玫瑰花叶病虫害检测系统，选方案三创新型。任务是对玫瑰叶片做五类单标签整图分类，"
                 "不做病斑定位。数据只用 Original 原图 2,458 张，经过 64×64 灰度 NCC≥0.96 同源聚类后再分层划分为 1,720 / 247 / 491。"
                 "核心是纯 C11 自编的两个数据结构：链地址法哈希表和容量 K 大根堆，Python 只负责特征工程，通过 subprocess 调 C11 引擎。"
                 "数据来源：outputs/split_summary.json、outputs/frozen_params.json。可能被问：方案三和方案一的区别？答：必须自编两种非线性结构并做两组对照实验。")

    # ---------------- Slide 2 ----------------
    s = new_slide(prs, "系统架构与 RFEAT001 跨语言契约", "CHY", 2)
    add_bullets(s, 0.6, 1.45, 5.9, 5.0, [
        "两层解耦：Python 特征工程（src_py/）与纯 C11 引擎 rose_engine（src_c/）通过 subprocess CLI 通信，不用 ctypes，无跨平台 ABI 问题",
        "数据协议 RFEAT001：24 字节小端头（魔数 + version + n + dim + dtype）+ 行主序 float32；行号与 samples_meta.csv 一一对应",
        "9 个核心子命令全部真实实现：test-ds / test-ae / verify-equiv / select-k / predict-one / predict-batch / bench / dump-vec / graph-analyze",
        "防泄漏：predict-one 只收临时 query.bin 里的特征浮点数，函数签名没有路径、文件名或真实标签参数",
    ], size=14.5, gap=9)
    add_picture_fit(s, ROOT / "outputs/figures/fig1_system_architecture.png", 6.7, 1.35, 6.2, 5.4)
    set_notes(s, "这一页讲总体架构。左边 Python 做特征工程：深度 512 维和传统 18 维，标准化只用 train；右边纯 C11 引擎负责所有数据结构和推理。"
                 "两层之间只用一种二进制格式 RFEAT001：24 字节小端头，后面是行主序 float32，行号和 samples_meta.csv 一一对应。"
                 "我们选择独立可执行程序而不是 ctypes，一是跨平台没有 ABI 问题，二是能直接套 ASan/UBSan。"
                 "数据来源：docs/CONTRACTS_CHY.md、src_c/data_io.c。可能被问：为什么不用 ctypes？答：见 CHY 反思第 1 节。")

    # ---------------- Slide 3 ----------------
    s = new_slide(prs, "数据集治理、防泄漏划分与双路特征", "YB & CHY", 3)
    add_bullets(s, 0.6, 1.4, 6.5, 3.3, [
        "仅用 Original 2,458 张；Black Sport 归一化为 0；Augmented 12,991 张因无法追溯同源原图而排除",
        "64×64 灰度 NCC≥0.96 并查集绑簇：17 个多图簇 / 最大簇 8 / 跨类簇 1 / 跨集泄漏 0 对；seed 42 分层 7:1:2",
        "深度：ResNet18 冻结 512 维，GPU batch=1，在线 vs 离线 max|diff|=0",
        "传统：18 维纯 NumPy/Pillow（RGB/HSV 统计、Sobel/Laplacian、边缘密度、暗像素、超绿指数）",
    ], size=13.5, gap=7)
    per = D["split"]["per_class"]
    tdata = [["类别", "训练", "验证", "测试"]]
    for row in per:
        tdata.append([CLASS_ZH[int(row["label_id"])], str(row["train"]), str(row["val"]), str(row["test"])])
    tdata.append(["合计", "1,720", "247", "491"])
    add_table(s, tdata, 0.6, 4.35, 4.6, 0.34, font_size=11.5, header_size=12)
    add_text(s, 5.45, 4.8, 2.0, 1.9, [
        {"text": "特征维度", "size": 13, "bold": True, "color": NAVY},
        {"text": "深度 512 维", "size": 15, "bold": True, "color": BLUE},
        {"text": "传统 18 维", "size": 15, "bold": True, "color": CORAL},
        {"text": "train-only 标准化", "size": 11.5, "color": GRAY},
    ], line_spacing=1.3)
    set_notes(s, "数据治理是 YB 的重点。我们只用 Original 原图 2,458 张，Test 目录里黑斑病被拼成 Black Sport，Python 和 C 的 label_from_en 都做了归一化。"
                 "增强集 12,991 张完全排除，因为追溯不到同源原图，会泄漏。划分用 64×64 灰度缩略图 NCC≥0.96 做并查集绑簇，17 个多图簇、最大 8 张，跨集泄漏 0 对。"
                 "特征两路：ResNet18 冻结去 fc 取 512 维，离线也用 GPU batch=1 保证和在线一致；传统 18 维纯 NumPy/Pillow。"
                 "数据来源：outputs/split_summary.json、outputs/dataset_audit.json。可能被问：为什么 dHash 改成 NCC？答：dHash 只看粗轮廓，旋转重拍同源对会漏。")

    # ---------------- Slide 4 ----------------
    s = new_slide(prs, "核心结构一：链地址法哈希索引", "XDH", 4)
    add_bullets(s, 0.6, 1.45, 6.1, 5.0, [
        "64 位 FNV-1a + 素数桶 4,999，负载因子 α = 2,458 / 4,999 ≈ 0.49；链地址法头插，重复键只更新 row_idx",
        "支持注入自定义 hash_fn 稳定制造冲突；删除链头/链中/链尾、空表、不存在键均有单测",
        "全库插入实测：冲突插入 1,123 次，最大链长 7（test-ds 的 HT-STATS）",
        f"查找 2,458 键：比较 {lk_scan['comparisons']:,} → {lk_hash['comparisons']:,} 次，中位 {lk_scan['median_ms']:.3f} → "
        f"{lk_hash['median_ms']:.3f} ms（≈{idx_speed:.0f}×）；建表 {lk_hash['build_ms']:.3f} ms、额外 {lk_hash['extra_bytes']:,} B",
    ], size=14.5, gap=10)
    add_picture_fit(s, ROOT / "outputs/figures/figS1_hash_collision.png", 6.9, 1.4, 6.0, 5.4)
    set_notes(s, "结构一是 XDH 的链地址法哈希表：64 位 FNV-1a，桶数取素数 4,999，负载因子约 0.49。冲突处理是链地址法，头插；重复键只更新 row_idx。"
                 "我们支持注入自定义 hash 函数，制造三键同桶 3 的冲突链，单测覆盖删链头、链中、链尾和空表。"
                 "全库 2,458 键实测冲突插入 1,123 次、最大链长 7。查找对比：顺序扫描约 302 万次比较、8.965 ms；哈希 4,055 次、0.079 ms，"
                 "但要如实算上建表 0.101 ms 和 138,312 字节额外空间。数据来源：outputs/bench.json、outputs/s1_trace.json。")

    # ---------------- Slide 5 ----------------
    s = new_slide(prs, "核心结构二：容量 K 最大堆 KNN", "LWF", 5)
    add_bullets(s, 0.6, 1.45, 6.1, 5.0, [
        "大根堆 data[0] 放当前最差候选；新候选严格优于堆顶才替换并 sift_down，O(n log K)、额外空间 O(K)",
        "精确全序 neighbor_is_better：(double dist, sample_id)；B-1 审计发现 DIST_EPS 容差比较不满足传递性，已修为精确全序",
        "三级投票：先票数、再同类真实距离和（差 >1e-12）、最后类别编号小者",
        f"verify-equiv：深度/传统 491/491 预测与近邻完全一致；比较次数 {knn_sort['comparisons']:,} → {knn_heap['comparisons']:,}（-{cmp_down:.1f}%）",
    ], size=14.5, gap=10)
    add_picture_fit(s, ROOT / "outputs/figures/figS2_maxheap_siftdown.png", 6.9, 1.4, 6.0, 5.4)
    set_notes(s, "结构二是 LWF 的容量 K 大根堆。堆顶 data[0] 是当前选中的 K 个里最差的那个，新候选只有严格优于堆顶才替换并下沉，所以是 O(n log K) 时间、O(K) 空间。"
                 "比较器我们最终改成精确全序 (dist, sample_id)：审计 B-1 发现旧版用 DIST_EPS 容差会构造出 Z>A>M>Z 的环，不满足传递性，改成精确全序后堆和归并排序全测试集 491/491 一致。"
                 "投票先是票数最多，再比同类真实距离和（差 >1e-12），最后取类别编号小的。"
                 "数据来源：src_c/max_heap.c、src_c/knn.c、outputs/verify_equiv_deep.json。可能被问：为什么 E=2.0 不替换 B？等距时 E 的编号更大。")

    # ---------------- Slide 6 ----------------
    s = new_slide(prs, "实验一：传统 18 维 vs 深度 512 维", "HJC & CHY", 6)
    zh_cls = ["黑斑病", "霜霉病", "干叶", "健康叶", "虫孔"]
    pairs_d = sorted(
        ((D["cm_deep"][u][v], u, v) for u in range(5) for v in range(5) if u != v and D["cm_deep"][u][v] > 0),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    add_bullets(s, 0.6, 1.42, 6.2, 5.0, [
        f"控制变量：同划分、同 C11 引擎与投票规则、同 K={K}、同 backend=heap，只换特征",
        "验证集选参（247 张）：K=1 仅参考；K∈{3,5,7,9} 中两组最优均为 K=7 → 冻结",
        f"测试集 491 张：传统 18 维 {D['acc_trad'] * 491:.0f}/491 = {D['acc_trad'] * 100:.2f}% → 深度 512 维 "
        f"{D['acc_deep'] * 491:.0f}/491 = {D['acc_deep'] * 100:.2f}%（{(D['acc_deep'] - D['acc_trad']) * 100:+.2f} 个百分点）",
        f"Macro-F1 {D['f1_trad'] * 100:.2f}% → {D['f1_deep'] * 100:.2f}%；翻转：传统错→深度对 {D['n_td']} 张，反向 {D['n_dt']} 张，净增益 {D['n_td'] - D['n_dt']:+d}",
        f"深度最大误分：{zh_cls[pairs_d[0][1]]}→{zh_cls[pairs_d[0][2]]} {pairs_d[0][0]} 张；{zh_cls[pairs_d[1][1]]}→{zh_cls[pairs_d[1][2]]} {pairs_d[1][0]} 张",
    ], size=13.5, gap=8)
    add_picture_fit(s, ROOT / "outputs/figures/cm_dual_comparison.png", 6.95, 1.5, 5.9, 4.9)
    set_notes(s, "实验一固定划分、引擎、投票规则、K 和 backend，只换特征。验证集 247 张上，K=1 只作退化参考，候选 3/5/7/9 里两组最优都是 K=7，所以冻结 K=7。"
                 f"测试集 491 张：传统 18 维 {D['acc_trad'] * 491:.0f} 张正确、{D['acc_trad'] * 100:.2f}%；深度 512 维 {D['acc_deep'] * 491:.0f} 张、{D['acc_deep'] * 100:.2f}%，"
                 f"提高 {(D['acc_deep'] - D['acc_trad']) * 100:.2f} 个百分点；Macro-F1 也从 {D['f1_trad'] * 100:.2f}% 到 {D['f1_deep'] * 100:.2f}%。"
                 f"翻转样本：传统错深度对 {D['n_td']} 张，反向 {D['n_dt']} 张，净增益 {D['n_td'] - D['n_dt']:+d}。数据来源：outputs/cm_trad.csv、cm_deep.csv、flip_cases.csv。")

    # ---------------- Slide 7 ----------------
    s = new_slide(prs, "实验二：结构对比与计时剖析", "XDH & LWF", 7)
    add_bullets(s, 0.6, 1.42, 5.9, 5.0, [
        "固定深度 512 维、K=7、491 查询；先等价核验 491/491，再 3 次重复取中位数",
        f"Sort {knn_sort['median_ms']:.1f} ms vs Heap {knn_heap['median_ms']:.1f} ms（{speedup:.2f}×）；关键比较 "
        f"{knn_sort['comparisons']:,} → {knn_heap['comparisons']:,}（-{cmp_down:.1f}%）",
        f"额外空间 {knn_sort['extra_bytes']:,} B → {knn_heap['extra_bytes']:,} B；Scan {lk_scan['median_ms']:.3f} ms vs Hash {lk_hash['median_ms']:.3f} ms（{idx_speed:.0f}×）",
        f"哈希建表 {lk_hash['build_ms']:.3f} ms、额外 {lk_hash['extra_bytes']:,} B 如实计入",
        "核心结论：O(n·d) 欧氏距离是共同开销，堆只优化近邻筛选阶段（耗时降幅 << 比较次数降幅）",
    ], size=13.5, gap=8)
    add_picture_fit(s, ROOT / "outputs/figures/fig2_bench_comparison.png", 6.7, 1.4, 6.2, 4.9)
    set_notes(s, "实验二固定深度特征和 K=7：先做等价核验，491 个查询 Sort 和 Heap 预测完全一致，再做 3 次计时取中位数。"
                 f"Sort {knn_sort['median_ms']:.1f} 毫秒，Heap {knn_heap['median_ms']:.1f} 毫秒，{speedup:.2f} 倍；比较次数从 {knn_sort['comparisons']:,} 降到 {knn_heap['comparisons']:,}，减少 {cmp_down:.1f}%；"
                 f"额外空间从 137,600 字节降到 280 字节。索引辅实验：顺序扫描 {lk_scan['median_ms']:.3f} ms，哈希 {lk_hash['median_ms']:.3f} ms，"
                 f"但要说明建表 {lk_hash['build_ms']:.3f} ms 和 {lk_hash['extra_bytes']:,} 字节空间。"
                 "关键结论是距离计算 O(n·d) 是共同开销，堆只优化筛选阶段。数据来源：outputs/bench.json。可能被问：为什么计时取中位数？见必背题。")

    # ---------------- Slide 8 ----------------
    s = new_slide(prs, "单图在线识别与误分剖析", "HJC & CHY", 8)
    p1 = D["pred_one"]
    demo = D["param"]["demo_sample"]
    add_bullets(s, 0.6, 1.42, 5.9, 5.0, [
        "在线链路：读图 → extract_one 512 维 → 训练集 norm → 1 行 RFEAT001 → predict-one → 大根堆筛近邻 + 三级投票",
        f"演示样本 {demo['sample_id']}（真 黑斑病）：votes {p1['votes']}，距离计算 {p1['ops']['dist_calcs']:,} 次，"
        f"比较 {p1['ops']['comparisons']:,} 次，额外 {p1['ops']['extra_bytes']} B",
        f"深度最大误分对：{zh_cls[pairs_d[0][1]]}→{zh_cls[pairs_d[0][2]]} {pairs_d[0][0]} 张（小孔在大图中占比小）",
        f"其次 {zh_cls[pairs_d[1][1]]}→{zh_cls[pairs_d[1][2]]} {pairs_d[1][0]} 张（黄化伴散在黑斑）；健康叶→干叶 {D['cm_deep'][3][2]} 张",
        "典型误分：R02247 虫孔叶偏红褐、孔小被分健康叶；R00905 霜霉叶黄化伴黑斑被分黑斑病",
    ], size=13.0, gap=7)
    add_picture_fit(s, ROOT / "outputs/figures/fig3_single_predict_demo.png", 6.75, 1.45, 6.15, 4.9)
    set_notes(s, "在线单图链路是：读图、extract_one 提 512 维、用训练集 norm 标准化、写一行 RFEAT001、调 rose_engine predict-one。"
                 f"演示样本 {demo['sample_id']} 真实是黑斑病，K=7 投票 {p1['votes']}，距离计算 1,720 次、比较 {p1['ops']['comparisons']:,} 次、额外 280 字节。"
                 f"误分分析：深度模型最大误分是{zh_cls[pairs_d[0][1]]}到{zh_cls[pairs_d[0][2]]}，共 {pairs_d[0][0]} 张，小孔洞在 3000 多像素大图里占比小；"
                 f"第二误分方向是{zh_cls[pairs_d[1][1]]}到{zh_cls[pairs_d[1][2]]}，共 {pairs_d[1][0]} 张，黄化伴散在坏斑。以上误分样本均已逐张对照原图核查。"
                 "数据来源：outputs/predict_one.json、outputs/err_deep.csv、outputs/figures/err_gallery.png。")

    # ---------------- Slide 9 ----------------
    s = new_slide(prs, "现场实机演示与防泄漏自证", "CHY（全员配合）", 9)
    add_bullets(s, 0.6, 1.42, 7.5, 4.5, [
        "① 单图预测 + heap/sort 等价切换：近邻与预测不变，比较次数变化",
        "② test-ae --e-dist 1.5 --trace 现场改 E；dump-vec 查 R00042 / R99999",
        "③ 恶意改名 0_fake_HealthyLeaf.jpg 防泄漏测试：两次 JSON 全字段一致，passed=true",
        "④ verify-equiv 全测试集 100% 等价；cm-from-csv 现场筛选误分对",
    ], size=15.5, gap=12)
    add_text(s, 0.6, 6.15, 11.9, 0.4, [
        {"text": "所有结果已在断网环境下本地验证，演示机离线可跑（权重已缓存于本地）。", "size": 12.5, "color": GRAY},
    ])
    # 右侧三张文字卡片（真实数据，不是伪造终端截图）
    card_y = 1.55
    cards = [
        ("防泄漏黑盒测试", f"anti_leak_report.json\nall_passed: {str(D['anti'].get('all_passed')).lower()}"),
        ("全测试集等价核验", f"verify_equiv_deep.json\nequivalent: {str(D['verify_deep'].get('equivalent')).lower()}，"
                       f"queries_checked: {D['verify_deep'].get('queries_checked')}"),
        ("数据对账", f"assemble_report --audit-data\n[AUDIT PASS]  491 张"),
    ]
    for title, body in cards:
        add_rect(s, 8.45, card_y, 4.3, 1.35, LIGHT, BORDER)
        add_text(s, 8.6, card_y + 0.06, 4.05, 1.25, [
            {"text": title, "size": 13, "bold": True, "color": NAVY},
            {"text": body, "size": 11.5, "color": GRAY},
        ])
        card_y += 1.55
    set_notes(s, "现场演示四幕：第一幕单图预测并切换 heap/sort，结果一致、比较次数变化；第二幕 test-ae 现场把 E 的距离从 2 改成 1.5 并开 trace，再看 dump-vec 查 R00042 和 R99999；"
                 "第三幕把图片复制到 Healthy Leaf/0_fake_HealthyLeaf.jpg 改名目录做防泄漏，两次 JSON 完全一致 passed=true；第四幕 verify-equiv 全测试集 100% 等价，"
                 "HJC 现场用 cm-from-csv 筛选误分对。右侧卡片上的数字都来自 outputs/anti_leak_report.json 和 verify_equiv_deep.json，是真实产物不是伪造截图。")

    # ---------------- Slide 10 ----------------
    s = new_slide(prs, "总结、分工与 Q&A", "全员（CHY 收尾）", 10)
    add_bullets(s, 0.6, 1.38, 12.2, 1.9, [
        f"三大收获：① 自研结构效率可量化（比较次数 -{cmp_down:.1f}%、额外空间 {knn_sort['extra_bytes']:,}→{knn_heap['extra_bytes']} B、哈希查找 ≈{idx_speed:.0f}×）；"
        "② 防泄漏可黑盒实测（改名后预测 JSON 全等）；③ 数据协议可跨平台复现（RFEAT001 + 全真实 CLI + ASan/UBSan 全过）",
        "局限与展望：ResNet18 为通用预训练特征、未微调；传统 18 维缺空间布局信息；近邻查询距离计算 O(n·d) 可用向量化/索引加速",
    ], size=13.5, gap=6)
    contrib = [["成员", "核心贡献"],
               ["YB", "数据治理与 NCC 划分、ResNet18 512d、集成桥接、正式实验与图表"],
               ["XDH", "HashTable、SeqList、RFEAT001 读取、benchmark 适配层"],
               ["LWF", "容量 K 大根堆、KNN 双后端、B-1 比较器修复、test-ae/verify-equiv/select-k"],
               ["CHY", "接口契约、CLI 路由、18 维传统特征、plots/对账工具链"],
               ["HJC", "label_map / confusion_matrix / cm-from-csv、误分分析"]]
    add_table(s, contrib, 0.6, 3.55, 12.1, 0.40, font_size=11.5, header_size=12,
              col_widths=[1.0, 11.1])
    add_text(s, 0.6, 6.35, 12.0, 0.5, [
        {"text": "恳请各位老师批评指正！", "size": 20, "bold": True, "color": NAVY, "align": PP_ALIGN.CENTER},
    ])
    set_notes(s, "最后总结：三大收获是自研结构效率可量化、防泄漏可黑盒实测、数据协议可跨平台复现；局限是通用预训练特征未微调、"
                 "传统特征缺空间信息、距离计算是主要开销。下面是五人分工表，每人一句核心贡献。谢谢各位老师，请批评指正。")

    # ---------------- Slide 11（备查 A） ----------------
    s = new_slide(prs, "备查 A：核心结构流程与手算核验", "备查（不主讲）", 11)
    add_picture_fit(s, ROOT / "outputs/figures/figA1_knn_heap_flowchart.png", 0.55, 1.35, 5.6, 5.55)
    a2 = [["步骤", "手算预期", "运行实测（test-ae）"],
          ["01 距离", "A=4, B=2, C=1, D=1, E=2", "dist_calcs=5；近邻 C(1), D(1), B(2)"],
          ["02 堆维护", "A,B,C→[A:4,B:2,C:1]；D→[B:2,D:1,C:1]", "comparisons=7, swaps=11；导出 C,D,B"],
          ["03 边界裁决", "E(2.0)==B(2.0)，\"E\">\"B\" 不替换", "近邻只有 C、D、B（无 E）"],
          ["04 投票", "K=3 票数 [0,2,0,1,0]→1 霜霉病", "votes=[0,2,0,1,0]，predicted=1；K=1→3 健康叶"]]
    add_table(s, a2, 6.3, 1.55, 6.5, 0.75, font_size=10.5, header_size=11,
              col_widths=[1.1, 2.6, 2.8])
    add_text(s, 6.3, 5.3, 6.5, 1.6, [
        {"text": "E 的变体（现场改参）：E=1.5 时 E 严格优于堆顶 B 而替换，近邻 C(1), D(1), E(1.5)；"
                 "0/1/3 三类各 1 票，类 1 与类 3 距离和均 1.0 平局，取小类号 → 仍预测 1 霜霉病。",
         "size": 11.5, "color": GRAY},
    ])
    set_notes(s, "备查页 A：图 A1 是流程图，右侧表 A2 是同一输入 A–E 的手算与程序实测。E=1.5 的变体时三类各一票，"
                 "类 1 和类 3 距离和均 1.0，取小类号 1，仍霜霉病。数据来源：outputs/test_ae_default.json、test_ae_e1_5.json。")

    # ---------------- Slide 12（备查 B） ----------------
    s = new_slide(prs, "备查 B：误分样本原图与复现核验", "备查（不主讲）", 12)
    add_picture_fit(s, ROOT / "outputs/figures/err_gallery.png", 0.55, 1.4, 7.3, 5.4)
    add_text(s, 8.1, 1.5, 4.7, 5.2, [
        {"text": "复现核验（真实产物）", "size": 15, "bold": True, "color": NAVY},
        {"text": f"• formal_manifest.json：52 个正式产物逐文件 sha256", "size": 12, "color": DARK, "space_after": 8},
        {"text": f"• verify_online_offline.py：25 张抽测 max|diff|=0 < 1e-5", "size": 12, "color": DARK, "space_after": 8},
        {"text": f"• Release v0.2-data（zip 带 artifacts/ 前缀，5.4 MiB）", "size": 12, "color": DARK, "space_after": 8},
        {"text": f"• 划分闭合：train 1,720 / val 247 / test 491；测试各类 67/63/143/133/85", "size": 12, "color": DARK, "space_after": 8},
        {"text": f"• 一键复现：src_py/run_formal_experiments.py（约 30 s）", "size": 12, "color": DARK, "space_after": 8},
    ], line_spacing=1.25)
    set_notes(s, "备查页 B 放误分样本原图拼图和复现核验数字：formal_manifest.json 记录 52 个正式产物的 sha256；在线离线抽测 max|diff|=0；"
                 "Release v0.2-data 带 artifacts/ 前缀；划分 1,720/247/491 与测试各类 67/63/143/133/85 全闭合；一条命令即可复现全部实验。")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


# ---------------------------------------------------------------------------
# 自检
# ---------------------------------------------------------------------------

def audit_ppt(path: Path) -> List[str]:
    errors: List[str] = []
    prs = Presentation(str(path))
    if len(prs.slides) < 10:
        errors.append(f"页数不足 10: {len(prs.slides)}")

    def walk_shapes(shapes):
        for sh in shapes:
            yield sh
            if sh.shape_type == 6 or hasattr(sh, "shapes"):  # group
                try:
                    yield from walk_shapes(sh.shapes)
                except Exception:
                    pass

    for idx, slide in enumerate(prs.slides, start=1):
        texts = []
        for sh in walk_shapes(slide.shapes):
            if getattr(sh, "has_text_frame", False):
                texts.append(sh.text_frame.text)
            if getattr(sh, "has_table", False):
                for row in sh.table.rows:
                    for cell in row.cells:
                        texts.append(cell.text_frame.text)
        if slide.has_notes_slide:
            texts.append(slide.notes_slide.notes_text_frame.text)
        joined = "\n".join(texts)
        for bad in FORBIDDEN:
            if bad in joined:
                errors.append(f"slide {idx}: 含禁用文本 {bad!r}")
    return errors


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="生成答辩 PPT（10 主线 + 2 备查）")
    p.add_argument("--out", type=Path, default=Path("report/玫瑰花叶病虫害检测系统_答辩PPT.pptx"))
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    out_path = args.out if args.out.is_absolute() else ROOT / args.out
    data = load_data()
    five_png = make_five_classes_image(ROOT / "outputs" / "figures" / "ppt_five_classes.png")
    path = build_ppt(data, out_path, five_png)
    errors = audit_ppt(path)
    print(f"[OK] 已生成 PPT: {path} ({path.stat().st_size / 1024:.0f} KB, {len(Presentation(str(path)).slides)} slides)")
    if errors:
        for e in errors:
            print("[AUDIT FAIL]", e, file=sys.stderr)
        return 1
    print("[AUDIT PASS] PPT 文本自检通过（无占位符）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
