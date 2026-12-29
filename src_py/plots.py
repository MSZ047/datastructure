#!/usr/bin/env python3
"""Publication-grade 300 DPI visualization & Experiment-1 flip-case utility.

Rose Leaf Disease Detection System (Plan 3 v2.0) — CHY Visualization Module.

Provides:
  - Cross-platform CJK font auto-configuration (Windows + WSL + Linux, zero tofu boxes)
  - 7 publication-grade 300 DPI figures matching docs/CONTRACTS_CHY.md schemas:
      * Fig 1: System architecture & dataflow diagram
      * Fig S1: HashTable separate-chaining collision before/after diagram
      * Fig S2: MaxHeap top-K replace & sift-down before/after diagram
      * Fig A1: KNN / MaxHeap flowchart with branching conditions (steps 01~04)
      * Fig 2: Experiment-2 benchmark median latency & operation count 2x2 comparison
      * Fig 3: Single-image online prediction composite demo figure
      * Dual 5x5 confusion matrix heatmap (Traditional 18-D vs ResNet18 512-D)
  - Experiment-1 flip-case analyzer (`find_flip_cases`)
  - CLI for individual figures, batch regeneration from real outputs, and clearly
    watermarked template preview generation (never writing synthetic previews to outputs/).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")

import matplotlib.font_manager as fm  # noqa: E402
import matplotlib.patches as patches  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

def _configure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 on Windows to avoid GBK UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        reconfig = getattr(stream, "reconfigure", None)
        if callable(reconfig):
            try:
                reconfig(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


# ---------------------------------------------------------------------------
# Class metadata (aligned with configs/default.json)
# ---------------------------------------------------------------------------

DEFAULT_CLASSES: List[Dict[str, Any]] = [
    {"id": 0, "en": "Black Spot", "zh": "黑斑病", "aliases": ["black spot", "black sport"]},
    {"id": 1, "en": "Downy Mildew", "zh": "霜霉病", "aliases": ["downy mildew"]},
    {"id": 2, "en": "Dry Leaf", "zh": "干叶", "aliases": ["dry leaf"]},
    {"id": 3, "en": "Healthy Leaf", "zh": "健康叶", "aliases": ["healthy leaf"]},
    {"id": 4, "en": "Insect Hole", "zh": "虫孔", "aliases": ["insect hole"]},
]

CLASS_ID_TO_ZH: Dict[int, str] = {c["id"]: c["zh"] for c in DEFAULT_CLASSES}
CLASS_ID_TO_EN: Dict[int, str] = {c["id"]: c["en"] for c in DEFAULT_CLASSES}
CLASS_EN_TO_ZH: Dict[str, str] = {}
for _cls in DEFAULT_CLASSES:
    CLASS_EN_TO_ZH[_cls["en"].lower()] = _cls["zh"]
    for _alias in _cls["aliases"]:
        CLASS_EN_TO_ZH[_alias.lower()] = _cls["zh"]

# ---------------------------------------------------------------------------
# Academic Color Palette (soft muted, high contrast, colorblind-friendly)
# ---------------------------------------------------------------------------

PALETTE = {
    "navy": "#1E3A5F",
    "blue": "#2B6CB0",
    "blue_light": "#EBF4FF",
    "teal": "#2C7A7B",
    "teal_light": "#E6FFFA",
    "coral": "#C85A32",
    "coral_light": "#FFF5F0",
    "red": "#C53030",
    "red_light": "#FFF5F5",
    "green": "#2F855A",
    "green_light": "#F0FFF4",
    "amber": "#B7791F",
    "amber_light": "#FFFBEB",
    "purple": "#6B46C1",
    "purple_light": "#FAF5FF",
    "ink": "#1A202C",
    "muted": "#4A5568",
    "subtle": "#718096",
    "border": "#CBD5E0",
    "bg_card": "#F8FAFC",
    "bg_panel": "#EDF2F7",
    "white": "#FFFFFF",
}

TEMPLATE_WATERMARK_TEXT = "模板预览 · 非实测数据 (TEMPLATE PREVIEW)"

# ---------------------------------------------------------------------------
# Cross-Platform Chinese Font Auto-Configuration
# ---------------------------------------------------------------------------

CANDIDATE_CJK_FONTS: List[str] = [
    # Windows native
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    # WSL Windows bridge
    "/mnt/c/Windows/Fonts/msyh.ttc",
    "/mnt/c/Windows/Fonts/simhei.ttf",
    "/mnt/c/Windows/Fonts/NotoSansSC-VF.ttf",
    # Linux native
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]

FALLBACK_FONT_FAMILIES: List[str] = [
    "Microsoft YaHei",
    "SimHei",
    "Droid Sans Fallback",
    "Noto Sans CJK SC",
    "WenQuanYi Zen Hei",
    "DejaVu Sans",
]

_ACTIVE_ZH_FONT: str = ""
_STYLE_CONFIGURED: bool = False


def configure_matplotlib_style() -> str:
    """Probe and register a real CJK font, and set publication 300 DPI rcParams.

    Returns the active CJK font family name selected.
    """
    global _ACTIVE_ZH_FONT, _STYLE_CONFIGURED

    chosen_family = ""
    chosen_path: Optional[Path] = None
    for font_path_str in CANDIDATE_CJK_FONTS:
        font_path = Path(font_path_str)
        if font_path.is_file():
            try:
                fm.fontManager.addfont(str(font_path))
                prop = fm.FontProperties(fname=str(font_path))
                family_name = prop.get_name()
                if family_name:
                    chosen_family = family_name
                    chosen_path = font_path
                    break
            except Exception:
                continue

    # Register sibling bold/light weights when available (e.g., msyhbd.ttc next to msyh.ttc)
    # so bold Chinese text renders with genuine bold glyphs and zero findfont warnings.
    if chosen_path is not None:
        stem_lower = chosen_path.stem.lower()
        sibling_names: List[str] = []
        if stem_lower == "msyh":
            sibling_names = ["msyhbd.ttc", "msyhl.ttc"]
        elif "notosanscjk-regular" in stem_lower:
            sibling_names = ["NotoSansCJK-Bold.ttc"]
        for sib in sibling_names:
            sib_path = chosen_path.parent / sib
            if sib_path.is_file():
                try:
                    fm.fontManager.addfont(str(sib_path))
                except Exception:
                    pass

    if not chosen_family:
        available = {f.name for f in fm.fontManager.ttflist}
        for fallback in FALLBACK_FONT_FAMILIES:
            if fallback in available:
                chosen_family = fallback
                break
    if not chosen_family:
        chosen_family = "DejaVu Sans"

    # Build deduplicated priority font list
    sans_list: List[str] = [chosen_family]
    for fam in FALLBACK_FONT_FAMILIES:
        if fam not in sans_list:
            sans_list.append(fam)

    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = sans_list
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 300
    plt.rcParams["savefig.dpi"] = 300
    plt.rcParams["figure.facecolor"] = "white"
    plt.rcParams["axes.facecolor"] = "white"
    plt.rcParams["axes.edgecolor"] = PALETTE["border"]
    plt.rcParams["axes.linewidth"] = 0.9
    plt.rcParams["axes.titlesize"] = 11.5
    plt.rcParams["axes.titleweight"] = "bold"
    plt.rcParams["axes.labelsize"] = 10.0
    plt.rcParams["xtick.labelsize"] = 9.0
    plt.rcParams["ytick.labelsize"] = 9.0
    plt.rcParams["legend.fontsize"] = 8.8
    plt.rcParams["grid.color"] = "#E2E8F0"
    plt.rcParams["grid.linestyle"] = "--"
    plt.rcParams["grid.linewidth"] = 0.7

    _ACTIVE_ZH_FONT = chosen_family
    _STYLE_CONFIGURED = True
    return chosen_family


def get_active_zh_font() -> str:
    """Return the active CJK font family name (auto-configuring if needed)."""
    if not _STYLE_CONFIGURED:
        configure_matplotlib_style()
    return _ACTIVE_ZH_FONT


def _ensure_style() -> None:
    if not _STYLE_CONFIGURED:
        configure_matplotlib_style()


# ---------------------------------------------------------------------------
# Shared Drawing & I/O Helpers
# ---------------------------------------------------------------------------


def _add_watermark(fig: plt.Figure, watermark: Optional[str]) -> None:
    """Overlay a visible translucent diagonal watermark when explicitly requested."""
    if not watermark:
        return
    fig.text(
        0.50,
        0.50,
        watermark,
        fontsize=24,
        fontweight="bold",
        color="#B91C1C",
        alpha=0.17,
        ha="center",
        va="center",
        rotation=24,
        zorder=999,
        transform=fig.transFigure,
    )
    fig.text(
        0.985,
        0.985,
        watermark,
        fontsize=8.5,
        fontweight="bold",
        color="#991B1B",
        alpha=0.88,
        ha="right",
        va="top",
        zorder=1000,
        transform=fig.transFigure,
        bbox=dict(
            boxstyle="round,pad=0.28",
            facecolor="#FEE2E2",
            edgecolor="#DC2626",
            linewidth=0.9,
        ),
    )


def _save_figure(fig: plt.Figure, out_path: str | Path, watermark: Optional[str] = None) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    _add_watermark(fig, watermark)
    fig.savefig(
        str(out),
        dpi=300,
        bbox_inches="tight",
        pad_inches=0.18,
        facecolor="white",
    )
    plt.close(fig)
    return out


def _draw_box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    facecolor: str = PALETTE["bg_card"],
    edgecolor: str = PALETTE["navy"],
    title_color: str = PALETTE["ink"],
    subtitle_color: str = PALETTE["muted"],
    lw: float = 1.3,
    ls: str = "-",
    rounding: float = 0.6,
    title_size: float = 9.2,
    subtitle_size: float = 7.7,
    zorder: int = 3,
) -> None:
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle=f"round,pad=0.15,rounding_size={rounding}",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=lw,
        linestyle=ls,
        zorder=zorder,
    )
    ax.add_patch(box)
    cx = x + w / 2.0
    cy = y + h / 2.0
    if subtitle:
        ax.text(
            cx,
            y + h * 0.66,
            title,
            ha="center",
            va="center",
            fontsize=title_size,
            fontweight="bold",
            color=title_color,
            zorder=zorder + 1,
        )
        ax.text(
            cx,
            y + h * 0.28,
            subtitle,
            ha="center",
            va="center",
            fontsize=subtitle_size,
            color=subtitle_color,
            linespacing=1.28,
            zorder=zorder + 1,
        )
    else:
        ax.text(
            cx,
            cy,
            title,
            ha="center",
            va="center",
            fontsize=title_size,
            fontweight="bold",
            color=title_color,
            linespacing=1.25,
            zorder=zorder + 1,
        )


def _draw_arrow(
    ax: plt.Axes,
    start: Tuple[float, float],
    end: Tuple[float, float],
    color: str = PALETTE["navy"],
    lw: float = 1.4,
    ls: str = "-",
    rad: float = 0.0,
    mutation_scale: float = 12.0,
    zorder: int = 4,
) -> None:
    conn = f"arc3,rad={rad}" if abs(rad) > 1e-6 else "arc3,rad=0.0"
    arrow = FancyArrowPatch(
        start,
        end,
        arrowstyle="-|>",
        connectionstyle=conn,
        color=color,
        linewidth=lw,
        linestyle=ls,
        mutation_scale=mutation_scale,
        zorder=zorder,
    )
    ax.add_patch(arrow)


def _draw_diamond(
    ax: plt.Axes,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    text: str,
    facecolor: str = PALETTE["amber_light"],
    edgecolor: str = PALETTE["amber"],
    fontsize: float = 8.8,
    zorder: int = 3,
) -> None:
    pts = [
        (cx, cy + half_h),
        (cx + half_w, cy),
        (cx, cy - half_h),
        (cx - half_w, cy),
    ]
    poly = Polygon(
        pts,
        closed=True,
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=1.5,
        zorder=zorder,
    )
    ax.add_patch(poly)
    ax.text(
        cx,
        cy,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color=PALETTE["ink"],
        linespacing=1.25,
        zorder=zorder + 1,
    )


def _label_zh_from_id(label_id: int) -> str:
    return CLASS_ID_TO_ZH.get(int(label_id), f"类别{label_id}")


def _label_zh_from_en(label_en: str) -> str:
    key = label_en.strip().lower()
    return CLASS_EN_TO_ZH.get(key, label_en.strip())


def _format_bytes(n_bytes: int) -> str:
    if n_bytes >= 1024 * 1024:
        return f"{n_bytes / (1024 * 1024):.2f} MB"
    if n_bytes >= 1024:
        return f"{n_bytes / 1024:.1f} KB"
    return f"{n_bytes} B"


# ---------------------------------------------------------------------------
# Figure 1: System Architecture & Dataflow Diagram
# ---------------------------------------------------------------------------


def plot_fig1_system_architecture(out_path: str | Path) -> Path:
    """Plot Fig 1: System overall architecture & offline/online dataflow."""
    _ensure_style()
    fig, ax = plt.subplots(figsize=(15.0, 9.0), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 64)
    ax.axis("off")

    # Main Title Banner
    ax.text(
        50,
        62.4,
        "图 1：玫瑰叶部病害智能识别系统总体架构与数据流图",
        ha="center",
        va="center",
        fontsize=15.0,
        fontweight="bold",
        color=PALETTE["navy"],
    )
    ax.text(
        50,
        59.8,
        "离线特征工程 (Python) 与 在线预测算法引擎 (纯 C11 rose_engine) 严格解耦 · 全链路零数据泄漏隔离",
        ha="center",
        va="center",
        fontsize=9.6,
        color=PALETTE["muted"],
    )

    # Background Zones
    left_zone = FancyBboxPatch(
        (1.4, 2.2),
        43.4,
        54.0,
        boxstyle="round,pad=0.2,rounding_size=1.0",
        facecolor="#F8FAFC",
        edgecolor="#CBD5E0",
        linewidth=1.1,
        zorder=1,
    )
    right_zone = FancyBboxPatch(
        (48.2, 2.2),
        50.4,
        54.0,
        boxstyle="round,pad=0.2,rounding_size=1.0",
        facecolor="#F7FAFC",
        edgecolor="#CBD5E0",
        linewidth=1.1,
        zorder=1,
    )
    ax.add_patch(left_zone)
    ax.add_patch(right_zone)

    # Central Dashed Divider
    ax.plot(
        [46.5, 46.5],
        [2.0, 56.5],
        linestyle="--",
        linewidth=2.0,
        color=PALETTE["amber"],
        zorder=2,
    )
    ax.text(
        46.5,
        56.6,
        "离线 / 在线解耦边界",
        ha="center",
        va="bottom",
        fontsize=8.1,
        fontweight="bold",
        color=PALETTE["amber"],
        bbox=dict(boxstyle="round,pad=0.22", facecolor=PALETTE["amber_light"], edgecolor=PALETTE["amber"], lw=0.9),
        zorder=5,
    )

    # Zone Header Pills
    _draw_box(
        ax,
        3.2,
        52.4,
        39.8,
        3.1,
        "离线特征工程阶段 (Python)",
        facecolor=PALETTE["navy"],
        edgecolor=PALETTE["navy"],
        title_color="white",
        title_size=10.2,
        rounding=0.5,
        zorder=3,
    )
    _draw_box(
        ax,
        50.0,
        52.4,
        46.8,
        3.1,
        "在线预测与算法引擎阶段 (纯 C11 rose_engine)",
        facecolor=PALETTE["blue"],
        edgecolor=PALETTE["blue"],
        title_color="white",
        title_size=10.2,
        rounding=0.5,
        zorder=3,
    )

    # ================= LEFT ZONE (OFFLINE PYTHON) =================
    # Stage 1: Original Dataset
    _draw_box(
        ax,
        3.6,
        45.2,
        39.0,
        5.2,
        "Original Dataset 原始玫瑰叶片图像 (2,458 张)",
        "5 类病害：黑斑病 · 霜霉病 · 干叶 · 健康叶 · 虫孔",
        facecolor=PALETTE["white"],
        edgecolor=PALETTE["navy"],
        lw=1.3,
    )

    # Stage 2: Cleaning & Label Normalization
    _draw_box(
        ax,
        3.6,
        38.2,
        39.0,
        5.2,
        "数据清洗、去重与标签归一化",
        "图像损坏校验 · 重复样本去重 · \"Black Sport\" -> \"Black Spot\" 拼写修正",
        facecolor=PALETTE["white"],
        edgecolor=PALETTE["navy"],
        lw=1.3,
    )

    # Stage 3: Stratified Split + Zero-Leakage Wall
    split_outer = FancyBboxPatch(
        (3.4, 28.0),
        39.4,
        8.4,
        boxstyle="round,pad=0.15,rounding_size=0.7",
        facecolor=PALETTE["red_light"],
        edgecolor=PALETTE["red"],
        linewidth=1.5,
        linestyle="-",
        zorder=3,
    )
    ax.add_patch(split_outer)
    ax.text(
        23.1,
        34.5,
        "7 : 1 : 2 分层随机划分 (Train / Val / Test, seed = 42)",
        ha="center",
        va="center",
        fontsize=9.2,
        fontweight="bold",
        color=PALETTE["ink"],
        zorder=4,
    )
    ax.text(
        23.1,
        31.9,
        "Train (70%) 仅用于建库与参数拟合 ｜ Val (10%) 选 K ｜ Test (20%) 最终评测",
        ha="center",
        va="center",
        fontsize=7.6,
        color=PALETTE["muted"],
        zorder=4,
    )
    ax.text(
        23.1,
        29.4,
        "零泄漏隔离墙：严禁图像路径 / 文件名 / 真实标签进入特征计算与预测逻辑",
        ha="center",
        va="center",
        fontsize=7.7,
        fontweight="bold",
        color=PALETTE["red"],
        bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor=PALETTE["red"], lw=0.8),
        zorder=5,
    )

    # Stage 4: Dual Feature Extractors
    _draw_box(
        ax,
        3.6,
        19.0,
        18.6,
        6.8,
        "传统手工特征 (18 维)",
        "extract_trad.py\nRGB/HSV · Sobel/Laplacian\n暗斑比例 · 过绿指数 ExG",
        facecolor=PALETTE["coral_light"],
        edgecolor=PALETTE["coral"],
        title_color=PALETTE["coral"],
        lw=1.4,
        title_size=8.9,
        subtitle_size=7.4,
    )
    _draw_box(
        ax,
        24.0,
        19.0,
        18.6,
        6.8,
        "深度语义特征 (512 维)",
        "ResNet18 (去除 fc 分类层)\nImageNet 预训练视觉表征\n全局平均池化 512 维向量",
        facecolor=PALETTE["blue_light"],
        edgecolor=PALETTE["blue"],
        title_color=PALETTE["blue"],
        lw=1.4,
        title_size=8.9,
        subtitle_size=7.4,
    )

    # Stage 5: Train-only Normalization
    _draw_box(
        ax,
        3.6,
        11.6,
        39.0,
        5.2,
        "仅训练集 Fit 标准化 (Z-Score Normalization)",
        "mean / std 严格仅在 Train 子集拟合 -> norm_stats.json；Val / Test 严格复用",
        facecolor=PALETTE["amber_light"],
        edgecolor=PALETTE["amber"],
        lw=1.35,
    )

    # Stage 6: Binary Cache & Metadata
    _draw_box(
        ax,
        3.6,
        3.8,
        39.0,
        5.6,
        "二进制特征缓存与元数据导出",
        "RFEAT001 (.bin 小端 float32 矩阵)  +  samples_meta.csv (sample_id / split / label)",
        facecolor=PALETTE["green_light"],
        edgecolor=PALETTE["green"],
        title_color=PALETTE["green"],
        lw=1.5,
    )

    # Left Zone Arrows
    _draw_arrow(ax, (23.1, 45.1), (23.1, 43.6))
    _draw_arrow(ax, (23.1, 38.1), (23.1, 36.6))
    _draw_arrow(ax, (13.0, 27.9), (13.0, 26.0), color=PALETTE["coral"])
    _draw_arrow(ax, (33.3, 27.9), (33.3, 26.0), color=PALETTE["blue"])
    _draw_arrow(ax, (13.0, 18.9), (13.0, 17.0), color=PALETTE["coral"])
    _draw_arrow(ax, (33.3, 18.9), (33.3, 17.0), color=PALETTE["blue"])
    _draw_arrow(ax, (23.1, 11.5), (23.1, 9.6), color=PALETTE["green"])

    # ================= RIGHT ZONE (ONLINE C11 ENGINE) =================
    # Top Entry: Online Demo CLI
    _draw_box(
        ax,
        50.4,
        44.2,
        46.0,
        6.2,
        "在线单图推理入口 (demo_cli.py)",
        "输入单张待检玫瑰叶图 -> 调用同一提取器 + norm_stats.json -> 写入临时 query.bin -> 调度 rose_engine",
        facecolor=PALETTE["white"],
        edgecolor=PALETTE["blue"],
        title_color=PALETTE["blue"],
        lw=1.4,
    )

    # Core C11 Engine Container
    engine_box = FancyBboxPatch(
        (50.2, 16.5),
        46.4,
        25.0,
        boxstyle="round,pad=0.2,rounding_size=0.9",
        facecolor=PALETTE["white"],
        edgecolor=PALETTE["navy"],
        linewidth=1.8,
        zorder=2,
    )
    ax.add_patch(engine_box)
    ax.text(
        73.4,
        39.9,
        "核心 C11 算法与数据结构引擎 (rose_engine · -std=c11 零第三方依赖)",
        ha="center",
        va="center",
        fontsize=9.7,
        fontweight="bold",
        color=PALETTE["navy"],
        zorder=4,
    )

    # Data I/O strip inside engine
    _draw_box(
        ax,
        52.0,
        33.8,
        42.8,
        4.2,
        "二进制特征装载与样本索引构建 (data_io.c + label_map.c)",
        "高速载入 RFEAT001 矩阵、query.bin 与 samples_meta.csv 映射表",
        facecolor=PALETTE["bg_panel"],
        edgecolor=PALETTE["subtle"],
        lw=1.0,
        title_size=8.6,
        subtitle_size=7.4,
        zorder=3,
    )

    # Three Core Data Structure Cards
    _draw_box(
        ax,
        51.8,
        18.2,
        14.1,
        13.6,
        "核心结构一\nHashTable",
        "链地址法\n(Separate Chaining)\n\nO(1) 平均定位\nsample_id -> row_idx\n支持冲突探针追踪",
        facecolor=PALETTE["blue_light"],
        edgecolor=PALETTE["blue"],
        title_color=PALETTE["blue"],
        lw=1.6,
        title_size=9.1,
        subtitle_size=7.3,
        zorder=3,
    )
    _draw_box(
        ax,
        67.1,
        18.2,
        14.7,
        13.6,
        "核心结构二\nMaxHeap",
        "定容 K 大根堆\n(Binary Max-Heap)\n\nO(n log K) Top-K\n零全排序额外开销\n三级确定性投票裁决",
        facecolor=PALETTE["teal_light"],
        edgecolor=PALETTE["teal"],
        title_color=PALETTE["teal"],
        lw=1.6,
        title_size=9.1,
        subtitle_size=7.3,
        zorder=3,
    )
    _draw_box(
        ax,
        83.0,
        18.2,
        12.0,
        13.6,
        "可选结构三\nConfusionGraph",
        "有向加权图\n(Adjacency List)\n\n由 5x5 混淆矩阵\n提取易混淆病害对\nTop 误判有向边",
        facecolor=PALETTE["purple_light"],
        edgecolor=PALETTE["purple"],
        title_color=PALETTE["purple"],
        lw=1.35,
        ls="--",
        title_size=8.6,
        subtitle_size=7.2,
        zorder=3,
    )

    # Bottom Output Cards (3 columns)
    _draw_box(
        ax,
        50.4,
        3.8,
        14.4,
        9.4,
        "单图 JSON 预测",
        "predict-one 输出\n预测病害 + 票数分布\nTop-K 近邻 + 距离",
        facecolor=PALETTE["green_light"],
        edgecolor=PALETTE["green"],
        title_color=PALETTE["green"],
        lw=1.3,
        title_size=8.8,
        subtitle_size=7.3,
    )
    _draw_box(
        ax,
        66.2,
        3.8,
        14.8,
        9.4,
        "5x5 混淆矩阵与评测",
        "cm_trad / cm_deep.csv\n逐样本预测 pred_*.csv\n翻转案例与可视化",
        facecolor=PALETTE["blue_light"],
        edgecolor=PALETTE["blue"],
        title_color=PALETTE["blue"],
        lw=1.3,
        title_size=8.8,
        subtitle_size=7.3,
    )
    _draw_box(
        ax,
        82.4,
        3.8,
        14.0,
        9.4,
        "实验二性能基准",
        "bench.json 实测对比\nSort vs MaxHeap\nSeqScan vs HashTable",
        facecolor=PALETTE["amber_light"],
        edgecolor=PALETTE["amber"],
        title_color=PALETTE["amber"],
        lw=1.3,
        title_size=8.8,
        subtitle_size=7.3,
    )

    # Cross-Boundary Bridge Arrow: Offline Cache -> C11 Engine Data I/O
    ax.plot(
        [42.8, 46.5, 46.5],
        [6.6, 6.6, 35.9],
        color=PALETTE["green"],
        linewidth=1.8,
        zorder=4,
    )
    _draw_arrow(ax, (46.5, 35.9), (51.8, 35.9), color=PALETTE["green"], lw=1.8)
    ax.text(
        46.5,
        22.0,
        "离线缓存\nRFEAT001\n+ meta",
        ha="center",
        va="center",
        fontsize=7.3,
        fontweight="bold",
        color=PALETTE["green"],
        bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor=PALETTE["green"], lw=0.9),
        zorder=6,
    )

    # Right Zone Internal Arrows
    _draw_arrow(ax, (73.4, 44.0), (73.4, 41.7), color=PALETTE["blue"], lw=1.6)
    _draw_arrow(ax, (58.8, 33.7), (58.8, 32.0), color=PALETTE["blue"], lw=1.3)
    _draw_arrow(ax, (74.4, 33.7), (74.4, 32.0), color=PALETTE["teal"], lw=1.3)
    _draw_arrow(ax, (89.0, 33.7), (89.0, 32.0), color=PALETTE["purple"], lw=1.2, ls="--")

    # Engine -> Outputs
    _draw_arrow(ax, (57.6, 16.4), (57.6, 13.4), color=PALETTE["green"], lw=1.5)
    _draw_arrow(ax, (73.6, 16.4), (73.6, 13.4), color=PALETTE["blue"], lw=1.5)
    _draw_arrow(ax, (89.4, 16.4), (89.4, 13.4), color=PALETTE["amber"], lw=1.5)

    return _save_figure(fig, out_path)


# ---------------------------------------------------------------------------
# Figure S1: HashTable Collision Before / After State Comparison
# ---------------------------------------------------------------------------


def _draw_hash_panel(
    ax: plt.Axes,
    bucket_count: int,
    buckets_state: Dict[str, List[Dict[str, Any]]],
    collision_bucket: int,
    panel_title: str,
    highlight_new_key: Optional[str] = None,
    highlight_new_row: Optional[int] = None,
    footer_note: str = "",
) -> None:
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    # Panel frame
    frame = FancyBboxPatch(
        (1.0, 2.0),
        98.0,
        94.0,
        boxstyle="round,pad=0.2,rounding_size=1.2",
        facecolor=PALETTE["bg_card"],
        edgecolor=PALETTE["border"],
        linewidth=1.1,
        zorder=1,
    )
    ax.add_patch(frame)
    ax.text(
        50.0,
        92.2,
        panel_title,
        ha="center",
        va="center",
        fontsize=11.0,
        fontweight="bold",
        color=PALETTE["navy"],
        zorder=3,
    )

    # Determine displayed bucket indices (show all if <= 10, else compact window)
    norm_state: Dict[int, List[Dict[str, Any]]] = {}
    for k_str, nodes in buckets_state.items():
        try:
            norm_state[int(k_str)] = list(nodes)
        except (ValueError, TypeError):
            continue

    if bucket_count <= 10:
        display_indices: List[Optional[int]] = list(range(bucket_count))
    else:
        interesting = sorted(set(norm_state.keys()) | {0, collision_bucket, bucket_count - 1})
        display_indices = []
        prev: Optional[int] = None
        for idx in interesting:
            if prev is not None and idx > prev + 1:
                display_indices.append(None)
            display_indices.append(idx)
            prev = idx

    n_rows = max(len(display_indices), 1)
    top_y = 85.0
    bottom_y = 16.0 if footer_note else 7.5
    row_pitch = (top_y - bottom_y) / n_rows
    box_h = min(row_pitch * 0.72, 7.6)

    # Column header labels
    ax.text(12.5, 87.2, "桶数组 buckets[]", ha="center", va="center", fontsize=8.4, fontweight="bold", color=PALETTE["muted"])
    ax.text(56.0, 87.2, "单向冲突链表 (Separate Chaining)", ha="center", va="center", fontsize=8.4, fontweight="bold", color=PALETTE["muted"])

    for r_i, b_idx in enumerate(display_indices):
        cy = top_y - (r_i + 0.5) * row_pitch
        if b_idx is None:
            ax.text(12.5, cy, "...", ha="center", va="center", fontsize=11, fontweight="bold", color=PALETTE["subtle"])
            continue

        is_col_bucket = b_idx == collision_bucket
        b_fc = PALETTE["amber_light"] if is_col_bucket else PALETTE["white"]
        b_ec = PALETTE["coral"] if is_col_bucket else PALETTE["navy"]
        b_lw = 1.9 if is_col_bucket else 1.1

        b_x, b_w = 5.0, 15.0
        bucket_rect = FancyBboxPatch(
            (b_x, cy - box_h / 2.0),
            b_w,
            box_h,
            boxstyle="round,pad=0.1,rounding_size=0.45",
            facecolor=b_fc,
            edgecolor=b_ec,
            linewidth=b_lw,
            zorder=3,
        )
        ax.add_patch(bucket_rect)
        ax.text(
            b_x + b_w / 2.0,
            cy,
            f"bucket[{b_idx}]",
            ha="center",
            va="center",
            fontsize=8.4,
            fontweight="bold" if is_col_bucket else "normal",
            color=PALETTE["coral"] if is_col_bucket else PALETTE["ink"],
            zorder=4,
        )

        nodes = norm_state.get(b_idx, [])
        if not nodes:
            _draw_arrow(ax, (b_x + b_w + 0.3, cy), (26.5, cy), color=PALETTE["subtle"], lw=1.0, mutation_scale=9)
            ax.text(
                28.0,
                cy,
                "NULL",
                ha="left",
                va="center",
                fontsize=8.0,
                color=PALETTE["subtle"],
                style="italic",
                zorder=4,
            )
            continue

        # Draw linked list nodes cleanly within x in [25 .. 94]
        n_nodes = len(nodes)
        avail_w = 60.0
        gap = 4.6 if n_nodes <= 3 else 3.0
        node_w = min(22.5, max(12.5, (avail_w - gap * n_nodes) / max(n_nodes, 1)))
        cur_x = 25.8

        _draw_arrow(ax, (b_x + b_w + 0.3, cy), (cur_x - 0.3, cy), color=b_ec, lw=1.4, mutation_scale=10)

        for idx_n, node in enumerate(nodes):
            n_key = str(node.get("key", ""))
            n_row = node.get("row_idx", "")
            is_new = (
                highlight_new_key is not None
                and n_key == str(highlight_new_key)
                and (highlight_new_row is None or str(n_row) == str(highlight_new_row))
            )

            n_fc = PALETTE["coral_light"] if is_new else PALETTE["blue_light"]
            n_ec = PALETTE["coral"] if is_new else PALETTE["blue"]
            n_lw = 1.9 if is_new else 1.2

            node_rect = FancyBboxPatch(
                (cur_x, cy - box_h / 2.0),
                node_w,
                box_h,
                boxstyle="round,pad=0.1,rounding_size=0.5",
                facecolor=n_fc,
                edgecolor=n_ec,
                linewidth=n_lw,
                zorder=3,
            )
            ax.add_patch(node_rect)

            # Divider between payload and next-ptr cell
            ptr_x = cur_x + node_w * 0.78
            ax.plot(
                [ptr_x, ptr_x],
                [cy - box_h / 2.0, cy + box_h / 2.0],
                color=n_ec,
                linewidth=0.9,
                zorder=4,
            )
            ax.text(
                cur_x + (node_w * 0.78) / 2.0,
                cy + box_h * 0.16,
                f"key: {n_key}",
                ha="center",
                va="center",
                fontsize=7.6 if n_nodes <= 3 else 6.8,
                fontweight="bold",
                color=PALETTE["coral"] if is_new else PALETTE["ink"],
                zorder=5,
            )
            ax.text(
                cur_x + (node_w * 0.78) / 2.0,
                cy - box_h * 0.22,
                f"row={n_row}",
                ha="center",
                va="center",
                fontsize=7.1 if n_nodes <= 3 else 6.4,
                color=PALETTE["muted"],
                zorder=5,
            )
            ax.text(
                ptr_x + (node_w * 0.22) / 2.0,
                cy,
                "next",
                ha="center",
                va="center",
                fontsize=6.0,
                color=PALETTE["subtle"],
                zorder=5,
            )

            if is_new:
                ax.text(
                    cur_x + node_w / 2.0,
                    cy + box_h / 2.0 + 1.5,
                    "NEW 冲突挂链节点",
                    ha="center",
                    va="bottom",
                    fontsize=7.2,
                    fontweight="bold",
                    color=PALETTE["coral"],
                    bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor=PALETTE["coral"], lw=0.8),
                    zorder=6,
                )

            next_x = cur_x + node_w + gap
            if idx_n < n_nodes - 1:
                _draw_arrow(ax, (cur_x + node_w + 0.2, cy), (next_x - 0.3, cy), color=PALETTE["navy"], lw=1.3, mutation_scale=10)
            else:
                _draw_arrow(ax, (cur_x + node_w + 0.2, cy), (cur_x + node_w + 3.4, cy), color=PALETTE["subtle"], lw=1.1, mutation_scale=9)
                ax.text(
                    cur_x + node_w + 4.1,
                    cy,
                    "NULL",
                    ha="left",
                    va="center",
                    fontsize=7.6,
                    color=PALETTE["subtle"],
                    style="italic",
                    zorder=4,
                )
            cur_x = next_x

    if footer_note:
        _draw_box(
            ax,
            4.5,
            4.2,
            91.0,
            9.2,
            footer_note,
            facecolor=PALETTE["amber_light"],
            edgecolor=PALETTE["amber"],
            title_color=PALETTE["ink"],
            title_size=8.1,
            lw=1.2,
            rounding=0.6,
            zorder=4,
        )


def plot_figS1_hash_collision(
    s1_json_path: str | Path,
    out_path: str | Path,
    watermark: Optional[str] = None,
) -> Path:
    """Plot Fig S1: HashTable separate-chaining collision before/after comparison."""
    _ensure_style()
    with Path(s1_json_path).open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    bucket_count = int(data["bucket_count"])
    collision_bucket = int(data["collision_bucket"])
    inserted_key = str(data["inserted_key"])
    inserted_row_idx = data.get("inserted_row_idx", "")
    before_state = data.get("before", {})
    after_state = data.get("after", {})
    missing_key = str(data.get("lookup_missing_key", "N/A"))
    missing_cmp = int(data.get("lookup_missing_comparisons", 0))

    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(14.4, 7.2), dpi=300)
    fig.subplots_adjust(wspace=0.06, top=0.86, bottom=0.04, left=0.02, right=0.98)

    fig.suptitle(
        "图 S1：链地址法哈希表（HashTable）冲突插入前后状态对照图",
        fontsize=14.0,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.96,
    )
    fig.text(
        0.50,
        0.905,
        (
            f"桶数组容量 M = {bucket_count}  ｜  哈希冲突桶：bucket[{collision_bucket}]  ｜  "
            f"新插入键：\"{inserted_key}\" (row_idx={inserted_row_idx})"
        ),
        ha="center",
        va="center",
        fontsize=9.6,
        color=PALETTE["muted"],
    )

    before_len = len(before_state.get(str(collision_bucket), []))
    after_len = len(after_state.get(str(collision_bucket), []))

    _draw_hash_panel(
        ax_l,
        bucket_count=bucket_count,
        buckets_state=before_state,
        collision_bucket=collision_bucket,
        panel_title="(a) 冲突插入前 (Before Collision Insert)",
        footer_note=(
            f"插入前状态：bucket[{collision_bucket}] 已有 {before_len} 个节点；"
            f"新键 \"{inserted_key}\" 经哈希取模映射至同一桶 bucket[{collision_bucket}]，触发哈希冲突。"
        ),
    )
    _draw_hash_panel(
        ax_r,
        bucket_count=bucket_count,
        buckets_state=after_state,
        collision_bucket=collision_bucket,
        panel_title="(b) 冲突插入后 (After Collision Insert)",
        highlight_new_key=inserted_key,
        highlight_new_row=inserted_row_idx,
        footer_note=(
            f"插入后状态：bucket[{collision_bucket}] 链长增至 {after_len}（无覆盖丢失）。\n"
            f"查无此键探针：lookup(\"{missing_key}\") 遍历桶链至 NULL -> 比较次数 = {missing_cmp} 次（返回 -1）。"
        ),
    )

    return _save_figure(fig, out_path, watermark=watermark)


# ---------------------------------------------------------------------------
# Figure S2: MaxHeap Replace & Sift-Down Before / After Comparison
# ---------------------------------------------------------------------------


def _compute_tree_positions(n: int) -> List[Tuple[float, float]]:
    """Compute balanced (x, y) coordinates in [10..90] x [42..83] for a binary heap."""
    if n <= 0:
        return []
    max_level = int(math.floor(math.log2(n)))
    top_y = 79.0
    bot_y = 46.0
    level_step = (top_y - bot_y) / max(max_level, 1)

    coords: List[Tuple[float, float]] = []
    for idx in range(n):
        level = int(math.floor(math.log2(idx + 1)))
        pos_in_level = idx - ((1 << level) - 1)
        slots = 1 << level
        x = 8.0 + 84.0 * (pos_in_level + 0.5) / slots
        y = top_y - level * level_step if max_level > 0 else 64.0
        coords.append((x, y))
    return coords


def _draw_heap_panel(
    ax: plt.Axes,
    heap_nodes: List[Dict[str, Any]],
    panel_title: str,
    highlight_indices: Dict[int, str],
    highlight_tags: Dict[int, str],
    footer_note: str,
    sift_arrow: Optional[Tuple[int, int]] = None,
) -> None:
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    frame = FancyBboxPatch(
        (1.0, 2.0),
        98.0,
        94.0,
        boxstyle="round,pad=0.2,rounding_size=1.2",
        facecolor=PALETTE["bg_card"],
        edgecolor=PALETTE["border"],
        linewidth=1.1,
        zorder=1,
    )
    ax.add_patch(frame)
    ax.text(
        50.0,
        92.2,
        panel_title,
        ha="center",
        va="center",
        fontsize=11.0,
        fontweight="bold",
        color=PALETTE["navy"],
        zorder=3,
    )

    n = len(heap_nodes)
    coords = _compute_tree_positions(n)

    # Draw tree edges first
    for i in range(n):
        left = 2 * i + 1
        right = 2 * i + 2
        x0, y0 = coords[i]
        for child in (left, right):
            if child < n:
                xc, yc = coords[child]
                ax.plot([x0, xc], [y0, yc], color=PALETTE["subtle"], linewidth=1.6, zorder=2)

    # Draw tree nodes
    node_w = 24.0 if n <= 3 else (19.0 if n <= 7 else 14.0)
    node_h = 12.0 if n <= 7 else 9.5

    # Optional dashed sift-down trace arrow routed cleanly outside node borders
    if sift_arrow is not None:
        src_i, dst_i = sift_arrow
        if 0 <= src_i < n and 0 <= dst_i < n and src_i != dst_i:
            sx, sy = coords[src_i]
            dx, dy = coords[dst_i]
            if dx >= sx:
                start_pt = (sx + node_w / 2.0 + 0.8, sy)
                end_pt = (dx + node_w / 2.0 + 0.8, dy + 1.0)
                curve_rad = -0.34
            else:
                start_pt = (sx - node_w / 2.0 - 0.8, sy)
                end_pt = (dx - node_w / 2.0 - 0.8, dy + 1.0)
                curve_rad = 0.34
            _draw_arrow(
                ax,
                start_pt,
                end_pt,
                color=PALETTE["teal"],
                lw=1.9,
                ls="--",
                rad=curve_rad,
                mutation_scale=12,
                zorder=6,
            )

    for i, node in enumerate(heap_nodes):
        cx, cy = coords[i]
        style = highlight_indices.get(i, "normal")
        if style == "evict":
            fc, ec, tc, lw = PALETTE["coral_light"], PALETTE["coral"], PALETTE["coral"], 2.0
        elif style == "new":
            fc, ec, tc, lw = PALETTE["green_light"], PALETTE["green"], PALETTE["green"], 2.0
        elif style == "moved":
            fc, ec, tc, lw = PALETTE["amber_light"], PALETTE["amber"], PALETTE["amber"], 1.8
        else:
            fc, ec, tc, lw = PALETTE["blue_light"], PALETTE["blue"], PALETTE["navy"], 1.3

        rect = FancyBboxPatch(
            (cx - node_w / 2.0, cy - node_h / 2.0),
            node_w,
            node_h,
            boxstyle="round,pad=0.12,rounding_size=1.0",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
            zorder=4,
        )
        ax.add_patch(rect)

        sid = str(node.get("sample_id", ""))
        dist = float(node.get("dist", 0.0))
        lbl = int(node.get("label_id", -1))
        lbl_zh = _label_zh_from_id(lbl) if lbl >= 0 else "-"

        ax.text(
            cx,
            cy + node_h * 0.23,
            f"[{i}] {sid}",
            ha="center",
            va="center",
            fontsize=8.8 if n <= 7 else 7.4,
            fontweight="bold",
            color=tc,
            zorder=5,
        )
        ax.text(
            cx,
            cy - node_h * 0.18,
            f"d = {dist:.4f} ({lbl_zh})",
            ha="center",
            va="center",
            fontsize=7.6 if n <= 7 else 6.6,
            color=PALETTE["ink"],
            zorder=5,
        )

        tag = highlight_tags.get(i)
        if tag:
            ax.text(
                cx,
                cy + node_h / 2.0 + 1.4,
                tag,
                ha="center",
                va="bottom",
                fontsize=7.3,
                fontweight="bold",
                color=ec,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor=ec, lw=0.85),
                zorder=7,
            )

    # Bottom Array View: data[0 .. K-1]
    ax.text(
        8.0,
        30.8,
        f"底层数组视图 data[0..{max(n - 1, 0)}]：",
        ha="left",
        va="center",
        fontsize=8.6,
        fontweight="bold",
        color=PALETTE["navy"],
        zorder=4,
    )
    arr_left = 8.0
    arr_total_w = 84.0
    cell_w = arr_total_w / max(n, 1)
    arr_y = 17.5
    arr_h = 10.2

    for i, node in enumerate(heap_nodes):
        x0 = arr_left + i * cell_w
        style = highlight_indices.get(i, "normal")
        if style == "evict":
            fc, ec = PALETTE["coral_light"], PALETTE["coral"]
        elif style == "new":
            fc, ec = PALETTE["green_light"], PALETTE["green"]
        elif style == "moved":
            fc, ec = PALETTE["amber_light"], PALETTE["amber"]
        else:
            fc, ec = PALETTE["white"], PALETTE["navy"]

        cell = patches.Rectangle(
            (x0, arr_y),
            cell_w,
            arr_h,
            facecolor=fc,
            edgecolor=ec,
            linewidth=1.4 if style != "normal" else 1.0,
            zorder=3,
        )
        ax.add_patch(cell)
        sid = str(node.get("sample_id", ""))
        dist = float(node.get("dist", 0.0))
        ax.text(
            x0 + cell_w / 2.0,
            arr_y + arr_h * 0.65,
            f"data[{i}]: {sid}",
            ha="center",
            va="center",
            fontsize=8.1 if n <= 5 else 6.8,
            fontweight="bold",
            color=PALETTE["ink"],
            zorder=4,
        )
        ax.text(
            x0 + cell_w / 2.0,
            arr_y + arr_h * 0.28,
            f"d = {dist:.4f}",
            ha="center",
            va="center",
            fontsize=7.6 if n <= 5 else 6.5,
            color=PALETTE["muted"],
            zorder=4,
        )

    # Footer note box
    _draw_box(
        ax,
        5.0,
        4.6,
        90.0,
        9.4,
        footer_note,
        facecolor=PALETTE["amber_light"],
        edgecolor=PALETTE["amber"],
        title_color=PALETTE["ink"],
        title_size=8.1,
        lw=1.1,
        rounding=0.6,
        zorder=4,
    )


def plot_figS2_maxheap_siftdown(
    s2_json_path: str | Path,
    out_path: str | Path,
    watermark: Optional[str] = None,
) -> Path:
    """Plot Fig S2: MaxHeap root replacement & sift-down before/after comparison."""
    _ensure_style()
    with Path(s2_json_path).open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    k = int(data["k"])
    incoming = data["incoming"]
    evicted = data["evicted"]
    before_heap = list(data["before_heap"])
    after_heap = list(data["after_heap"])
    comparisons = int(data.get("comparisons", 0))
    swaps = int(data.get("swaps", 0))

    in_id = str(incoming.get("sample_id", ""))
    in_dist = float(incoming.get("dist", 0.0))
    in_zh = _label_zh_from_id(int(incoming.get("label_id", -1)))
    ev_id = str(evicted.get("sample_id", ""))
    ev_dist = float(evicted.get("dist", 0.0))
    ev_zh = _label_zh_from_id(int(evicted.get("label_id", -1)))

    # Locate where incoming landed in after_heap and which indices changed
    new_pos = -1
    after_hl: Dict[int, str] = {}
    after_tags: Dict[int, str] = {}
    for idx, node in enumerate(after_heap):
        if str(node.get("sample_id", "")) == in_id and abs(float(node.get("dist", -1.0)) - in_dist) <= 1e-9:
            new_pos = idx
            after_hl[idx] = "new"
            after_tags[idx] = "NEW 替换下沉落位" if idx > 0 else "NEW 替换堆顶(满足堆序)"
        elif idx < len(before_heap) and str(before_heap[idx].get("sample_id", "")) != str(node.get("sample_id", "")):
            after_hl[idx] = "moved"
            after_tags[idx] = "上移补位"

    before_hl = {0: "evict"} if before_heap else {}
    before_tags = {0: "堆顶 data[0]（当前最差候选）"} if before_heap else {}

    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(14.4, 7.6), dpi=300)
    fig.subplots_adjust(wspace=0.06, top=0.83, bottom=0.03, left=0.02, right=0.98)

    fig.suptitle(
        f"图 S2：定容 K={k} 大根堆（MaxHeap）堆顶替换与下沉（Sift-Down）前后对照图",
        fontsize=13.8,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.965,
    )
    fig.text(
        0.50,
        0.892,
        (
            f"新候选进入：{in_id} (d={in_dist:.4f}, {in_zh})  ->  优于并淘汰堆顶：{ev_id} (d={ev_dist:.4f}, {ev_zh})\n"
            f"本次替换下沉操作统计：关键比较次数 = {comparisons} 次  ｜  节点交换/移动 = {swaps} 次"
        ),
        ha="center",
        va="center",
        fontsize=9.2,
        color=PALETTE["ink"],
        linespacing=1.45,
        bbox=dict(boxstyle="round,pad=0.35", facecolor=PALETTE["teal_light"], edgecolor=PALETTE["teal"], lw=1.0),
    )

    _draw_heap_panel(
        ax_l,
        heap_nodes=before_heap,
        panel_title="(a) 替换前堆状态 (Before Replace)",
        highlight_indices=before_hl,
        highlight_tags=before_tags,
        footer_note=(
            f"替换前：堆已满 (size={len(before_heap)}/{k})，堆顶 data[0]={ev_id} (d={ev_dist:.4f}) 为当前最差候选。\n"
            f"判定 neighbor_is_better({in_id}, {ev_id}) == True，触发堆顶替换。"
        ),
    )
    _draw_heap_panel(
        ax_r,
        heap_nodes=after_heap,
        panel_title="(b) 替换并下沉后堆状态 (After Replace & Sift-Down)",
        highlight_indices=after_hl,
        highlight_tags=after_tags,
        footer_note=(
            f"替换后：{ev_id} (d={ev_dist:.4f}) 已被淘汰；{in_id} 落位于 data[{new_pos if new_pos >= 0 else 0}]。\n"
            f"满足大根堆性质 parent >= child（比较 {comparisons} 次，交换 {swaps} 次）。"
        ),
        sift_arrow=(0, new_pos) if new_pos > 0 else None,
    )

    return _save_figure(fig, out_path, watermark=watermark)


# ---------------------------------------------------------------------------
# Figure A1: KNN / MaxHeap Flowchart with Branching Conditions (Steps 01~04)
# ---------------------------------------------------------------------------


def _draw_step_badge(ax: plt.Axes, x: float, y: float, text: str, color: str = PALETTE["navy"]) -> None:
    ax.text(
        x,
        y,
        text,
        ha="center",
        va="center",
        fontsize=8.6,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.28", facecolor=color, edgecolor=color, lw=0.8),
        zorder=6,
    )


def plot_figA1_knn_heap_flowchart(out_path: str | Path) -> Path:
    """Plot Fig A1: KNN / MaxHeap flowchart with branching conditions (steps 01~04)."""
    _ensure_style()
    fig, ax = plt.subplots(figsize=(12.2, 12.6), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 114)
    ax.axis("off")

    # Title
    ax.text(
        50.0,
        111.0,
        "图 A1：基于定容大根堆（MaxHeap）的 Top-K 最近邻检索算法流程图",
        ha="center",
        va="center",
        fontsize=14.0,
        fontweight="bold",
        color=PALETTE["navy"],
    )
    ax.text(
        50.0,
        107.8,
        "步骤编号 [01]~[04] 与 C11 核心实现 (knn.c / max_heap.c) 严格一致 · 确定性三级平局裁决",
        ha="center",
        va="center",
        fontsize=9.4,
        color=PALETTE["muted"],
    )

    # Start capsule
    _draw_box(
        ax,
        20.0,
        98.2,
        60.0,
        6.2,
        "开始：输入查询特征 q (D 维)、训练集 X (N×D)、近邻数 K",
        "初始化空定容大根堆 heap (capacity = K, size = 0) · 索引 i = 0",
        facecolor=PALETTE["navy"],
        edgecolor=PALETTE["navy"],
        title_color="white",
        subtitle_color="#E2E8F0",
        rounding=2.4,
        title_size=9.4,
        subtitle_size=8.0,
    )

    # Step [01]: Compute Euclidean distance
    _draw_box(
        ax,
        20.0,
        85.5,
        60.0,
        8.6,
        "遍历训练样本 i，计算真实欧氏距离并构造候选节点",
        "d = sqrt( sum_{j=0}^{D-1} (q[j] - X[i][j])^2 )\ncand = { row_idx = i, sample_id, label_id, dist = d }",
        facecolor=PALETTE["blue_light"],
        edgecolor=PALETTE["blue"],
        title_color=PALETTE["navy"],
        lw=1.5,
        title_size=9.4,
        subtitle_size=8.0,
    )
    _draw_step_badge(ax, 21.8, 93.8, "[01]", PALETTE["blue"])

    # Step [02]: Decision diamond heap.size < K ?
    _draw_diamond(
        ax,
        44.0,
        74.0,
        17.5,
        6.2,
        "heap.size < K ?\n(堆未满)",
        facecolor=PALETTE["amber_light"],
        edgecolor=PALETTE["amber"],
        fontsize=9.0,
    )
    _draw_step_badge(ax, 27.0, 79.4, "[02]", PALETTE["amber"])

    # [02] Yes branch -> Right box (insert & sift_up)
    _draw_box(
        ax,
        68.5,
        69.5,
        27.5,
        9.0,
        "尾插并迭代 sift_up()",
        "heap.data[size++] = cand\n沿父节点上滤维护大根堆性质",
        facecolor=PALETTE["green_light"],
        edgecolor=PALETTE["green"],
        title_color=PALETTE["green"],
        lw=1.4,
        title_size=8.9,
        subtitle_size=7.6,
    )

    # Step [03]: Decision diamond neighbor_is_better(cand, heap.data[0]) ?
    _draw_diamond(
        ax,
        44.0,
        54.8,
        20.5,
        7.5,
        "neighbor_is_better(\ncand, heap.data[0]) ?",
        facecolor=PALETTE["amber_light"],
        edgecolor=PALETTE["amber"],
        fontsize=8.7,
    )
    _draw_step_badge(ax, 27.6, 61.2, "[03]", PALETTE["amber"])

    # Comparator rule callout card (cleanly positioned inside open whitespace right of loop rail)
    _draw_box(
        ax,
        6.0,
        64.5,
        19.6,
        11.6,
        "确定性比较规则",
        "1) 若 |d1 - d2| > 1e-12：\n   d1 < d2 更优\n2) 若等距 (<= 1e-12)：\n   sample_id 字典序更小更优",
        facecolor=PALETTE["white"],
        edgecolor=PALETTE["subtle"],
        title_color=PALETTE["navy"],
        ls="--",
        lw=1.0,
        title_size=8.0,
        subtitle_size=6.8,
    )
    ax.plot([15.8, 24.0], [64.3, 56.4], color=PALETTE["subtle"], lw=0.95, ls=":", zorder=2)

    # [03] Yes branch -> Left box (replace root & sift_down)
    _draw_box(
        ax,
        14.5,
        36.2,
        31.5,
        9.0,
        "替换堆顶并迭代 sift_down(0)",
        "heap.data[0] = cand（淘汰最差近邻）\n与更劣子节点下沉交换恢复堆序",
        facecolor=PALETTE["teal_light"],
        edgecolor=PALETTE["teal"],
        title_color=PALETTE["teal"],
        lw=1.5,
        title_size=8.9,
        subtitle_size=7.6,
    )

    # [03] No branch -> Right box (discard)
    _draw_box(
        ax,
        68.5,
        50.4,
        27.5,
        8.6,
        "直接丢弃候选 cand",
        "当前样本劣于堆顶最差近邻\n不修改堆结构，跳过进入下一轮",
        facecolor=PALETTE["bg_panel"],
        edgecolor=PALETTE["subtle"],
        title_color=PALETTE["muted"],
        lw=1.2,
        title_size=8.8,
        subtitle_size=7.6,
    )

    # Loop check diamond
    _draw_diamond(
        ax,
        50.0,
        25.8,
        18.0,
        5.5,
        "尚有未扫描样本？\n(i + 1 < N)",
        facecolor=PALETTE["bg_card"],
        edgecolor=PALETTE["navy"],
        fontsize=8.7,
    )

    # Step [04]: Export Top-K & 3-level deterministic voting
    _draw_box(
        ax,
        14.0,
        7.8,
        72.0,
        10.8,
        "导出有序 Top-K 近邻并执行三级确定性投票裁决",
        "① 票数最大优先：argmax votes[c]   ｜   ② 同票距离和最小：argmin Σd_c (|s1-s2|>1e-12)\n"
        "③ 仍并列按最小类别编号：argmin label_id   ->   输出预测类别、投票分布、近邻表与 ops 统计",
        facecolor=PALETTE["green_light"],
        edgecolor=PALETTE["green"],
        title_color=PALETTE["navy"],
        lw=1.6,
        title_size=9.5,
        subtitle_size=7.9,
    )
    _draw_step_badge(ax, 16.0, 18.4, "[04]", PALETTE["green"])

    # Bottom Complexity Bar
    _draw_box(
        ax,
        14.0,
        1.2,
        72.0,
        4.4,
        "复杂度总结：时间 O(N·D + N log K)（优于全排序 O(N·D + N log N)）  ｜  额外空间 O(K)",
        facecolor=PALETTE["navy"],
        edgecolor=PALETTE["navy"],
        title_color="white",
        title_size=8.6,
        rounding=0.7,
    )

    # ================= ARROWS & BRANCH LABELS =================
    # Start -> [01]
    _draw_arrow(ax, (50.0, 98.0), (50.0, 94.3))
    # [01] -> [02]
    ax.plot([50.0, 50.0, 44.0], [85.3, 82.8, 82.8], color=PALETTE["navy"], lw=1.4, zorder=4)
    _draw_arrow(ax, (44.0, 82.8), (44.0, 80.3))

    # [02] Yes -> Right box
    _draw_arrow(ax, (61.6, 74.0), (68.3, 74.0), color=PALETTE["green"], lw=1.5)
    ax.text(64.8, 75.5, "Yes", ha="center", va="bottom", fontsize=8.4, fontweight="bold", color=PALETTE["green"])

    # [02] No -> [03]
    _draw_arrow(ax, (44.0, 67.7), (44.0, 62.6), color=PALETTE["coral"], lw=1.5)
    ax.text(45.5, 65.2, "No (堆已满)", ha="left", va="center", fontsize=8.2, fontweight="bold", color=PALETTE["coral"])

    # [03] Yes -> Replace & sift_down
    ax.plot([44.0, 44.0, 30.2], [47.1, 46.8, 46.8], color=PALETTE["teal"], lw=1.5, zorder=4)
    _draw_arrow(ax, (30.2, 46.8), (30.2, 45.4), color=PALETTE["teal"], lw=1.5)
    ax.text(36.0, 47.6, "Yes (更优)", ha="center", va="bottom", fontsize=8.3, fontweight="bold", color=PALETTE["teal"])

    # [03] No -> Discard
    _draw_arrow(ax, (65.1, 54.8), (68.3, 54.8), color=PALETTE["subtle"], lw=1.4)
    ax.text(66.6, 56.2, "No", ha="center", va="bottom", fontsize=8.3, fontweight="bold", color=PALETTE["muted"])

    # Merge right branches ([02] Yes and [03] No) down to Loop check
    ax.plot([96.2, 98.0, 98.0, 50.0], [74.0, 74.0, 33.2, 33.2], color=PALETTE["green"], lw=1.35, zorder=3)
    ax.plot([82.2, 82.2, 98.0], [50.2, 33.2, 33.2], color=PALETTE["subtle"], lw=1.35, zorder=3)
    # Merge [03] Yes to Loop check
    ax.plot([30.2, 30.2, 50.0], [36.0, 33.2, 33.2], color=PALETTE["teal"], lw=1.45, zorder=3)
    _draw_arrow(ax, (50.0, 33.2), (50.0, 31.4), color=PALETTE["navy"], lw=1.5)

    # Loop Yes -> feedback arrow along unobstructed far-left margin back to [01]
    ax.plot([32.0, 2.8, 2.8], [25.8, 25.8, 89.8], color=PALETTE["blue"], lw=1.6, zorder=4)
    _draw_arrow(ax, (2.8, 89.8), (19.8, 89.8), color=PALETTE["blue"], lw=1.6)
    ax.text(
        18.8,
        27.1,
        "Yes (i ← i + 1)",
        ha="center",
        va="bottom",
        fontsize=8.3,
        fontweight="bold",
        color=PALETTE["blue"],
        bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor=PALETTE["blue"], lw=0.7),
        zorder=5,
    )

    # Loop No -> [04]
    _draw_arrow(ax, (50.0, 20.2), (50.0, 18.8), color=PALETTE["green"], lw=1.6)
    ax.text(51.8, 19.6, "No (全部扫描完毕)", ha="left", va="center", fontsize=8.3, fontweight="bold", color=PALETTE["green"])

    # [04] -> Bottom bar
    _draw_arrow(ax, (50.0, 7.6), (50.0, 5.8), color=PALETTE["navy"], lw=1.4)

    return _save_figure(fig, out_path)


# ---------------------------------------------------------------------------
# Figure 2: Experiment-2 Benchmark Comparison (2x2 Layout)
# ---------------------------------------------------------------------------


def _annotate_bar_top(
    ax: plt.Axes,
    bar: Any,
    text: str,
    color: str = PALETTE["ink"],
    is_log: bool = False,
    fontsize: float = 8.6,
    y_anchor: Optional[float] = None,
) -> None:
    h = bar.get_height() if y_anchor is None else max(bar.get_height(), y_anchor)
    x = bar.get_x() + bar.get_width() / 2.0
    if is_log:
        y = max(h, 1e-6) * 1.18
    else:
        y_min, y_max = ax.get_ylim()
        y = h + (y_max - y_min) * 0.032
    ax.text(x, y, text, ha="center", va="bottom", fontsize=fontsize, fontweight="bold", color=color)


def _style_bench_ax(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", alpha=0.65, zorder=0)
    ax.set_axisbelow(True)


def plot_fig2_bench_comparison(
    bench_json_path: str | Path,
    out_path: str | Path,
    watermark: Optional[str] = None,
) -> Path:
    """Plot Fig 2: 2x2 benchmark comparison of latency, comparisons, and extra bytes."""
    _ensure_style()
    with Path(bench_json_path).open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    k = int(data.get("k", 3))
    trials = int(data.get("trials", 3))
    n_train = int(data.get("n_train", 0))
    n_test = int(data.get("n_test", 0))
    dim = int(data.get("dim", 0))

    knn_sort = data["knn"]["sort"]
    knn_heap = data["knn"]["heap"]
    lkp_scan = data["lookup"]["scan"]
    lkp_hash = data["lookup"]["hash"]

    fig, axes = plt.subplots(2, 2, figsize=(14.0, 9.8), dpi=300)
    fig.subplots_adjust(hspace=0.38, wspace=0.30, top=0.87, bottom=0.07, left=0.07, right=0.94)

    fig.suptitle(
        "图 2：实验二核心数据结构与算法性能基准对比",
        fontsize=14.4,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.965,
    )
    fig.text(
        0.50,
        0.922,
        f"训练集 N_train = {n_train:,}  ｜  测试集 N_test = {n_test:,}  ｜  特征维度 D = {dim}  ｜  K = {k}  ｜  重复测试 Trials = {trials}",
        ha="center",
        va="center",
        fontsize=9.6,
        color=PALETTE["muted"],
    )

    # ---- (a) KNN Median Latency ----
    ax = axes[0, 0]
    _style_bench_ax(ax)
    s_ms = float(knn_sort["median_ms"])
    h_ms = float(knn_heap["median_ms"])
    bars = ax.bar(
        ["全排序基线\n(Full Sort)", "定容大根堆\n(Max-Heap)"],
        [s_ms, h_ms],
        width=0.46,
        color=[PALETTE["coral"], PALETTE["blue"]],
        edgecolor=PALETTE["navy"],
        linewidth=0.8,
        zorder=3,
    )
    # Optional min-max trial whiskers
    for idx_b, entry in enumerate((knn_sort, knn_heap)):
        t_list = entry.get("trials_ms", [])
        if len(t_list) >= 2:
            med = float(entry["median_ms"])
            lo = max(0.0, med - min(t_list))
            hi = max(0.0, max(t_list) - med)
            ax.errorbar(
                idx_b,
                med,
                yerr=[[lo], [hi]],
                fmt="none",
                ecolor=PALETTE["ink"],
                elinewidth=1.2,
                capsize=4,
                zorder=5,
            )

    s_max = max(knn_sort.get("trials_ms") or [s_ms])
    h_max = max(knn_heap.get("trials_ms") or [h_ms])
    top_a = max(s_max, h_max, 1e-3) * 1.30
    ax.set_ylim(0, top_a)
    ax.set_ylabel("中位耗时 (ms)")
    ax.set_title("(a) KNN 检索中位耗时对比", pad=10, color=PALETTE["navy"])
    _annotate_bar_top(ax, bars[0], f"{s_ms:.2f} ms", PALETTE["coral"], y_anchor=s_max)
    _annotate_bar_top(ax, bars[1], f"{h_ms:.2f} ms", PALETTE["blue"], y_anchor=h_max)
    speedup_knn = s_ms / h_ms if h_ms > 1e-12 else float("inf")
    badge_a = f"加速比：{speedup_knn:.2f}×" if math.isfinite(speedup_knn) else "加速比：N/A"
    ax.text(
        0.96,
        0.90,
        badge_a,
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.8,
        fontweight="bold",
        color=PALETTE["green"],
        bbox=dict(boxstyle="round,pad=0.3", facecolor=PALETTE["green_light"], edgecolor=PALETTE["green"], lw=0.9),
    )

    # ---- (b) KNN Comparisons & Extra Bytes ----
    ax = axes[0, 1]
    _style_bench_ax(ax)
    s_cmp = int(knn_sort["comparisons"])
    h_cmp = int(knn_heap["comparisons"])
    s_mem = int(knn_sort.get("extra_bytes", 0))
    h_mem = int(knn_heap.get("extra_bytes", 0))

    x_cmp = np.array([0.0, 0.36])
    x_mem = np.array([1.18, 1.54])

    bars_cmp = ax.bar(
        x_cmp,
        [s_cmp, h_cmp],
        width=0.30,
        color=[PALETTE["coral"], PALETTE["blue"]],
        edgecolor=PALETTE["navy"],
        linewidth=0.8,
        zorder=3,
    )
    ax.set_ylim(0, max(s_cmp, h_cmp, 1) * 1.32)
    ax.set_ylabel("关键比较次数 (次)", color=PALETTE["navy"])
    ax.tick_params(axis="y", labelcolor=PALETTE["navy"])

    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_color(PALETTE["teal"])
    bars_mem = ax2.bar(
        x_mem,
        [s_mem / 1024.0, h_mem / 1024.0],
        width=0.30,
        color=[PALETTE["coral_light"], PALETTE["teal_light"]],
        edgecolor=[PALETTE["coral"], PALETTE["teal"]],
        hatch="///",
        linewidth=1.1,
        zorder=3,
    )
    ax2.set_ylim(0, max(s_mem, h_mem, 1024) / 1024.0 * 1.32)
    ax2.set_ylabel("额外内存占用 (KB)", color=PALETTE["teal"])
    ax2.tick_params(axis="y", labelcolor=PALETTE["teal"])

    ax.set_xticks([0.18, 1.36])
    ax.set_xticklabels(["关键比较次数\n(Sort vs Heap)", "额外内存字节数\n(Sort vs Heap)"])
    ax.set_title("(b) KNN 关键比较次数与额外内存对比", pad=10, color=PALETTE["navy"])

    _annotate_bar_top(ax, bars_cmp[0], f"{s_cmp:,}", PALETTE["coral"], fontsize=7.9)
    _annotate_bar_top(ax, bars_cmp[1], f"{h_cmp:,}", PALETTE["blue"], fontsize=7.9)
    _annotate_bar_top(ax2, bars_mem[0], _format_bytes(s_mem), PALETTE["coral"], fontsize=7.9)
    _annotate_bar_top(ax2, bars_mem[1], _format_bytes(h_mem), PALETTE["teal"], fontsize=7.9)

    cmp_red = (1.0 - h_cmp / s_cmp) * 100.0 if s_cmp > 0 else 0.0
    ax.text(
        0.50,
        0.91,
        f"比较减少 {cmp_red:.1f}% ｜ Sort(橙) vs Heap(蓝)",
        transform=ax.transAxes,
        ha="center",
        va="top",
        fontsize=8.1,
        fontweight="bold",
        color=PALETTE["navy"],
        bbox=dict(boxstyle="round,pad=0.25", facecolor=PALETTE["bg_card"], edgecolor=PALETTE["border"], lw=0.8),
    )

    # ---- (c) Lookup Median Latency ----
    ax = axes[1, 0]
    _style_bench_ax(ax)
    sc_ms = float(lkp_scan["median_ms"])
    hs_ms = float(lkp_hash["median_ms"])
    hs_build = float(lkp_hash.get("build_ms", 0.0))

    bars_c = ax.bar(
        ["顺序扫描\n(SeqScan)", "链地址哈希表\n(HashTable)"],
        [sc_ms, hs_ms],
        width=0.46,
        color=[PALETTE["coral"], PALETTE["blue"]],
        edgecolor=PALETTE["navy"],
        linewidth=0.8,
        zorder=3,
    )
    for idx_b, entry in enumerate((lkp_scan, lkp_hash)):
        t_list = entry.get("trials_ms", [])
        if len(t_list) >= 2:
            med = float(entry["median_ms"])
            lo = max(0.0, med - min(t_list))
            hi = max(0.0, max(t_list) - med)
            ax.errorbar(
                idx_b,
                med,
                yerr=[[lo], [hi]],
                fmt="none",
                ecolor=PALETTE["ink"],
                elinewidth=1.2,
                capsize=4,
                zorder=5,
            )

    sc_max = max(lkp_scan.get("trials_ms") or [sc_ms])
    hs_max = max(lkp_hash.get("trials_ms") or [hs_ms])
    ax.set_ylim(0, max(sc_max, hs_max, 1e-4) * 1.38)
    ax.set_ylabel("中位查找耗时 (ms)")
    ax.set_title("(c) 样本定位查找中位耗时对比", pad=10, color=PALETTE["navy"])
    _annotate_bar_top(ax, bars_c[0], f"{sc_ms:.3f} ms", PALETTE["coral"], y_anchor=sc_max)
    _annotate_bar_top(ax, bars_c[1], f"{hs_ms:.3f} ms", PALETTE["blue"], y_anchor=hs_max)

    speedup_lkp = sc_ms / hs_ms if hs_ms > 1e-12 else float("inf")
    badge_c = f"查找加速比：{speedup_lkp:.2f}×" if math.isfinite(speedup_lkp) else "查找加速比：N/A"
    ax.text(
        0.96,
        0.92,
        f"{badge_c}\nHashTable 建表耗时：{hs_build:.3f} ms (单列)",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.2,
        fontweight="bold",
        color=PALETTE["teal"],
        linespacing=1.35,
        bbox=dict(boxstyle="round,pad=0.28", facecolor=PALETTE["teal_light"], edgecolor=PALETTE["teal"], lw=0.9),
    )

    # ---- (d) Lookup Comparisons (Auto Log Scale when ratio > 20x) ----
    ax = axes[1, 1]
    _style_bench_ax(ax)
    sc_cmp = int(lkp_scan["comparisons"])
    hs_cmp = int(lkp_hash["comparisons"])
    ratio_cmp = sc_cmp / max(hs_cmp, 1)
    use_log = ratio_cmp > 20.0

    bars_d = ax.bar(
        ["顺序扫描\n(SeqScan)", "链地址哈希表\n(HashTable)"],
        [max(sc_cmp, 1) if use_log else sc_cmp, max(hs_cmp, 1) if use_log else hs_cmp],
        width=0.46,
        color=[PALETTE["coral"], PALETTE["blue"]],
        edgecolor=PALETTE["navy"],
        linewidth=0.8,
        zorder=3,
    )
    if use_log:
        ax.set_yscale("log")
        ax.set_ylim(max(1, min(sc_cmp, hs_cmp) * 0.3), max(sc_cmp, hs_cmp, 10) * 6.0)
        ax.set_ylabel("关键比较次数 (次，对数坐标)")
        title_d = "(d) 样本定位关键比较次数对比（对数尺度）"
    else:
        ax.set_ylim(0, max(sc_cmp, hs_cmp, 1) * 1.30)
        ax.set_ylabel("关键比较次数 (次)")
        title_d = "(d) 样本定位关键比较次数对比"

    ax.set_title(title_d, pad=10, color=PALETTE["navy"])
    _annotate_bar_top(ax, bars_d[0], f"{sc_cmp:,}", PALETTE["coral"], is_log=use_log)
    _annotate_bar_top(ax, bars_d[1], f"{hs_cmp:,}", PALETTE["blue"], is_log=use_log)

    ax.text(
        0.96,
        0.92,
        f"比较次数缩减：{ratio_cmp:.1f}×",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.6,
        fontweight="bold",
        color=PALETTE["green"],
        bbox=dict(boxstyle="round,pad=0.28", facecolor=PALETTE["green_light"], edgecolor=PALETTE["green"], lw=0.9),
    )

    return _save_figure(fig, out_path, watermark=watermark)


# ---------------------------------------------------------------------------
# Figure 3: Single-Image Prediction Composite Demo Figure
# ---------------------------------------------------------------------------


def plot_fig3_single_predict_demo(
    predict_json_path: str | Path,
    image_path: str | Path,
    out_path: str | Path,
    watermark: Optional[str] = None,
) -> Path:
    """Plot Fig 3: Single-image query composite (Image + Vote Bar + Top-K Table)."""
    _ensure_style()
    with Path(predict_json_path).open("r", encoding="utf-8") as fh:
        pred = json.load(fh)

    with Image.open(Path(image_path)) as im:
        img = im.convert("RGB")

    pred_id = int(pred.get("pred_label_id", 0))
    pred_en = str(pred.get("pred_label_en", CLASS_ID_TO_EN.get(pred_id, "")))
    pred_zh = str(pred.get("pred_label_zh", _label_zh_from_id(pred_id)))
    k = int(pred.get("k", 3))
    backend = str(pred.get("backend", "heap"))
    lookup = str(pred.get("lookup", "hash"))
    votes = list(pred.get("votes", [0] * 5))
    dist_sums = list(pred.get("dist_sums", [0.0] * 5))
    neighbors = list(pred.get("neighbors", []))
    ops = pred.get("ops", {})

    # Ensure length 5 for 5 classes
    while len(votes) < 5:
        votes.append(0)
    while len(dist_sums) < 5:
        dist_sums.append(0.0)

    fig = plt.figure(figsize=(14.2, 8.2), dpi=300)
    gs = GridSpec(2, 2, figure=fig, width_ratios=[1.05, 1.35], height_ratios=[1.12, 1.0], wspace=0.20, hspace=0.30)
    fig.subplots_adjust(top=0.88, bottom=0.06, left=0.04, right=0.97)

    fig.suptitle(
        "图 3：单张玫瑰叶片病害在线识别演示（rose_engine 推理结果）",
        fontsize=14.2,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.955,
    )

    # ---- Left Column (Image + Prediction Badge) ----
    ax_img = fig.add_subplot(gs[:, 0])
    ax_img.imshow(img)
    ax_img.set_xticks([])
    ax_img.set_yticks([])
    for spine in ax_img.spines.values():
        spine.set_edgecolor(PALETTE["navy"])
        spine.set_linewidth(1.8)

    ax_img.set_title("待检查询叶片原图", fontsize=11.0, fontweight="bold", color=PALETTE["navy"], pad=10)

    ops_line = ""
    if ops:
        ops_line = (
            f"\n距离计算：{int(ops.get('dist_calcs', 0)):,} 次 ｜ "
            f"关键比较：{int(ops.get('comparisons', 0)):,} 次 ｜ "
            f"额外内存：{_format_bytes(int(ops.get('extra_bytes', 0)))}"
        )
    summary_text = (
        f"预测结果：{pred_zh} ({pred_en})\n"
        f"K = {k} ｜ 检索后端：{backend} ｜ 索引：{lookup}"
        f"{ops_line}"
    )
    ax_img.text(
        0.50,
        -0.06,
        summary_text,
        transform=ax_img.transAxes,
        ha="center",
        va="top",
        fontsize=9.2,
        fontweight="bold",
        color=PALETTE["navy"],
        linespacing=1.45,
        bbox=dict(boxstyle="round,pad=0.45", facecolor=PALETTE["blue_light"], edgecolor=PALETTE["blue"], lw=1.3),
    )

    # ---- Top-Right: 5-Class Vote Count Horizontal Bar Chart ----
    ax_bar = fig.add_subplot(gs[0, 1])
    _style_bench_ax(ax_bar)
    ax_bar.grid(axis="x", alpha=0.65, zorder=0)
    ax_bar.grid(axis="y", visible=False)

    class_names_zh = [CLASS_ID_TO_ZH[i] for i in range(5)]
    y_pos = np.arange(5)
    bar_colors = [PALETTE["blue"] if i == pred_id else "#CBD5E0" for i in range(5)]
    edge_colors = [PALETTE["navy"] if i == pred_id else "#94A3B8" for i in range(5)]

    ax_bar.barh(
        y_pos,
        votes[:5],
        height=0.58,
        color=bar_colors,
        edgecolor=edge_colors,
        linewidth=1.0,
        zorder=3,
    )
    ax_bar.set_yticks(y_pos)
    ax_bar.set_yticklabels(class_names_zh, fontsize=9.6, fontweight="bold")
    ax_bar.invert_yaxis()

    max_v = max(max(votes[:5]), k, 1)
    ax_bar.set_xlim(0, max_v * 1.48 + 0.5)
    ax_bar.set_xticks(range(0, max_v + 2))
    ax_bar.set_xlabel("近邻投票数 (Votes)")
    ax_bar.set_title("(a) 5 类病害投票统计与同类距离和 (Σd)", fontsize=11.0, color=PALETTE["navy"], pad=8)

    for i in range(5):
        v = int(votes[i])
        ds = float(dist_sums[i])
        txt = f"{v} 票  (Σd = {ds:.4f})" if v > 0 else "0 票"
        ax_bar.text(
            v + max_v * 0.03 + 0.04,
            i,
            txt,
            ha="left",
            va="center",
            fontsize=8.6,
            fontweight="bold" if i == pred_id else "normal",
            color=PALETTE["blue"] if i == pred_id else PALETTE["subtle"],
        )

    # ---- Bottom-Right: Top-K Nearest Neighbors Table ----
    ax_tbl = fig.add_subplot(gs[1, 1])
    ax_tbl.axis("off")
    ax_tbl.set_title(f"(b) Top-{k} 最近邻样本明细表", fontsize=11.0, fontweight="bold", color=PALETTE["navy"], pad=6)

    col_labels = ["排名 (Rank)", "样本编号", "真实类别", "欧氏距离 (Dist)"]
    rows_data: List[List[str]] = []
    for idx_n, nb in enumerate(neighbors):
        rk = nb.get("rank", idx_n + 1)
        sid = str(nb.get("sample_id", "-"))
        lbl_zh = str(nb.get("label_zh") or _label_zh_from_id(int(nb.get("label_id", -1))))
        dist_val = float(nb.get("dist", 0.0))
        rows_data.append([f"#{rk}", sid, lbl_zh, f"{dist_val:.6f}"])
    if not rows_data:
        rows_data.append(["-", "-", "无近邻记录", "-"])

    table = ax_tbl.table(
        cellText=rows_data,
        colLabels=col_labels,
        cellLoc="center",
        loc="upper center",
        colWidths=[0.18, 0.28, 0.26, 0.28],
    )
    table.auto_set_font_size(False)
    font_sz = 9.0 if len(rows_data) <= 5 else (8.0 if len(rows_data) <= 9 else 7.0)
    table.set_fontsize(font_sz)
    table.scale(1.0, 1.65 if len(rows_data) <= 5 else 1.30)

    for (r, c), cell in table.get_celld().items():
        cell.set_edgecolor(PALETTE["border"])
        cell.set_linewidth(0.8)
        if r == 0:
            cell.set_facecolor(PALETTE["navy"])
            cell.set_text_props(color="white", fontweight="bold")
        elif r == 1:
            cell.set_facecolor(PALETTE["blue_light"])
            cell.set_text_props(color=PALETTE["navy"], fontweight="bold")
        else:
            cell.set_facecolor(PALETTE["bg_card"] if r % 2 == 0 else "white")
            cell.set_text_props(color=PALETTE["ink"])

    return _save_figure(fig, out_path, watermark=watermark)


# ---------------------------------------------------------------------------
# Dual 5x5 Confusion Matrix Heatmap (Traditional vs Deep)
# ---------------------------------------------------------------------------


def _read_confusion_csv(csv_path: str | Path) -> Tuple[List[str], np.ndarray]:
    """Read 5x5 confusion matrix CSV per docs/CONTRACTS_CHY.md Section 5."""
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        rows = [r for r in reader if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        raise ValueError(f"Confusion matrix CSV is empty or malformed: {csv_path}")

    header_en = [c.strip() for c in rows[0][1:]]
    n_cls = len(header_en)
    if n_cls == 0 or len(rows) < 1 + n_cls:
        raise ValueError(
            f"Confusion matrix CSV expected {n_cls} data rows, got {len(rows) - 1}: {csv_path}"
        )
    labels_zh = [_label_zh_from_en(name) for name in header_en]
    mat = np.zeros((n_cls, n_cls), dtype=np.int64)
    for r_idx, row in enumerate(rows[1 : 1 + n_cls]):
        if len(row) < 1 + n_cls:
            raise ValueError(
                f"Confusion matrix CSV row {r_idx} has {len(row) - 1} columns, expected {n_cls}: {csv_path}"
            )
        for c_idx in range(n_cls):
            val = int(row[c_idx + 1].strip())
            if val < 0:
                raise ValueError(
                    f"Confusion matrix CSV has negative count ({val}) at ({r_idx}, {c_idx}): {csv_path}"
                )
            mat[r_idx, c_idx] = val
    return labels_zh, mat


def _draw_single_cm(
    ax: plt.Axes,
    mat: np.ndarray,
    labels_zh: List[str],
    panel_title: str,
) -> Any:
    n = mat.shape[0]
    row_sums = mat.sum(axis=1)
    total = int(mat.sum())
    correct = int(np.trace(mat))
    acc = (correct / total * 100.0) if total > 0 else 0.0

    # Row-normalized values for heatmap shading (5x5), plus an extra neutral column for Row Sum
    row_norm = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        if row_sums[i] > 0:
            row_norm[i, :] = mat[i, :] / float(row_sums[i])

    # Build a masked array of shape (n, n+1) so the rightmost column is styled neutrally
    ext_norm = np.ma.masked_all((n, n + 1), dtype=np.float64)
    ext_norm[:, :n] = row_norm

    cmap = plt.get_cmap("Blues").with_extremes(bad=PALETTE["bg_panel"])

    im = ax.imshow(ext_norm, cmap=cmap, vmin=0.0, vmax=1.0, aspect="auto")

    # Grid lines between cells + bold separator before Row Sum column
    ax.set_xticks(np.arange(n + 1))
    ax.set_yticks(np.arange(n))
    ax.set_xticklabels(labels_zh + ["行合计\n(Row Sum)"], fontsize=9.2, fontweight="bold")
    ax.set_yticklabels(labels_zh, fontsize=9.4, fontweight="bold")
    ax.set_xlabel("预测类别 (Predicted)", fontsize=9.8, fontweight="bold", color=PALETTE["navy"], labelpad=8)
    ax.set_ylabel("真实类别 (True)", fontsize=9.8, fontweight="bold", color=PALETTE["navy"], labelpad=8)

    # Minor gridlines for crisp cell borders
    ax.set_xticks(np.arange(-0.5, n + 1, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, n, 1), minor=True)
    ax.grid(which="minor", color="white", linestyle="-", linewidth=1.6)
    ax.tick_params(which="minor", bottom=False, left=False)
    ax.axvline(n - 0.5, color=PALETTE["navy"], linewidth=2.2)

    # Annotate counts & row recall percentages
    for i in range(n):
        for j in range(n):
            val = int(mat[i, j])
            pct = row_norm[i, j] * 100.0
            txt_color = "white" if row_norm[i, j] > 0.55 else PALETTE["ink"]
            ax.text(
                j,
                i,
                f"{val}\n({pct:.1f}%)",
                ha="center",
                va="center",
                fontsize=8.6,
                fontweight="bold" if i == j else "normal",
                color=txt_color,
                linespacing=1.25,
            )
        # Row sum cell
        ax.text(
            n,
            i,
            f"{int(row_sums[i])}",
            ha="center",
            va="center",
            fontsize=9.4,
            fontweight="bold",
            color=PALETTE["navy"],
        )

    ax.set_title(
        f"{panel_title}\nAccuracy = {correct} / {total} ({acc:.2f}%)",
        fontsize=11.0,
        fontweight="bold",
        color=PALETTE["navy"],
        pad=11,
    )
    return im, acc, correct, total


def plot_dual_confusion_matrix(
    cm_trad_csv: str | Path,
    cm_deep_csv: str | Path,
    out_path: str | Path,
    watermark: Optional[str] = None,
) -> Path:
    """Plot side-by-side 5x5 confusion matrix heatmaps (Traditional 18-D vs ResNet18 512-D)."""
    _ensure_style()
    labels_t, mat_t = _read_confusion_csv(cm_trad_csv)
    labels_d, mat_d = _read_confusion_csv(cm_deep_csv)

    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(15.4, 7.0), dpi=300)
    fig.subplots_adjust(wspace=0.26, top=0.80, bottom=0.14, left=0.07, right=0.91)

    im_l, acc_t, _, _ = _draw_single_cm(ax_l, mat_t, labels_t, "(a) 传统 18 维手工特征 (Traditional)")
    im_r, acc_d, _, _ = _draw_single_cm(ax_r, mat_d, labels_d, "(b) ResNet18 512 维深度特征 (Deep)")
    delta = acc_d - acc_t

    # Shared colorbar on the far right
    cbar_ax = fig.add_axes([0.928, 0.16, 0.015, 0.62])
    cbar = fig.colorbar(im_r, cax=cbar_ax)
    cbar.set_label("行归一化召回率 (Row Recall)", fontsize=9.2, color=PALETTE["navy"])
    cbar.ax.tick_params(labelsize=8.4)

    fig.suptitle(
        f"双 5×5 混淆矩阵热力图对比：传统 18 维特征 vs ResNet18 512 维特征（ΔAcc = {delta:+.2f}%）",
        fontsize=13.8,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.955,
    )
    fig.text(
        0.50,
        0.898,
        "每格显示 样本数 (行召回率 %)，最右列为各真实类别行合计 (Row Sum)，便于核对测试集各类样本总数",
        ha="center",
        va="center",
        fontsize=9.3,
        color=PALETTE["muted"],
    )

    return _save_figure(fig, out_path, watermark=watermark)


# ---------------------------------------------------------------------------
# Experiment-1 Flip-Case Analyzer
# ---------------------------------------------------------------------------


def find_flip_cases(
    pred_trad_csv: str | Path,
    pred_deep_csv: str | Path,
    out_csv: str | Path,
) -> Dict[str, Any]:
    """Align trad & deep test predictions by sample_id and export categorized flip cases.

    Categories:
      - trad_wrong_deep_right: Traditional wrong -> Deep right (core positive flips)
      - trad_right_deep_wrong: Traditional right -> Deep wrong (negative flips)
      - both_right: Both correct
      - both_wrong: Both wrong
    """
    trad_path = Path(pred_trad_csv)
    deep_path = Path(pred_deep_csv)

    def _load_preds(p: Path) -> Dict[str, Dict[str, str]]:
        records: Dict[str, Dict[str, str]] = {}
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                sid = row["sample_id"].strip()
                records[sid] = {k: (v.strip() if v is not None else "") for k, v in row.items()}
        return records

    trad_map = _load_preds(trad_path)
    deep_map = _load_preds(deep_path)

    common_ids = sorted(set(trad_map.keys()) & set(deep_map.keys()))
    only_trad = sorted(set(trad_map.keys()) - set(deep_map.keys()))
    only_deep = sorted(set(deep_map.keys()) - set(trad_map.keys()))
    if only_trad or only_deep:
        print(
            f"[WARN] Sample ID mismatch: only_in_trad={len(only_trad)}, only_in_deep={len(only_deep)}; "
            f"analyzing {len(common_ids)} aligned samples.",
            file=sys.stderr,
        )

    cat_priority = {
        "trad_wrong_deep_right": 0,
        "trad_right_deep_wrong": 1,
        "both_wrong": 2,
        "both_right": 3,
    }
    counts = {k: 0 for k in cat_priority}
    rows_out: List[Dict[str, Any]] = []

    for sid in common_ids:
        tr = trad_map[sid]
        dp = deep_map[sid]
        true_id = int(tr["true_label_id"])
        dp_true_id = int(dp["true_label_id"])
        if true_id != dp_true_id:
            raise ValueError(
                f"Ground-truth label mismatch for sample_id={sid}: trad={true_id} vs deep={dp_true_id}"
            )
        trad_pred = int(tr["pred_label_id"])
        deep_pred = int(dp["pred_label_id"])

        trad_ok = trad_pred == true_id
        deep_ok = deep_pred == true_id
        if (not trad_ok) and deep_ok:
            cat = "trad_wrong_deep_right"
        elif trad_ok and (not deep_ok):
            cat = "trad_right_deep_wrong"
        elif trad_ok and deep_ok:
            cat = "both_right"
        else:
            cat = "both_wrong"
        counts[cat] += 1

        rel_path = dp.get("rel_path") or tr.get("rel_path", "")
        rows_out.append(
            {
                "sample_id": sid,
                "category": cat,
                "true_label_id": true_id,
                "true_label_en": CLASS_ID_TO_EN.get(true_id, ""),
                "true_label_zh": _label_zh_from_id(true_id),
                "trad_pred_id": trad_pred,
                "trad_pred_zh": _label_zh_from_id(trad_pred),
                "deep_pred_id": deep_pred,
                "deep_pred_zh": _label_zh_from_id(deep_pred),
                "trad_top1_id": tr.get("top1_neighbor_id", ""),
                "trad_top1_dist": tr.get("top1_dist", ""),
                "deep_top1_id": dp.get("top1_neighbor_id", ""),
                "deep_top1_dist": dp.get("top1_dist", ""),
                "rel_path": rel_path,
            }
        )

    rows_out.sort(key=lambda r: (cat_priority[r["category"]], r["sample_id"]))

    out_p = Path(out_csv)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "sample_id",
        "category",
        "true_label_id",
        "true_label_en",
        "true_label_zh",
        "trad_pred_id",
        "trad_pred_zh",
        "deep_pred_id",
        "deep_pred_zh",
        "trad_top1_id",
        "trad_top1_dist",
        "deep_top1_id",
        "deep_top1_dist",
        "rel_path",
    ]
    with out_p.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows_out)

    total = len(common_ids)
    trad_correct = counts["both_right"] + counts["trad_right_deep_wrong"]
    deep_correct = counts["both_right"] + counts["trad_wrong_deep_right"]
    summary = {
        "total": total,
        "trad_wrong_deep_right": counts["trad_wrong_deep_right"],
        "trad_right_deep_wrong": counts["trad_right_deep_wrong"],
        "both_right": counts["both_right"],
        "both_wrong": counts["both_wrong"],
        "trad_accuracy": (trad_correct / total) if total > 0 else 0.0,
        "deep_accuracy": (deep_correct / total) if total > 0 else 0.0,
        "net_flip_gain": counts["trad_wrong_deep_right"] - counts["trad_right_deep_wrong"],
        "out_csv": str(out_p),
    }

    print(
        f"[Flip-Case Summary] total={total} | "
        f"trad_wrong_deep_right={counts['trad_wrong_deep_right']} | "
        f"trad_right_deep_wrong={counts['trad_right_deep_wrong']} | "
        f"both_right={counts['both_right']} | "
        f"both_wrong={counts['both_wrong']} | "
        f"net_gain={summary['net_flip_gain']:+d} | "
        f"out={out_p}"
    )
    return summary


# ---------------------------------------------------------------------------
# Batch Regeneration from Real Outputs & Watermarked Template Preview
# ---------------------------------------------------------------------------


def render_all_from_outputs(outputs_dir: str | Path, image_path: Optional[str | Path] = None) -> List[Path]:
    """Regenerate every figure whose real input file exists inside outputs_dir."""
    out_root = Path(outputs_dir)
    fig_dir = out_root / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []

    # Architecture & flowchart have no experimental data — always safe to render
    p1 = plot_fig1_system_architecture(fig_dir / "fig1_system_architecture.png")
    generated.append(p1)
    print(f"[OK] Generated {p1}")

    pa1 = plot_figA1_knn_heap_flowchart(fig_dir / "figA1_knn_heap_flowchart.png")
    generated.append(pa1)
    print(f"[OK] Generated {pa1}")

    # Fig S1
    s1_candidates = [out_root / "s1_trace.json", out_root / "traces" / "s1_trace.json"]
    s1_src = next((p for p in s1_candidates if p.is_file()), None)
    if s1_src:
        p = plot_figS1_hash_collision(s1_src, fig_dir / "figS1_hash_collision.png")
        generated.append(p)
        print(f"[OK] Generated {p} from {s1_src}")
    else:
        print(f"[SKIP] Fig S1: missing s1_trace.json under {out_root}")

    # Fig S2
    s2_candidates = [out_root / "s2_trace.json", out_root / "traces" / "s2_trace.json"]
    s2_src = next((p for p in s2_candidates if p.is_file()), None)
    if s2_src:
        p = plot_figS2_maxheap_siftdown(s2_src, fig_dir / "figS2_maxheap_siftdown.png")
        generated.append(p)
        print(f"[OK] Generated {p} from {s2_src}")
    else:
        print(f"[SKIP] Fig S2: missing s2_trace.json under {out_root}")

    # Fig 2
    bench_src = out_root / "bench.json"
    if bench_src.is_file():
        p = plot_fig2_bench_comparison(bench_src, fig_dir / "fig2_bench_comparison.png")
        generated.append(p)
        print(f"[OK] Generated {p} from {bench_src}")
    else:
        print(f"[SKIP] Fig 2: missing {bench_src}")

    # Fig 3
    pred_one_src = out_root / "predict_one.json"
    if pred_one_src.is_file():
        resolved_img: Optional[Path] = Path(image_path) if image_path else None
        if resolved_img is None:
            with pred_one_src.open("r", encoding="utf-8") as fh:
                pj = json.load(fh)
            if pj.get("image_path"):
                cand_img = Path(pj["image_path"])
                if cand_img.is_file():
                    resolved_img = cand_img
        if resolved_img and resolved_img.is_file():
            p = plot_fig3_single_predict_demo(pred_one_src, resolved_img, fig_dir / "fig3_single_predict_demo.png")
            generated.append(p)
            print(f"[OK] Generated {p} from {pred_one_src} + {resolved_img}")
        else:
            print(f"[SKIP] Fig 3: found {pred_one_src} but no valid --image provided")
    else:
        print(f"[SKIP] Fig 3: missing {pred_one_src}")

    # Dual 5x5 CM
    cm_t = out_root / "cm_trad.csv"
    cm_d = out_root / "cm_deep.csv"
    if cm_t.is_file() and cm_d.is_file():
        p = plot_dual_confusion_matrix(cm_t, cm_d, fig_dir / "cm_dual_comparison.png")
        generated.append(p)
        print(f"[OK] Generated {p} from {cm_t} & {cm_d}")
    else:
        print(f"[SKIP] Dual CM: requires both {cm_t} and {cm_d}")

    # Flip cases
    pred_t = out_root / "pred_trad.csv"
    pred_d = out_root / "pred_deep.csv"
    if pred_t.is_file() and pred_d.is_file():
        find_flip_cases(pred_t, pred_d, out_root / "flip_cases.csv")
    else:
        print(f"[SKIP] Flip cases: requires both {pred_t} and {pred_d}")

    return generated


def _create_synthetic_leaf_preview_image(dst_path: Path) -> None:
    """Create a clearly synthetic illustration image for watermarked template preview only."""
    img = Image.new("RGB", (320, 320), (242, 246, 238))
    draw = ImageDraw.Draw(img)
    # Draw stylized green leaf silhouette + dark spots (synthetic preview placeholder)
    draw.ellipse((55, 40, 265, 275), fill=(72, 138, 76), outline=(42, 92, 46), width=4)
    draw.line((160, 45, 160, 298), fill=(52, 108, 55), width=5)
    for y in (100, 145, 190, 230):
        draw.line((160, y, 105, y - 22), fill=(58, 116, 60), width=3)
        draw.line((160, y, 215, y - 22), fill=(58, 116, 60), width=3)
    # Stylized dark spots
    for cx, cy, r in ((125, 130, 16), (195, 165, 20), (145, 210, 14), (185, 115, 11)):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(48, 36, 32), outline=(145, 128, 42), width=3)
    img.save(str(dst_path))


def render_templates_preview(out_dir: str | Path) -> List[Path]:
    """Generate ALL 7 preview figures using clearly watermarked synthetic template fixtures.

    Refuses to write inside `outputs/` to enforce strict anti-fabrication hygiene.
    """
    out_p = Path(out_dir).resolve()
    if "outputs" in [part.lower() for part in out_p.parts]:
        raise ValueError(
            f"Refusing to write synthetic template previews inside an 'outputs' directory: {out_p}"
        )
    out_p.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []

    # 1 & A1: Architecture & Flowchart (no experimental metrics)
    generated.append(plot_fig1_system_architecture(out_p / "fig1_system_architecture.png"))
    generated.append(plot_figA1_knn_heap_flowchart(out_p / "figA1_knn_heap_flowchart.png"))

    with tempfile.TemporaryDirectory(prefix="rose_plot_tpl_") as tmp_str:
        tmp = Path(tmp_str)

        # Synthetic S1 fixture (matches CONTRACTS_CHY.md Section 7)
        s1_fixture = {
            "bucket_count": 8,
            "collision_bucket": 3,
            "inserted_key": "R00099",
            "inserted_row_idx": 99,
            "before": {
                "1": [{"key": "R00005", "row_idx": 5}],
                "3": [{"key": "R00011", "row_idx": 11}],
                "6": [{"key": "R00042", "row_idx": 42}],
            },
            "after": {
                "1": [{"key": "R00005", "row_idx": 5}],
                "3": [{"key": "R00099", "row_idx": 99}, {"key": "R00011", "row_idx": 11}],
                "6": [{"key": "R00042", "row_idx": 42}],
            },
            "lookup_missing_key": "R99999",
            "lookup_missing_comparisons": 2,
        }
        s1_json = tmp / "s1_trace.json"
        s1_json.write_text(json.dumps(s1_fixture, ensure_ascii=False, indent=2), encoding="utf-8")
        generated.append(
            plot_figS1_hash_collision(s1_json, out_p / "figS1_hash_collision.png", watermark=TEMPLATE_WATERMARK_TEXT)
        )

        # Synthetic S2 fixture (matches CONTRACTS_CHY.md Section 7)
        s2_fixture = {
            "k": 3,
            "incoming": {"sample_id": "R00088", "label_id": 1, "dist": 1.1500},
            "evicted": {"sample_id": "R00023", "label_id": 2, "dist": 2.0400},
            "before_heap": [
                {"sample_id": "R00023", "label_id": 2, "dist": 2.0400},
                {"sample_id": "R00010", "label_id": 0, "dist": 1.0200},
                {"sample_id": "R00017", "label_id": 1, "dist": 1.4800},
            ],
            "after_heap": [
                {"sample_id": "R00017", "label_id": 1, "dist": 1.4800},
                {"sample_id": "R00010", "label_id": 0, "dist": 1.0200},
                {"sample_id": "R00088", "label_id": 1, "dist": 1.1500},
            ],
            "comparisons": 3,
            "swaps": 1,
        }
        s2_json = tmp / "s2_trace.json"
        s2_json.write_text(json.dumps(s2_fixture, ensure_ascii=False, indent=2), encoding="utf-8")
        generated.append(
            plot_figS2_maxheap_siftdown(s2_json, out_p / "figS2_maxheap_siftdown.png", watermark=TEMPLATE_WATERMARK_TEXT)
        )

        # Synthetic Bench fixture (matches CONTRACTS_CHY.md Section 4)
        bench_fixture = {
            "k": 3,
            "trials": 3,
            "n_train": 1720,
            "n_test": 491,
            "dim": 512,
            "knn": {
                "sort": {
                    "median_ms": 14.80,
                    "trials_ms": [14.3, 14.8, 15.2],
                    "comparisons": 148200,
                    "dist_calcs": 844520,
                    "extra_bytes": 137600,
                },
                "heap": {
                    "median_ms": 2.95,
                    "trials_ms": [2.88, 2.95, 3.04],
                    "comparisons": 24600,
                    "dist_calcs": 844520,
                    "extra_bytes": 120,
                },
            },
            "lookup": {
                "scan": {
                    "median_ms": 0.96,
                    "trials_ms": [0.92, 0.96, 1.01],
                    "comparisons": 420000,
                    "extra_bytes": 0,
                    "build_ms": 0.0,
                },
                "hash": {
                    "median_ms": 0.075,
                    "trials_ms": [0.070, 0.075, 0.081],
                    "comparisons": 520,
                    "extra_bytes": 65536,
                    "build_ms": 0.14,
                },
            },
        }
        bench_json = tmp / "bench.json"
        bench_json.write_text(json.dumps(bench_fixture, ensure_ascii=False, indent=2), encoding="utf-8")
        generated.append(
            plot_fig2_bench_comparison(bench_json, out_p / "fig2_bench_comparison.png", watermark=TEMPLATE_WATERMARK_TEXT)
        )

        # Synthetic Fig 3 fixture (matches CONTRACTS_CHY.md Section 3)
        pred_fixture = {
            "pred_label_id": 0,
            "pred_label_en": "Black Spot",
            "pred_label_zh": "黑斑病",
            "k": 3,
            "backend": "heap",
            "lookup": "hash",
            "votes": [2, 1, 0, 0, 0],
            "dist_sums": [1.084200, 0.691500, 0.0, 0.0, 0.0],
            "neighbors": [
                {"rank": 1, "row_idx": 12, "sample_id": "R00012", "label_id": 0, "label_en": "Black Spot", "label_zh": "黑斑病", "dist": 0.492100},
                {"rank": 2, "row_idx": 84, "sample_id": "R00084", "label_id": 0, "label_en": "Black Spot", "label_zh": "黑斑病", "dist": 0.592100},
                {"rank": 3, "row_idx": 219, "sample_id": "R00219", "label_id": 1, "label_en": "Downy Mildew", "label_zh": "霜霉病", "dist": 0.691500},
            ],
            "ops": {"dist_calcs": 1720, "comparisons": 3456, "swaps_or_moves": 42, "extra_bytes": 120},
            "stub_mode": False,
        }
        pred_json = tmp / "predict_one.json"
        pred_json.write_text(json.dumps(pred_fixture, ensure_ascii=False, indent=2), encoding="utf-8")
        preview_img = tmp / "synthetic_leaf.png"
        _create_synthetic_leaf_preview_image(preview_img)
        generated.append(
            plot_fig3_single_predict_demo(
                pred_json, preview_img, out_p / "fig3_single_predict_demo.png", watermark=TEMPLATE_WATERMARK_TEXT
            )
        )

        # Synthetic Dual 5x5 CM fixtures (matches CONTRACTS_CHY.md Section 5)
        cm_trad_csv = tmp / "cm_trad.csv"
        cm_trad_csv.write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,45,6,5,4,7\n"
            "Downy Mildew,5,42,7,5,4\n"
            "Dry Leaf,6,8,108,10,11\n"
            "Healthy Leaf,4,6,8,107,8\n"
            "Insect Hole,5,6,9,7,58\n",
            encoding="utf-8",
        )
        cm_deep_csv = tmp / "cm_deep.csv"
        cm_deep_csv.write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,60,2,1,2,2\n"
            "Downy Mildew,1,55,3,2,2\n"
            "Dry Leaf,2,3,130,3,5\n"
            "Healthy Leaf,1,1,2,127,2\n"
            "Insect Hole,2,2,4,3,74\n",
            encoding="utf-8",
        )
        generated.append(
            plot_dual_confusion_matrix(
                cm_trad_csv, cm_deep_csv, out_p / "cm_dual_comparison.png", watermark=TEMPLATE_WATERMARK_TEXT
            )
        )

    return generated


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Rose Leaf Disease Detection — 300 DPI Publication Plots & Flip-Case Analyzer"
    )
    parser.add_argument("--fig1", metavar="OUT_PNG", help="Generate Fig 1 (system architecture)")
    parser.add_argument("--figA1", metavar="OUT_PNG", help="Generate Fig A1 (KNN / MaxHeap flowchart)")
    parser.add_argument("--figS1", metavar="S1_JSON", help="Generate Fig S1 from s1_trace.json (requires --out)")
    parser.add_argument("--figS2", metavar="S2_JSON", help="Generate Fig S2 from s2_trace.json (requires --out)")
    parser.add_argument("--fig2", metavar="BENCH_JSON", help="Generate Fig 2 from bench.json (requires --out)")
    parser.add_argument(
        "--fig3", metavar="PRED_JSON", help="Generate Fig 3 from predict-one JSON (requires --image and --out)"
    )
    parser.add_argument("--image", metavar="IMG_PATH", help="Query image path for --fig3 or --all-from-outputs")
    parser.add_argument("--cm-dual", action="store_true", help="Generate dual 5x5 confusion matrix heatmap")
    parser.add_argument("--cm-trad", metavar="CSV", help="Traditional 5x5 confusion matrix CSV")
    parser.add_argument("--cm-deep", metavar="CSV", help="Deep 5x5 confusion matrix CSV")
    parser.add_argument("--out", metavar="OUT_PNG", help="Output PNG path for single-figure commands")

    parser.add_argument("--find-flips", action="store_true", help="Run Experiment-1 flip-case analyzer")
    parser.add_argument("--pred-trad", metavar="CSV", help="Traditional test predictions CSV")
    parser.add_argument("--pred-deep", metavar="CSV", help="Deep test predictions CSV")
    parser.add_argument("--out-csv", metavar="OUT_CSV", help="Output flip-case CSV path")

    parser.add_argument(
        "--all-from-outputs",
        action="store_true",
        help="Regenerate every figure whose real input exists in --outputs-dir",
    )
    parser.add_argument("--outputs-dir", default="outputs", help="Real outputs directory (default: outputs)")

    parser.add_argument(
        "--render-templates-preview",
        action="store_true",
        help="Render all 7 figures into --out-dir using clearly watermarked synthetic templates",
    )
    parser.add_argument(
        "--out-dir",
        default="tests/_preview_plots",
        help="Target directory for --render-templates-preview (default: tests/_preview_plots)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_utf8_stdio()
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    active_font = configure_matplotlib_style()

    did_work = False

    if args.fig1:
        p = plot_fig1_system_architecture(args.fig1)
        print(f"[OK] Fig 1 -> {p} (font={active_font})")
        did_work = True

    if args.figA1:
        p = plot_figA1_knn_heap_flowchart(args.figA1)
        print(f"[OK] Fig A1 -> {p} (font={active_font})")
        did_work = True

    if args.figS1:
        if not args.out:
            parser.error("--figS1 requires --out <png>")
        p = plot_figS1_hash_collision(args.figS1, args.out)
        print(f"[OK] Fig S1 -> {p} (font={active_font})")
        did_work = True

    if args.figS2:
        if not args.out:
            parser.error("--figS2 requires --out <png>")
        p = plot_figS2_maxheap_siftdown(args.figS2, args.out)
        print(f"[OK] Fig S2 -> {p} (font={active_font})")
        did_work = True

    if args.fig2:
        if not args.out:
            parser.error("--fig2 requires --out <png>")
        p = plot_fig2_bench_comparison(args.fig2, args.out)
        print(f"[OK] Fig 2 -> {p} (font={active_font})")
        did_work = True

    if args.fig3:
        if not args.image or not args.out:
            parser.error("--fig3 requires both --image <img_path> and --out <png>")
        p = plot_fig3_single_predict_demo(args.fig3, args.image, args.out)
        print(f"[OK] Fig 3 -> {p} (font={active_font})")
        did_work = True

    if args.cm_dual:
        if not args.cm_trad or not args.cm_deep or not args.out:
            parser.error("--cm-dual requires --cm-trad, --cm-deep, and --out")
        p = plot_dual_confusion_matrix(args.cm_trad, args.cm_deep, args.out)
        print(f"[OK] Dual CM -> {p} (font={active_font})")
        did_work = True

    if args.find_flips:
        if not args.pred_trad or not args.pred_deep or not args.out_csv:
            parser.error("--find-flips requires --pred-trad, --pred-deep, and --out-csv")
        find_flip_cases(args.pred_trad, args.pred_deep, args.out_csv)
        did_work = True

    if args.all_from_outputs:
        paths = render_all_from_outputs(args.outputs_dir, image_path=args.image)
        print(f"[OK] Batch rendered {len(paths)} figure(s) (font={active_font})")
        did_work = True

    if args.render_templates_preview:
        paths = render_templates_preview(args.out_dir)
        print(f"[OK] Rendered {len(paths)} preview figure(s) into {args.out_dir} (font={active_font})")
        for p in paths:
            print(f"  - {p}")
        did_work = True

    if not did_work:
        parser.print_help()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
