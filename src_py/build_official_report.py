#!/usr/bin/env python3
"""按学校官方模板 report/template/report_template.docx 生成正式课程设计报告（Stage 4）。

- 所有数字来自 outputs/ 的真实产物（cm_*.csv / bench.json / select_k_*.csv / predict_one.json ...）
- 严格保持官方模板章节结构：删除方案一/二专页与填写说明、读图示例，保留方案三专页 + 公共 4.4 + 教师附录
- 保存后用 zipfile + python-docx 做硬审计（占位符零容忍 / 方案一二专页清除 / 数学对账 / 7.5 五人完整性 / 图片检查）
- 审计结果写入 outputs/report_build_audit.json；任一硬项不过返回退出码 1

用法：
  python src_py/build_official_report.py                       # 读取 configs/student_info.json
  python src_py/build_official_report.py --strict-final        # 终稿模式：学生信息齐全且 5 人 confirmed=true 才生成
  python src_py/build_official_report.py --allow-draft-preview # 学生信息未填时先出 outputs/report_draft_preview.docx
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from docx.table import Table
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_helpers():
    spec = importlib.util.spec_from_file_location(
        "hjc_report_helpers", ROOT / "src" / "report_helpers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()

CLASS_EN = ["Black Spot", "Downy Mildew", "Dry Leaf", "Healthy Leaf", "Insect Hole"]
CLASS_ZH = ["黑斑病", "霜霉病", "干叶", "健康叶", "虫孔"]
MEMBERS = ["YB", "XDH", "LWF", "CHY", "HJC"]
MEMBER_MODULE = {
    "YB": "数据治理与划分 / ResNet18 深度特征 / 构建 CI / 引擎集成与正式实验",
    "XDH": "哈希表、顺序表、数据 IO 与基准测试模块",
    "LWF": "容量 K 大根堆、KNN 与 test-ae / verify-equiv / select-k 验收",
    "CHY": "接口契约、CLI 路由、18 维传统特征、演示/出图/对账工具链",
    "HJC": "标签映射、混淆矩阵、cm-from-csv 与误分分析",
}


# ---------------------------------------------------------------------------
# 基础读取
# ---------------------------------------------------------------------------

def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def read_cm(path: Path) -> List[List[int]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or [c.strip() for c in rows[0]] != ["true_label"] + CLASS_EN:
        raise AssertionError(f"{path}: 不是 6 列契约格式混淆矩阵")
    data = [r for r in rows[1:] if any(c.strip() for c in r)]
    if len(data) != 5:
        raise AssertionError(f"{path}: 期望 5 行，实际 {len(data)}")
    return [[int(x.strip()) for x in r[1:6]] for r in data]


def pct(num: int, den: int) -> str:
    return f"{num / den * 100.0:.2f}%"


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u3000", " ").replace("／", "/")).strip()


def el_text(el) -> str:
    return "".join(t.text or "" for t in el.iter(qn("w:t")))


def find_par(doc, needle: str, *, exact: bool = False, required: bool = True):
    for p in doc.paragraphs:
        t = p.text
        if (t.strip() == needle) if exact else (needle in t):
            return p
    if required:
        raise KeyError(f"找不到段落: {needle!r}")
    return None


def find_all_pars(doc, needle: str) -> List[Paragraph]:
    return [p for p in doc.paragraphs if needle in p.text]


class Cursor:
    """在某个 body 元素之后依次插入段落/表格/图片。"""

    def __init__(self, doc, anchor_el):
        self.doc = doc
        self.el = anchor_el

    def _place(self, new_el):
        self.el.addnext(new_el)
        self.el = new_el

    def par(self, text: str = "", *, size: float = 10.5, bold: bool = False,
            color: Optional[str] = None, align: Optional[str] = None,
            italic: bool = False) -> Paragraph:
        p_el = OxmlElement("w:p")
        self._place(p_el)
        par = Paragraph(p_el, self.doc)
        if align is not None:
            par.paragraph_format.alignment = H.ALIGN[align]
        if text:
            r = par.add_run(text)
            H.set_run(r, size=size, color=color or H.DARK, bold=bold, italic=italic)
        return par

    def caption(self, text: str) -> Paragraph:
        return self.par(text, size=9.0, color=H.CAPTION, align="center")

    def image(self, image_path: Path, width_in: float) -> Paragraph:
        p_el = OxmlElement("w:p")
        self._place(p_el)
        par = Paragraph(p_el, self.doc)
        pf = par.paragraph_format
        pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
        # 必须把行距设为单倍（相对）——否则继承模板固定行高，LibreOffice 会把行内图片裁成一条细带
        pf.line_spacing = 1.0
        pf.space_before = Pt(4.0)
        pf.space_after = Pt(2.0)
        run = par.add_run()
        run.add_picture(str(image_path), width=Inches(width_in))
        return par

    def table(self, rows: int, cols: int, style_from=None) -> Table:
        t = self.doc.add_table(rows=rows, cols=cols)
        if style_from is not None:
            t.style = style_from.style
            # 复制原表的 tblPr（边框/宽度等直接属性），新表才有与模板一致的边框
            src_pr = style_from._tbl.tblPr
            if src_pr is not None:
                old_pr = t._tbl.tblPr
                if old_pr is not None:
                    t._tbl.remove(old_pr)
                t._tbl.insert(0, copy.deepcopy(src_pr))
        self._place(t._tbl)
        return t

    def adopt(self, new_el) -> None:
        self._place(new_el)


# ---------------------------------------------------------------------------
# 证据数据加载与一致性断言
# ---------------------------------------------------------------------------

def load_evidence(root: Path) -> Dict[str, Any]:
    o = root / "outputs"
    d: Dict[str, Any] = {}
    d["frozen"] = read_json(o / "frozen_params.json")
    d["K"] = int(d["frozen"]["frozen_k"])
    d["bench"] = read_json(o / "bench.json")
    d["bench_trad"] = read_json(o / "bench_trad.json")
    d["equiv"] = read_json(o / "equivalence_summary.json")
    d["verify_deep"] = read_json(o / "verify_equiv_deep.json")
    d["verify_trad"] = read_json(o / "verify_equiv_trad.json")
    d["dump"] = read_json(o / "dump_vec_audit.json")
    d["pred_one"] = read_json(o / "predict_one.json")
    d["pred_one_trad"] = read_json(o / "predict_one_trad.json")
    d["anti"] = read_json(o / "anti_leak_report.json")
    d["param"] = read_json(o / "param_change_demo.json")
    d["s1"] = read_json(o / "s1_trace.json")
    d["s2"] = read_json(o / "s2_trace.json")
    d["ae_def"] = read_json(o / "test_ae_default.json")
    d["ae_15"] = read_json(o / "test_ae_e1_5.json")
    d["manifest"] = read_json(o / "formal_manifest.json")
    d["split_summary"] = read_json(o / "split_summary.json")
    d["dataset_audit"] = read_json(o / "dataset_audit.json")
    d["feature_meta"] = read_json(root / "artifacts" / "feature_meta.json")

    d["cm_trad"] = read_cm(o / "cm_trad.csv")
    d["cm_deep"] = read_cm(o / "cm_deep.csv")
    d["cm_groups"] = {
        "trad": d["cm_trad"],
        "deep": d["cm_deep"],
        "trad_sort": read_cm(o / "cm_trad_sort.csv"),
        "deep_sort": read_cm(o / "cm_deep_sort.csv"),
        "deep_scan": read_cm(o / "cm_deep_scan.csv"),
        "trad_scan": read_cm(o / "cm_trad_scan.csv"),
    }
    d["correct_trad"] = sum(d["cm_trad"][i][i] for i in range(5))
    d["correct_deep"] = sum(d["cm_deep"][i][i] for i in range(5))

    d["sk_deep"] = {int(r["k_requested"]): r for r in read_csv_rows(o / "select_k_all_deep.csv")}
    d["sk_trad"] = {int(r["k_requested"]): r for r in read_csv_rows(o / "select_k_all_trad.csv")}

    d["sel_manifest"] = read_csv_rows(root / "artifacts" / "split_manifest.csv")
    d["excluded_rows"] = read_csv_rows(root / "artifacts" / "excluded_samples.csv")
    d["err_deep"] = read_csv_rows(o / "err_deep.csv")
    d["err_trad"] = read_csv_rows(o / "err_trad.csv")
    d["flip_rows"] = read_csv_rows(o / "flip_cases.csv")

    # ---- 硬断言：数字必须自洽 ----
    if d["correct_trad"] != d["equiv"]["groups"]["trad"]["correct"]:
        raise AssertionError("cm_trad 对角线之和与 equivalence_summary 不一致")
    if d["correct_deep"] != d["equiv"]["groups"]["deep"]["correct"]:
        raise AssertionError("cm_deep 对角线之和与 equivalence_summary 不一致")
    if sum(sum(r) for r in d["cm_trad"]) != 491 or sum(sum(r) for r in d["cm_deep"]) != 491:
        raise AssertionError("混淆矩阵总数不是 491")
    if d["verify_deep"].get("equivalent") is not True or d["verify_trad"].get("equivalent") is not True:
        raise AssertionError("verify-equiv 未通过")
    if d["anti"].get("all_passed") is not True:
        raise AssertionError("防泄漏报告未全部通过")
    return d


def counts_by_class(rows: List[Dict[str, str]]) -> List[Dict[str, int]]:
    out = []
    for cid in range(5):
        sub = [r for r in rows if int(r["label_id"]) == cid]
        c = Counter(r["split"] for r in sub)
        out.append({
            "id": cid, "received": len(sub),
            "train": c.get("train", 0), "val": c.get("val", 0), "test": c.get("test", 0),
        })
    return out


# ---------------------------------------------------------------------------
# 学生信息 / 7.5 草稿加载
# ---------------------------------------------------------------------------

def load_student_info(path: Path) -> Tuple[Dict[str, Any], bool]:
    info = read_json(path)
    complete = True
    for k in ("major", "class_name", "group_no", "teacher", "start_end_date", "submit_date"):
        v = str(info.get(k, "")).strip()
        if not v or "【" in v:
            complete = False
    for m in MEMBERS:
        mm = info.get("members", {}).get(m, {})
        for k in ("name", "student_id"):
            v = str(mm.get(k, "")).strip()
            if not v or "【" in v:
                complete = False
    return info, complete


def preview_info(info: Dict[str, Any]) -> Dict[str, Any]:
    """学生信息未填时，用全角下划线做中性占位（不含任何禁用占位符）。"""
    blank = "＿＿＿"
    def clean(v: Any) -> str:
        s = str(v).strip()
        return blank if (not s or "【" in s) else s
    out = dict(info)
    for k in ("major", "class_name", "group_no", "teacher", "start_end_date", "submit_date"):
        out[k] = clean(out.get(k, ""))
    out["members"] = {
        m: {"name": clean(info.get("members", {}).get(m, {}).get("name", "")),
            "student_id": clean(info.get("members", {}).get(m, {}).get("student_id", ""))}
        for m in MEMBERS
    }
    return out


def load_p12(p12_dir: Path) -> Dict[str, Dict[str, Any]]:
    files = {}
    for m in MEMBERS:
        p = p12_dir / f"{m}.json"
        if not p.is_file():
            raise FileNotFoundError(f"缺少 7.5 数据文件: {p}")
        data = read_json(p)
        for key in ("member", "confirmed", "p1_rows", "p2_title", "p2_initial_text",
                    "p2_revised_text", "p2_verify", "qa_prep", "summary"):
            if key not in data:
                raise KeyError(f"{p}: 缺字段 {key}")
        if len(data["p1_rows"]) != 5:
            raise AssertionError(f"{p}: p1_rows 必须是 5 行")
        files[m] = data
    return files


# ---------------------------------------------------------------------------
# 代码片段提取
# ---------------------------------------------------------------------------

def extract_lines(path: Path, start_marker: str, end_marker: str) -> Tuple[int, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, l in enumerate(lines) if start_marker in l)
    end = None
    for i in range(start, len(lines)):
        if end_marker == "}":
            if lines[i] == "}":
                end = i
                break
        elif end_marker in lines[i]:
            end = i
            break
    if end is None:
        raise ValueError(f"extract_lines 找不到结束标记 {end_marker!r}: {path}")
    return start + 1, "\n".join(lines[start:end + 1])


def extract_common_header(path: Path) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    i0 = next(i for i, l in enumerate(lines) if l.startswith("#define NUM_CLASSES"))
    i1 = next(i for i, l in enumerate(lines) if l.startswith("#define RFEAT_DTYPE_F32"))
    i2 = next(i for i, l in enumerate(lines) if "uint64_t dist_calcs" in l) - 1
    i3 = next(i for i, l in enumerate(lines) if l.startswith("} SampleRecord;"))
    top = "\n".join(lines[i0:i1 + 1])
    structs = "\n".join(lines[i2:i3 + 1])
    return top + "\n\n" + structs


# ---------------------------------------------------------------------------
# 主构建流程
# ---------------------------------------------------------------------------

def build(args: argparse.Namespace) -> int:
    template = args.template if args.template.is_absolute() else ROOT / args.template
    out_path = args.out if args.out.is_absolute() else ROOT / args.out
    info_raw, complete = load_student_info(args.student_info)
    p12 = load_p12(args.p12_dir)

    unconfirmed = [m for m in MEMBERS if not bool(p12[m].get("confirmed"))]

    if args.strict_final:
        if not complete:
            print("[ERROR] --strict-final：configs/student_info.json 仍有 【占位】 或空值，拒绝生成。", file=sys.stderr)
            return 1
        if unconfirmed:
            print(f"[ERROR] --strict-final：以下成员 7.5 仍未本人确认: {', '.join(unconfirmed)}", file=sys.stderr)
            return 1

    preview = False
    if not complete:
        if not args.allow_draft_preview:
            print(
                "[ERROR] configs/student_info.json 还没有填真实姓名/学号/班级等；"
                "请先填好，或加 --allow-draft-preview 生成 outputs/report_draft_preview.docx 先看排版。",
                file=sys.stderr,
            )
            return 1
        preview = True
        info = preview_info(info_raw)
        out_path = ROOT / "outputs" / "report_draft_preview.docx"
    else:
        info = info_raw
    names = {m: info["members"][m]["name"] for m in MEMBERS}
    sids = {m: info["members"][m]["student_id"] for m in MEMBERS}

    D = load_evidence(ROOT)
    K = D["K"]
    fig_dir = ROOT / "outputs" / "figures"
    o_dir = ROOT / "outputs"

    # ---- 读真实产物里的零散值 ----
    bench = D["bench"]
    knn_sort = bench["knn"]["sort"]
    knn_heap = bench["knn"]["heap"]
    lk_scan = bench["lookup"]["scan"]
    lk_hash = bench["lookup"]["hash"]
    knn_speedup = bench["knn_main"]["speedup_full_sort_over_heap"]
    idx_speedup = bench["index_aux"]["speedup_linear_over_hash"]
    cmp_down = (1.0 - knn_heap["comparisons"] / knn_sort["comparisons"]) * 100.0
    test_counts = [sum(r) for r in D["cm_trad"]]
    if test_counts != [sum(r) for r in D["cm_deep"]]:
        raise AssertionError("trad/deep 混淆矩阵行和不一致")

    s1 = D["s1"]
    s2 = D["s2"]
    ae_def = D["ae_def"]
    ae_15 = D["ae_15"]
    p1 = D["pred_one"]
    p1_param = D["param"]["demo_sample"]
    demo_sid = p1_param["sample_id"]
    demo_row = int(D["dump"]["samples"][demo_sid]["row_idx"])
    demo_meta = next(r for r in read_csv_rows(ROOT / "artifacts" / "samples_meta.csv")
                     if r["sample_id"] == demo_sid)
    demo_true_id = int(demo_meta["label_id"])
    p1_trad = D["pred_one_trad"]

    ctest_log = (o_dir / "formal_logs" / "ctest_final.log")
    test_ds_log = (o_dir / "formal_logs" / "test_ds.log").read_text(encoding="utf-8")
    ht_stats_line = next((l.strip() for l in test_ds_log.splitlines() if l.startswith("[HT-STATS]")), "")
    if not ht_stats_line:
        raise AssertionError("test_ds.log 中缺 [HT-STATS] 行")

    fm = D["feature_meta"]
    transform_flat = re.sub(r"\s+", " ", str(fm.get("transform", ""))).strip()

    # ---- 打开模板 ----
    doc = docx.Document(str(template))
    T = list(doc.tables)
    assert len(T) == 59, f"模板顶层表格数应为 59，实际 {len(T)}"
    P0 = list(doc.paragraphs)
    body_els = list(doc.element.body)

    # ---- 先深拷贝 7.5 的四个表块（必须在任何填充前做）----
    idx_p75 = next(i for i, el in enumerate(body_els)
                   if el.tag.endswith("}p") and norm_text(el_text(el)).startswith("7.5"))
    idx_appendix = next(i for i in range(idx_p75 + 1, len(body_els))
                        if body_els[i].tag.endswith("}p") and norm_text(el_text(body_els[i])).startswith("附录"))
    orig_75 = body_els[idx_p75 + 1:idx_appendix]
    orig_75_tbls = [el for el in orig_75 if el.tag.endswith("}tbl")]
    if orig_75_tbls != [T[49]._tbl, T[50]._tbl, T[51]._tbl, T[52]._tbl]:
        raise AssertionError("7.5 区间的 4 个表格不是 T49..T52")
    intro_el = orig_75[0]  # “每位成员填写一份……”段落保留并改写为总说明
    block_els_orig = orig_75[1:]
    member_copies = [[copy.deepcopy(el) for el in block_els_orig] for _ in range(5)]
    for el in block_els_orig:
        el.getparent().remove(el)

    # ======================================================================
    # 1) 封面与前置段落
    # ======================================================================
    t0 = T[0]
    H.fill_data(t0.cell(1, 1), info["major"], size=10.5, color=H.DARK, align="center", valign="center")
    H.fill_data(t0.cell(1, 3), info["class_name"], size=10.5, color=H.DARK, align="center", valign="center")
    H.fill_data(t0.cell(2, 1), names["YB"], size=10.5, color=H.DARK, align="center", valign="center")
    H.fill_data(t0.cell(2, 3), sids["YB"], size=10.5, color=H.DARK, align="center", valign="center")
    others = "、".join(f"{m}（{names[m]}）" for m in MEMBERS if m != "YB")
    H.fill_data(t0.cell(3, 1), others, size=10.5, color=H.DARK, align="center", valign="center")
    H.fill_data(t0.cell(4, 1), info["start_end_date"], size=10.5, color=H.DARK, align="center", valign="center")
    H.fill_data(t0.cell(5, 1), info["submit_date"], size=10.5, color=H.DARK, align="center", valign="center")

    # 封面方案三勾选
    # 注意：不要给 ☑ 单独设 Segoe UI Symbol 字体——本机 LibreOffice 下该字体会导致文档内 宋体 段落回退字体异常（豆腐块），
    # 统一沿用段落默认中文字体即可正常显示 ☑。
    p_scheme3 = next(p for p in P0 if p.text.strip().startswith("□") and "方案三" in p.text)
    H.clear_para_runs(p_scheme3)
    p_scheme3.add_run("☑　方案三　深度视觉特征提取与数据结构优化（创新型）")

    # 关键词
    kw = find_par(doc, "关键词　玫瑰花叶病虫害")
    H.replace_keep_style(kw, "关键词　玫瑰花叶病虫害；图像分类；K 近邻；最大堆；链地址法哈希表")

    # 数据集
    ds = find_par(doc, "数据集　Rose Leaf Disease Dataset")
    H.replace_keep_style(ds, "数据集　Rose Leaf Disease Dataset　　　实际版本或下载日期　2026-12-28（Original 原图，2,458 张）")

    # ======================================================================
    # 2) 第 1 章 T1~T4
    # ======================================================================
    tr_acc, dp_acc = D["correct_trad"], D["correct_deep"]
    gain_pp = (dp_acc - tr_acc) / 491.0 * 100.0
    n_td = sum(1 for r in D["flip_rows"] if r["category"] == "trad_wrong_deep_right")
    n_dt = sum(1 for r in D["flip_rows"] if r["category"] == "trad_right_deep_wrong")
    n_both = sum(1 for r in D["flip_rows"] if r["category"] == "both_right")
    n_bothw = sum(1 for r in D["flip_rows"] if r["category"] == "both_wrong")
    net_flip = n_td - n_dt
    summary_text = (
        f"本组按任务书选题 3 方案三（创新型）实现玫瑰花叶病虫害五分类系统。数据只用 Rose Leaf Disease Dataset 的 "
        f"Original 原图 2,458 张（Augmented 12,991 张无法追溯同源原图，不参与），经 64×64 灰度 NCC≥0.96 近重复聚类后"
        f"按簇分层 7:1:2（seed=42）划分训练 1,720 / 验证 247 / 测试 491 张。特征为冻结 ResNet18（IMAGENET1K_V1，去 fc）"
        f"512 维深度特征与自编 18 维传统特征；分类器为纯 C11 自编 K 近邻（手写归并排序与容量 K 大根堆两种后端、"
        f"三级投票裁决），并用链地址法哈希表按 sample_id 建索引，Python 通过 subprocess 调用 rose_engine CLI，"
        f"预测函数只接收特征向量。验证集选出共同冻结 K={K}；测试集传统 18 维正确 {tr_acc}/491（{pct(tr_acc, 491)}），"
        f"深度 512 维正确 {dp_acc}/491（{pct(dp_acc, 491)}），提高 {gain_pp:.2f} 个百分点，翻转净增益 "
        f"{net_flip:+d} 张。"
        f"实验二固定深度特征与 K={K}、3 次重复取中位数：大根堆把近邻筛选比较次数从 {knn_sort['comparisons']:,} 降到 "
        f"{knn_heap['comparisons']:,}（减少 {cmp_down:.1f}%），中位耗时 {knn_sort['median_ms']:.2f} ms → "
        f"{knn_heap['median_ms']:.2f} ms（{knn_speedup:.2f}×），额外空间 {knn_sort['extra_bytes']:,} B → "
        f"{knn_heap['extra_bytes']:,} B，两后端 491/491 预测完全一致；哈希索引查找比较次数 {lk_scan['comparisons']:,} → "
        f"{lk_hash['comparisons']:,}、中位耗时 {lk_scan['median_ms']:.3f} ms → {lk_hash['median_ms']:.3f} ms，"
        f"代价是建表 {lk_hash['build_ms']:.3f} ms 与 {lk_hash['extra_bytes']:,} B 额外空间。在线/离线特征 max|diff|=0，"
        f"防泄漏改名测试传统与深度均 passed=true。"
    )
    H.fill_placeholder(T[1].cell(0, 0), [("p", summary_text)], size=10.2)

    t2 = T[2]
    H.fill_data(t2.cell(3, 1), (
        "方案三（创新型）。特征表示：冻结 ResNet18（IMAGENET1K_V1，去 fc）512 维深度特征 + 自编 18 维传统特征"
        "（RGB/HSV 统计量、Sobel/Laplacian、边缘密度、暗像素比例、超绿指数）；分类方法：纯 C11 自编 K 近邻"
        "（容量 K 大根堆与手写归并排序两种后端 + 三级投票），Python 经 subprocess 调 rose_engine CLI，不调用预训练模型 fc 输出。"
        "选择依据：方案三起评分 90，并要求两种非线性结构（大根堆、链地址哈希表）与两组对照实验。"
    ), size=10.0)
    H.fill_data(t2.cell(4, 1), (
        "链地址法哈希表（src_c/hash_table.c，64 位 FNV-1a，桶数 4999）：保存全库 2,458 条 sample_id → 行号映射，"
        "支持 ht_insert / ht_find / ht_delete 与冲突注入测试，用于按编号定位特征向量与元数据行（dump-vec、索引基准）。"
    ), size=10.0)
    H.fill_data(t2.cell(5, 1), (
        "容量 K 最大堆（src_c/max_heap.c）：堆顶 data[0] 是已选 K 个里最差候选，新候选严格优于堆顶才替换并 sift_down，"
        "O(n log K) 时间、O(K) 额外空间；与哈希表协作——哈希按编号定位样本，堆按特征距离筛选近邻。"
        "替代方案：手写归并排序全排序（同样正确，O(n log n) 时间、O(n) 空间，作为等价性参照与实验二基准）。"
    ), size=10.0)
    H.fill_data(t2.cell(6, 1), (
        "实验一：固定划分、C11 引擎、投票规则、K 与 backend=heap，只替换特征（传统 18 维 vs 深度 512 维），"
        "指标为测试集正确数/准确率、混淆矩阵与翻转样本；并附传统+sort、深度+sort、深度+heap 三组配置与 Scan vs Hash 一致性。"
        "实验二：固定深度特征与 K，比较手写归并排序 vs 容量 K 大根堆（先 491/491 等价核验，再 3 次重复取中位数，"
        "记录操作数与额外空间），辅测哈希查找 vs 顺序扫描。"
    ), size=10.0)

    H.fill_placeholder(T[3].cell(0, 0), [
        ("image", fig_dir / "fig1_system_architecture.png", 6.0),
        ("caption", "图 1　系统总体流程与数据边界（离线特征工程 / 在线纯 C11 推理；train/val/test 隔离与 HashTable/MaxHeap 位置）"),
    ])

    H.fill_placeholder(T[4].cell(0, 0), [
        ("p", "一张图片从读取到输出类别的过程：① Python 读取图像（Pillow 解码并 convert('RGB') 为 ndarray）→ "
              "② 特征提取（深度：Resize(256)/CenterCrop(224)/ImageNet 归一化 → 冻结 ResNet18 去 fc 取 avgpool 后 512 维；"
              "传统：256×256 RGB 计算 18 维统计）→ ③ 用仅训练集拟合的 deep_512_norm.json / norm_stats_trad_18.json 标准化 → "
              "④ 写入临时 1 行 RFEAT001 .bin（24 字节小端头：魔数 RFEAT001 8B，version / n_samples / dim / dtype 各 4B uint32）→ "
              "⑤ subprocess 调 rose_engine predict-one → C 引擎读库特征与训练子集，大根堆/归并排序筛近邻、三级投票 → ⑥ Python 显示结果。"),
        ("p", "防泄漏：预测函数签名 knn_predict_one(const KnnTrainSet *train, const float *query, size_t k, KnnBackend backend, "
              "NeighborItem *out_neighbors, size_t out_capacity, KnnResult *out_result, FILE *trace) 只接收特征矩阵与查询向量指针，"
              "没有文件路径、文件名或查询标签参数；rel_path 只在预测完成后用于展示与 CSV 导出。黑盒改名测试把原图字节复制到 "
              "<tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg 后再预测，两次 JSON 全字段完全相同（传统与深度均 passed=true）。"),
    ], size=10.0)

    # ======================================================================
    # 3) 第 2 章 T5~T8
    # ======================================================================
    per = counts_by_class(D["sel_manifest"])
    excl_by_cls = Counter(int(r["label_id"]) for r in D["excluded_rows"] if r.get("label_id", "") != "")
    tot_excl = len(D["excluded_rows"])
    for cid in range(5):
        c = per[cid]
        ex = int(excl_by_cls.get(cid, 0))
        if c["received"] - ex != c["train"] + c["val"] + c["test"]:
            raise AssertionError(f"类 {cid} 实收-排除 != 训+验+测")
    tot = [sum(per[c][k] for c in range(5)) for k in ("received", "train", "val", "test")]
    if (tot[0], tot[1], tot[2], tot[3]) != (2458, 1720, 247, 491):
        raise AssertionError(f"总计不符: {tot}")
    t5 = T[5]
    for cid in range(5):
        c = per[cid]
        H.fill_data_row(t5, cid + 1, [
            str(cid), CLASS_EN[cid], CLASS_ZH[cid], str(c["received"]), str(c["received"]),
            str(int(excl_by_cls.get(cid, 0))), str(c["train"]), str(c["val"]), str(c["test"]),
        ], size=9.0)
    H.fill_data_row(t5, 6, [
        "合计", "5 类", "全部类别", str(tot[0]), str(tot[0]), str(tot_excl),
        str(tot[1]), str(tot[2]), str(tot[3]),
    ], size=9.0)

    ss = D["split_summary"]
    da = D["dataset_audit"]["diff_original_vs_precessed"]["count_diff_by_label_and_split"]
    t6_text = (
        f"异常与差异审计：\n"
        f"① 标签映射：原始 Test 目录黑斑病拼写为 Black Sport，Python（src_py 侧映射）与 C 侧 label_from_en 均先转小写并兼容 "
        f"\"black sport\" → 0；未知名/空串/NULL 返回 -1，不按目录遍历顺序编号。\n"
        f"② 三版本差异：Original 2,458 张（Train 1,967 / Test 491）为唯一正式数据源；Precessed 2,445 张（Train 1,953 / Test 492）"
        f"不作主数据，净少 13 张 = Dry Leaf 少 10（712→702，Train 571→561）+ Insect Hole 少 3（427→424，Train 342→339），"
        f"另有 Black Spot 1 张从 Train 移至 Test（总数 335 不变，Train 268→267、Test 67→68，故 Train 合计 -14、Test +1）；"
        f"Downy Mildew 与 Healthy Leaf 两版一致。Precessed 图像经重新编码且 Train/Test 各自从 1 重新编号（存在重名），"
        f"故以 (类别, split) 目录计数为准；早期按文件名比对的 266 假差异是重名覆盖所致，已修正。\n"
        f"③ Augmented 12,991 张彻底排除：文件名无法追溯同源原图，若与原图分处训练/测试会造成同源数据泄漏。\n"
        f"④ 统一划分：SHA256 精确重复 0 组、标签冲突 0 组（排除 0 张）；64×64 灰度 NCC≥0.96 并查集绑簇得到 "
        f"{ss['near_dup_multi_item_clusters']} 个多图簇（覆盖 {ss['near_dup_multi_item_samples']} 张）、最大簇 "
        f"{ss['near_dup_max_cluster_size']} 张、跨类簇 {ss['near_dup_cross_class_clusters']} 个、跨集 NCC≥0.96 泄漏 "
        f"{ss['near_dup_cross_split_pairs']} 对；再按簇分层 7:1:2（seed=42）得到 train {ss['total_train']} / val "
        f"{ss['total_val']} / test {ss['total_test']}。数据读自 outputs/split_summary.json 与 outputs/dataset_audit.json。"
    )
    H.fill_placeholder(T[6].cell(0, 0), t6_text, size=9.8)

    common_code = extract_common_header(ROOT / "src_c" / "common.h")
    H.fill_placeholder(T[7].cell(0, 0), [
        ("code", common_code),
        ("p", "以上为 src_c/common.h 的真实结构与常量定义（SampleRecord 保存 row_idx/sample_id/split/label_id/rel_path；"
              "NeighborItem 为堆与 KNN 共用的候选节点；OpsCounter 记录 dist_calcs/comparisons/swaps_or_moves/extra_bytes）。"
              "哈希表节点 HashNode（src_c/hash_table.h）存 key[SAMPLE_ID_MAX]、row_idx 与 next 指针；"
              "SeqList（src_c/seq_list.h）以可增长数组保存 SampleRecord 并维护 size 与 class_counts[5]；"
              "特征矩阵按 RFEAT001 行主序 float32 保存，行号 row_idx 与样本一一对应。"),
    ], size=9.4)

    t8 = T[8]
    H.fill_data(t8.cell(1, 1), (
        "深度：Pillow 解码并 convert('RGB')，torchvision weights.transforms()：Resize(256, BILINEAR) → CenterCrop(224) → "
        "ToTensor → ImageNet mean/std Normalize（IMAGENET1K_V1）。传统：RGB 解码后 bilinear 缩放到 256×256，"
        "像素值归一到 [0,1] 用 float64 统计后导出 float32。"
    ), size=9.6)
    d42 = D["dump"]["samples"]["R00042"]["hash"]["values"]
    H.fill_data(t8.cell(2, 1), (
        "18 维传统特征按序：RGB 均值/标准差 6；HSV 均值/标准差 6；Sobel 梯度幅值均值/std 2；Laplacian 方差 1；"
        "边缘密度（幅值×256² 阈值 0.15）1；暗像素比例（亮度<0.20）1；超绿指数 2G−R−B 均值 1。"
        f"示例（R00042 标准化后前 8 维，dump-vec 实测）：{', '.join(f'{v:.4f}' for v in d42[:8])}。"
    ), size=9.6)
    H.fill_data(t8.cell(3, 1), (
        "只对 split=='train' 的 1,720 条拟合逐维 mean/std；std<1e-12 的零方差维输出置 0；参数写入 deep_512_norm.json / "
        "norm_stats_trad_18.json 并随 .bin 发布。单图在线：深度 extract_one 与离线同用 GPU batch_size=1、同 transform 与 cuDNN 内核，"
        "verify_online_offline.py 25 张抽测 max|diff|=0.000e+00；query_deep --verify-row-idx 实测 0；传统单图与批量共用 "
        "extract_trad_from_rgb_array，实测 max_diff=0.0。"
    ), size=9.6)
    H.fill_data(t8.cell(4, 1), (
        "未使用任何训练增强或微调：ResNet18 冻结权重、eval + no_grad，只作特征提取器。Augmented 12,991 张增强图不参与；"
        "训练集仍为 1,720 张 Original 原图。"
    ), size=9.6)

    # ======================================================================
    # 4) 第 3 章 T9~T15
    # ======================================================================
    H.replace_keep_style(find_par(doc, "3.1　结构一"), "3.1　结构一　链地址法哈希表（src_c/hash_table.c）")
    H.replace_keep_style(find_par(doc, "3.2　结构二"), "3.2　结构二　固定容量 K 最大堆（src_c/max_heap.c）")

    t9 = T[9]
    H.fill_data(t9.cell(1, 1), (
        "全库 2,458 个 sample_id（R00000～R02457）需按字符串键定位特征行与元数据行；bench 的索引辅实验各做 2,458 次查找。"
        "选用链地址法哈希表（Separate Chaining）：O(1) 平均查找、支持动态插入/删除/重复键更新。"
        "替代方案：SeqList 顺序表线性扫描 O(n)（本项目保留作对照基准，实测 2,458 次查找 3,022,111 次比较）。"
        "选择依据：键是任意字符串，不能假设“值就是数组下标”，哈希表以键值映射消除 O(n) 线性扫描。"
    ), size=9.6)
    H.fill_data(t9.cell(2, 1), (
        "HashTable{buckets: HashNode**, bucket_count, size, collision_inserts, max_chain_len, hash_fn}；"
        "HashNode{key[24], row_idx: uint32_t, next}。桶数正式取素数 4999（负载因子 α = 2458/4999 ≈ 0.4917），"
        "冲突节点头插到同桶链表头，重复键只更新 row_idx 不新增节点。不变式：size 等于节点总数、每个节点只出现在一个桶链表中、"
        "桶号 = hash_fn(key, bucket_count) % bucket_count。"
    ), size=9.6)
    H.fill_data(t9.cell(3, 1), (
        "src_c/hash_table.c：ht_init(ht, 4999, NULL)（默认 64 位 FNV-1a：offset basis 14695981039346656037、prime 1099511628211，"
        "对桶数取模）、ht_insert（成功 0；键已存在则更新 row_idx 返回 0）、ht_find（找到返回 0 写 out_row_idx，未找到 -1，"
        "沿链 strcmp 计入 OpsCounter.comparisons）、ht_delete（头/中/尾均可删，删后重算 max_chain_len）、ht_load_factor、ht_extra_bytes。"
        "调用时机：predict-one / predict-batch 构建 ht_all 并把近邻 sample_id 查回全库行号（--lookup hash）；bench 索引辅实验；"
        "dump-vec 按编号查向量。"
    ), size=9.6)
    H.fill_data(t9.cell(4, 1), (
        "n=2,458 键、m=4,999 桶，α=n/m=0.4917：平均查找 O(1+α)（实测 2,458 次查找共 4,055 次键比较，平均 1.65 次/键），"
        "最坏单链退化 O(n)；插入/删除平均 O(1)+O(L)、最坏 O(n)；额外空间 = bucket_count×sizeof(HashNode*) + "
        "size×sizeof(HashNode) = 39,992 + 98,320 = 138,312 B（ht_extra_bytes 实测）。"
    ), size=9.6)

    ht_line_no, ht_code = extract_lines(ROOT / "src_c" / "hash_table.c", "int ht_find(", "}")
    H.fill_placeholder(T[10].cell(0, 0), [
        ("p", f"[实测] {ht_stats_line}（outputs/formal_logs/test_ds.log，全库 2,458 键插入 4,999 桶：冲突插入 1,123 次、最大链长 7）。"),
        ("code", f"/* src_c/hash_table.c:{ht_line_no} 起（ht_find，20 行） */\n{ht_code}"),
        ("p", "ht_init 用 calloc 建桶数组；ht_insert 先沿链找同 key（找到就只更新 row_idx），否则头插新节点并维护 collision_inserts 与 "
              "max_chain_len。"), 
    ], size=9.4)

    t11 = T[11]
    H.fill_data(t11.cell(1, 1), (
        "KNN 需从 1,720 个训练向量中选与查询向量欧氏距离最小的 K 个。选用容量 K 的大根堆（数组实现）：堆顶 data[0] 是当前已选 K 个"
        "中最差候选，新候选严格优于堆顶才替换并下沉，时间 O(n log K)、额外空间 O(K)。替代方案：全排序（手写归并排序 O(n log n)、"
        "O(n) 空间，保留作等价性参照与实验二基准）。"
    ), size=9.6)
    H.fill_data(t11.cell(2, 1), (
        "MaxHeap{NeighborItem *data; size_t size; size_t capacity}；NeighborItem{row_idx, sample_id, label_id, dist}。"
        "data[0..size-1] 为层序数组；大根堆不变式：对任意 i>0，父结点 (i-1)/2 不优于结点 i（父的距离不小于，或等距时 sample_id 不小于）。"
        "比较器 neighbor_is_better：先比精确 double dist 小者优，完全相等时 strcmp(sample_id) 小者优（精确全序，不用 DIST_EPS；"
        "DIST_EPS 只用于投票距离和并列）。堆数组下标顺序不是近邻顺序，heap_export_sorted 才输出优→差顺序。"
    ), size=9.6)
    H.fill_data(t11.cell(3, 1), (
        "src_c/max_heap.c：heap_init / heap_free / heap_clear；heap_push_or_replace(h, item, ops)（未满时尾插并迭代 sift_up；"
        "已满时仅当 neighbor_is_better(item, &data[0]) 为真才替换堆顶并迭代 sift_down，返回 1=插入/替换、0=丢弃）；"
        "heap_push_or_replace_traced 额外输出 [HEAP] trace；heap_export_sorted 把堆内 K 项按优→差导出。"
        "调用时机：knn_predict_one 的 heap 后端（每查询维护容量 K 堆），以及 test-ds 的 S2 演练。"
    ), size=9.6)
    H.fill_data(t11.cell(4, 1), (
        "n=1,720 训练向量、d=512、K=7：距离计算 O(n·d)（两后端共同）；建堆+替换筛选 O(n log K)（每候选至多一次 sift_down，"
        "迭代实现栈 O(1)）；导出按实现为复制 K 项后堆排序 O(K log K)；额外工作空间 K×sizeof(NeighborItem) = 7×40 = 280 B（实测）。"
        "对比全排序：O(n log n) 时间与 2n×sizeof(NeighborItem)=137,600 B。"
    ), size=9.6)

    mp_line_no, mp_code = extract_lines(ROOT / "src_c" / "max_heap.c",
                                        "int heap_push_or_replace_traced(", "}")
    H.fill_placeholder(T[12].cell(0, 0), [
        ("code", f"/* src_c/max_heap.c:{mp_line_no} 起（heap_push_or_replace_traced） */\n{mp_code}"),
        ("p", "heap_push_or_replace 直接调用上面的 traced 实现并传 trace=NULL；全排序基准与大根堆共用同一 neighbor_is_better 与同一欧氏距离函数 "
              "（knn.c 的 euclidean），因此结果严格等价（verify-equiv 491/491）。"),
    ], size=9.2)

    # ---- T13：12 行结构测试记录 ----
    t13_rows = [
        ("结构一 哈希表", "正常插入与查回（全库规模）",
         "2,458 个键 R00000..R02457 插入 4999 桶（默认 FNV-1a，值 (i×7)%2458），再逐一 ht_find",
         "[PASS] 全库 2,458 个键插入 4999 桶哈希表全部成功；[PASS] 2,458 个键逐一查回，row_idx 100% 匹配；" + ht_stats_line, "通过"),
        ("结构一 哈希表", "重复键更新", "先插 R00001→10，再插 R00001→99，再查",
         "[PASS] 重复插入同一键只更新 row_idx（10 -> 99），size 不增加", "通过"),
        ("结构一 哈希表", "注入常值哈希制造冲突", "ht_init(&ht,7,const_bucket3_hash) 后插 R10001/R10002/R10003，三键同挂桶 3",
         "[PASS] 注入常值哈希：3 个不同键挂同一桶 3（max_chain_len==3, collision_inserts>=2）；[PASS] 头插链顺序：bucket[3] 链为 R10003 -> R10002 -> R10001", "通过"),
        ("结构一 哈希表", "不存在键 / 空串键", "普通表与冲突表 ht_find(\"R99999\")、ht_find(\"\")",
         "[PASS] 普通表查询不存在的键 R99999 返回 -1；[PASS] 冲突表查询空串键返回 -1", "通过"),
        ("结构一 哈希表", "删除链头 / 链中 / 链尾", "链 R10003→R10002→R10001 删头；重插后删中；删尾；再删不存在的 R99999",
         "[PASS] 删除链头 R10003：返回 0、查不到、size==2；[PASS] 删除链中 R10002…；[PASS] 删除链尾 R10001…；[PASS] 删除不存在的键返回非 0 且 size 不变", "通过"),
        ("结构一 哈希表", "空表边界", "空表（5 桶）ht_find / ht_delete",
         "[PASS] 空表查找返回 -1 不崩溃；[PASS] 空表删除返回非 0 且 size 保持 0", "通过"),
        ("SeqList 顺序表", "插入 / 计数 / 线性查找", "5 条 S00000..S00004（label 0..4），查 S00003 与 S99999",
         "[PASS] 顺序表插入 5 条样本记录后 size == 5；[PASS] 查存在的 S00003：返回 row_idx=3，比较 4 次；[PASS] 查不存在的 S99999：返回 -1，比较 5 次", "通过"),
        ("结构二 最大堆", "容量 K=1 边界", "capacity=1，依次推 A(3.0)→B(1.0)→C(5.0)",
         "[PASS] 容量 K=1 大根堆：只保留最优候选 B，较差的 C 被丢弃", "通过"),
        ("结构二 最大堆 / KNN", "K>n 截断与等距全序", "A–E 5 点 2 维 k=10；B(2.0) 与 E(2.0) 比较",
         "[PASS] K=10 > n_train=5：截断为 k_used==5 不越界，预测霜霉病(1)；[PASS] 等距时 sample_id 小者优（B 优于 E），每次调用 comparisons+1", "通过"),
        ("结构二 最大堆", "替换下沉 trace", "K=3 满堆 [A:4, B:2, C:1] 推 D(1.0) → heap_push_or_replace_traced",
         "[PASS] heap_push_or_replace_traced：D(1.0) 替换 A(4.0) 下沉，输出 [HEAP] trace（见 outputs/s2_trace.json）", "通过"),
        ("基础映射与矩阵", "HJC label_map / confusion_matrix 48 项", "越界保护、Black Sport 兼容、5 张假样本 5×5 手算对拍、cm_add_sample 原子失败、明细表满 1024、误分导出与筛选",
         "rose_selftest_run 48/48；[PASS] 实际 5×5 矩阵与手算期望矩阵逐格一致（25/25）；[PASS] 第 MAX_SAMPLES+1 条 cm_add_sample 返回 -1", "通过"),
        ("★ConfusionGraph", "守恒 / 可达跳数 / 有环互混 / 空图", "非对称 5×5 矩阵、0→2→4 可达、0<->2 双向环、仅对角矩阵",
         "[PASS] ConfusionGraph 边权守恒…；[PASS] BFS：直接 hop=1、间接 hop=2、不可达 hop=-1；[PASS] 有环：…互混对 0<->2 且 DFS 不停机；[PASS] 全对角空图…", "通过"),
    ]
    H.ensure_rows(T[13], len(t13_rows))
    for i, row in enumerate(t13_rows, start=1):
        H.fill_data_row(T[13], i, list(row), size=8.4)
    # 表下补一句 ctest / ASan 证据
    cur = Cursor(doc, T[13]._tbl)
    cur.par("以上 12 组用例在 Release 与 ASan+UBSan（-fsanitize=address,undefined，含 LeakSanitizer）两种构建下均通过；"
            "ctest 5 个测试目标（max_heap_lwf、knn_lwf、xdh_core_suite、benchmark_smoke、confusion_graph_suite）5/5 通过，"
            "详见 outputs/formal_logs/ctest_final.log 与 test_ds.log。", size=9.6, color=H.MUTED)

    # ---- T14 / T15：S1 / S2 文字 + 图 ----
    ckey = str(s1["collision_bucket"])

    def chain_text(state: Dict[str, Any]) -> str:
        nodes = state.get(ckey, [])
        parts = [f"[{n['key']}:row={n['row_idx']}]" for n in nodes]
        return f"bucket[{s1['collision_bucket']}] → " + " → ".join(parts) + " → NULL"

    s1_before_txt = (
        f"插入前：{chain_text(s1['before'])}（链长 {len(s1['before'].get(ckey, []))}；"
        f"collision_inserts={s1['collision_inserts_before']}，max_chain_len={s1['max_chain_len_before']}）"
    )
    s1_after_txt = (
        f"插入后（新键 {s1['inserted_key']} row_idx={s1['inserted_row_idx']} 头插）：{chain_text(s1['after'])}"
        f"（链长 {len(s1['after'].get(ckey, []))}；collision_inserts={s1['collision_inserts_after']}，"
        f"max_chain_len={s1['max_chain_len_after']}）；查询缺失键 {s1['lookup_missing_key']} 返回 -1，"
        f"比较 {s1['lookup_missing_comparisons']} 次"
    )
    H.fill_data(T[14].cell(1, 0), s1_before_txt, size=9.2, color=H.NAVY, align="left")
    H.fill_data(T[14].cell(1, 1), s1_after_txt, size=9.2, color=H.NAVY, align="left")

    def heap_txt(nodes) -> str:
        return "  ".join(f"data[{i}]={n['sample_id']}(d={float(n['dist']):.1f},{CLASS_ZH[int(n['label_id'])]})"
                         for i, n in enumerate(nodes))

    s2_in = s2["incoming"]
    s2_ev = s2["evicted"]
    s2_before = heap_txt(s2["before_heap"])
    s2_after = heap_txt(s2["after_heap"])
    H.fill_data(T[15].cell(1, 0), f"替换前（层序数组 data[0..{s2['k'] - 1}]，非近邻顺序）：{s2_before}", size=9.2, color=H.NAVY, align="left")
    H.fill_data(T[15].cell(1, 1), (
        f"推入 {s2_in['sample_id']}(d={float(s2_in['dist']):.1f},{CLASS_ZH[int(s2_in['label_id'])]}) 替换堆顶 "
        f"{s2_ev['sample_id']}(d={float(s2_ev['dist']):.1f}) 并下沉后：{s2_after}；本次比较 {s2['comparisons']} 次、"
        f"交换/移动 {s2['swaps']} 次"
    ), size=9.2, color=H.NAVY, align="left")

    # 图题与说明段（原本各两处同名段落，按出现顺序分给 S1/S2）
    s1_title = find_all_pars(doc, "图 S1")[0]
    H.replace_keep_style(s1_title, f"图 S1　链地址法哈希表　　操作：同桶键插入前后冲突链表变化（头插法）　　记录人：{names['XDH']}")
    s2_title = find_all_pars(doc, "图 S2")[0]
    H.replace_keep_style(s2_title, f"图 S2　固定容量 K 最大堆　　操作：插入 D 替换堆顶 A 并下沉　　记录人：{names['LWF']}")

    key_steps = find_all_pars(doc, "输入与关键步骤")
    if len(key_steps) < 2:
        raise AssertionError("找不到 2 处 '输入与关键步骤' 段落")
    H.replace_keep_style(key_steps[0],
                         f"输入与关键步骤：ht_init(&ht,7,NULL)，在 R00000.. 中找前两个 ht_default_hash(key,7)%7==3 的键 "
                         f"{s1['before']['3'][0]['key']} 与 {s1['inserted_key']}，先插前者再插后者（头插）；"
                         f"源文件及函数：src_c/ds_selftest.c · ds_write_s1_json · src_c/hash_table.c · ht_insert / ht_find")
    H.replace_keep_style(key_steps[1],
                         f"输入与关键步骤：K=3 的堆依次推入 A(4.0) B(2.0) C(1.0) 后推 D(1.0)，D 替换堆顶 A 并下沉；"
                         f"源文件及函数：src_c/max_heap.c · heap_push_or_replace_traced · src_c/ds_selftest.c · ds_write_s2_json")

    props = [p for p in find_all_pars(doc, "说明必须保持的性质")]
    if len(props) < 2:
        raise AssertionError("找不到 2 处 '说明必须保持的性质' 段落")
    H.replace_keep_style(props[0],
                         "必须保持的性质：每个键只出现在其哈希桶的那条单链中，链上结点数之和 = size；头插新节点后 size+1 且旧链不丢。"
                         "实际改变字段：ht.buckets[3] 由指向 R00007 变为指向新节点 R00012，新节点 next 指向旧链头；"
                         "collision_inserts 0→1、max_chain_len 1→2；验证方法：test-ds 逐桶遍历与 ht_find 查回（outputs/s1_trace.json）。")
    H.replace_keep_style(props[1],
                         "必须保持的性质：大根堆不变式——对任意 i>0，父结点 (i-1)/2 不优于结点 i（父距离≥子距离，等距时 sample_id 不小于）；"
                         "堆顶 data[0] 是当前 K 个里最差候选。实际改变：data[0] 由 A 变为 D 后再与更差孩子 B 交换为 B，"
                         "data[1] 变为 D，data[2] 仍为 C；size 仍为 3。验证方法：test-ds 的 K=3 trace 与 heap_export_sorted 结果核对。")

    # S1/S2 图片插在表后
    c14 = Cursor(doc, T[14]._tbl)
    c14.image(fig_dir / "figS1_hash_collision.png", 6.0)
    c14.caption("图 S1　链地址法哈希表冲突插入前后对照（桶数 M=7，桶 3 头插新键，数据来自 outputs/s1_trace.json）")
    c15 = Cursor(doc, T[15]._tbl)
    c15.image(fig_dir / "figS2_maxheap_siftdown.png", 6.0)
    c15.caption("图 S2　容量 K=3 大根堆堆顶替换与下沉（堆数组布局 data[0..2]，注意与 heap_export_sorted 的优→差近邻顺序不同；数据来自 outputs/s2_trace.json）")

    # ======================================================================
    # 5) 方案三专页 T26~T29 + 4.4 T30~T33
    # ======================================================================
    H.replace_keep_style(find_par(doc, "4　核心算法设计与验证　／　方案三"), "4　核心算法设计与验证（方案三）")
    H.replace_keep_style(find_par(doc, "深度视觉特征提取与数据结构优化（创新型）　　仅选"),
                         "深度视觉特征提取与数据结构优化（创新型）：ResNet18 冻结 512 维 + 自编 18 维传统特征，纯 C11 KNN（大根堆/归并排序）与链地址法哈希索引。")
    H.replace_keep_style(find_par(doc, "4.4　算法流程图与逐步核验（所选方案填写）"), "4.4　算法流程图与逐步核验")

    t26 = T[26]
    H.fill_data(t26.cell(1, 1), (
        f"{fm.get('model')}，权重 {fm.get('weights')}（{fm.get('weights_url')}），torch {fm.get('torch_version')}；"
        f"model.fc 置为 Identity（extract_layer: {fm.get('extract_layer')}），mode: {fm.get('mode')}；"
        "不使用预训练模型的 1000 类分类输出。"
    ), size=9.4)
    H.fill_data(t26.cell(2, 1), f"Pillow 解码并 exif_transpose → convert('RGB')；{transform_flat}；输出 avgpool 后 512 维（去 fc）。", size=9.4)
    d42s = D["dump"]["samples"]["R00042"]["hash"]
    H.fill_data(t26.cell(3, 1), (
        f"离线 src_py/extract_deep.py（device_used={fm.get('device_used')} / {fm.get('gpu_name')}，batch_size=1）→ "
        f"outputs/raw_deep_512.npy 中间缓存 → src_py/normalize.py（只 train 1,720 条拟合）→ artifacts/features_deep_512.bin（5,034,008 B）；"
        f"在线 extract_one 共用同一 transform 与 deep_512_norm.json；verify_online_offline.py 25 张抽测 max|diff|=0.000e+00 < 1e-5。"
        f"编号与行号：R00042 ↔ row_idx={d42s['row_idx']}，前 8 维 {', '.join(f'{v:.4f}' for v in d42s['values'][:8])}（dump-vec 实测）。"
    ), size=9.2)
    H.fill_data(t26.cell(4, 1), (
        "2,458 行 × 512 维全部有限（无 NaN/Inf）；行数与 samples_meta.csv（含表头 2,459 行）一一对应；RFEAT001 头"
        "（RFEAT001 / version=1 / n=2458 / dim=512 / dtype=1）与 5,034,008 字节逐项校验；train-only 标准化；"
        "早期 GPU batch=32 离线与在线单图差 1.8e-5~3.5e-5，改 batch=1 后 max|diff|=0（已纳入 P2 记录）。"
    ), size=9.2)

    # T27：4.2 自编分类器与选参
    sk_d = D["sk_deep"]
    sk_t = D["sk_trad"]
    cands = [3, 5, 7, 9]
    H.fill_placeholder(T[27].cell(0, 0), [
        ("p", "自编 KNN 分类器关键步骤：① 取 split==train 的 1,720 条训练特征矩阵；② 对查询向量 x 与每个训练向量计算欧氏距离 "
              "d = sqrt(Σ_j (x_j − t_j)²)（double 累加、一次 sqrt，每查询固定 1,720 次距离计算）；③ heap 后端用容量 K 大根堆维护最优 K 个"
              "（O(n log K)），sort 后端用手写归并全排序（O(n log n)），两后端共用同一 neighbor_is_better 精确全序与同一投票函数；"
              "④ 投票三级裁决：票数最多 → 同类真实距离和最小（差 >1e-12 才算更小）→ 类别编号小者；⑤ 只接收特征向量，不接收路径/标签。"),
        ("p", f"候选参数：K ∈ {{3,5,7,9}}（K=1 只作退化对照，不参与采纳）；用 rose_engine select-k 只读验证集 247 张评估："
              f"深度 512 维 K=3/5/7/9 正确数 {sk_d[3]['correct']}/{sk_d[5]['correct']}/{sk_d[7]['correct']}/{sk_d[9]['correct']}，"
              f"传统 18 维 {sk_t[3]['correct']}/{sk_t[5]['correct']}/{sk_t[7]['correct']}/{sk_t[9]['correct']}；"
              f"两组都在 K={D['frozen']['best_k_deep_candidates']} 取得验证最高（与 LWF C 端 select-k best_k 一致），故共同冻结 K={K}。"
              f"测试集全程未参与选参。"),
    ], size=9.8)

    # 4-2a 验证集选 K 表
    cur = Cursor(doc, T[27]._tbl)
    cur.caption("表 4-2a　验证集选 K（247 张）：候选 {3,5,7,9} 与参考对照 K=1")
    t_sel = cur.table(6, 5, style_from=T[28])
    H.fill_header_row(t_sel, {0: "K", 1: "验证图数", 2: "预测正确数（传统 / 深度）",
                              3: "验证准确率（传统 / 深度）", 4: "选择或舍弃依据"})
    for i, kk in enumerate([1, 3, 5, 7, 9], start=1):
        td = D["sk_trad"][kk]
        de = D["sk_deep"][kk]
        if kk == 1:
            reason = "仅参考对照：K=1 投票与堆下沉退化，不纳入采纳"
        elif kk == K:
            reason = f"采纳：候选集内验证准确率最高（两组 best_k={K}，与 LWF C 端 select-k 输出一致）；冻结 K={K}"
        else:
            reason = "验证准确率低于候选内最优，舍弃"
        H.fill_data_row(t_sel, i, [
            str(kk), "247",
            f"{td['correct']} / {de['correct']}",
            f"{float(td['accuracy']) * 100:.2f}% / {float(de['accuracy']) * 100:.2f}%",
            reason,
        ], size=8.8)
    H.no_split_rows(t_sel, start_row=1)

    # 4-2b A-E 手算核对表
    cur.caption("表 4-2b　A–E 样例手算与程序核对（test-ae 真实输出）")
    t_ae = cur.table(4, 5, style_from=T[28])
    H.fill_header_row(t_ae, {0: "配置", 1: "近邻序列（按优劣排序）", 2: "票数分布 [c0..c4]",
                             3: "预测类别", 4: "手算核对"})
    def nbrs_str(kd) -> str:
        return ", ".join(f"{n['sample_id']}({n['label_id']},{float(n['dist']):g})" for n in kd["neighbors"])
    def votes_str(kd) -> str:
        return "[" + ",".join(str(v) for v in kd["votes"]) + "]"
    rows_ae = [
        ("K=3，默认 E=2.0", nbrs_str(ae_def["k3"]), votes_str(ae_def["k3"]),
         f"{ae_def['k3']['predicted_label']} {CLASS_ZH[ae_def['k3']['predicted_label']]}",
         "C、D、B 中类 1 有 D、B 两票（票数 2 唯一最多），直接胜出 → 霜霉病"),
        ("K=1，默认 E=2.0", nbrs_str(ae_def["k1"]), votes_str(ae_def["k1"]),
         f"{ae_def['k1']['predicted_label']} {CLASS_ZH[ae_def['k1']['predicted_label']]}",
         "仅最近邻 C 一票 → 健康叶"),
        ("K=3，变体 E=1.5", nbrs_str(ae_15["k3"]), votes_str(ae_15["k3"]),
         f"{ae_15['k3']['predicted_label']} {CLASS_ZH[ae_15['k3']['predicted_label']]}",
         "三类各 1 票；类 0 距离和 1.5 出局；类 1 与类 3 距离和均 1.0 平局，取小类号 1 → 霜霉病"),
    ]
    for i, row in enumerate(rows_ae, start=1):
        H.fill_data_row(t_ae, i, list(row), size=8.5)
    H.no_split_rows(t_ae, start_row=1)
    cur.par("任务书抽查题“为什么 K=3 时 E 不能替换 B”：默认 E=2.0 时堆已满，堆顶 B(d=2.0) 是当前最差候选；E 与 B 等距，按精确全序比较 "
            "sample_id 有 \"E\" > \"B\"，E 不严格优于堆顶，heap_push_or_replace 返回 0 丢弃 E；因此最终近邻为 C、D、B，与 test-ae 实测一致"
            "（E 的逻辑来自 src_c/max_heap.c 的 neighbor_is_better 精确全序，不是 DIST_EPS 容差）。", size=9.4, color=H.MUTED)

    # 4.3 T28
    t28 = T[28]
    H.fill_data_row(t28, 1, ["传统", "18", f"C11 KNN heap K={K}", "491", str(tr_acc), pct(tr_acc, 491)], size=9.6)
    H.fill_data_row(t28, 2, ["深度", "512", f"C11 KNN heap K={K}", "491", str(dp_acc), pct(dp_acc, 491)], size=9.6)
    cur = Cursor(doc, T[28]._tbl)
    cur.par(f"控制变量：两组使用同一划分（train 1,720 / val 247 / test 491）、同一 C11 引擎与投票规则、同一冻结 K={K} 与 backend=heap，"
            "唯一变量是特征表示（传统 18 维 vs 深度 512 维）。", size=9.6, color=H.MUTED)

    # 4-3a 标题段（T29 之前）
    cap_p = OxmlElement("w:p")
    T[29]._tbl.addprevious(cap_p)
    cap_par = Paragraph(cap_p, doc)
    cap_par.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap_par.add_run("表 4-3a　传统 18 维特征 5×5 混淆矩阵（测试集 491 张，行=真实类别、列=预测类别）")
    H.set_run(r, size=9.0, color=H.CAPTION)

    def fill_cm_table(tbl: Table, mat: List[List[int]]) -> None:
        for r_i in range(5):
            for c_i in range(5):
                H.fill_data(tbl.cell(r_i + 1, c_i + 1), str(mat[r_i][c_i]), size=9.5,
                            color=H.NAVY, align="center", valign="center")
            H.fill_data(tbl.cell(r_i + 1, 6), str(sum(mat[r_i])), size=9.5, color=H.NAVY,
                        align="center", valign="center", bold=True)
        for c_i in range(5):
            col_sum = sum(mat[r_i][c_i] for r_i in range(5))
            H.fill_data(tbl.cell(6, c_i + 1), str(col_sum), size=9.5, color=H.NAVY,
                        align="center", valign="center", bold=True)
        H.fill_data(tbl.cell(6, 6), str(sum(sum(r) for r in mat)), size=9.5, color=H.NAVY,
                    align="center", valign="center", bold=True)

    fill_cm_table(T[29], D["cm_trad"])
    H.no_split_rows(T[29], start_row=0)

    # T29 之后：4-3b 深度克隆表 + 双热力图 + 三组配置表 + 翻盘案例
    cur = Cursor(doc, T[29]._tbl)
    cur.caption("表 4-3b　深度 ResNet18 512 维特征 5×5 混淆矩阵（测试集 491 张，行=真实类别、列=预测类别）")
    deep_tbl_el = copy.deepcopy(T[29]._tbl)
    cur.adopt(deep_tbl_el)
    deep_tbl = Table(deep_tbl_el, doc)
    # 清空后重填
    for r_i in range(len(deep_tbl.rows)):
        for c_i in range(len(deep_tbl.columns)):
            cell = deep_tbl.cell(r_i, c_i)
            if r_i == 0:
                continue
            if c_i == 0 and r_i <= 5:
                keep = f"{r_i - 1} {CLASS_ZH[r_i - 1]}"
                H.fill_data(cell, keep, size=9.2, color=H.NAVY, align="center", valign="center")
            elif c_i == 0 and r_i == 6:
                H.fill_data(cell, "列合计", size=9.2, color=H.NAVY, align="center", valign="center", bold=True)
    fill_cm_table(deep_tbl, D["cm_deep"])
    H.no_split_rows(deep_tbl, start_row=0)

    cur.image(fig_dir / "cm_dual_comparison.png", 6.0)
    cur.caption(f"图 4-1（双混淆矩阵热力图）：传统 18 维 vs 深度 512 维测试集 5×5 混淆矩阵对照"
                f"（Accuracy {pct(tr_acc, 491)} vs {pct(dp_acc, 491)}；数据来自 outputs/cm_trad.csv 与 outputs/cm_deep.csv）")

    # 实验一三组配置对照表
    cur.caption("表 4-3c　实验一三组配置对照（同一测试集 491 张，K 冻结相同）")
    t_cfg = cur.table(4, 6, style_from=T[28])
    H.fill_header_row(t_cfg, {0: "特征", 1: "筛选后端", 2: "K", 3: "测试正确数 / 参评数", 4: "准确率", 5: "与主线 heap 预测一致数"})
    g = D["equiv"]["groups"]
    cfg_rows = [
        ("传统 18 维", "sort（手写归并排序）", str(K),
         f"{g['trad_sort']['correct']} / {g['trad_sort']['total']}", pct(g["trad_sort"]["correct"], g["trad_sort"]["total"]),
         f"{D['equiv']['trad_heap_vs_sort']['pred_same']}/{D['equiv']['trad_heap_vs_sort']['total']}"),
        ("深度 512 维", "sort（手写归并排序）", str(K),
         f"{g['deep_sort']['correct']} / {g['deep_sort']['total']}", pct(g["deep_sort"]["correct"], g["deep_sort"]["total"]),
         f"{D['equiv']['deep_heap_vs_sort']['pred_same']}/{D['equiv']['deep_heap_vs_sort']['total']}"),
        ("深度 512 维", "heap（容量 K 大根堆，主线）", str(K),
         f"{g['deep']['correct']} / {g['deep']['total']}", pct(g["deep"]["correct"], g["deep"]["total"]), "491/491（主线）"),
    ]
    for i, row in enumerate(cfg_rows, start=1):
        H.fill_data_row(t_cfg, i, list(row), size=8.8)
    H.no_split_rows(t_cfg, start_row=1)
    cur.par(f"Scan vs Hash 预测一致性（equivalence_summary.json）：深度 {D['equiv']['deep_hash_vs_scan']['pred_same']}/491，"
            f"传统 {D['equiv']['trad_hash_vs_scan']['pred_same']}/491。", size=9.4, color=H.MUTED)

    # 翻盘案例
    cur.caption("表 4-3d　实验一翻转样本统计（按 sample_id 对齐 pred_trad.csv 与 pred_deep.csv）")
    t_flip = cur.table(5, 4, style_from=T[28])
    H.fill_header_row(t_flip, {0: "类别", 1: "数量（张）", 2: "占比", 3: "说明"})
    flip_rows = [
        ("传统错 → 深度对", str(n_td), pct(n_td, 491), "深度特征带来的净增益来源"),
        ("传统对 → 深度错", str(n_dt), pct(n_dt, 491), "深度特征造成的反向翻转"),
        ("两者都对", str(n_both), pct(n_both, 491), "共同正确"),
        ("两者都错", str(n_bothw), pct(n_bothw, 491), "共同误分"),
    ]
    for i, row in enumerate(flip_rows, start=1):
        H.fill_data_row(t_flip, i, list(row), size=8.8)
    H.no_split_rows(t_flip, start_row=1)

    flips = [r for r in D["flip_rows"] if r["category"] == "trad_wrong_deep_right"][:5]
    cur.par(f"净翻转增益 {n_td} − {n_dt} = {n_td - n_dt:+d} 张。典型“传统错→深度对”样本（最多列 5 个，全部来自 outputs/flip_cases.csv）："
            + "；".join(f"{r['sample_id']}（真 {r['true_label_zh']}，传统预测 {r['trad_pred_zh']} → 深度预测 {r['deep_pred_zh']}）" for r in flips)
            + "。", size=9.4, color=H.MUTED)

    # 另一组特征的混淆矩阵句
    p_other = find_par(doc, "另一组特征的混淆矩阵")
    diag_t = [D["cm_trad"][i][i] for i in range(5)]
    diag_d = [D["cm_deep"][i][i] for i in range(5)]
    err_t = 491 - tr_acc
    err_d = 491 - dp_acc
    def top_err(mat):
        best = (-1, None)
        for rr in range(5):
            for cc in range(5):
                if rr != cc and mat[rr][cc] > best[0]:
                    best = (mat[rr][cc], (rr, cc))
        return best[0], best[1]
    n_te, (tr_, tc_) = top_err(D["cm_trad"])
    pairs_d = sorted(
        ((D["cm_deep"][u][v], u, v) for u in range(5) for v in range(5) if u != v and D["cm_deep"][u][v] > 0),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    top1_ds = f"{CLASS_ZH[pairs_d[0][1]]}→{CLASS_ZH[pairs_d[0][2]]} {pairs_d[0][0]} 张"
    top2_ds = (f"{CLASS_ZH[pairs_d[1][1]]}→{CLASS_ZH[pairs_d[1][2]]} {pairs_d[1][0]} 张" if len(pairs_d) > 1 else "无")
    H.replace_keep_style(p_other,
        f"另一组特征的混淆矩阵　所用特征：传统 18 维特征（同 C11 KNN、K={K}、backend=heap）。与第 6 章深度 512 维逐类对照："
        f"对角线正确数 传统 {diag_t} vs 深度 {diag_d}（顺序 黑斑病/霜霉病/干叶/健康叶/虫孔）；总误分 传统 {err_t} 张、深度 {err_d} 张。"
        f"传统最大单向误分对为 {CLASS_ZH[tr_]}→{CLASS_ZH[tc_]} {n_te} 张。"
        f"五类对角线正确数变化（传统→深度）：黑斑病 {diag_t[0]}→{diag_d[0]}、霜霉病 {diag_t[1]}→{diag_d[1]}、干叶 {diag_t[2]}→{diag_d[2]}、健康叶 {diag_t[3]}→{diag_d[3]}、虫孔 {diag_t[4]}→{diag_d[4]}。"
        f"深度模型的前两位单向误分方向依次为 {top1_ds}（第一）与 {top2_ds}（第二）；"
        f"其中霜霉病→黑斑病 {D['cm_deep'][1][0]} 张（传统 {D['cm_trad'][1][0]} 张），说明黄化伴深色坏斑的霜霉叶与黑斑病在全局特征上仍存在混淆。")

    # T30：只留方案三行
    for r_i in reversed(range(1, len(T[30].rows))):
        if T[30].cell(r_i, 0).text.strip() != "方案三":
            H.delete_row(T[30], r_i)

    # 4.4 T31 / T32 / T33
    H.fill_placeholder(T[31].cell(0, 0), [
        ("image", fig_dir / "figA1_knn_heap_flowchart.png", 5.6),
        ("caption", "图 A1　基于定容大根堆的 Top-K 最近邻检索算法流程（步骤 01～04 与表 A2 对应）"),
    ])

    def ops_of(kd) -> Dict[str, int]:
        return kd["ops"]

    a2_ops = ops_of(ae_def["k3"])
    t32 = T[32]
    H.fill_data_row(t32, 1, [
        "01", "knn_predict_one(); query, train.features[i], euclidean()",
        "距离：A(4,0)→4.0；B(0,2)→2.0；C(1,0)→1.0；D(0,−1)→1.0；E(2,0)→2.0（对 5 个训练点逐一计算欧氏距离）",
        f"k3.ops.dist_calcs={a2_ops['dist_calcs']}；实测近邻距离 C=1, D=1, B=2",
        "对全部 5 个训练向量逐一计算欧氏距离（每查询固定 n_train 次）",
    ], size=8.4)
    H.fill_data_row(t32, 2, [
        "02", "heap_push_or_replace(); MaxHeap.data[0..2], size, capacity",
        "A、B、C 尾插后堆布局 [A:4, B:2, C:1]；D(1.0) 替换堆顶 A 并下沉与更差孩子 B 交换 → [B:2, D:1, C:1]",
        f"k3.ops: comparisons={a2_ops['comparisons']}, swaps_or_moves={a2_ops['swaps_or_moves']}, extra_bytes={a2_ops['extra_bytes']}；导出近邻 C, D, B",
        "仅当 neighbor_is_better(item, &data[0]) 为真才替换堆顶并迭代 sift_down（O(log K)）",
    ], size=8.4)
    H.fill_data_row(t32, 3, [
        "03", "neighbor_is_better(); E(2.0) vs 堆顶 B(2.0)",
        "E(d=2.0) == B(d=2.0)，sample_id \"E\" > \"B\" → 返回 0，E 不替换被丢弃",
        f"k3 近邻只有 C、D、B（无 E）；k1 近邻 C → predicted_label={ae_def['k1']['predicted_label']} 健康叶",
        "等距时 sample_id 字典序小者优；不严格优于堆顶即丢弃（返回 0）",
    ], size=8.4)
    H.fill_data_row(t32, 4, [
        "04", "vote_neighbors(); votes[5], dist_sums[5], predicted_label",
        "K=3：票数 [0,2,0,1,0] → 预测 1 霜霉病；K=1：仅 C → 预测 3 健康叶",
        f"k3.votes={ae_def['k3']['votes']}，dist_sums={[round(x, 6) if isinstance(x, float) else x for x in ae_def['k3']['dist_sums']]}，"
        f"predicted_label={ae_def['k3']['predicted_label']}；k1.predicted_label={ae_def['k1']['predicted_label']}",
        "先比票数；同票比真实距离和（差 >1e-12 才算更小）；仍平局取类别编号较小者",
    ], size=8.4)

    H.replace_keep_style(find_par(doc, "图 A1　〔算法名称〕"),
                         f"图 A1　基于定容大根堆的 Top-K 最近邻检索算法流程（A–E 样例与 K={K} 主线）　　作者：{names['YB']}　　日期：2026-12-31")
    H.replace_keep_style(find_par(doc, "样本／输入〔填写〕"),
                         "样本／输入　A–E 五样本（A(4,0) 类 0 / B(0,2) 类 1 / C(1,0) 类 3 / D(0,−1) 类 1 / E(2,0) 类 0，查询点 (0,0)）　　"
                         "参数　K=3、E=2.0；变体 E=1.5　代码版本或文件日期　src_c/knn.c、src_c/max_heap.c（2026-12-31，./build/rose_engine）")
    H.replace_keep_style(find_par(doc, "图 A3　代码与运行记录"), "图 A3　代码与运行记录")

    H.fill_placeholder(T[33].cell(0, 0), [
        ("image", fig_dir / "figA3_code_log.png", 5.2),
        ("caption", "图 A3　投票裁决代码（src_c/knn.c 真实行号）与 test-ae --e-dist 1.5 --trace 真实运行记录对照"),
        ("p", f"现场改参变体（E 的距离 2.0 → 1.5，K=3）：E(1.5) 严格优于堆顶 B(2.0) 而替换，最终近邻为 "
              f"{', '.join(f'{n['sample_id']}({n['label_id']},{float(n['dist']):g})' for n in ae_15['k3']['neighbors'])}，"
              f"votes={ae_15['k3']['votes']}，dist_sums={[float(x) for x in ae_15['k3']['dist_sums']]}，"
              f"predicted_label={ae_15['k3']['predicted_label']}（仍霜霉病）。"
              "裁决过程：0/1/3 三类各 1 票；类 0 的距离和为 1.5 被排除；类 1 与类 3 的距离和均为 1.0（差 0 ≤ 1e-12 平局），"
              "按类别编号小者取 1。"),
    ], size=9.0)

    # ======================================================================
    # 6) 第 5 章 T34~T39
    # ======================================================================
    H.fill_placeholder(T[34].cell(0, 0), [
        ("p", "实验假设与控制变量：实验一假设“在相同分类器与参数下，深度特征可分性优于传统特征”。控制变量：同一划分（train 1,720 / val 247 / "
              "test 491）、同一 C11 引擎与投票规则、同一冻结 K 与 backend=heap（lookup=hash），唯一变量为特征维度（18 vs 512）。"
              "实验二假设“大根堆与归并排序结果完全等价，且堆在近邻筛选阶段显著减少比较次数与额外空间”。控制变量：固定深度 512 维特征、K 冻结、"
              "491 条测试查询，只改近邻筛选后端（Sort vs Heap）；辅测固定同一 2,458 条记录的 sample_id 键，只改查找方式（Scan vs Hash）。"),
        ("p", "正确性核对方法：① verify-equiv 对 491 个测试查询逐项比较两后端的 row_idx/sample_id/label_id/dist（double 逐位）、votes、dist_sums 与预测；"
              "② bench 计时前先做 Sort==Heap 与 Scan==Hash 等价预核验并打印通过数；③ 计时 3 次取中位数，OpsCounter 各轮一致才输出；"
              "④ 设备：Arch Linux x86_64，GCC 16.2.1 -O3 Release 构建（不用 ASan 版本测耗时），RTX 5060 仅用于离线特征提取。"),
    ], size=9.8)

    t35 = T[35]
    vd, vt = D["verify_deep"], D["verify_trad"]
    H.ensure_rows(t35, 4)
    H.fill_data_row(t35, 1, [
        "深度 512 维 Sort vs Heap（verify-equiv）",
        f"{vd['queries_checked']}/{vd['queries_checked']}",
        "无",
        f"prediction_mismatch={vd['prediction_mismatch']}，neighbor_mismatch={vd['neighbor_mismatch']}，errors={vd['errors']}；等效",
    ], size=8.8)
    H.fill_data_row(t35, 2, [
        "传统 18 维 Sort vs Heap（verify-equiv）",
        f"{vt['queries_checked']}/{vt['queries_checked']}",
        "无",
        f"prediction_mismatch={vt['prediction_mismatch']}，neighbor_mismatch={vt['neighbor_mismatch']}，errors={vt['errors']}；等效",
    ], size=8.8)
    H.fill_data_row(t35, 3, [
        "深度 512 维 Scan vs Hash（predict-batch）",
        f"{D['equiv']['deep_hash_vs_scan']['pred_same']}/491",
        "无",
        "lookup=hash 与 lookup=scan 的 pred_label_id 逐样本相同（equivalence_summary.json）",
    ], size=8.8)
    H.fill_data_row(t35, 4, [
        "传统 18 维 Scan vs Hash（predict-batch）",
        f"{D['equiv']['trad_hash_vs_scan']['pred_same']}/491",
        "无",
        "lookup=hash 与 lookup=scan 的 pred_label_id 逐样本相同（equivalence_summary.json）",
    ], size=8.8)
    H.no_split_rows(t35, start_row=1)

    t36 = T[36]
    t36_o = bench.get("knn", {})
    H.fill_data_row(t36, 1, [
        "Full Sort（手写归并排序）", f"1,720 训练 / 491 查询（d=512, K={K}）",
        f"{knn_sort['trials_ms'][0]:.3f}", f"{knn_sort['trials_ms'][1]:.3f}", f"{knn_sort['trials_ms'][2]:.3f}",
        f"{knn_sort['median_ms']:.3f}",
    ], size=8.8)
    H.fill_data_row(t36, 2, [
        "Max-Heap（容量 K 堆）", f"1,720 训练 / 491 查询（d=512, K={K}）",
        f"{knn_heap['trials_ms'][0]:.3f}", f"{knn_heap['trials_ms'][1]:.3f}", f"{knn_heap['trials_ms'][2]:.3f}",
        f"{knn_heap['median_ms']:.3f}",
    ], size=8.8)

    cur = Cursor(doc, T[36]._tbl)
    cur.caption("表 5-2b　索引查找重复计时（Scan vs Hash，2,458 个 sample_id 键，Release 构建，单位 ms）")
    t_idx = cur.table(3, 6, style_from=T[36])
    H.fill_header_row(t_idx, {0: "方法", 1: "任务规模", 2: "第 1 次", 3: "第 2 次", 4: "第 3 次", 5: "中位数"})
    for i, (name, st) in enumerate((("顺序扫描 sl_find_linear", lk_scan), ("哈希查找 ht_find", lk_hash)), start=1):
        H.fill_data_row(t_idx, i, [
            name, "2,458 个 sample_id 键（全库 2,458 条记录）",
            f"{st['trials_ms'][0]:.3f}", f"{st['trials_ms'][1]:.3f}", f"{st['trials_ms'][2]:.3f}",
            f"{st['median_ms']:.3f}",
        ], size=8.8)
    H.no_split_rows(t_idx, start_row=1)

    t37 = T[37]
    H.fill_data_row(t37, 1, [
        "Full Sort（手写归并排序）",
        f"{bench['knn_main']['methods']['full_sort_merge']['prep_ms']:.3f}（工作缓冲预分配在计时外）",
        "0.000（KNN 不建索引）",
        f"比较 {knn_sort['comparisons']:,} 次；距离 {knn_sort['dist_calcs']:,} 次",
        f"{knn_sort['extra_bytes']:,} B（{knn_sort['extra_bytes'] / 1024:.1f} KiB）；2·n·sizeof(NeighborItem)",
    ], size=8.4)
    H.fill_data_row(t37, 2, [
        "Max-Heap（容量 K 堆）",
        f"{bench['knn_main']['methods']['max_heap']['prep_ms']:.3f}（工作缓冲预分配在计时外）",
        "0.000（KNN 不建索引）",
        f"比较 {knn_heap['comparisons']:,} 次；距离 {knn_heap['dist_calcs']:,} 次",
        f"{knn_heap['extra_bytes']:,} B（K={K} × 40 B）；K·sizeof(NeighborItem)",
    ], size=8.4)

    cur = Cursor(doc, T[37]._tbl)
    cur.par(f"索引附加（bench.json index_aux）：哈希建表 ht_build_ms={lk_hash['build_ms']:.3f} ms（单列，不计入查询计时），"
            f"哈希查找比较 {lk_hash['comparisons']:,} 次 vs 顺序扫描 {lk_scan['comparisons']:,} 次；"
            f"哈希额外空间 {lk_hash['extra_bytes']:,} B（顺序扫描 0 B）；hash_load_factor="
            f"{bench['index_aux']['hash_load_factor']:.4f}，桶数 {bench['index_aux']['bucket_count']}。", size=9.4, color=H.MUTED)

    H.fill_placeholder(T[38].cell(0, 0), [
        ("p", "变量定义：n=训练样本数 1,720；d=特征维度（512 / 18）；K=冻结近邻数 7；m=哈希桶数 4,999；α=n/m 或全库 2,458/m；"
              "NeighborItem 占 40 B（row_idx 4 + sample_id 24 + label_id 4 + dist 8，含对齐）。"),
        ("p", "KNN 近邻筛选：两种后端都要对每个查询计算 n 个欧氏距离，距离部分 O(n·d) 为共同开销。Full Sort 时间 O(n·d + n log n)、"
              "额外空间 2n·sizeof(NeighborItem)（归并临时数组 + 候选数组，另加 O(log n) 递归栈）；Max-Heap 时间 O(n·d + n log K)、"
              "额外空间 K·sizeof(NeighborItem)（迭代 sift_down，栈 O(1)）。代入 n=1,720、K=7：比较次数实测 7,932,412 → 943,818"
              f"（减少 {cmp_down:.1f}%），额外空间 137,600 B → 280 B（约 491×），中位耗时 {knn_sort['median_ms']:.2f} → "
              f"{knn_heap['median_ms']:.2f} ms（{knn_speedup:.2f}×）。"),
        ("p", f"实测解释：距离计算 O(n·d) 占单查询耗时的大头（两后端 dist_calcs 都是 {knn_sort['dist_calcs']:,}），"
              f"所以堆虽把比较次数降到 {knn_heap['comparisons'] / knn_sort['comparisons'] * 100:.1f}%，"
              f"墙钟耗时只降到 {knn_heap['median_ms'] / knn_sort['median_ms'] * 100:.1f}%（{knn_speedup:.2f}×）"
              "——这正是“堆只优化近邻筛选阶段”的定量证据（与 LWF 小 Plan 5.3 的分析点一致）。"),
        ("p", "哈希查找：n 键 m 桶，平均桶链长 α=0.4917，均摊查找 O(1+α) 期望常数、最坏 O(n)（单桶长链）；插入/删除均摊 O(1)。"
              f"实测 2,458 次查找共 {lk_hash['comparisons']:,} 次键比较（平均 1.65 次/键）vs 顺序扫描 {lk_scan['comparisons']:,} 次（约 1,230 次/键），"
              f"耗时 {lk_hash['median_ms']:.3f} ms vs {lk_scan['median_ms']:.3f} ms（{idx_speedup:.0f}×）；代价是建表 {lk_hash['build_ms']:.3f} ms 与 "
              f"{lk_hash['extra_bytes']:,} B 额外空间。当查询次数远大于 1、键为非连续任意字符串且需要频繁按编号定位时，哈希表收益显著。"),
    ], size=9.8)

    H.fill_placeholder(T[39].cell(0, 0), [
        ("image", fig_dir / "fig2_bench_comparison.png", 6.0),
        ("caption", "图 2　实验二核心数据结构与算法性能基准对比（(a)(b) KNN Sort vs Heap；(c)(d) 查找 Scan vs Hash；数据源 outputs/bench.json）"),
    ], size=9.6)

    # ======================================================================
    # 7) 第 6 章 T40~T44
    # ======================================================================
    p1_nb = p1["neighbors"]
    read_text = (
        f"读图：测试样本 {demo_sid}（{demo_meta['rel_path']}，真实类别 {CLASS_ZH[demo_true_id]}），深度 512 维在线特征 k={p1['k']}、"
        f"backend={p1['backend']}、lookup={p1['lookup']}；前 3 个近邻："
        + "、".join(f"{n['sample_id']}（{n['label_zh']}，d={float(n['dist']):.3f}）" for n in p1_nb[:3])
        + f"；votes={p1['votes']}，dist_sums={[round(float(x), 4) for x in p1['dist_sums']]}，"
        f"预测 {p1['pred_label_id']} {p1['pred_label_zh']}；ops：dist_calcs={p1['ops']['dist_calcs']}，"
        f"comparisons={p1['ops']['comparisons']}，extra_bytes={p1['ops']['extra_bytes']} B。"
    )
    H.fill_placeholder(T[40].cell(0, 0), [
        ("image", fig_dir / "fig3_single_predict_demo.png", 6.0),
        ("caption", f"图 3　测试样本 {demo_sid} 单图在线预测复合结果（真实类别：{CLASS_ZH[demo_true_id]}；预测：{p1['pred_label_zh']}，K={p1['k']}）"),
        ("p", read_text),
    ], size=9.6)

    # T41 参数变更
    cfg = p1_param["configs"]
    by_label = {c["label"]: c for c in cfg}
    b0 = by_label["baseline_k_heap_hash"]
    bs = by_label["switch_backend_sort"]
    bl = by_label["switch_lookup_scan"]
    kf = D["param"].get("k_flip_case", {})
    pc_text_1 = (
        f"现场修改：固定 K={K} 与同一查询向量（{demo_sid} 原图在线深度特征），只切换等价检索结构——backend heap↔sort、"
        f"lookup hash↔scan。修改前后预测类别均为 {b0['pred_label_id']} {b0['pred_label_zh']}，近邻列表与 votes（{b0['votes']}）完全不变；"
        f"变化的只有 ops：heap comparisons={b0['ops_comparisons']} → sort comparisons={bs['ops_comparisons']}；"
        f"lookup scan 与 hash 的 comparisons 均为 {bl['ops_comparisons']}（lookup 只影响 sample_id 回查步，不改变近邻筛选计数）。"
    )
    if kf.get("found"):
        ka, kb = kf["at_k_a"], kf["at_k_b"]
        pc_text_2 = (
            f"修改 K：对测试集用 predict-batch 重跑 K={kf['k_b']} 并与主模型 K={kf['k_a']} 对比，共 {kf['total_differing_samples']} 个样本预测翻转；"
            f"取 {kf['sample_id']}（真实 {CLASS_ZH[int(kf['true_label_id'])]}）：K={kf['k_a']} 时 votes={ka['votes']} → 预测 {ka['pred_label_id']} "
            f"{CLASS_ZH[int(ka['pred_label_id'])]}；K={kf['k_b']} 时 votes={kb['votes']} → 预测 {kb['pred_label_id']} {CLASS_ZH[int(kb['pred_label_id'])]}。"
            f"近邻组成从 {', '.join(n['sample_id'] for n in ka['neighbors'][:4])}… 变为 {', '.join(n['sample_id'] for n in kb['neighbors'][:4])}…，"
            "说明 K 改变候选邻居集合后边界样本票数可翻转；而等价检索结构切换时结果保持不变。"
        )
    else:
        pc_text_2 = ("修改 K：在 K=1/3/5 与 K=7 的测试集预测对比中未观察到预测翻转，仅近邻组成与票数分布发生变化"
                     "（见 outputs/param_change_demo.json）。")
    H.fill_placeholder(T[41].cell(0, 0), [("p", pc_text_1), ("p", pc_text_2)], size=9.6)

    # 6.2
    H.replace_keep_style(find_par(doc, "最终模型及特征"),
        f"最终模型及特征　深度 ResNet18 512 维（IMAGENET1K_V1 冻结去 fc）+ 自编 C11 KNN（K={K}，backend=heap，lookup=hash，训练集 1,720）"
        f"　　　　逐图预测 CSV 路径　outputs/pred_deep.csv")
    fill_cm_table(T[42], D["cm_deep"])
    H.no_split_rows(T[42], start_row=0)
    H.replace_keep_style(find_par(doc, "正确数（对角线之和）"),
        f"正确数（对角线之和）{dp_acc} 张 ÷ 参评总数 491 张 × 100% ＝ {dp_acc / 491 * 100:.2f}%。")

    # 现场 cm-from-csv 筛选真实输出
    cm_from_csv_cmd = [str(ROOT / "build" / "rose_engine"), "cm-from-csv", "outputs/pred_deep.csv",
                       "build/live_cm_check.csv", "build/live_mis_check.csv", "0", "2"]
    proc02 = subprocess.run(cm_from_csv_cmd, cwd=str(ROOT),
                            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc02.returncode != 0:
        raise RuntimeError(f"cm-from-csv 现场演示命令失败: {proc02.stderr}")
    out02 = proc02.stdout.strip()
    tail02 = [l for l in out02.splitlines() if l.startswith("[筛选]") or "正确数" in l or "cm_from_csv" in l]
    cur = Cursor(doc, T[42]._tbl)
    cur.par("现场筛选指定误分类对（真实运行命令与输出）：./build/rose_engine cm-from-csv outputs/pred_deep.csv build/live_cm_check.csv "
            "build/live_mis_check.csv 0 2 → " + " ｜ ".join(tail02), size=9.2, color=H.MUTED)
    cur.par("说明：最终深度模型 cm[0][2]（黑斑病→干叶）为 0 张，因此 0→2 筛选命中 0；对照最大误分对 4→3（虫孔→健康叶）运行相同命令并传 4 3 "
            f"得到 [筛选] 共 {D['cm_deep'][4][3]} 张。两者输出到 build/ 下的临时 CSV（HJC 7 列格式），不覆盖正式 outputs/cm_deep.csv。",
            size=9.2, color=H.MUTED)

    # 6.3 误分案例
    err_cases = [
        ("R02247", "叶片整体呈浅粉褐至肉色调，可见清晰网状叶脉而无明显坏死斑，左中部偏下有一枚近圆形孔洞（孔缘略褐）；"
                   "原图 3056×3056 下孔洞面积占比很小，ResNet18 全局池化特征易被整体叶色与质地主导，从而偏向颜色偏浅的健康叶。"),
        ("R00905", "叶片上部仍保持绿色，中下部大面积黄化，叶面散布多枚深褐色至黑色坏死小斑，主脉旁中上部还有一块较大的深褐色不规则枯斑；"
                   "“黄化底加密集黑色坏斑”的视觉组合与黑斑病的典型外观高度相似。"),
        ("R01951", "整片叶已呈深红褐色、边缘略收卷，除主脉旁极少量淡色痕迹外几乎无绿色（数据集标注为健康叶，可能为红叶嫩叶品种或拍摄前自然老化）；"
                   "颜色与偏干质地和干叶高度接近，属于标注为健康但表型偏红褐的干化边界样本。"),
        ("R00997", "叶片大面积黄白化、仅边缘残留少量淡绿，左中部偏上有一枚边缘褐色、内部橙褐透空的近圆形斑，孔状外观接近虫孔，同时叶面和下缘另有几处深褐焦枯；"
                   "孔状特征吸引虫孔近邻，但整体黄白褪绿又接近健康叶/霜霉样本，多类特征混合使票型分散后由虫孔占相对多数。"),
        ("R02253", "叶片鲜绿有光泽、无大片黑斑，上方偏左有一枚灰褐色近圆形小孔（外观近似一枚小褐斑），下方偏右另有一枚不规则形透出白底的小孔；"
                   "孔洞整体占比很小，其中灰褐色圆斑在缩略特征中更像黑斑病的小斑点，孔洞边缘信号不足以支撑虫孔类。"),
    ]
    err_by_sid = {r["sample_id"]: r for r in D["err_deep"]}
    votes_info: Dict[str, Dict[str, Any]] = {}
    try:
        from src_py.normalize import read_rfeat_bin, write_rfeat_bin  # type: ignore
        feats = read_rfeat_bin(ROOT / "artifacts" / "features_deep_512.bin")
        meta_all = {r["sample_id"]: r for r in read_csv_rows(ROOT / "artifacts" / "samples_meta.csv")}
        for sid, _ in err_cases:
            if sid not in err_by_sid:
                continue
            row = int(meta_all[sid]["row_idx"])
            with tempfile.TemporaryDirectory(prefix="rose_errvote_") as td:
                q = Path(td) / "q.bin"
                write_rfeat_bin(q, feats[row:row + 1])
                p = subprocess.run(
                    [str(ROOT / "build" / "rose_engine"), "predict-one",
                     "--feat", str(ROOT / "artifacts" / "features_deep_512.bin"),
                     "--meta", str(ROOT / "artifacts" / "samples_meta.csv"),
                     "--query", str(q), "--k", str(K), "--backend", "heap", "--lookup", "hash"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
                votes_info[sid] = json.loads(p.stdout)
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(f"误分样本近邻投票查询失败: {exc}") from exc

    t43 = T[43]
    H.ensure_rows(t43, 5)
    picked_sids = []
    for i, (sid, evidence) in enumerate(err_cases, start=1):
        rec = err_by_sid[sid]
        picked_sids.append(sid)
        t_id, p_id = int(rec["true_label_id"]), int(rec["pred_label_id"])
        votes = votes_info[sid]["votes"]
        vote_txt = "、".join(f"{CLASS_ZH[c]}{votes[c]}" for c in range(5) if votes[c] > 0)
        H.fill_data_row(t43, i, [
            sid, CLASS_ZH[t_id], CLASS_ZH[p_id],
            f"{evidence} Top-{K} 近邻票型：{vote_txt}（votes={votes}）。",
        ], size=8.4)
    H.no_split_rows(t43, start_row=1)
    cur = Cursor(doc, T[43]._tbl)
    cur.image(fig_dir / "err_gallery.png", 6.0)
    err_pair_types = len({(int(r["true_label_id"]), int(r["pred_label_id"])) for r in D["err_deep"]})
    cur.caption(f"图 6-2　深度 512 维模型测试集代表性误分样本原图拼图（覆盖全部 {err_pair_types} 种非对角误分类型并含上表 5 个分析样本；数据源：outputs/err_deep.csv）")

    # T44 讨论（全部数值从 cm_deep 动态计算）
    cm_d = D["cm_deep"]
    row_sums_d = [sum(cm_d[r]) for r in range(5)]
    err_per_cls_d = [row_sums_d[r] - cm_d[r][r] for r in range(5)]
    off_d = sorted(
        ((cm_d[u][v], u, v) for u in range(5) for v in range(5) if u != v and cm_d[u][v] > 0),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    t1_n, t1_u, t1_v = off_d[0]
    other_p = "、".join(f"{CLASS_ZH[u]}→{CLASS_ZH[v]} {n} 张" for n, u, v in off_d[1:4]) or "无"
    H.fill_placeholder(T[44].cell(0, 0), [
        ("p", f"结合混淆矩阵与原图看易混类别（测试集各类样本量 黑斑病 {row_sums_d[0]} / 霜霉病 {row_sums_d[1]} / 干叶 {row_sums_d[2]} / 健康叶 {row_sums_d[3]} / 虫孔 {row_sums_d[4]}）："
              f"深度 512 维模型最大误分对是 {CLASS_ZH[t1_u]}→{CLASS_ZH[t1_v]} {t1_n} 张（占{CLASS_ZH[t1_u]}类 {row_sums_d[t1_u]} 张的 {t1_n / row_sums_d[t1_u] * 100:.1f}%），"
              f"其余主要误分方向为 {other_p}。"
              "原图观察（图 6-2 与上表）：小孔洞在大分辨率原图里面积占比小，整片叶又偏浅粉褐色时容易被全局特征归向浅色健康叶；"
              "而灰褐色小圆孔在特征缩略后近似小黑点，可能被判为黑斑病。霜霉病若伴随大面积黄化与密集黑色坏死斑，其全局颜色分布与黑斑病接近；"
              "另有少数标注为健康叶的样本整叶呈红褐色、偏干枯表型，因而落入干叶类。"),
        ("p", f"与各类误分数量的关系：干叶（{row_sums_d[2]} 张）误分 {err_per_cls_d[2]} 张、黑斑病（{row_sums_d[0]} 张）误分 {err_per_cls_d[0]} 张、"
              f"健康叶（{row_sums_d[3]} 张）误分 {err_per_cls_d[3]} 张，这几类在测试集上的类内判别较稳定；"
              f"虫孔（{row_sums_d[4]} 张）误分 {err_per_cls_d[4]} 张、霜霉病（{row_sums_d[1]} 张）误分 {err_per_cls_d[1]} 张，误分主要集中于上述外观跨类重叠的方向。"
              "以上仅为与混淆矩阵和原图一致的观察，不作因果断言；可行改进方向包括局部病斑区域裁剪、局部纹理/边缘特征与深度特征融合，而非单纯调整 K。"),
    ], size=9.6)

    # ======================================================================
    # 8) 第 7 章 T45~T48
    # ======================================================================
    H.fill_placeholder(T[45].cell(0, 0), [
        ("p", f"设计结论：本组以纯 C11 自编 K 近邻（容量 K 大根堆 + 手写归并排序）与链地址法哈希表为核心，配合冻结 ResNet18 512 维特征与 18 维传统特征，"
              f"完成五分类任务。测试集上深度 512 维 {dp_acc}/491（{pct(dp_acc, 491)}）优于传统 18 维 {tr_acc}/491（{pct(tr_acc, 491)}），"
              f"提升 {gain_pp:.2f} 个百分点；翻转净增益 {n_td - n_dt:+d} 张。结构效率可量化：堆把比较次数从 {knn_sort['comparisons']:,} 降到 "
              f"{knn_heap['comparisons']:,}（-{cmp_down:.1f}%）、额外空间 137,600 B → 280 B，中位耗时 {knn_sort['median_ms']:.2f} → "
              f"{knn_heap['median_ms']:.2f} ms；哈希查找比较次数比顺序扫描降低约 {lk_scan['comparisons'] / lk_hash['comparisons']:.0f} 倍。"),
        ("p", f"代价与反思：① 距离计算 O(n·d) 是两后端共同必经开销，所以堆的墙钟加速（{knn_speedup:.2f}×）明显小于比较次数降幅（{cmp_down:.1f}%），"
              f"更大规模可考虑 SIMD/向量化或 KD-tree/近似最近邻；② 哈希按编号定位快，但需要额外 {lk_hash['extra_bytes']:,} B 与 {lk_hash['build_ms']:.3f} ms 建表，只适合需要多次按编号查询的场景；"
              "③ ResNet18 是 ImageNet 通用预训练特征、未微调，对黄化伴斑的霜霉病与黑斑病区分有限；18 维传统特征是全局统计，缺乏空间布局与早期微小病斑信息。"),
        ("p", "一个真实调试问题与修正：离线 GPU batch=32 的深度特征与在线单图（batch=1）在 cuDNN 选择了不同卷积算法，标准化后差 1.8e-5~3.5e-5 超过 <1e-5 门禁；"
              "定位后把离线也改为 batch_size=1（同 shape、同 kernel），2,458 张重提约 4 分 21 秒，最终在线/离线 max|diff|=0（verify_online_offline.py 25/25 PASS）。"
              "可验证的下一步：把单图在线特征与批量特征扩到全库 2,458 张对比；对误分样本做 2×2 空间金字塔统计并对深度特征做低秩投影以降低距离计算量。"),
    ], size=9.5)

    # T46 分工表
    t46 = T[46]
    team_rows = [
        ("YB", "数据治理与划分（NCC≥0.96 聚类）、ResNet18 512d batch=1、构建/CI、引擎集成桥接、正式实验与图表、Release",
         "src_py/prepare_split.py、src_py/extract_deep.py、src_py/normalize.py、src_c/engine_bridge.c、src_c/ds_selftest.c、src_c/confusion_graph.c",
         "CTest 5/5、test-ds 87 项、verify-equiv 491/491、bench mock_knn=false、outputs/formal_manifest.json；PR #1/#2/#3/#5/#6/#9 与集成分支"),
        ("XDH", "链地址法哈希表、顺序表、RFEAT001 读取、计时与基准适配层、11 组单测",
         "src_c/hash_table.c、src_c/seq_list.c、src_c/data_io.c、src_c/benchmark.c、src_c/timer.c、tests/test_xdh_core.c",
         "ctest xdh_core_suite / benchmark_smoke 通过；[HT-STATS] 全库统计与 outputs/bench.json；分支 feat/xdh-hash-bench(e3b3233)"),
        ("LWF", "容量 K 大根堆、KNN 两种后端、三级投票、select-k 与 test-ae/verify-equiv 验收、B-1 比较器审计修复",
         "src_c/max_heap.c、src_c/knn.c、src_c/test_suite.c、src_c/cli_bridge.c、tests/test_max_heap_lwf.c、tests/test_knn_lwf.c",
         "ctest max_heap_lwf / knn_lwf 通过；test-ae K=3→1、K=1→3；verify-equiv 491/491；PR #7/#8"),
        ("CHY", "跨模块契约、CLI 路由、18 维传统特征、demo_cli 防泄漏、plots 300 DPI 出图、assemble_report --audit-data、集成测试",
         "src_c/main.c、src_py/extract_trad.py、src_py/demo_cli.py、src_py/plots.py、src_py/assemble_report.py、tests/test_integration.py",
         "tests/test_integration.py 全量测试 OK（含生产引擎真实资产验收）；demo_cli --anti-leak-test passed=true；assemble_report --audit-data [AUDIT PASS]；PR #4"),
        ("HJC", "label_map / confusion_matrix / cm-from-csv、样本台账核对、误分清单与筛选演示模块",
         "src_c/label_map.c、src_c/confusion_matrix.c、src_c/test_cm.c、src_c/cm_from_csv.c",
         "test-ds 的 HJC 48/48；cm-from-csv 筛选 0→2 与 4→3 实际输出；outputs/err_deep.csv 与图 6-2"),
    ]
    H.ensure_rows(t46, 5)
    for i, (m, work, files, ev) in enumerate(team_rows, start=1):
        mcls = str(info.get("members", {}).get(m, {}).get("class_name", "")).strip()
        label = f"{names[m]}（{sids[m]}，{mcls}）" if mcls else f"{names[m]}（{sids[m]}）"
        H.fill_data_row(t46, i, [label, work, files, ev], size=8.0)
    H.no_split_rows(t46, start_row=1)

    # T47 个人总结
    H.fill_placeholder(T[47].cell(0, 0),
                       [("p", f"{m}（{names[m]}）：{p12[m]['summary']}") for m in MEMBERS], size=9.6)

    # T48 复现步骤（7 行）
    gcc_ver = subprocess.run(["gcc", "--version"], capture_output=True, text=True, check=False).stdout.splitlines()[0].strip()
    cmake_ver = subprocess.run(["cmake", "--version"], capture_output=True, text=True, check=False).stdout.splitlines()[0].strip()
    uname_r = subprocess.run(["uname", "-r"], capture_output=True, text=True, check=False).stdout.strip()
    py_ver = sys.version.split()[0]
    torch_ver = fm.get("torch_version", "")
    t48_rows = [
        ("环境与依赖",
         f"Arch Linux（内核 {uname_r}）、{gcc_ver}、{cmake_ver}、Python {py_ver}（.venv：torch {torch_ver}、numpy、Pillow、matplotlib、python-docx、python-pptx）；"
         f"NVIDIA GeForce RTX 5060 Laptop GPU（{fm.get('gpu_name')}）；Windows 队友只需 MinGW-w64/MSVC + CMake≥3.16 + Python（numpy/Pillow/matplotlib/python-docx，"
         "传统在线 _demo_cli.py_ 零 PyTorch 依赖）。"),
        ("代码与特征资产准备",
         "git clone https://github.com/MSZ047/datastructure.git → git checkout main；从 Release v0.2-data 下载 v0.2-data.zip（包内带 artifacts/ 前缀）"
         "解压到仓库根：Linux `unzip -o ~/Downloads/v0.2-data.zip -d .`；Windows PowerShell `Expand-Archive -Path \"$env:USERPROFILE\\Downloads\\v0.2-data.zip\" -DestinationPath . -Force`；"
         "自检 `ls -l artifacts/features_deep_512.bin artifacts/features_trad_18.bin`（5,034,008 与 177,000）、`head -c 8 artifacts/features_deep_512.bin`（RFEAT001）、"
         "`wc -l artifacts/samples_meta.csv`（2459）。"),
        ("编译与基础测试",
         "Linux `./build.sh`（Release → build/rose_engine）与 `./build.sh --debug`（ASan+UBSan → build-debug/rose_engine）；Windows `build.bat` 或 "
         "`cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --config Release`；`ctest --test-dir build --output-on-failure`（5/5）、"
         "`./build/rose_engine test-ds`、`./build/rose_engine test-ae --e-dist 1.5 --trace`、`python tests/test_integration.py`（22 项 OK）；"
         "输出位置 outputs/formal_logs/。"),
        ("缓存核验与特征重提（可选离线）",
         "包内 features_deep_512.bin / features_trad_18.bin 已是正式缓存，无需重提；有 Original 原图时：`python src_py/verify_online_offline.py`（25/25 max|diff|=0 <1e-5）；"
         "重新提取：`python src_py/extract_deep.py --help` / `python src_py/extract_trad.py --help` 按真实参数运行后 `python src_py/normalize.py --help` 生成 .bin 与 norm json。"),
        ("一键复现实验一二与出图",
         "`python src_py/run_formal_experiments.py --dataset-root \"<Original 根目录>\" --engine build/rose_engine`（约 30 s）；"
         "无原图/无 torch 的 Windows 队友：`python src_py/run_formal_experiments.py --engine build/rose_engine --skip-online-image`；"
         "输出：outputs/select_k*.csv、pred_*.csv、cm_*.csv、err_*.csv、bench.json、bench_trad.json、verify_equiv_*.json、equivalence_summary.json、"
         "predict_one.json、anti_leak_report.json、param_change_demo.json、s1/s2_trace.json、flip_cases.csv、outputs/figures/*.png（9 张）、formal_manifest.json；"
         "最后 `python src_py/assemble_report.py --audit-data --meta artifacts/samples_meta.csv --outputs-dir outputs` 复核 [AUDIT PASS]。"),
        ("单图在线与防泄漏演示",
         "`bash scripts/demo_all.sh`（四幕：单图与切换、test-ae 改参 / dump-vec、黑盒改名防泄漏、verify-equiv 与 cm-from-csv 筛选）；"
         "核心 4 条：`python src_py/demo_cli.py --engine build/rose_engine --image <图> --norm-stats artifacts/norm_stats_trad_18.json "
         "--feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv --k 7 --backend heap --lookup hash`；"
         "`./build/rose_engine test-ae --e-dist 1.5 --trace`；`./build/rose_engine verify-equiv --feat artifacts/features_deep_512.bin "
         "--meta artifacts/samples_meta.csv --k 7`；`./build/rose_engine cm-from-csv outputs/pred_deep.csv build/live_cm_check.csv build/live_mis_check.csv 0 2`。"),
        ("报告与 PPT 再生成",
         "`python src_py/build_official_report.py --strict-final`（填好 configs/student_info.json 且 5 人 confirmed 后 → report/玫瑰花叶病虫害检测系统_课程设计报告.docx；"
         "学生信息未填时可加 --allow-draft-preview 先出 outputs/report_draft_preview.docx）；`python src_py/build_ppt.py` → report/玫瑰花叶病虫害检测系统_答辩PPT.pptx；"
         "`python src_py/package_submission.py --out-dir <上级目录> --group-no <组号>` 打白名单提交包。"),
    ]
    H.ensure_rows(T[48], 7)
    for i, (a, b) in enumerate(t48_rows, start=1):
        H.fill_data_row(T[48], i, [a, b], size=8.2)
    H.no_split_rows(T[48], start_row=1)

    # ======================================================================
    # 9) 7.4 参考资料与提交核对
    # ======================================================================
    p_ref2 = find_par(doc, "[2] 〔补充实际使用")
    H.replace_keep_style(p_ref2,
        "[2] 《数据结构》课程设计任务书（选题 3：基于机器视觉的玫瑰花叶病虫害检测系统，方案三·创新型）. 课程组, 2026.")
    refs_extra = [
        f"[3] TorchVision. ResNet18_Weights.IMAGENET1K_V1（resnet18-f37072fd.pth）. PyTorch {torch_ver}, {fm.get('weights_url')}.",
        "[4] 严蔚敏, 李冬梅, 吴伟民. 数据结构（C 语言版）. 北京: 清华大学出版社.（顺序表、链地址法哈希表、堆与归并排序章节）",
        "[5] 本组技术文档：docs/CONTRACTS_CHY.md、docs/design/D2_LWF_interface_proposal.md、docs/MAINLINE.md 与总 Plan v2.0。",
    ]
    anchor = p_ref2
    for txt in refs_extra:
        new_p = copy.deepcopy(p_ref2._p)
        anchor._p.addnext(new_p)
        par = Paragraph(new_p, doc)
        H.replace_keep_style(par, txt)
        anchor = par

    # 提交核对清单
    p_check = next(p for p in doc.paragraphs if "□ 源码及运行说明" in p.text)
    items = ["源码及运行说明", "样本划分清单", "特征文件与提取程序", "模型配置说明（冻结预训练权重，无微调训练参数）",
             "逐图预测表与混淆矩阵 / 实验 JSON", "课程设计报告（方案三专页 + 4.4 + 5 人 7.5）", "小组答辩 PPT（不含 13GB 原图）"]
    from docx.shared import Pt as _Pt
    from docx.dml.color import RGBColor as _RGB
    H.clear_para_runs(p_check)
    for i, it in enumerate(items):
        if i > 0:
            br = p_check.add_run()
            br.add_break()
            br.font.size = _Pt(10.5)
            br.font.color.rgb = _RGB.from_string(H.MUTED)
        r = p_check.add_run("☑ " + it)
        r.font.size = _Pt(10.5)
        r.font.color.rgb = _RGB.from_string(H.MUTED)

    # ======================================================================
    # 10) 7.5 五人小节
    # ======================================================================
    p75 = find_par(doc, "7.5　个人过程记录与迭代佐证")
    H.replace_keep_style(p75, "7.5　个人过程记录与迭代佐证")
    intro_par = Paragraph(intro_el, doc)
    H.replace_keep_style(intro_par,
        "本节按成员列出 5 人各自的阶段成果（表 P1）、一次修改或边界验证记录（图 P2 与核验要点）及个人答辩准备，"
        "内容来自 docs/process_logs/P1P2/*.json 的本人过程记录与仓库可核查文件。")

    anchor_el = intro_el
    for mi, m in enumerate(MEMBERS):
        data = p12[m]
        block = member_copies[mi]
        # 子标题：复制 表 P1 标题段样式
        tbl_elems = [el for el in block if el.tag.endswith("}tbl")]
        if len(tbl_elems) != 4:
            raise AssertionError(f"{m} 的 7.5 块应有 4 个表，实际 {len(tbl_elems)}")
        t49_el, t50_el, t51_el, t52_el = tbl_elems
        p_p1_title = next(el for el in block if el.tag.endswith("}p") and el_text(el).strip().startswith("表 P1"))
        sub_el = copy.deepcopy(p_p1_title)
        sub_par = Paragraph(sub_el, doc)
        H.replace_keep_style(sub_par, f"7.5.{mi + 1} {m}（{names[m]}）")
        anchor_el.addnext(sub_el)
        anchor_el = sub_el
        for el in block:
            anchor_el.addnext(el)
            anchor_el = el

        # 改写块内说明段
        for el in block:
            if not el.tag.endswith("}p"):
                continue
            txt = el_text(el).strip()
            par = Paragraph(el, doc)
            if txt.startswith("姓名"):
                H.replace_keep_style(par, f"姓名：{names[m]}　　学号：{sids[m]}　　负责模块：{MEMBER_MODULE[m]}")
            elif txt.startswith("选取一个真实问题"):
                H.replace_keep_style(par, f"选取一个真实问题（{data['p2_title']}）。记录人：{names[m]}")

        t49 = Table(t49_el, doc)
        for ri in range(1, 6):
            H.fill_data_row(t49, ri, [str(x) for x in data["p1_rows"][ri - 1]], size=8.0)
        H.no_split_rows(t49, start_row=1)

        t50 = Table(t50_el, doc)
        H.fill_data(t50.cell(1, 0), data["p2_initial_text"], size=8.6, color=H.NAVY, align="justify")
        H.fill_data(t50.cell(1, 1), data["p2_revised_text"], size=8.6, color=H.NAVY, align="justify")

        H.no_split_rows(t50, start_row=0)
        t51 = Table(t51_el, doc)
        for ri, key in enumerate(["复现条件", "判断依据", "修改或验证", "复测结论"], start=1):
            H.fill_data(t51.cell(ri, 1), data["p2_verify"].get(key, ""), size=8.6, color=H.NAVY, align="justify")
        H.no_split_rows(t51, start_row=1)

        t52 = Table(t52_el, doc)
        qa_lines = [l for l in data["qa_prep"].split("\n") if l.strip()]
        H.fill_placeholder(t52.cell(0, 0), [("p", l) for l in qa_lines], size=9.0)

        # 有真实 P2 图片则插在 T50 之后
        p2_img = data.get("p2_image")
        if p2_img:
            img_path = ROOT / p2_img
            if not img_path.is_file():
                raise FileNotFoundError(f"{m} 的 p2_image 不存在: {img_path}")
            from PIL import Image as _PILImage
            with _PILImage.open(img_path) as _im:
                _w_px, _h_px = _im.size
            # 限制高度 ≤ 6.1 in、宽度 ≤ 4.8 in，整张图一页放得下
            _width_in = min(4.8, 6.1 * _w_px / _h_px)
            c = Cursor(doc, t50_el)
            c.image(img_path, _width_in)
            c.caption(data.get("p2_image_caption") or f"图 P2（{m}）真实对照图：{p2_img}")

    # ======================================================================
    # 11) 删除模板自带的说明/示例/方案一二专页（最后执行）
    # ======================================================================
    # 11.1 方案一 + 方案二专页
    def is_callout(el, substr: str) -> bool:
        return el.tag.endswith("}p") and substr in norm_text(el_text(el))

    idx_p1 = next(i for i, el in enumerate(body_els)
                  if is_callout(el, "核心算法设计与验证 / 方案一"))
    idx_p3 = next(i for i, el in enumerate(body_els)
                  if el.tag.endswith("}p") and "核心算法设计与验证" in norm_text(el_text(el))
                  and "方案三" in el_text(el) and len(norm_text(el_text(el))) < 60)
    if not idx_p1 < idx_p3:
        raise AssertionError("方案一/方案三专页顺序异常")
    between = body_els[idx_p1:idx_p3]
    if any("核心算法设计与验证" in norm_text(el_text(el)) and "方案三" in el_text(el) for el in between):
        raise AssertionError("区间内出现了方案三标题")
    if any(el.tag.endswith("}p") and norm_text(el_text(el)).startswith("4.4") for el in between):
        raise AssertionError("区间内出现 4.4 标题")
    for el in between:
        if el.getparent() is not None:
            el.getparent().remove(el)

    # 11.2 填写说明
    p_fill_note = next((p for p in P0 if "填写说明" in p.text and "保留所选方案专页" in p.text), None)
    if p_fill_note is not None and p_fill_note._p.getparent() is not None:
        p_fill_note._p.getparent().remove(p_fill_note._p)

    # 11.3 读图示例块（读图示例标题 → 图 S1 标题之前），绝不删 T14/T15
    els_now = list(doc.element.body)
    idx_read = next(i for i, el in enumerate(els_now)
                    if el.tag.endswith("}p") and "读图示例" in el_text(el))
    idx_s1 = next(i for i, el in enumerate(els_now)
                  if el.tag.endswith("}p") and el_text(el).strip().startswith("图 S1"))
    if idx_read >= idx_s1:
        raise AssertionError("读图示例区间异常")
    for el in els_now[idx_read:idx_s1]:
        if el.tag.endswith("}tbl") and el in (T[14]._tbl, T[15]._tbl):
            raise AssertionError("禁止删到 T14/T15")
    for el in els_now[idx_read:idx_s1]:
        if el.getparent() is not None:
            el.getparent().remove(el)

    # 11.4 清理剩余所有 〔...〕（教师附录与 7.5 模板页眉提示等）
    def iter_all_paragraphs(d):
        for p in d.paragraphs:
            yield p
        def walk_tbl(t):
            for row in t.rows:
                for c in row.cells:
                    for p in c.paragraphs:
                        yield p
                    for nt in c.tables:
                        yield from walk_tbl(nt)
        for t in d.tables:
            yield from walk_tbl(t)

    for par in list(iter_all_paragraphs(doc)):
        if "〔" in par.text:
            new_text = re.sub(r"〔[^〕]*〕", "", par.text)
            new_text = new_text.strip()
            H.replace_keep_style(par, new_text)

    # 若 T33 与第 5 章标题之间只剩一个空段落，删掉它避免出现整页空白
    el_after = T[33]._tbl.getnext()
    if el_after is not None and el_after.tag.endswith("}p") and el_text(el_after).strip() == "":
        nxt = el_after.getnext()
        if nxt is not None and "对照实验与复杂度分析" in el_text(nxt):
            el_after.getparent().remove(el_after)

    # 保存
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    print(f"[OK] 已生成报告: {out_path} ({out_path.stat().st_size / 1024:.0f} KB)")

    # ======================================================================
    # 12) 硬审计
    # ======================================================================
    audit = audit_saved_docx(out_path, template, D, T28_expected=(tr_acc, dp_acc), K=K, preview=preview)
    audit["generated_at"] = __import__("datetime").datetime.now().isoformat(timespec="seconds")
    audit["output"] = str(out_path.relative_to(ROOT)) if out_path.is_relative_to(ROOT) else str(out_path)
    audit["preview_mode"] = preview
    audit["student_info_complete"] = complete
    audit["unconfirmed_7_5"] = unconfirmed
    audit["confirmed_7_5"] = [m for m in MEMBERS if bool(p12[m].get("confirmed"))]
    (ROOT / "outputs" / "report_build_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if audit["errors"]:
        print("[AUDIT FAIL] 报告硬审计未通过:", file=sys.stderr)
        for e in audit["errors"]:
            print("  -", e, file=sys.stderr)
        return 1
    print("[AUDIT PASS] 报告硬审计通过（占位符 0、方案一二专页已删、数学对账通过、7.5 五人完整、图片检查通过）")
    if unconfirmed:
        print(f"[WARNING] 以下成员 7.5 仍待本人确认（confirmed=false）: {', '.join(unconfirmed)}")
    if preview:
        print("[WARNING] 当前为学生信息占位预览稿（outputs/report_draft_preview.docx），填好 configs/student_info.json 后请正式重生成。")
    return 0


# ---------------------------------------------------------------------------
# 硬审计
# ---------------------------------------------------------------------------

def audit_saved_docx(path: Path, template: Path, D: Dict[str, Any], *,
                     T28_expected: Tuple[int, int], K: int, preview: bool) -> Dict[str, Any]:
    errors: List[str] = []
    info: Dict[str, Any] = {}

    forbidden = ["〔", "〕", "{{BIND", "{{FIG", "待填", "待回填", "待队友", "[草稿", "【"]
    with zipfile.ZipFile(path) as z:
        xml_names = [n for n in z.namelist() if n.startswith("word/") and n.endswith(".xml")]
        for n in xml_names:
            x = z.read(n).decode("utf-8", errors="replace")
            for s in forbidden:
                if s in x:
                    errors.append(f"{n}: 含禁用占位符 {s!r}")
            if re.search(r"\b(?:TODO|TBD|FIXME)\b", x):
                errors.append(f"{n}: 含 TODO/TBD/FIXME")
        # 图片检查
        rels_xml = z.read("word/_rels/document.xml.rels").decode("utf-8")
        import xml.etree.ElementTree as ET
        relroot = ET.fromstring(rels_xml)
        relmap = {r.get("Id"): r.get("Target") for r in relroot}
        doc_xml = z.read("word/document.xml").decode("utf-8")
        embeds = re.findall(r'r:embed="([^"]+)"', doc_xml)
        info["embedded_images"] = len(embeds)

    if len(embeds) < 10:
        errors.append(f"被引用的图片只有 {len(embeds)} 张（期望 ≥10）")

    with zipfile.ZipFile(template) as zt:
        orig_media_hashes = {
            hashlib.sha256(zt.read(n)).hexdigest()
            for n in zt.namelist() if n.startswith("word/media/") and not n.endswith("/")
        }
        # 模板封面校徽（第一处 r:embed 引用的图片）属于模板版式，允许保留
        import xml.etree.ElementTree as ET
        trel = ET.fromstring(zt.read("word/_rels/document.xml.rels").decode("utf-8"))
        trelmap = {r.get("Id"): r.get("Target") for r in trel}
        tdoc = zt.read("word/document.xml").decode("utf-8")
        first_embed = re.search(r'r:embed="([^"]+)"', tdoc)
        allowed_template_hashes = set()
        if first_embed:
            tgt = trelmap.get(first_embed.group(1), "")
            if tgt.startswith("media/") and ("word/" + tgt) in zt.namelist():
                allowed_template_hashes.add(hashlib.sha256(zt.read("word/" + tgt)).hexdigest())
        orig_media_hashes = orig_media_hashes - allowed_template_hashes
    with zipfile.ZipFile(path) as z:
        import xml.etree.ElementTree as ET
        relroot = ET.fromstring(z.read("word/_rels/document.xml.rels").decode("utf-8"))
        relmap = {r.get("Id"): r.get("Target") for r in relroot}
        doc_xml = z.read("word/document.xml").decode("utf-8")
        for rid in sorted(set(re.findall(r'r:embed="([^"]+)"', doc_xml))):
            target = relmap.get(rid, "")
            if not target.startswith("media/"):
                continue
            member = "word/" + target
            if member in z.namelist():
                h = hashlib.sha256(z.read(member)).hexdigest()
                if h in orig_media_hashes:
                    errors.append(f"仍引用了模板原示例图片: {target}")

    d = docx.Document(str(path))
    all_text = "\n".join(p.text for p in d.paragraphs)
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                all_text += "\n" + c.text

    if re.search(r"核心算法设计与验证.*方案一", all_text) or re.search(r"核心算法设计与验证.*方案二", all_text):
        errors.append("仍存在方案一/方案二专页标题")
    for marker in ("方案一专页", "方案二专页", "【方案一】", "【方案二】"):
        if marker in all_text:
            errors.append(f"仍存在 {marker}")

    # 混淆矩阵 3 张
    cm_tables = []
    for t in d.tables:
        if len(t.columns) >= 6 and t.rows and t.cell(0, 0).text.strip().replace(" ", "") in ("真实／预测", "真实/预测"):
            cm_tables.append(t)
    info["cm_tables"] = len(cm_tables)
    if len(cm_tables) != 3:
        errors.append(f"混淆矩阵表应为 3 张（4.3 传统、4.3 深度、6.2 深度），实际 {len(cm_tables)}")
    else:
        expected_rows = [sum(r) for r in D["cm_trad"]]
        for ti, t in enumerate(cm_tables):
            mat = []
            try:
                for ri in range(1, 6):
                    mat.append([int(t.cell(ri, ci).text.strip()) for ci in range(1, 6)])
            except Exception as exc:
                errors.append(f"混淆矩阵表 {ti} 解析失败: {exc}")
                continue
            if [sum(r) for r in mat] != expected_rows or sum(sum(r) for r in mat) != 491:
                errors.append(f"混淆矩阵表 {ti} 行和 {[sum(r) for r in mat]} != {expected_rows}")
            want = D["cm_trad"] if ti == 0 else D["cm_deep"]
            if mat != want:
                errors.append(f"混淆矩阵表 {ti} 与 cm_{'trad' if ti == 0 else 'deep'}.csv 不一致")

    # T28
    t28 = None
    for t in d.tables:
        if len(t.columns) == 6 and t.rows and t.cell(0, 0).text.strip() == "特征" \
                and t.cell(0, 2).text.strip() == "分类器参数":
            t28 = t
            break
    if t28 is None:
        errors.append("找不到 4.3 实验一特征对比表")
    else:
        want = (T28_expected[0], T28_expected[1])
        for ri, w in ((1, want[0]), (2, want[1])):
            try:
                correct = int(t28.cell(ri, 4).text.strip())
                acc_txt = t28.cell(ri, 5).text.strip().rstrip("%")
                acc = float(acc_txt)
                if correct != w or abs(acc - w / 491 * 100) > 0.01:
                    errors.append(f"4.3 特征表第 {ri} 行数字不符: correct={correct}, acc={acc}")
            except Exception as exc:
                errors.append(f"4.3 特征表第 {ri} 行解析失败: {exc}")

    # 7.5 五个子节
    for mi, m in enumerate(MEMBERS, start=1):
        pat = f"7.5.{mi}"
        if not any(p.text.strip().startswith(pat) and m in p.text for p in d.paragraphs):
            errors.append(f"缺少 7.5 子节标题: {pat} {m}")

    # T46 5 人
    t46 = None
    for t in d.tables:
        if len(t.columns) >= 4 and t.rows and t.cell(0, 0).text.strip() == "姓名及学号":
            t46 = t
            break
    if t46 is None:
        errors.append("找不到 7.2 个人分工表")
    elif len(t46.rows) - 1 < 5:
        errors.append(f"7.2 分工表数据行不足 5 行: {len(t46.rows) - 1}")
    else:
        for ri in range(1, 6):
            vals = [t46.cell(ri, ci).text.strip() for ci in range(4)]
            if any(v == "" for v in vals):
                errors.append(f"7.2 分工表第 {ri} 行有空单元格")

    return {"errors": errors, "info": info}


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="按官方模板生成课程设计报告（Stage 4）")
    p.add_argument("--template", type=Path, default=Path("report/template/report_template.docx"))
    p.add_argument("--out", type=Path, default=Path("report/玫瑰花叶病虫害检测系统_课程设计报告.docx"))
    p.add_argument("--student-info", type=Path, default=ROOT / "configs/student_info.json")
    p.add_argument("--p12-dir", type=Path, default=ROOT / "docs/process_logs/P1P2")
    p.add_argument("--strict-final", action="store_true",
                   help="终稿门禁：学生信息齐全且 5 人 confirmed=true 才允许生成")
    p.add_argument("--allow-draft-preview", action="store_true",
                   help="学生信息未填时允许写 outputs/report_draft_preview.docx 预览稿")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())
