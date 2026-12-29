#!/usr/bin/env python3
"""Automated Word (.docx) report assembler and D10 pre-submission quality auditor.

Responsibilities (CHY - Plan 3 v2.0):
1. Load & mathematically reconcile real experimental outputs in ``outputs/``:
   - ``cm_trad.csv``, ``cm_deep.csv`` (5x5 confusion matrices)
   - ``bench.json`` (KNN sort vs heap, Lookup scan vs hash)
   - ``select_k.csv`` (optional K-selection validation table)
   - Optional ``samples_meta.csv`` test-split per-class count reconciliation.
2. Assemble Markdown drafts in ``docs/report_drafts/*.md`` (plus independent 5-member
   P1/P2 logs in ``docs/process_logs/``) into a cleanly formatted ``.docx`` report:
   - Deterministic Plan 3 v2.0 section ordering.
   - Automatic stripping of Plan 1 / Plan 2 boilerplate blocks (``方案一`` / ``方案二``专页)
     and internal defense crib blocks while strictly preserving Plan 3 and public §4.4.
   - Unified Chinese/English typography (SimSun / Microsoft YaHei / Calibri), styled
     tables, code blocks, figure embedding (300 DPI PNGs from ``outputs/figures/``),
     and ``{{BIND:...}}`` real-data token substitution.
   - Hard release gate: without ``--allow-draft``, refuses to emit a final ``.docx``
     if any ``〔...〕`` placeholder, ``TODO``/``TBD``, unbound ``{{BIND:...}}``/``{{FIG:...}}``,
     or missing real ``outputs/`` data remains.
3. D10 Audit mode (``--audit-docx`` and ``--audit-data``):
   - Recursively inspects every paragraph, table cell (including nested tables),
     header, and footer of a ``.docx`` for residual placeholders or Plan 1/2 markers.
   - Verifies exact mathematical reconciliation of confusion matrices and test counts
     within ``1e-9``.
   - Returns exit code 0 on 100% pass, non-zero with itemized failure report otherwise.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

REPO_ROOT: Path = Path(__file__).resolve().parent.parent


def _configure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 on Windows to avoid GBK UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        reconfig = getattr(stream, "reconfigure", None)
        if callable(reconfig):
            try:
                reconfig(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

DEFAULT_CLASSES = [
    {"id": 0, "en": "Black Spot", "zh": "黑斑病"},
    {"id": 1, "en": "Downy Mildew", "zh": "霜霉病"},
    {"id": 2, "en": "Dry Leaf", "zh": "干叶"},
    {"id": 3, "en": "Healthy Leaf", "zh": "健康叶"},
    {"id": 4, "en": "Insect Hole", "zh": "虫孔"},
]

# Canonical Plan 3 v2.0 report section order:
# (section_key, default_owner, default_title)
CANONICAL_SECTIONS: list[tuple[str, str, str]] = [
    ("1.1", "CHY", "1.1 摘要"),
    ("1.2", "YB", "1.2 研究背景与问题定义"),
    ("1.3", "YB", "1.3 系统目标与技术路线"),
    ("2.1", "HJC", "2.1 数据集构成与分层划分统计"),
    ("2.2.1", "CHY", "2.2.1 传统 18 维视觉特征工程"),
    ("2.2.2", "YB", "2.2.2 深度 ResNet18 512 维特征工程"),
    ("3.1", "XDH", "3.1 底层二进制 I/O、顺序表与链地址哈希表"),
    ("3.2", "LWF", "3.2 固定容量 K 最大堆与 KNN 核心引擎"),
    ("3.3", "HJC", "3.3 标签映射与混淆矩阵评测模块"),
    ("4.1", "YB", "4.1 数据切分与防数据泄露规范"),
    ("4.2", "LWF", "4.2 数据结构正确性与等价性验证"),
    ("4.3", "CHY", "4.3 实验一与实验二对照设计"),
    ("4.4", "LWF", "4.4 复杂度分析与工程权衡（公共 4.4）"),
    ("5.1", "XDH", "5.1 基准测试方案与计时统计"),
    ("5.2", "XDH", "5.2 性能对比结果与操作计数剖析"),
    ("5.3", "LWF", "5.3 K 值选择与消融实验分析"),
    ("6.2", "HJC", "6.2 混淆矩阵与错误混淆图分析"),
    ("6.3", "HJC", "6.3 典型错分与翻盘案例剖析"),
    ("7.3", "YB", "7.3 总结、局限性与未来展望"),
]

TEAM_MEMBERS_P1_P2 = ["CHY", "YB", "XDH", "LWF", "HJC"]

# Regex patterns for D10 audit & token handling
RE_BIND_TOKEN = re.compile(r"\{\{BIND:([A-Za-z0-9_]+(?:[.\-][A-Za-z0-9_]+)*)\}\}")
RE_FIG_TOKEN = re.compile(r"\{\{FIG:([^|\}]+?)(?:\|([^\}]+))?\}\}")
RE_MD_IMAGE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$")
RE_SECTION_NUM = re.compile(r"^(\d+(?:\.\d+){1,2})\b")
RE_PLAN12_HEADING = re.compile(r"(方案一|方案二)(?:专页|专用|模板|\s|：|:|（|\(|$)")
RE_INTERNAL_BLOCK = re.compile(
    r"<!--\s*INTERNAL_DEFENSE_NOTES_START\s*-->.*?<!--\s*INTERNAL_DEFENSE_NOTES_END\s*-->",
    flags=re.DOTALL,
)

# Forbidden patterns in a release .docx (D10 gate)
AUDIT_FORBIDDEN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("模板提示符〔/〕", re.compile(r"[〔〕]")),
    ("方案一/方案二专页残留", re.compile(r"方案[一二]专页|【方案[一二]】")),
    ("未绑定数据占位符 {{BIND:...}}", re.compile(r"\{\{BIND:[^}]*\}\}|\{\{BIND:")),
    ("未绑定图片占位符 {{FIG:...}}", re.compile(r"\{\{FIG:[^}]*\}\}|\{\{FIG:")),
    ("草稿/待回填标记", re.compile(r"\[草稿|待队友合稿|待回填")),
    ("未清理 TODO/TBD/FIXME", re.compile(r"\b(?:TODO|TBD|FIXME)\b", re.IGNORECASE)),
]


@dataclass
class ConfusionMatrixReport:
    name: str
    path: Path
    labels: list[str]
    matrix: list[list[int]]
    row_sums: list[int]
    col_sums: list[int]
    correct: int
    total: int
    accuracy: float
    per_class_recall: dict[str, float]
    per_class_precision: dict[str, float]
    per_class_f1: dict[str, float]
    macro_f1: float
    top_misclassification: tuple[str, str, int] | None


@dataclass
class VerifiedOutputs:
    cm_trad: ConfusionMatrixReport | None = None
    cm_deep: ConfusionMatrixReport | None = None
    bench: dict[str, Any] | None = None
    select_k: list[dict[str, Any]] = field(default_factory=list)
    bindings: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def load_class_names(config_path: Path | None = None) -> list[str]:
    """Load canonical 5 English class names from configs/default.json if available.

    Supports both YB's dict schema (``{"0": {"en": ..., "cn": ...}}``) and list schema
    (``[{"id": 0, "en": ..., "zh": ...}]``).
    """
    if config_path and config_path.is_file():
        data = json.loads(config_path.read_text(encoding="utf-8"))
        raw_classes = data.get("classes")
        if isinstance(raw_classes, dict) and len(raw_classes) == 5:
            ordered = sorted(raw_classes.items(), key=lambda kv: int(kv[0]))
            return [str(val["en"]) for _, val in ordered]
        if isinstance(raw_classes, list) and len(raw_classes) == 5:
            ordered_list = sorted(raw_classes, key=lambda item: int(item["id"]))
            return [str(item["en"]) for item in ordered_list]
    return [str(item["en"]) for item in DEFAULT_CLASSES]


def load_expected_test_counts(
    meta_path: Path, class_names: list[str] | None = None
) -> list[int]:
    """Count per-class samples in the ``test`` split of ``samples_meta.csv``."""
    canonical = class_names or load_class_names()
    name_to_idx = {name.lower(): idx for idx, name in enumerate(canonical)}
    counts = [0] * len(canonical)

    if not meta_path.is_file():
        raise FileNotFoundError(f"samples_meta.csv not found: {meta_path}")

    with meta_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in {meta_path}")
        for line_no, row in enumerate(reader, start=2):
            split_val = (row.get("split") or "").strip().lower()
            if split_val != "test":
                continue
            label_idx: int | None = None
            raw_id = (row.get("label_id") or "").strip()
            if raw_id != "":
                try:
                    label_idx = int(raw_id)
                except ValueError as exc:
                    raise ValueError(
                        f"{meta_path}:{line_no}: invalid label_id '{raw_id}'"
                    ) from exc
            else:
                raw_name = (
                    row.get("label_en") or row.get("label") or row.get("class") or ""
                ).strip()
                label_idx = name_to_idx.get(raw_name.lower())
            if label_idx is None or not (0 <= label_idx < len(canonical)):
                raise ValueError(
                    f"{meta_path}:{line_no}: unable to map test row to class 0..4"
                )
            counts[label_idx] += 1
    return counts


def _parse_confusion_matrix(
    csv_path: Path,
    name: str,
    class_names: list[str],
    expected_test_counts: list[int] | None,
    errors: list[str],
) -> ConfusionMatrixReport | None:
    """Parse and mathematically verify a 5x5 confusion matrix CSV."""
    if not csv_path.is_file():
        errors.append(f"Missing confusion matrix CSV: {csv_path}")
        return None

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))

    if len(rows) < 2:
        errors.append(f"{csv_path}: CSV has fewer than 2 rows")
        return None

    header = [cell.strip() for cell in rows[0]]
    expected_header = ["true_label", *class_names]
    if len(header) != 6 or header[1:] != class_names:
        errors.append(
            f"{csv_path}: unexpected header {header}; expected {expected_header}"
        )
        return None

    data_rows = [row for row in rows[1:] if any(cell.strip() for cell in row)]
    if len(data_rows) != 5:
        errors.append(
            f"{csv_path}: expected 5 class rows, got {len(data_rows)}"
        )
        return None

    matrix: list[list[int]] = []
    for r_idx, row in enumerate(data_rows):
        if len(row) != 6:
            errors.append(
                f"{csv_path}: row {r_idx + 1} has {len(row)} columns, expected 6"
            )
            return None
        row_label = row[0].strip()
        if row_label != class_names[r_idx]:
            errors.append(
                f"{csv_path}: row {r_idx + 1} label '{row_label}' != expected '{class_names[r_idx]}'"
            )
            return None
        parsed_vals: list[int] = []
        for c_idx, raw_val in enumerate(row[1:]):
            try:
                val = int(raw_val.strip())
            except ValueError:
                errors.append(
                    f"{csv_path}: non-integer cell at ({r_idx}, {c_idx}): '{raw_val}'"
                )
                return None
            if val < 0:
                errors.append(
                    f"{csv_path}: negative count at ({r_idx}, {c_idx}): {val}"
                )
                return None
            parsed_vals.append(val)
        matrix.append(parsed_vals)

    row_sums = [sum(r) for r in matrix]
    col_sums = [sum(matrix[r][c] for r in range(5)) for c in range(5)]
    total = sum(row_sums)
    correct = sum(matrix[i][i] for i in range(5))

    if total <= 0:
        errors.append(f"{csv_path}: total confusion matrix count must be > 0")
        return None

    if expected_test_counts is not None:
        if len(expected_test_counts) != 5:
            errors.append(
                f"expected_test_counts must have 5 entries, got {len(expected_test_counts)}"
            )
        elif row_sums != expected_test_counts:
            errors.append(
                f"{csv_path}: row sums {row_sums} != expected test counts {expected_test_counts}"
            )

    accuracy = correct / total
    if not (0.0 <= accuracy <= 1.0) or not math.isfinite(accuracy):
        errors.append(
            f"{csv_path}: invalid computed accuracy ({correct}/{total} = {accuracy})"
        )

    per_class_recall: dict[str, float] = {}
    per_class_precision: dict[str, float] = {}
    per_class_f1: dict[str, float] = {}
    f1_values: list[float] = []
    for i, cname in enumerate(class_names):
        tp = matrix[i][i]
        rec = (tp / row_sums[i]) if row_sums[i] > 0 else 0.0
        prec = (tp / col_sums[i]) if col_sums[i] > 0 else 0.0
        f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_class_recall[cname] = rec
        per_class_precision[cname] = prec
        per_class_f1[cname] = f1
        f1_values.append(f1)
    macro_f1 = sum(f1_values) / len(f1_values)

    top_err: tuple[str, str, int] | None = None
    for r in range(5):
        for c in range(5):
            if r == c:
                continue
            cnt = matrix[r][c]
            if cnt > 0 and (top_err is None or cnt > top_err[2]):
                top_err = (class_names[r], class_names[c], cnt)

    return ConfusionMatrixReport(
        name=name,
        path=csv_path,
        labels=class_names,
        matrix=matrix,
        row_sums=row_sums,
        col_sums=col_sums,
        correct=correct,
        total=total,
        accuracy=accuracy,
        per_class_recall=per_class_recall,
        per_class_precision=per_class_precision,
        per_class_f1=per_class_f1,
        macro_f1=macro_f1,
        top_misclassification=top_err,
    )


def _flatten_json(prefix: str, obj: Any, out: dict[str, str]) -> None:
    """Flatten JSON scalar leaves into dot-path binding keys."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_json(f"{prefix}.{k}", v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if isinstance(obj, float):
            out[prefix] = f"{obj:.4f}".rstrip("0").rstrip(".") or "0"
        else:
            out[prefix] = str(obj)
    elif isinstance(obj, str):
        out[prefix] = obj


