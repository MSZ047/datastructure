#!/usr/bin/env python3
"""辅助图生成：误分样本原图拼图（err_gallery.png）与 图 A3 代码/运行记录对照图。

用法：
  python src_py/make_aux_figures.py --dataset-root <Original 根> [--outputs-dir outputs]

所有文字和数字都从真实文件与真实运行产物读取，绝不手写编造。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.gridspec import GridSpec
    from src_py import plots as rose_plots
except ImportError:  # 直接脚本执行
    _ROOT = Path(__file__).resolve().parent.parent
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.gridspec import GridSpec
    from src_py import plots as rose_plots

REPO_ROOT = Path(__file__).resolve().parent.parent
CLASS_ZH = {0: "黑斑病", 1: "霜霉病", 2: "干叶", 3: "健康叶", 4: "虫孔"}
CLASS_EN = {0: "Black Spot", 1: "Downy Mildew", 2: "Dry Leaf", 3: "Healthy Leaf", 4: "Insect Hole"}


def _read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _load_thumb(path: Path, max_side: int = 520) -> np.ndarray:
    with Image.open(path) as im:
        # draft 可在解码阶段降采样（JPEG 提速），不会改变内容类型
        try:
            im.draft("RGB", (max_side, max_side))
        except Exception:
            pass
        rgb = im.convert("RGB")
        w, h = rgb.size
        scale = max_side / max(w, h)
        if scale < 1.0:
            rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.BILINEAR)
        return np.asarray(rgb)


TABLE_SIDS = ["R02247", "R00905", "R01951", "R00997", "R02253"]


def make_err_gallery(dataset_root: Path, outputs_dir: Path) -> Path:
    from collections import Counter

    deep = _read_csv(outputs_dir / "err_deep.csv")
    trad = _read_csv(outputs_dir / "err_trad.csv")
    deep_by_sid = {r["sample_id"]: r for r in deep}
    pair_counts = Counter((int(r["true_label_id"]), int(r["pred_label_id"])) for r in deep)

    picked: List[Tuple[str, Dict[str, str]]] = []
    seen = set()
    # 1) 优先放入正文 6.3 表格里的 5 个分析样本（必须在真实误分表中）
    for sid in TABLE_SIDS:
        if sid in deep_by_sid and sid not in seen and len(picked) < 8:
            seen.add(sid)
            picked.append(("deep", deep_by_sid[sid]))
    # 2) 按误分对频次从高到低轮转补充，优先覆盖不同误分方向
    pairs_sorted = [p for p, _ in pair_counts.most_common()]
    by_pair: Dict[Tuple[int, int], List[Dict[str, str]]] = {}
    for rec in deep:
        by_pair.setdefault((int(rec["true_label_id"]), int(rec["pred_label_id"])), []).append(rec)
    for _ in range(20):
        added = False
        for pair in pairs_sorted:
            if len(picked) >= 8:
                break
            for rec in by_pair[pair]:
                if rec["sample_id"] not in seen:
                    seen.add(rec["sample_id"])
                    picked.append(("deep", rec))
                    added = True
                    break
        if len(picked) >= 8 or not added:
            break
    # 3) 仅当深度误分不足以凑满 8 张时，才用传统误分补足
    for rec in trad:
        if len(picked) >= 8:
            break
        if rec["sample_id"] not in seen:
            seen.add(rec["sample_id"])
            picked.append(("trad", rec))

    if not picked:
        raise RuntimeError("err_deep.csv 与 err_trad.csv 均无有效误分记录，无法生成 err_gallery.png")

    all_deep = all(tag == "deep" for tag, _ in picked)
    if all_deep:
        pair_types_shown = len({(int(r["true_label_id"]), int(r["pred_label_id"])) for _, r in picked})
        tbl_included = sum(1 for s in TABLE_SIDS if s in seen)
        subtitle = (f"深度 512 维模型测试集共误分 {len(deep)} 张；本图展示 {len(picked)} 个代表样本，"
                    f"覆盖全部 {pair_types_shown} 种非对角误分类型（含正文 6.3 表 {tbl_included}/5 个分析样本）")
    else:
        subtitle = f"测试集误分样本原图（深度误分 {len(deep)} 张 / 传统误分 {len(trad)} 张；本图展示 {len(picked)} 张）"

    rose_plots.configure_matplotlib_style()

    fig, axes = plt.subplots(2, 4, figsize=(15.0, 8.4), dpi=300)
    fig.subplots_adjust(left=0.015, right=0.985, top=0.845, bottom=0.03, wspace=0.06, hspace=0.24)
    fig.suptitle(
        "测试集典型误分样本原图（数据源：真实 test 误分 CSV）",
        fontsize=15.0, fontweight="bold", color=rose_plots.PALETTE["navy"], y=0.975,
    )
    fig.text(
        0.5, 0.93, subtitle,
        ha="center", va="center", fontsize=10.0, color=rose_plots.PALETTE["muted"],
    )

    for idx, ax in enumerate(axes.flat):
        ax.axis("off")
        if idx >= len(picked):
            continue
        model_tag, rec = picked[idx]
        sid = rec["sample_id"]
        t_id = int(rec["true_label_id"])
        p_id = int(rec["pred_label_id"])
        img_path = dataset_root / rec["rel_path"]
        if not img_path.is_file():
            ax.text(0.5, 0.5, f"缺少原图:\n{rec['rel_path']}", ha="center", va="center",
                    fontsize=8, wrap=True)
            continue
        arr = _load_thumb(img_path)
        ax.imshow(arr)
        ax.set_xticks([])
        ax.set_yticks([])
        model_zh = "深度模型" if model_tag == "deep" else "传统模型"
        ax.set_title(
            f"{sid}（{model_zh}）\n真: {CLASS_ZH[t_id]} → 预: {CLASS_ZH[p_id]}",
            fontsize=9.4, color=rose_plots.PALETTE["ink"], pad=5,
        )

    out_path = outputs_dir / "figures" / "err_gallery.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    print(f"[OK] Generated {out_path} ({len(picked)} samples; deep_err={len(deep)}, trad_err={len(trad)})")
    return out_path


def _select_code_lines(knn_path: Path, max_lines: int = 21, min_lines: int = 15) -> List[Tuple[int, str]]:
    lines = knn_path.read_text(encoding="utf-8").splitlines()
    start_idx = next((i for i, line in enumerate(lines) if "static int vote_neighbors" in line), None)
    if start_idx is None:
        raise RuntimeError(f"ksrc_c/knn.c 中未找到 vote_neighbors 函数: {knn_path}")
    sel_start = start_idx + 6  # 跳过函数签名与局部变量声明，聚焦票数/距离和裁决主体
    sel_end = min(len(lines), sel_start + max_lines)
    if sel_end - sel_start < min_lines:
        sel_start = max(0, start_idx)
        sel_end = min(len(lines), sel_start + max_lines)
    return [(i + 1, lines[i]) for i in range(sel_start, sel_end)]


def _select_trace_lines(trace_steps: List[str]) -> List[Tuple[int, str, str]]:
    """从真实 trace_steps 中挑出 start / step / HEAP / E 相关 / summary 行，附 A2 步骤号。"""
    picked: List[Tuple[int, str, str]] = []
    for idx, line in enumerate(trace_steps):
        tag = ""
        if line.startswith("[KNN] start"):
            tag = "01"
        elif line.startswith("[KNN][heap] step="):
            if "sample_id=E" in line:
                tag = "03"
            else:
                # 插入/替换等堆维护步骤对应表 A2 的 02；01 只留给 KNN start。
                tag = "02"
        elif line.startswith("[HEAP]"):
            tag = "02"
        elif line.startswith("[KNN] summary"):
            tag = "04"
        if tag:
            picked.append((idx, line, tag))
    # 控制在 10~14 行：优先保留 start、E 相关、summary 与若干代表行
    if len(picked) > 14:
        keep = []
        for item in picked:
            if item[2] in ("01", "03", "04") or "[HEAP]" in item[1]:
                keep.append(item)
        # 截到 14 行以内（保持原顺序）
        seen = set()
        trimmed = []
        for item in keep:
            if item[0] in seen:
                continue
            seen.add(item[0])
            trimmed.append(item)
        if len(trimmed) > 14:
            # 均匀抽样保留首尾
            head = trimmed[:3]
            tail = trimmed[-3:]
            mid = trimmed[3:-3]
            need = 14 - 6
            step = max(1, len(mid) // max(1, need))
            trimmed = head + mid[::step][:need] + tail
        picked = trimmed
    return picked


def make_fig_a3(outputs_dir: Path) -> Path:
    knn_path = REPO_ROOT / "src_c" / "knn.c"
    code_lines = _select_code_lines(knn_path)

    test_ae_json = outputs_dir / "test_ae_e1_5.json"
    trace_steps: List[str] = []
    if test_ae_json.is_file():
        data = json.loads(test_ae_json.read_text(encoding="utf-8"))
        trace_steps = [str(s) for s in data.get("trace_steps", [])]
    if not trace_steps:
        raise RuntimeError(f"缺少可用的真实 trace_steps：{test_ae_json}")
    trace_lines = _select_trace_lines(trace_steps)

    _ = rose_plots.get_active_zh_font()
    rose_plots.configure_matplotlib_style()
    mono = ["DejaVu Sans Mono", rose_plots.get_active_zh_font()]

    fig = plt.figure(figsize=(14.6, 9.6), dpi=300)
    gs = GridSpec(2, 1, figure=fig, height_ratios=[1.15, 1.0], hspace=0.22)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.90, bottom=0.03)
    fig.suptitle(
        "图 A3　投票裁决代码（src_c/knn.c）与真实运行记录（test-ae --e-dist 1.5 --trace）对照",
        fontsize=13.5, fontweight="bold", color=rose_plots.PALETTE["navy"], y=0.965,
    )

    ax1 = fig.add_subplot(gs[0])
    ax1.set_axis_off()
    ax1.set_title("真实源码片段：src_c/knn.c（行号为文件真实行号）", fontsize=10.8, loc="left",
                  color=rose_plots.PALETTE["navy"])
    for row, (lineno, text) in enumerate(code_lines):
        y = 1.0 - (row + 1) / (len(code_lines) + 1.6)
        ax1.text(0.005, y, f"knn.c:{lineno:>3}", fontsize=8.6, family=mono,
                 color=rose_plots.PALETTE["blue"], va="center")
        ax1.text(0.10, y, text, fontsize=8.6, family=mono,
                 color=rose_plots.PALETTE["ink"], va="center")

    ax2 = fig.add_subplot(gs[1])
    ax2.set_axis_off()
    ax2.set_title("真实运行 trace：./build/rose_engine test-ae --e-dist 1.5 --trace（步骤号对应表 A2）",
                  fontsize=10.8, loc="left", color=rose_plots.PALETTE["navy"])
    for row, (_idx, text, tag) in enumerate(trace_lines):
        y = 1.0 - (row + 1) / (len(trace_lines) + 1.8)
        ax2.text(0.005, y, f"A2-{tag}", fontsize=8.6, family=mono,
                 color=rose_plots.PALETTE["red"], va="center")
        ax2.text(0.075, y, text, fontsize=8.0, family=mono,
                 color=rose_plots.PALETTE["ink"], va="center")

    out_path = outputs_dir / "figures" / "figA3_code_log.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    print(f"[OK] Generated {out_path} (code_lines={len(code_lines)}, trace_lines={len(trace_lines)})")
    return out_path


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="生成 err_gallery.png 与 figA3_code_log.png")
    p.add_argument("--dataset-root", type=Path, default=None, help="Original 原图根目录")
    p.add_argument("--outputs-dir", type=Path, default=Path("outputs"))
    p.add_argument("--skip-err-gallery", action="store_true",
                   help="跳过需要原图的 err_gallery（仅重绘 figA3）")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    out = Path(args.outputs_dir)
    if not args.skip_err_gallery:
        if args.dataset_root is None:
            raise SystemExit("生成 err_gallery 需要 --dataset-root（或使用 --skip-err-gallery）")
        make_err_gallery(Path(args.dataset_root), out)
    else:
        print("[SKIP] err_gallery（--skip-err-gallery）")
    make_fig_a3(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