def _parse_bench_json(bench_path: Path, errors: list[str]) -> dict[str, Any] | None:
    """Parse and validate outputs/bench.json against CONTRACTS_CHY.md §4."""
    if not bench_path.is_file():
        errors.append(f"Missing benchmark JSON: {bench_path}")
        return None
    try:
        data = json.loads(bench_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{bench_path}: invalid JSON ({exc})")
        return None

    required_top = ("k", "trials", "n_train", "n_test", "dim", "knn", "lookup")
    for key in required_top:
        if key not in data:
            errors.append(f"{bench_path}: missing required key '{key}'")

    knn = data.get("knn", {})
    lookup = data.get("lookup", {})
    for sub_name, sub_obj in (("knn.sort", knn.get("sort")), ("knn.heap", knn.get("heap"))):
        if not isinstance(sub_obj, dict):
            errors.append(f"{bench_path}: missing object '{sub_name}'")
            continue
        for req_k in ("median_ms", "comparisons", "dist_calcs", "extra_bytes"):
            if req_k not in sub_obj:
                errors.append(f"{bench_path}: missing '{sub_name}.{req_k}'")
            elif not isinstance(sub_obj[req_k], (int, float)) or sub_obj[req_k] < 0:
                errors.append(f"{bench_path}: invalid negative/non-numeric '{sub_name}.{req_k}'")
        trials_ms = sub_obj.get("trials_ms")
        if isinstance(trials_ms, list) and trials_ms and isinstance(sub_obj.get("median_ms"), (int, float)):
            expected_med = float(statistics.median(float(x) for x in trials_ms))
            if not math.isclose(float(sub_obj["median_ms"]), expected_med, rel_tol=1e-6, abs_tol=1e-6):
                errors.append(
                    f"{bench_path}: '{sub_name}.median_ms' ({sub_obj['median_ms']}) != median(trials_ms) ({expected_med})"
                )

    for sub_name, sub_obj in (("lookup.scan", lookup.get("scan")), ("lookup.hash", lookup.get("hash"))):
        if not isinstance(sub_obj, dict):
            errors.append(f"{bench_path}: missing object '{sub_name}'")
            continue
        for req_k in ("median_ms", "comparisons", "extra_bytes"):
            if req_k not in sub_obj:
                errors.append(f"{bench_path}: missing '{sub_name}.{req_k}'")
            elif not isinstance(sub_obj[req_k], (int, float)) or sub_obj[req_k] < 0:
                errors.append(f"{bench_path}: invalid negative/non-numeric '{sub_name}.{req_k}'")
        trials_ms = sub_obj.get("trials_ms")
        if isinstance(trials_ms, list) and trials_ms and isinstance(sub_obj.get("median_ms"), (int, float)):
            expected_med = float(statistics.median(float(x) for x in trials_ms))
            if not math.isclose(float(sub_obj["median_ms"]), expected_med, rel_tol=1e-6, abs_tol=1e-6):
                errors.append(
                    f"{bench_path}: '{sub_name}.median_ms' ({sub_obj['median_ms']}) != median(trials_ms) ({expected_med})"
                )

    return data


def _parse_select_k_csv(select_k_path: Path, warnings: list[str]) -> list[dict[str, Any]]:
    """Parse optional outputs/select_k.csv."""
    if not select_k_path.is_file():
        warnings.append(f"Optional select_k.csv not found: {select_k_path}")
        return []
    rows_out: list[dict[str, Any]] = []
    with select_k_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            cleaned = {k.strip(): (v.strip() if v is not None else "") for k, v in row.items() if k}
            if cleaned:
                rows_out.append(cleaned)
    return rows_out


def load_and_verify_outputs(
    outputs_dir: Path,
    expected_test_counts: list[int] | None = None,
    config_path: Path | None = None,
    reported_accuracies: dict[str, float] | None = None,
) -> VerifiedOutputs:
    """Load real outputs/ files, verify mathematical reconciliation, and build bindings."""
    result = VerifiedOutputs()
    class_names = load_class_names(config_path)

    cm_trad = _parse_confusion_matrix(
        outputs_dir / "cm_trad.csv", "trad", class_names, expected_test_counts, result.errors
    )
    cm_deep = _parse_confusion_matrix(
        outputs_dir / "cm_deep.csv", "deep", class_names, expected_test_counts, result.errors
    )
    result.cm_trad = cm_trad
    result.cm_deep = cm_deep

    # Cross-check that cm_trad and cm_deep evaluate on identical per-class test counts
    if cm_trad and cm_deep and cm_trad.row_sums != cm_deep.row_sums:
        result.errors.append(
            f"Test split mismatch between cm_trad ({cm_trad.row_sums}) "
            f"and cm_deep ({cm_deep.row_sums})"
        )

    # Cross-check optional pred_trad.csv / pred_deep.csv against cm_*.csv cell-by-cell
    for pred_name, cm_obj in (("pred_trad.csv", cm_trad), ("pred_deep.csv", cm_deep)):
        pred_path = outputs_dir / pred_name
        if pred_path.is_file() and cm_obj is not None:
            rebuilt = [[0] * 5 for _ in range(5)]
            try:
                with pred_path.open("r", encoding="utf-8-sig", newline="") as fh:
                    reader = csv.DictReader(fh)
                    for row in reader:
                        t_id = int(row["true_label_id"].strip())
                        p_id = int(row["pred_label_id"].strip())
                        if not (0 <= t_id < 5 and 0 <= p_id < 5):
                            raise ValueError(f"label id out of range 0..4: true={t_id}, pred={p_id}")
                        rebuilt[t_id][p_id] += 1
            except Exception as exc:
                result.errors.append(f"{pred_path}: failed pred->cm cross-check ({exc})")
            else:
                if rebuilt != cm_obj.matrix:
                    result.errors.append(
                        f"{pred_path}: reconstructed 5x5 matrix disagrees with {cm_obj.path.name}"
                    )

    # Optional explicit reported accuracy reconciliation check (exact within 1e-9)
    if reported_accuracies:
        for key, cm_obj in (("trad", cm_trad), ("deep", cm_deep)):
            if key in reported_accuracies and cm_obj is not None:
                expected_acc = float(reported_accuracies[key])
                actual_acc = cm_obj.correct / cm_obj.total
                if not math.isclose(actual_acc, expected_acc, rel_tol=0.0, abs_tol=1e-9):
                    result.errors.append(
                        f"Accuracy mismatch for {key}: sum(diag)/sum(all)={actual_acc:.12f} "
                        f"!= reported {expected_acc:.12f}"
                    )

    bench = _parse_bench_json(outputs_dir / "bench.json", result.errors)
    result.bench = bench

    # Reconcile bench.n_test against confusion matrix total when both exist
    if bench and cm_deep and "n_test" in bench:
        if int(bench["n_test"]) != cm_deep.total:
            result.errors.append(
                f"bench.json n_test ({bench['n_test']}) != cm_deep total ({cm_deep.total})"
            )

    result.select_k = _parse_select_k_csv(outputs_dir / "select_k.csv", result.warnings)

    # Populate verified binding dictionary
    b = result.bindings
    if cm_trad:
        b["trad_accuracy_pct"] = f"{cm_trad.accuracy * 100:.2f}%"
        b["trad_accuracy"] = f"{cm_trad.accuracy:.6f}"
        b["trad_correct"] = str(cm_trad.correct)
        b["trad_total"] = str(cm_trad.total)
        b["trad_macro_f1"] = f"{cm_trad.macro_f1 * 100:.2f}%"
        if cm_trad.top_misclassification:
            t_cls, p_cls, cnt = cm_trad.top_misclassification
            b["cm_trad_top_err"] = f"{t_cls} → {p_cls}（{cnt} 例）"
        else:
            b["cm_trad_top_err"] = "无错分"
        for idx, cname in enumerate(class_names):
            b[f"trad_recall_{idx}"] = f"{cm_trad.per_class_recall[cname] * 100:.2f}%"

    if cm_deep:
        b["deep_accuracy_pct"] = f"{cm_deep.accuracy * 100:.2f}%"
        b["deep_accuracy"] = f"{cm_deep.accuracy:.6f}"
        b["deep_correct"] = str(cm_deep.correct)
        b["deep_total"] = str(cm_deep.total)
        b["deep_macro_f1"] = f"{cm_deep.macro_f1 * 100:.2f}%"
        if cm_deep.top_misclassification:
            t_cls, p_cls, cnt = cm_deep.top_misclassification
            b["cm_deep_top_err"] = f"{t_cls} → {p_cls}（{cnt} 例）"
        else:
            b["cm_deep_top_err"] = "无错分"
        for idx, cname in enumerate(class_names):
            b[f"deep_recall_{idx}"] = f"{cm_deep.per_class_recall[cname] * 100:.2f}%"

    if cm_trad and cm_deep:
        gain_pp = (cm_deep.accuracy - cm_trad.accuracy) * 100.0
        b["acc_gain_pp"] = f"{gain_pp:+.2f}"

    if bench:
        _flatten_json("bench", bench, b)
        b["best_k"] = str(bench.get("k", ""))
        b["bench_trials"] = str(bench.get("trials", ""))
        b["n_train"] = str(bench.get("n_train", ""))
        b["n_test"] = str(bench.get("n_test", ""))
        b["bench_dim"] = str(bench.get("dim", ""))

        knn_sort = bench.get("knn", {}).get("sort", {})
        knn_heap = bench.get("knn", {}).get("heap", {})
        if "median_ms" in knn_sort and "median_ms" in knn_heap:
            s_ms = float(knn_sort["median_ms"])
            h_ms = float(knn_heap["median_ms"])
            b["knn_sort_ms"] = f"{s_ms:.2f}"
            b["knn_heap_ms"] = f"{h_ms:.2f}"
            b["knn_speedup"] = f"{(s_ms / h_ms):.2f}x" if h_ms > 0 else "N/A"
        if "comparisons" in knn_sort and "comparisons" in knn_heap:
            s_cmp = int(knn_sort["comparisons"])
            h_cmp = int(knn_heap["comparisons"])
            b["knn_sort_cmp"] = f"{s_cmp:,}"
            b["knn_heap_cmp"] = f"{h_cmp:,}"
            if s_cmp > 0:
                b["knn_cmp_reduction"] = f"{(1.0 - h_cmp / s_cmp) * 100:.2f}%"
            else:
                b["knn_cmp_reduction"] = "N/A"
        if "extra_bytes" in knn_sort and "extra_bytes" in knn_heap:
            b["knn_sort_bytes"] = f"{int(knn_sort['extra_bytes']):,}"
            b["knn_heap_bytes"] = f"{int(knn_heap['extra_bytes']):,}"
        if "dist_calcs" in knn_heap:
            b["knn_dist_calcs"] = f"{int(knn_heap['dist_calcs']):,}"

        l_scan = bench.get("lookup", {}).get("scan", {})
        l_hash = bench.get("lookup", {}).get("hash", {})
        if "median_ms" in l_scan and "median_ms" in l_hash:
            sc_ms = float(l_scan["median_ms"])
            ha_ms = float(l_hash["median_ms"])
            b["lookup_scan_ms"] = f"{sc_ms:.3f}"
            b["lookup_hash_ms"] = f"{ha_ms:.3f}"
            b["lookup_speedup"] = f"{(sc_ms / ha_ms):.2f}x" if ha_ms > 0 else "N/A"
        if "comparisons" in l_scan and "comparisons" in l_hash:
            sc_cmp = int(l_scan["comparisons"])
            ha_cmp = int(l_hash["comparisons"])
            b["lookup_scan_cmp"] = f"{sc_cmp:,}"
            b["lookup_hash_cmp"] = f"{ha_cmp:,}"
            if sc_cmp > 0:
                b["lookup_cmp_reduction"] = f"{(1.0 - ha_cmp / sc_cmp) * 100:.2f}%"
            else:
                b["lookup_cmp_reduction"] = "N/A"
        if "extra_bytes" in l_hash:
            b["lookup_hash_bytes"] = f"{int(l_hash['extra_bytes']):,}"
        if "build_ms" in l_hash:
            b["lookup_hash_build_ms"] = f"{float(l_hash['build_ms']):.3f}"

    return result


# ---------------------------------------------------------------------------
# Markdown preprocessing: Plan 1/2 stripping, section extraction, token bind
# ---------------------------------------------------------------------------

def strip_boilerplate_blocks(md_text: str) -> str:
    """Strip internal defense notes and Plan 1 / Plan 2 boilerplate blocks.

    Strictly preserves Plan 3 content and public section 4.4.
    """
    text = RE_INTERNAL_BLOCK.sub("", md_text)
    lines = text.splitlines()
    kept: list[str] = []
    skip_level: int | None = None

    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            if skip_level is not None and level <= skip_level:
                skip_level = None
            if skip_level is None and RE_PLAN12_HEADING.search(title):
                # Never strip Plan 3 or public 4.4 even if mentioned incidentally
                if "方案三" not in title and "4.4" not in title:
                    skip_level = level
                    continue
        if skip_level is None:
            kept.append(line)

    return "\n".join(kept)


def extract_sections_from_markdown(md_text: str) -> list[tuple[str, str]]:
    """Split a cleaned Markdown document into (section_key, markdown_chunk) items."""
    cleaned = strip_boilerplate_blocks(md_text)
    lines = cleaned.splitlines()
    chunks: list[tuple[str, list[str]]] = []
    current_key = "preamble"
    current_lines: list[str] = []

    for line in lines:
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            heading_text = m.group(2).strip()
            num_m = RE_SECTION_NUM.match(heading_text)
            if num_m:
                if current_lines:
                    chunks.append((current_key, current_lines))
                current_key = num_m.group(1)
                current_lines = [line]
                continue
            if heading_text.startswith("图 ") or "图注" in heading_text:
                if current_lines:
                    chunks.append((current_key, current_lines))
                current_key = "figures_notes"
                current_lines = [line]
                continue
        current_lines.append(line)

    if current_lines:
        chunks.append((current_key, current_lines))

    return [(k, "\n".join(v).strip()) for k, v in chunks if "\n".join(v).strip()]


def collect_ordered_markdown(
    drafts_dir: Path,
    logs_dir: Path,
) -> tuple[str, list[str]]:
    """Collect all report drafts and independent P1/P2 logs in Plan 3 v2.0 order."""
    section_map: dict[str, list[str]] = {}
    extra_blocks: list[str] = []
    missing_sections: list[str] = []

    if drafts_dir.is_dir():
        for md_path in sorted(drafts_dir.glob("*.md")):
            content = md_path.read_text(encoding="utf-8")
            for key, chunk in extract_sections_from_markdown(content):
                if key == "preamble":
                    # Ignore standalone file title banners like "# CHY 报告草稿"
                    continue
                if key == "figures_notes":
                    extra_blocks.append(chunk)
                    continue
                section_map.setdefault(key, []).append(chunk)

    assembled_parts: list[str] = [
        "# 玫瑰叶片病害检测系统实验报告（方案三 v2.0）",
        "",
    ]

    for sec_key, owner, default_title in CANONICAL_SECTIONS:
        if sec_key in section_map:
            assembled_parts.extend(section_map[sec_key])
            assembled_parts.append("")
        else:
            missing_sections.append(f"{default_title}（责任人：{owner}）")
            assembled_parts.append(f"## {default_title}")
            assembled_parts.append("")
            assembled_parts.append(f"〔待队友合稿：{owner} 负责章节 {default_title}〕")
            assembled_parts.append("")

    # Include any additional numbered sections not in canonical list (in sorted order)
    canonical_keys = {k for k, _, _ in CANONICAL_SECTIONS}
    for sec_key in sorted(section_map.keys()):
        if sec_key not in canonical_keys:
            assembled_parts.extend(section_map[sec_key])
            assembled_parts.append("")

    if extra_blocks:
        assembled_parts.append("## 附录：论文配图与图注汇总")
        assembled_parts.append("")
        assembled_parts.extend(extra_blocks)
        assembled_parts.append("")

    # Section 7.5: 5 independent member P1 & P2 logs
    assembled_parts.append("## 7.5 过程日志（P1）与个人技术反思（P2）")
    assembled_parts.append("")
    for member in TEAM_MEMBERS_P1_P2:
        p1_path = logs_dir / f"{member}_P1_log.md"
        p2_path = logs_dir / f"{member}_P2_reflection.md"
        assembled_parts.append(f"### 7.5.{TEAM_MEMBERS_P1_P2.index(member) + 1} 成员 {member} 个人过程日志与反思")
        assembled_parts.append("")
        if p1_path.is_file():
            assembled_parts.append(strip_boilerplate_blocks(p1_path.read_text(encoding="utf-8")).strip())
        else:
            missing_sections.append(f"7.5 {member} P1 过程日志")
            assembled_parts.append(f"〔待队友合稿：{member} 独立提交 docs/process_logs/{member}_P1_log.md〕")
        assembled_parts.append("")
        if p2_path.is_file():
            assembled_parts.append(strip_boilerplate_blocks(p2_path.read_text(encoding="utf-8")).strip())
        else:
            missing_sections.append(f"7.5 {member} P2 反思")
            assembled_parts.append(f"〔待队友合稿：{member} 独立提交 docs/process_logs/{member}_P2_reflection.md〕")
        assembled_parts.append("")

    return "\n".join(assembled_parts), missing_sections


def substitute_bindings(text: str, bindings: dict[str, str]) -> tuple[str, list[str]]:
    """Replace ``{{BIND:key}}`` tokens (and adjacent ``〔待回填：...〕`` notes) with verified data."""
    unbound: list[str] = []
    paired_re = re.compile(
        r"`?\{\{BIND:([A-Za-z0-9_]+(?:[.\-][A-Za-z0-9_]+)*)\}\}`?(?:[ \t]*〔待回填：[^〕]+〕)?"
    )

    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in bindings:
            return bindings[key]
        unbound.append(key)
        return match.group(0)

    rendered = paired_re.sub(_repl, text)
    return rendered, sorted(set(unbound))


# ---------------------------------------------------------------------------
# DOCX styling & rendering helpers
# ---------------------------------------------------------------------------

def _set_run_fonts(run: Any, latin: str = "Calibri", east_asia: str = "SimSun") -> None:
    run.font.name = latin
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), latin)
    r_fonts.set(qn("w:hAnsi"), latin)
    r_fonts.set(qn("w:eastAsia"), east_asia)
    r_fonts.set(qn("w:cs"), latin)


def _configure_document_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    r_pr = normal.element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), "Calibri")
    r_fonts.set(qn("w:hAnsi"), "Calibri")
    r_fonts.set(qn("w:eastAsia"), "SimSun")

    heading_specs = [
        ("Heading 1", 16, RGBColor(0x1B, 0x36, 0x5D)),
        ("Heading 2", 13.5, RGBColor(0x1B, 0x36, 0x5D)),
        ("Heading 3", 11.5, RGBColor(0x2B, 0x4C, 0x7E)),
        ("Heading 4", 10.5, RGBColor(0x2B, 0x4C, 0x7E)),
    ]
    for style_name, size_pt, color in heading_specs:
        style = doc.styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(size_pt)
        style.font.bold = True
        style.font.color.rgb = color
        sr_pr = style.element.get_or_add_rPr()
        sr_fonts = sr_pr.find(qn("w:rFonts"))
        if sr_fonts is None:
            sr_fonts = OxmlElement("w:rFonts")
            sr_pr.insert(0, sr_fonts)
        sr_fonts.set(qn("w:ascii"), "Calibri")
        sr_fonts.set(qn("w:hAnsi"), "Calibri")
        sr_fonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(0.9)
        section.right_margin = Inches(0.9)


def _add_formatted_runs(paragraph: Any, text: str, base_size_pt: float = 10.5) -> None:
    """Render inline Markdown (**bold**, `code`, *italic*) into Word runs."""
    token_re = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)")
    pos = 0
    for match in token_re.finditer(text):
        if match.start() > pos:
            r = paragraph.add_run(text[pos:match.start()])
            r.font.size = Pt(base_size_pt)
            _set_run_fonts(r, "Calibri", "SimSun")
        tok = match.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            r = paragraph.add_run(tok[2:-2])
            r.bold = True
            r.font.size = Pt(base_size_pt)
            _set_run_fonts(r, "Calibri", "SimSun")
        elif tok.startswith("`") and tok.endswith("`"):
            r = paragraph.add_run(tok[1:-1])
            r.font.size = Pt(max(base_size_pt - 1.0, 8.5))
            r.font.color.rgb = RGBColor(0x8B, 0x1E, 0x3F)
            _set_run_fonts(r, "Consolas", "SimSun")
        elif tok.startswith("*") and tok.endswith("*"):
            r = paragraph.add_run(tok[1:-1])
            r.italic = True
            r.font.size = Pt(base_size_pt)
            _set_run_fonts(r, "Calibri", "SimSun")
        pos = match.end()
    if pos < len(text):
        r = paragraph.add_run(text[pos:])
        r.font.size = Pt(base_size_pt)
        _set_run_fonts(r, "Calibri", "SimSun")


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tc_pr.append(shd)


def _set_table_borders(table: Any) -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="4A607A"/>'
        '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1B365D"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="D0D7DE"/>'
        '<w:left w:val="none"/>'
        '<w:right w:val="none"/>'
        '<w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)


def _add_markdown_table(doc: Document, table_lines: list[str]) -> None:
    rows_cells: list[list[str]] = []
    for idx, raw_line in enumerate(table_lines):
        stripped = raw_line.strip().strip("|")
        cells = [c.strip() for c in stripped.split("|")]
        # Skip separator line like | --- | :---: |
        if idx == 1 and all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
            continue
        rows_cells.append(cells)

    if not rows_cells:
        return

    n_cols = max(len(r) for r in rows_cells)
    table = doc.add_table(rows=len(rows_cells), cols=n_cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(table)

    for r_idx, row_vals in enumerate(rows_cells):
        row = table.rows[r_idx]
        for c_idx in range(n_cols):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = row.cells[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            if r_idx == 0:
                _set_cell_shading(cell, "1B365D")
                run = p.add_run(val)
                run.bold = True
                run.font.size = Pt(9.5)
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                _set_run_fonts(run, "Calibri", "Microsoft YaHei")
            else:
                if r_idx % 2 == 0:
                    _set_cell_shading(cell, "F4F7FA")
                _add_formatted_runs(p, val, base_size_pt=9.5)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


def _embed_figure(
    doc: Document,
    fig_spec: str,
    caption: str,
    figures_dir: Path,
    repo_root: Path,
    missing_figures: list[str],
) -> None:
    """Embed an existing 300 DPI PNG image or emit an explicit placeholder."""
    candidates = [
        Path(fig_spec),
        repo_root / fig_spec,
        figures_dir / Path(fig_spec).name,
        figures_dir / fig_spec,
    ]
    resolved: Path | None = None
    for cand in candidates:
        if cand.is_file():
            resolved = cand
            break

    if resolved is not None:
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(6)
        p_img.paragraph_format.space_after = Pt(2)
        p_img.add_run().add_picture(str(resolved), width=Inches(5.8))
    else:
        missing_figures.append(fig_spec)
        p_ph = doc.add_paragraph()
        p_ph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p_ph.add_run(f"〔待回填图片：{fig_spec}〕")
        run.bold = True
        run.font.color.rgb = RGBColor(0xB0, 0x00, 0x20)
        _set_run_fonts(run, "Calibri", "SimSun")

    if caption:
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(2)
        p_cap.paragraph_format.space_after = Pt(8)
        run = p_cap.add_run(caption)
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
        _set_run_fonts(run, "Calibri", "Microsoft YaHei")


def render_markdown_to_docx(
    md_text: str,
    out_path: Path,
    figures_dir: Path,
    repo_root: Path,
    draft_banner: bool = False,
) -> list[str]:
    """Render processed Markdown text to a styled Word document.

    Returns a list of missing figure specs encountered during rendering.
    """
    doc = Document()
    _configure_document_styles(doc)
    missing_figures: list[str] = []

    if draft_banner:
        p_banner = doc.add_paragraph()
        p_banner.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p_banner.add_run(
            "[草稿/待队友合稿] 本文件包含未回填实测数据或待合稿章节，严禁作为 D10 终稿提交！"
        )
        run.bold = True
        run.font.size = Pt(11)
        run.font.color.rgb = RGBColor(0xB0, 0x00, 0x20)
        _set_run_fonts(run, "Calibri", "Microsoft YaHei")

    lines = md_text.splitlines()
    idx = 0
    in_code_block = False
    code_lines: list[str] = []

    while idx < len(lines):
        line = lines[idx]

        # Fenced code block
        if line.strip().startswith("```"):
            if not in_code_block:
                in_code_block = True
                code_lines = []
            else:
                in_code_block = False
                p_code = doc.add_paragraph()
                p_code.paragraph_format.left_indent = Inches(0.25)
                p_code.paragraph_format.space_before = Pt(3)
                p_code.paragraph_format.space_after = Pt(5)
                run = p_code.add_run("\n".join(code_lines))
                run.font.size = Pt(8.5)
                _set_run_fonts(run, "Consolas", "SimSun")
            idx += 1
            continue

        if in_code_block:
            code_lines.append(line)
            idx += 1
            continue

        stripped = line.strip()
        if not stripped:
            idx += 1
            continue

        # Markdown table block
        if stripped.startswith("|") and "|" in stripped[1:]:
            table_lines: list[str] = []
            while idx < len(lines) and lines[idx].strip().startswith("|"):
                table_lines.append(lines[idx])
                idx += 1
            _add_markdown_table(doc, table_lines)
            continue

        # Headings
        h_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if h_match:
            level = min(len(h_match.group(1)), 4)
            heading_text = h_match.group(2).strip()
            p = doc.add_heading(level=level)
            r = p.add_run(heading_text)
            _set_run_fonts(r, "Calibri", "Microsoft YaHei")
            idx += 1
            continue

        # Figure token {{FIG:path|caption}}
        fig_match = RE_FIG_TOKEN.fullmatch(stripped)
        if fig_match:
            _embed_figure(
                doc,
                fig_match.group(1).strip(),
                (fig_match.group(2) or "").strip(),
                figures_dir,
                repo_root,
                missing_figures,
            )
            idx += 1
            continue

        # Standard Markdown image ![caption](path)
        img_match = RE_MD_IMAGE.match(stripped)
        if img_match:
            _embed_figure(
                doc,
                img_match.group(2).strip(),
                img_match.group(1).strip(),
                figures_dir,
                repo_root,
                missing_figures,
            )
            idx += 1
            continue

        # Blockquote
        if stripped.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.3)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(4)
            _add_formatted_runs(p, stripped[2:].strip(), base_size_pt=10.0)
            idx += 1
            continue

        # Bullet list item
        if re.match(r"^[-*]\s+", stripped):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            _add_formatted_runs(p, re.sub(r"^[-*]\s+", "", stripped))
            idx += 1
            continue

        # Ordered list item
        if re.match(r"^\d+\.\s+", stripped):
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            _add_formatted_runs(p, re.sub(r"^\d+\.\s+", "", stripped))
            idx += 1
            continue

        # Regular paragraph
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.25
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        _add_formatted_runs(p, stripped)
        idx += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return missing_figures


# ---------------------------------------------------------------------------
# D10 DOCX Auditor (paragraphs + nested tables + headers/footers)
# ---------------------------------------------------------------------------

def _iter_table_cells_text(table: Any, prefix: str) -> Iterable[tuple[str, str]]:
    for r_idx, row in enumerate(table.rows):
        for c_idx, cell in enumerate(row.cells):
            loc = f"{prefix} Row {r_idx + 1} Col {c_idx + 1}"
            for p_idx, para in enumerate(cell.paragraphs):
                if para.text:
                    yield f"{loc} Para {p_idx + 1}", para.text
            for nt_idx, nested in enumerate(cell.tables):
                yield from _iter_table_cells_text(nested, f"{loc} NestedTable {nt_idx + 1}")


def audit_docx(docx_path: Path) -> list[str]:
    """Scan every paragraph, table cell, header, and footer of a .docx for D10 blockers."""
    if not docx_path.is_file():
        return [f"DOCX file not found: {docx_path}"]

    doc = Document(str(docx_path))
    findings: list[str] = []

    def _scan_text(location: str, text: str) -> None:
        for rule_name, pattern in AUDIT_FORBIDDEN_PATTERNS:
            for match in pattern.finditer(text):
                start = max(0, match.start() - 16)
                end = min(len(text), match.end() + 24)
                snippet = text[start:end].replace("\n", " ")
                findings.append(f"[{rule_name}] {location}: ...{snippet}...")

    for p_idx, para in enumerate(doc.paragraphs, start=1):
        if para.text:
            _scan_text(f"Paragraph #{p_idx}", para.text)

    for t_idx, table in enumerate(doc.tables, start=1):
        for loc, text in _iter_table_cells_text(table, f"Table #{t_idx}"):
            _scan_text(loc, text)

    for s_idx, section in enumerate(doc.sections, start=1):
        for h_idx, para in enumerate(section.header.paragraphs, start=1):
            if para.text:
                _scan_text(f"Section #{s_idx} Header Para #{h_idx}", para.text)
        for ht_idx, table in enumerate(section.header.tables, start=1):
            for loc, text in _iter_table_cells_text(table, f"Section #{s_idx} Header Table #{ht_idx}"):
                _scan_text(loc, text)
        for f_idx, para in enumerate(section.footer.paragraphs, start=1):
            if para.text:
                _scan_text(f"Section #{s_idx} Footer Para #{f_idx}", para.text)
        for ft_idx, table in enumerate(section.footer.tables, start=1):
            for loc, text in _iter_table_cells_text(table, f"Section #{s_idx} Footer Table #{ft_idx}"):
                _scan_text(loc, text)

    return findings


# ---------------------------------------------------------------------------
# High-level assembler orchestrator & CLI entrypoint
# ---------------------------------------------------------------------------

def assemble_docx(
    drafts_dir: Path,
    logs_dir: Path,
    outputs_dir: Path,
    figures_dir: Path,
    out_path: Path,
    repo_root: Path,
    config_path: Path | None = None,
    meta_path: Path | None = None,
    allow_draft: bool = False,
) -> int:
    """Orchestrate data verification, markdown assembly, token binding, and release gating."""
    expected_counts: list[int] | None = None
    if meta_path is not None:
        try:
            expected_counts = load_expected_test_counts(meta_path, load_class_names(config_path))
        except Exception as exc:
            print(f"[ERROR] Failed to read --meta {meta_path}: {exc}", file=sys.stderr)
            return 2

    verified = load_and_verify_outputs(
        outputs_dir=outputs_dir,
        expected_test_counts=expected_counts,
        config_path=config_path,
    )

    raw_md, missing_sections = collect_ordered_markdown(drafts_dir, logs_dir)
    bound_md, unbound_tokens = substitute_bindings(raw_md, verified.bindings)

    # Hard release gate check BEFORE writing final release .docx
    gate_failures: list[str] = []
    if not allow_draft:
        if verified.errors:
            gate_failures.extend(f"Data verification: {e}" for e in verified.errors)
        if missing_sections:
            gate_failures.extend(f"Missing section/log: {s}" for s in missing_sections)
        if unbound_tokens:
            gate_failures.append(f"Unbound data tokens: {', '.join(unbound_tokens)}")
        for rule_name, pattern in AUDIT_FORBIDDEN_PATTERNS:
            # {{FIG:...}} directives are converted to embedded images during render_markdown_to_docx();
            # their file existence is validated explicitly below, and post-write audit_docx() ensures
            # zero raw {{FIG:...}} text leaks into the final .docx.
            if "{{FIG:" in rule_name:
                continue
            if pattern.search(bound_md):
                gate_failures.append(f"Residual forbidden text ({rule_name}) found in assembled draft")

        # Check all referenced figures exist before release (both {{FIG:...}} and Markdown ![...](...))
        referenced_figs: list[str] = [m.group(1).strip() for m in RE_FIG_TOKEN.finditer(bound_md)]
        referenced_figs.extend(m.group(2).strip() for m in RE_MD_IMAGE.finditer(bound_md))
        for fig_spec in referenced_figs:
            if not any(
                p.is_file()
                for p in (
                    Path(fig_spec),
                    repo_root / fig_spec,
                    figures_dir / Path(fig_spec).name,
                    figures_dir / fig_spec,
                )
            ):
                gate_failures.append(f"Missing referenced figure: {fig_spec}")

        if gate_failures:
            print("[RELEASE GATE BLOCKED] Refusing to write final release .docx:", file=sys.stderr)
            for item in gate_failures:
                print(f"  - {item}", file=sys.stderr)
            print(
                "Hint: supply real outputs/ and complete teammate drafts, "
                "or pass --allow-draft to build a labeled draft preview.",
                file=sys.stderr,
            )
            return 1

    missing_figs = render_markdown_to_docx(
        md_text=bound_md,
        out_path=out_path,
        figures_dir=figures_dir,
        repo_root=repo_root,
        draft_banner=allow_draft,
    )

    # Final self-audit on release build
    if not allow_draft:
        post_findings = audit_docx(out_path)
        if post_findings:
            out_path.unlink(missing_ok=True)
            print("[RELEASE GATE BLOCKED] Post-write D10 audit failed:", file=sys.stderr)
            for f in post_findings:
                print(f"  - {f}", file=sys.stderr)
            return 1

    mode_label = "DRAFT" if allow_draft else "RELEASE"
    print(f"[OK] Assembled {mode_label} report: {out_path}")
    if allow_draft:
        print(
            f"     Summary: missing_sections={len(missing_sections)}, "
            f"unbound_tokens={len(unbound_tokens)}, missing_figures={len(missing_figs)}, "
            f"data_errors={len(verified.errors)}"
        )
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Rose Leaf Disease Detection System (Plan 3 v2.0) - "
            "Automated Word (.docx) Report Assembler & D10 Quality Auditor"
        )
    )
    parser.add_argument(
        "--drafts-dir",
        type=Path,
        default=Path("docs/report_drafts"),
        help="Directory containing team Markdown report sections (default: docs/report_drafts)",
    )
    parser.add_argument(
        "--logs-dir",
        type=Path,
        default=Path("docs/process_logs"),
        help="Directory containing independent P1/P2 logs (default: docs/process_logs)",
    )
    parser.add_argument(
        "--outputs-dir",
        type=Path,
        default=Path("outputs"),
        help="Directory containing real cm_*.csv, bench.json, select_k.csv (default: outputs)",
    )
    parser.add_argument(
        "--figures-dir",
        type=Path,
        default=Path("outputs/figures"),
        help="Directory containing 300 DPI PNG figures (default: outputs/figures)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/default.json"),
        help="Project config JSON defining canonical 5 classes (default: configs/default.json)",
    )
    parser.add_argument(
        "--meta",
        type=Path,
        default=None,
        help="Optional samples_meta.csv for exact per-class test split count reconciliation",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("outputs/Rose_Leaf_Disease_Report_Plan3.docx"),
        help="Output .docx path when assembling (default: outputs/Rose_Leaf_Disease_Report_Plan3.docx)",
    )
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow assembling a clearly watermarked [草稿/待队友合稿] .docx with unresolved placeholders",
    )
    parser.add_argument(
        "--audit-docx",
        type=Path,
        default=None,
        help="D10 Audit Mode: scan every paragraph/table/header/footer of a .docx for forbidden markers",
    )
    parser.add_argument(
        "--audit-data",
        action="store_true",
        help="D10 Audit Mode: verify mathematical reconciliation of outputs/ confusion matrices and bench.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = REPO_ROOT if (REPO_ROOT / "configs").is_dir() else Path.cwd()

    # Audit-only mode if --audit-docx or --audit-data is provided
    if args.audit_docx is not None or args.audit_data:
        exit_code = 0
        if args.audit_docx is not None:
            findings = audit_docx(args.audit_docx)
            if findings:
                print(
                    f"[AUDIT FAIL] {args.audit_docx}: {len(findings)} D10 blocker(s) found:",
                    file=sys.stderr,
                )
                for item in findings:
                    print(f"  - {item}", file=sys.stderr)
                exit_code = 1
            else:
                print(f"[AUDIT PASS] {args.audit_docx}: 0 placeholders, 0 Plan 1/2 leftovers, 0 unbound tokens.")

        if args.audit_data:
            expected_counts: list[int] | None = None
            if args.meta is not None:
                try:
                    expected_counts = load_expected_test_counts(
                        args.meta, load_class_names(args.config)
                    )
                except Exception as exc:
                    print(f"[AUDIT FAIL] --meta {args.meta}: {exc}", file=sys.stderr)
                    return 1
            verified = load_and_verify_outputs(
                outputs_dir=args.outputs_dir,
                expected_test_counts=expected_counts,
                config_path=args.config,
            )
            if verified.errors:
                print(
                    f"[AUDIT FAIL] Data reconciliation failed ({len(verified.errors)} error(s)):",
                    file=sys.stderr,
                )
                for err in verified.errors:
                    print(f"  - {err}", file=sys.stderr)
                exit_code = 1
            else:
                trad_acc = verified.bindings.get("trad_accuracy_pct", "N/A")
                deep_acc = verified.bindings.get("deep_accuracy_pct", "N/A")
                print(
                    f"[AUDIT PASS] Data reconciled in {args.outputs_dir}: "
                    f"trad_acc={trad_acc}, deep_acc={deep_acc}, "
                    f"n_test={verified.bindings.get('deep_total', 'N/A')}"
                )
        return exit_code

    # Default: assemble mode
    return assemble_docx(
        drafts_dir=args.drafts_dir,
        logs_dir=args.logs_dir,
        outputs_dir=args.outputs_dir,
        figures_dir=args.figures_dir,
        out_path=args.out,
        repo_root=repo_root,
        config_path=args.config,
        meta_path=args.meta,
        allow_draft=args.allow_draft,
    )


if __name__ == "__main__":
    raise SystemExit(main())
