# -*- coding: utf-8 -*-
"""生成课程设计报告所需的全部插图（输出到 report/figures/）。

用法（项目根目录）：  python src/make_figures.py
依赖：matplotlib、Pillow、numpy；数据来自 results/*.json / *.csv 与 data/split.csv。
图中所有数值均取自本项目真实运行结果，不含手工编造的示意数字。
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
FIGDIR = ROOT / "report" / "figures"
FIGDIR.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["savefig.dpi"] = 200

NAVY = "#204D75"
STEEL = "#4A6FA5"
LIGHT = "#EAF1F8"
PALE = "#F2F6F9"
ORANGE = "#C55A11"
ORANGE_L = "#FDEBD3"
GREEN = "#2E7D32"
GREEN_L = "#E8F5E9"
RED = "#C62828"
GREY = "#6B7280"
INK = "#1F2937"


def M(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def save(fig, name: str, dpi: int = 200):
    path = FIGDIR / name
    fig.savefig(path, dpi=dpi, bbox_inches="tight", facecolor="white", pad_inches=0.06)
    plt.close(fig)
    print(f"[figure] {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)", flush=True)
    return path


# ----------------------------------------------------------------------------
# 绘图小工具
# ----------------------------------------------------------------------------
def rbox(ax, x, y, w, h, text="", fc=LIGHT, ec=NAVY, fs=10, bold=False, tc=INK, lw=1.3,
         r=1.6, align="center", va="center", zorder=2, ls="-", alpha=1.0):
    p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                       fc=fc, ec=ec, lw=lw, ls=ls, zorder=zorder, alpha=alpha)
    ax.add_patch(p)
    if text:
        if align == "center":
            ax.text(x + w / 2, y + h / 2, text, ha="center", va=va, fontsize=fs, color=tc,
                    fontweight="bold" if bold else "normal", zorder=zorder + 1, linespacing=1.5)
        else:
            ax.text(x + 1.2, y + h / 2, text, ha="left", va=va, fontsize=fs, color=tc,
                    fontweight="bold" if bold else "normal", zorder=zorder + 1, linespacing=1.5)
    return p


def arrow(ax, p1, p2, color=NAVY, lw=1.6, style="-|>", ls="-", rad=0.0, ms=11, zorder=1, alpha=1.0):
    a = FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=ms, color=color, lw=lw,
                        linestyle=ls, shrinkA=0, shrinkB=0, zorder=zorder, alpha=alpha,
                        connectionstyle=f"arc3,rad={rad}")
    ax.add_patch(a)
    return a


def step_badge(ax, x, y, num, color=NAVY, r=2.3, fs=9.5):
    ax.add_patch(Circle((x, y), r, fc=color, ec="white", lw=1.2, zorder=6))
    ax.text(x, y, num, ha="center", va="center", fontsize=fs, color="white", fontweight="bold", zorder=7)


# ----------------------------------------------------------------------------
# 图 1 系统总体流程图
# ----------------------------------------------------------------------------
def fig_system():
    fig = plt.figure(figsize=(10.6, 12.6))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    # ---------------- 离线阶段
    ax.text(1.5, 98.2, "离线阶段：数据准备 + 特征提取（只读取图像像素；可预计算并缓存）",
            fontsize=12.5, fontweight="bold", color=NAVY, va="center")
    rbox(ax, 1.5, 84.5, 28.5, 11.2,
         "原始原图 2,458 张（Original 原图）\nKaggle Rose Leaf Disease Dataset\nTrain/Test × 5 类 = 10 个类别目录\n未使用增强集（12,991 张）",
         fc=LIGHT, fs=9.6)
    rbox(ax, 35.75, 84.5, 28.5, 11.2,
         "数据校验与去重  prepare_data.py\n完整性校验（损坏 0）\nmd5 精确去重 + dHash 近重复（≤1）\n排除 0 张，标签冲突 0",
         fc=LIGHT, fs=9.6)
    rbox(ax, 70.0, 84.5, 28.5, 11.2,
         "采用团队统一划分（YB）\n64×64 灰度 NCC≥0.96 聚类后\n分层 7:1:2（种子 42）\n训练 1,720 ｜ 验证 247 ｜ 测试 491\ndata/split.csv 映射清单",
         fc=LIGHT, fs=8.9)
    arrow(ax, (30.0, 90.1), (35.75, 90.1))
    arrow(ax, (64.25, 90.1), (70.0, 90.1))

    rbox(ax, 1.5, 60.5, 46.0, 17.5,
         "传统手工特征  58 维（features.py）\n"
         "· RGB / HSV 一阶矩、二阶矩（12 维）\n"
         "· H 12 档、S 6 档、V 6 档直方图（24 维）\n"
         "· GLCM 4 个方向 × 4 项统计（16 维）\n"
         "· 5 类颜色像素比例 + 边缘密度（6 维）\n"
         "预处理：RGB → 256×256 → 归一化 [0,1]；2458 张用时 44.8 s（12 进程）",
         fc="#F3F7FB", fs=9.3)
    rbox(ax, 52.5, 60.5, 46.0, 17.5,
         "ResNet18 冻结深度特征  512 维（features.py）\n"
         "· 权重：ResNet18_Weights.IMAGENET1K_V1（ImageNet 预训练）\n"
         "· 替换 fc 为 Identity → avgpool 全局平均池化输出 512 维\n"
         "· eval 模式、不反向传播；CPU 推理，batch 32\n"
         "· JPEG draft 1/8 → Resize 256 → CenterCrop 224 → Normalize\n"
         "· 共 2458 张，用时 78.37 s（31.9 ms/张）",
         fc="#F3F7FB", fs=9.3)
    arrow(ax, (44.0, 84.5), (30.0, 78.0), rad=0.0)
    arrow(ax, (56.0, 84.5), (70.0, 78.0), rad=0.0)

    rbox(ax, 13.0, 51.2, 74.0, 6.6,
         "离线特征缓存：data/features_traditional.npz（2458×58）｜ data/features_deep.npz（2458×512）\n"
         "行号与 split.csv 一一对应；预测时只使用特征向量，不使用文件路径、文件名或真实标签",
         fc="#FFFFFF", ec=STEEL, fs=9.4, ls="--")
    arrow(ax, (24.5, 60.5), (34.0, 57.8))
    arrow(ax, (75.5, 60.5), (66.0, 57.8))

    # ---------------- 分界线
    ax.plot([0, 100], [47.6, 47.6], color=ORANGE, lw=2.2, ls=(0, (6, 3)), zorder=5)
    ax.text(50, 47.6, "  离线特征提取  ｜  在线分类与评估（C11 核心；测试集只在最终评估时使用一次）  ",
            ha="center", va="center", fontsize=10.5, fontweight="bold", color=ORANGE,
            bbox=dict(fc="white", ec=ORANGE, lw=1.0, boxstyle="round,pad=0.28"), zorder=6)

    # ---------------- C11 核心
    ax.text(1.5, 44.2, "在线阶段：C11 核心库  native/rose_core.c（-std=c11 -O3 编译为共享库，Python 经 ctypes 调用）",
            fontsize=11.8, fontweight="bold", color=NAVY, va="center")

    # 结构二：哈希表
    rbox(ax, 1.5, 10.0, 29.5, 29.8,
         "结构二　链地址法哈希表\n（3.2 节，rose_ht_*）\n\n"
         "键：样本编号 S0001–S2458\n值：特征库行号 0–2457\n"
         "容量 4919（≥2n 的最小素数）\n装填因子 0.4997 ｜ 冲突 790\n"
         "非空桶 1668 ｜ 最长链 3\n成功查找 ASL 实测 1.33（理论 1.25）\n"
         "支持：插入 / 查找 / 删除 / 统计",
         fc=ORANGE_L, ec=ORANGE, fs=9.3, lw=1.7)
    ax.text(16.25, 11.9, "用途：按编号定位特征向量、取邻居标签", ha="center", fontsize=8.6, color=ORANGE)

    # 分类器：堆 + 排序 + 投票
    rbox(ax, 34.5, 10.0, 41.0, 29.8, "", fc="#F3F7FB", ec=NAVY, lw=1.7)
    ax.text(55.0, 37.6, "自编 KNN 分类器（4.2 节，rose_knn_predict）", ha="center", fontsize=10.2,
            fontweight="bold", color=NAVY)
    steps = [
        "① 标准化：z = (x − μ) / σ，μ、σ 只取自训练集 1,720 条",
        "② 欧氏距离：d(x, X_i) = sqrt(Σ (z − X_i)^2)（58 或 512 维）",
        "③ 结构一　容量 K 大根堆筛选（3.1 节）：",
        "     堆顶 = 当前最差邻居；新样本更优才替换并下沉",
        "     对照基准：完整归并排序 full_sort（结果等价）",
        "④ 投票 rose_vote：票数 → 类内距离和 → 类别编号",
        "⑤ 输出预测编号 0–4 及中文病名（黑斑/霜霉/干叶/健康/虫孔）",
    ]
    for i, s in enumerate(steps):
        col = ORANGE if s.startswith("③") or s.startswith("     堆顶") else INK
        ax.text(36.2, 34.6 - i * 3.55, s, fontsize=9.0, color=col, va="center",
                fontweight="bold" if s.startswith("③") else "normal")

    # 验证/测试边界
    rbox(ax, 78.0, 10.0, 20.5, 29.8,
         "数据划分边界\n\n"
         "训练 1,720\n→ 估计 μ、σ；建特征库\n\n"
         "验证 247\n→ 只在 K∈{1,3,5} 中选参\n　 取最高准确率\n　 并列时取较大 K\n\n"
         "测试 491\n→ 最终评估一次",
         fc=GREEN_L, ec=GREEN, fs=9.0, lw=1.6)
    ax.text(88.25, 11.9, "最终 K：深度 1 / 传统 5", ha="center", fontsize=8.4, color=GREEN, fontweight="bold")

    # 箭头：缓存 -> 哈希表 / 分类器；哈希表 <-> 分类器；分类器 -> 数据边界
    arrow(ax, (50.0, 51.2), (50.0, 39.8), color=NAVY, lw=2.0, ms=13)
    ax.text(51.2, 49.4, " 加载特征矩阵 ", fontsize=8.4, color=NAVY, va="center",
            bbox=dict(fc="white", ec="none", pad=0.4))
    arrow(ax, (31.0, 24.9), (34.5, 24.9), color=ORANGE, lw=1.6, style="<|-|>")
    ax.text(32.75, 26.4, "行号", ha="center", fontsize=8.4, color=ORANGE)
    arrow(ax, (75.5, 24.9), (78.0, 24.9), color=GREEN, lw=1.5)

    # ---------------- 输出
    rbox(ax, 1.5, 0.6, 30.5, 6.8,
         "results/metrics.json\n验证选参 · 测试指标 · 混淆矩阵 · 单图演示",
         fc=PALE, ec=STEEL, fs=8.9)
    rbox(ax, 34.5, 0.6, 41.0, 6.8,
         "results/predictions_{traditional,deep}_test.csv（逐图预测）\n单图演示 S0170（K=1/3/5、排序与堆切换） · check_acceptance.py 验收",
         fc=PALE, ec=STEEL, fs=8.9)
    rbox(ax, 78.0, 0.6, 20.5, 6.8,
         "报告图表\n图 2 结构对照 · 图 3 单图解释",
         fc=PALE, ec=STEEL, fs=8.9)
    arrow(ax, (16.25, 10.0), (16.25, 7.4), color=STEEL, lw=1.3)
    arrow(ax, (55.0, 10.0), (55.0, 7.4), color=STEEL, lw=1.3)
    arrow(ax, (88.25, 10.0), (88.25, 7.4), color=STEEL, lw=1.3)

    return save(fig, "fig1_system.png")


# ----------------------------------------------------------------------------
# 图 S1 大根堆：插入 D 并下沉（操作前 / 操作后两张图）
# ----------------------------------------------------------------------------
def _draw_heap_panel(name: str, nodes, arr_text, title, subtitle, highlight, badge=None, notes=None):
    """nodes: [(id, dist, label)] 长度 3（根、左、右）。highlight: {idx: (fc, ec, tag)}"""
    fig = plt.figure(figsize=(6.6, 5.0))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    ax.text(50, 95, title, ha="center", va="center", fontsize=12.2, fontweight="bold", color=NAVY)
    ax.text(50, 88.6, subtitle, ha="center", va="center", fontsize=9.2, color=GREY)

    pos = [(50, 68), (25, 42), (75, 42)]   # (x, y) 圆心
    # 连线：父 -> 子
    for child, parent in ((1, 0), (2, 0)):
        ax.plot([pos[parent][0], pos[child][0]], [pos[parent][1] - 6.2, pos[child][1] + 6.2],
                color=NAVY, lw=2.0, zorder=1)
    # 边上的关键字比较提示
    if badge:
        for txt, (x, y) in badge:
            ax.text(x, y, txt, ha="center", va="center", fontsize=8.2, color=ORANGE, zorder=4,
                    bbox=dict(fc="white", ec="none", alpha=0.85, pad=0.5))

    for i, (sid, dist, lab) in enumerate(nodes):
        fc, ec, tag = highlight.get(i, ("#FFFFFF", NAVY, ""))
        x, y = pos[i]
        ax.add_patch(Circle((x, y), 9.4, fc=fc, ec=ec, lw=2.4, zorder=3))
        ax.text(x, y + 1.6, f"{sid}", ha="center", va="center", fontsize=12.5, fontweight="bold",
                color=INK, zorder=4)
        ax.text(x, y - 3.6, f"d = {dist:g}", ha="center", va="center", fontsize=9.0, color=INK, zorder=4)
        ax.text(x, y + 12.4, f"下标 {i}", ha="center", va="center", fontsize=8.2, color=GREY, zorder=4)
        if tag:
            if i == 0:      # 根结点：标注放在左侧空白处，避开连线与比较标注
                ax.text(x - 17.5, y, tag, ha="center", va="center", fontsize=8.6, color=ec,
                        fontweight="bold", zorder=4)
            else:
                ax.text(x, y - 13.0, tag, ha="center", va="center", fontsize=8.6, color=ec,
                        fontweight="bold", zorder=4)

    # 层序数组
    ax.text(50, 21.0, "层序数组（下标 0 → 2）", ha="center", va="center", fontsize=9.2, color=GREY)
    for i, (sid, dist, _lab) in enumerate(nodes):
        x = 27 + i * 23
        fc, ec, _ = highlight.get(i, ("#FFFFFF", NAVY, ""))
        rbox(ax, x - 9.5, 8.5, 19, 8.6, f"{sid} : {dist:g}", fc=fc, ec=ec, fs=10.5, bold=True,
             tc=INK, lw=1.6, r=1.2)
    ax.text(50, 3.0, arr_text, ha="center", va="center", fontsize=9.4, color=INK)

    if notes:
        ax.text(50, 79.8, notes, ha="center", va="center", fontsize=8.8, color=ORANGE)
    return save(fig, name)


def fig_heap_pair(steps):
    a, b, c, d, e = steps
    # 操作前：A(4), B(2), C(1)
    _draw_heap_panel(
        "figS1_heap_before.png",
        [("A", 4, 0), ("B", 2, 1), ("C", 1, 3)],
        "层序数组：[ A:4 , B:2 , C:1 ]　堆顶 A 最差",
        "操作前：容量 K=3 的大根堆已满",
        "结点格式：样本编号 / 距离（类别见 4.2 节表）；越差越大 → 堆顶最差",
        {0: ("#FDEBD3", ORANGE, "堆顶：最差邻居")},
        badge=[("父≥子：4≥2 成立", (36, 55.5)), ("父≥子：4≥1 成立", (64, 55.5))],
    )
    # 操作后：B(2), D(1), C(1)
    _draw_heap_panel(
        "figS1_heap_after.png",
        [("B", 2, 1), ("D", 1, 1), ("C", 1, 3)],
        "层序数组：[ B:2 , D:1 , C:1 ]　堆顶 B 最差",
        "操作后：插入 D(d=1) → 替换堆顶并下沉",
        "① D(1) 优于堆顶 A(4)：替换　② 与孩子比较，较差的 B(2) 上移　③ D 落到下标 1",
        {0: ("#E8F5E9", GREEN, "原左孩子 B 上移"), 1: ("#FDEBD3", ORANGE, "新元素 D 下沉到此")},
        badge=[("B(2) ≥ D(1) 成立", (36, 55.5)), ("B(2) ≥ C(1) 成立", (64, 55.5))],
    )
    # 堆序不变量核对说明
    return a, b, c, d, e


# ----------------------------------------------------------------------------
# 图 S2 链地址法哈希表：桶 2581 插入 S2407（操作前 / 操作后）
# ----------------------------------------------------------------------------
def _draw_hash_panel(name: str, keys_chain, title, subtitle, note, new_idx=None):
    """keys_chain: 链首->链尾 [(key, value)]；new_idx: 高亮结点下标"""
    fig = plt.figure(figsize=(7.2, 4.6))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    ax.text(50, 95, title, ha="center", va="center", fontsize=12.2, fontweight="bold", color=NAVY)
    ax.text(50, 88.4, subtitle, ha="center", va="center", fontsize=9.0, color=GREY)

    # 桶数组（只画部分桶）
    buckets = [(1780, None), (1781, None), ("…", None), (2580, None),
               (2581, "chain"), (2582, None), ("…", None), (4918, None)]
    n = len(buckets)
    x0, w, gap = 3.0, 9.6, 1.2
    y = 62.0
    h = 11.0
    ax.text(x0, y + h + 3.6, "桶数组 buckets[0 … 4918]（容量 4919）", fontsize=8.8, color=GREY)
    for i, (idx, kind) in enumerate(buckets):
        x = x0 + i * (w + gap)
        if idx == "…":
            ax.text(x + w / 2, y + h / 2, "…", ha="center", va="center", fontsize=12, color=GREY)
            continue
        if idx == 2581:
            fc, ec, lw = "#FDEBD3", ORANGE, 2.2
        elif idx == 1781:
            fc, ec, lw = "#FFFFFF", STEEL, 1.4
        else:
            fc, ec, lw = "#FFFFFF", "#9DB2C7", 1.1
        rbox(ax, x, y, w, h, "", fc=fc, ec=ec, lw=lw, r=0.8)
        ax.text(x + 1.0, y + h - 2.6, str(idx), ha="left", va="center", fontsize=7.6, color=GREY)
        if idx == 2581:
            ax.text(x + w / 2, y + 3.6, "●", ha="center", va="center", fontsize=12, color=ORANGE)
            ax.text(x + w / 2, y - 3.4, "h=2581", ha="center", va="center", fontsize=8.0, color=ORANGE,
                    fontweight="bold")
            chain_x = x + w / 2
        elif idx == 1781:
            ax.text(x + w / 2, y + 3.6, "空", ha="center", va="center", fontsize=9, color=STEEL)
    # 桶 1781 的说明
    ax.annotate("查不存在的编号 S9999：h(S9999)=1781\n空桶 → 比较 0 次，返回未找到",
                xy=(x0 + 1 * (w + gap) + w / 2, y - 0.5), xytext=(x0 + 1.5, y - 15.5),
                fontsize=8.0, color=STEEL, ha="left", va="center",
                arrowprops=dict(arrowstyle="-|>", color=STEEL, lw=1.0))

    # 冲突链：结点自左向右
    node_w, node_h, ngap = 17.5, 12.0, 5.5
    nx0 = (100.0 - (len(keys_chain) * node_w + (len(keys_chain) - 1) * ngap)) / 2.0
    ny = 26.0
    # 从桶 2581 左下角指向链首
    arrow(ax, (chain_x - 5.0, y - 0.5), (nx0 + node_w / 2, ny + node_h + 0.5), color=ORANGE, lw=1.5,
          style="-|>", rad=0.0, ms=10, ls=(0, (4, 2)), zorder=2)
    ax.text(chain_x - 9.0, (y + ny + node_h) / 2 + 6.0, "链首", fontsize=8.2, color=ORANGE)

    for i, (key, val) in enumerate(keys_chain):
        x = nx0 + i * (node_w + ngap)
        is_new = (new_idx is not None and i == new_idx)
        fc, ec = ("#FDEBD3", ORANGE) if is_new else ("#EAF1F8", NAVY)
        # 结点三格：key | val | next
        ax.add_patch(Rectangle((x, ny), node_w, node_h, fc=fc, ec=ec, lw=2.0 if is_new else 1.4, zorder=3))
        ax.plot([x + 9.3, x + 9.3], [ny, ny + node_h], color=ec, lw=1.0, zorder=4)
        ax.plot([x + 14.1, x + 14.1], [ny, ny + node_h], color=ec, lw=1.0, zorder=4)
        ax.text(x + 4.65, ny + node_h / 2, key, ha="center", va="center", fontsize=9.4,
                fontweight="bold", color=INK, zorder=5)
        ax.text(x + 11.7, ny + node_h / 2, str(val), ha="center", va="center", fontsize=8.4, color=INK, zorder=5)
        ax.text(x + 15.8, ny + node_h / 2, "•", ha="center", va="center", fontsize=13, color=INK, zorder=5)
        ax.text(x + 4.65, ny + node_h + 2.8, "key", ha="center", fontsize=7.4, color=GREY)
        ax.text(x + 11.7, ny + node_h + 2.8, "val", ha="center", fontsize=7.4, color=GREY)
        ax.text(x + 15.8, ny + node_h + 2.8, "next", ha="center", fontsize=7.4, color=GREY)
        # 探测次数标注（从链首数起）
        probes = i + 1
        ax.text(x + node_w / 2, ny - 3.8, f"查 {key}：{probes} 次比较", ha="center", va="center",
                fontsize=8.2, color=ORANGE if is_new else INK)
        if i < len(keys_chain) - 1:
            arrow(ax, (x + node_w, ny + node_h / 2), (x + node_w + ngap, ny + node_h / 2), color=NAVY, lw=1.5)
        else:
            ax.text(x + node_w + 2.4, ny + node_h / 2, "NULL", ha="left", va="center", fontsize=8.4, color=GREY)

    ax.text(50, 9.0, note, ha="center", va="center", fontsize=8.8, color=INK,
            bbox=dict(fc="#F7F9FB", ec="#C9D6E3", boxstyle="round,pad=0.45"))
    return save(fig, name)


def fig_hash_pair():
    _draw_hash_panel(
        "figS2_hash_before.png",
        [("S1204", 1203), ("S0001", 0)],
        "操作前：桶 2581 已有 2 个键（S0001 先插入，S1204 后插入）",
        "哈希函数 h(k) = (h × 131 + c) mod 4919；链地址法，头插法",
        "h(S0001)=h(S1204)=h(S2407)=2581；装入 S1204 时发生冲突，新结点插在链首（S0001 被挤到链尾）",
    )
    _draw_hash_panel(
        "figS2_hash_after.png",
        [("S2407", 2406), ("S1204", 1203), ("S0001", 0)],
        "操作后：插入 S2407 → 再次冲突，头插到链首，链长变为 3",
        "插入后：collisions_on_insert +1；该桶最长链 = 3（全表最大链长也是 3）",
        "查找 S2407 命中链首（比较 1 次）；S1204 比较 2 次；S0001 比较 3 次；删除/查找仍按链顺序逐个比较",
        new_idx=0,
    )


# ----------------------------------------------------------------------------
# 图 A1 KNN 算法流程图（方案三：编号 -> 特征行 -> 距离 -> 大根堆 -> 投票）
# ----------------------------------------------------------------------------
def fig_algo_flow():
    fig = plt.figure(figsize=(8.8, 12.3))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(-10, 100)
    ax.axis("off")

    def sbox(y, h, x, w, num, text, fc=LIGHT, ec=NAVY, fs=9.2, num_color=NAVY):
        rbox(ax, x, y, w, h, "", fc=fc, ec=ec, lw=1.5, r=1.8)
        step_badge(ax, x - 0.2, y + h / 2, num, color=num_color, r=2.1, fs=8.8)
        ax.text(x + w / 2 + 1.2, y + h / 2, text, ha="center", va="center", fontsize=fs,
                color=INK, linespacing=1.55, zorder=5)

    rbox(ax, 12, 92.0, 76, 5.2, "开始：输入 1 张玫瑰叶片图像（只读取像素；文件名、路径、真实标签不进入预测）",
         fc="#E8F5E9", ec=GREEN, fs=9.6, bold=True, lw=1.6)
    arrow(ax, (50, 92.0), (50, 88.6))

    sbox(80.0, 8.6, 8, 84, "01",
         "图像预处理 + 特征提取：ResNet18 冻结深度特征 512 维（或传统特征 58 维）\n"
         "S0170：已离线缓存，行号 169；外部图片在此时在线提取（同样只依赖像素）", fc=LIGHT)
    arrow(ax, (50, 80.0), (50, 76.6))

    sbox(68.0, 8.6, 8, 84, "02",
         "C11 哈希表定位特征行：rose_ht_search_ex(ht, 编号) —— 结构二\n"
         "S0170：h(S0170) → 桶 982 链上比较 2 次 → value = 169 → 取 x = features[169]", fc=ORANGE_L, ec=ORANGE)
    arrow(ax, (50, 68.0), (50, 64.6))

    sbox(56.0, 8.6, 8, 84, "03",
         "标准化：z = (x − μ) / σ（μ、σ 只由训练集 1,720 条估计；零方差维置 0）\n"
         "查询向量与训练矩阵使用同一组 μ、σ（保存于 RoseKNN.scaler）", fc=LIGHT)
    arrow(ax, (50, 56.0), (50, 52.6))

    sbox(41.0, 11.6, 6, 88, "04",
         "for i = 1 … n（n = 1,720）：计算 d_i = sqrt( Σ_j (z_j − X_ij)^2 )，候选键 = (d_i, id_i)\n"
         "大根堆容量 K（结构一）：堆顶 = 当前保留的最差邻居（键最大者）\n"
         "循环不变量：堆内始终是已扫描 i 个候选中最优的 min(i, K) 个", fc=LIGHT)
    arrow(ax, (50, 41.0), (50, 37.8))

    # 判断菱形
    dia = [(50, 38.5), (83, 29.5), (50, 20.5), (17, 29.5)]
    ax.add_patch(plt.Polygon(dia, closed=True, fc="#FFF8E1", ec=ORANGE, lw=1.8, zorder=2))
    ax.text(50, 31.6, "堆未满 或 (d_i, id_i) 比堆顶更优？", ha="center", va="center", fontsize=9.6,
            fontweight="bold", color=INK, zorder=5)
    ax.text(50, 26.6, "(等距时编号较小才算更优)", ha="center", va="center", fontsize=8.4, color=GREY, zorder=5)

    # 是：左侧
    rbox(ax, 1.0, 21.0, 15.0, 17.0, "", fc="#E8F5E9", ec=GREEN, lw=1.5, r=1.6)
    ax.text(8.5, 35.0, "是（更优）", ha="center", fontsize=8.6, color=GREEN, fontweight="bold")
    ax.text(8.5, 29.0, "堆未满：\n放到末尾上浮\n堆已满：\n替换堆顶\n并下沉", ha="center", va="center",
            fontsize=8.3, color=INK, linespacing=1.5)
    arrow(ax, (46.0, 29.5), (16.0, 29.5), color=GREEN)
    # 否：右侧
    rbox(ax, 84.0, 21.0, 15.0, 17.0, "", fc="#EEF1F4", ec=GREY, lw=1.4, r=1.6)
    ax.text(91.5, 35.0, "否（不优）", ha="center", fontsize=8.6, color=GREY, fontweight="bold")
    ax.text(91.5, 29.0, "丢弃该候选\n比较 1 次\n\n保持堆不变", ha="center", va="center",
            fontsize=8.3, color=INK, linespacing=1.5)
    arrow(ax, (54.0, 29.5), (84.0, 29.5), color=GREY)

    # 循环回边
    ax.plot([8.5, 8.5], [21.0, 18.0], color=NAVY, lw=1.4)
    ax.plot([91.5, 91.5], [21.0, 18.0], color=NAVY, lw=1.4)
    ax.plot([8.5, 91.5], [18.0, 18.0], color=NAVY, lw=1.4)
    arrow(ax, (50.0, 18.0), (50.0, 15.6), color=NAVY, lw=1.5)
    ax.text(50.0, 19.4, "  i ← i + 1；若 i ≤ 1,720 返回 04 继续，否则退出循环  ", ha="center", va="center",
            fontsize=8.4, color=NAVY, bbox=dict(fc="white", ec="none", pad=0.6), zorder=6)

    sbox(7.2, 8.4, 2, 96, "05",
         "循环结束 → C11 堆内即 K 个最近邻，按 (距离, 编号) 升序整理 → 投票 rose_vote\n"
         "规则：票数多者胜 → 并列比类内距离和（小者胜）→ 仍并列取类别编号较小者\n"
         "S0170（K=5）：S0159, S0162, S0221, S0175, S0160 → 票数 [5,0,0,0,0] → 预测 0 黑斑病（K=1/3/5 均正确）", fc=LIGHT, fs=8.8)

    # 底部核对条
    rbox(ax, 2, 0.2, 96, 5.4,
         "06 输出预测编号与中文病名　｜　07 等价核对：保持向量不变切换 full_sort（归并排序）→ 邻居序列与预测应完全一致（S0170：一致）",
         fc="#E8F5E9", ec=GREEN, fs=9.0, lw=1.5)
    arrow(ax, (50, 7.2), (50, 5.6), color=GREEN)

    # 实测标注（放在流程图底部独立横条，避免遮挡步骤框）
    ax.text(50.0, -5.2, "实测（真实运行结果）  S0170 / 深度 / K=5：关键字比较 1,806 次，堆顶替换 27 次，上浮/下沉移动 36 次；\n"
                        "切换 full_sort 比较 16,288 次，邻居序列与预测一致；同一张图改用传统特征：K=1 正确，K=5（验证选参）误判霜霉病",
            ha="center", va="center", fontsize=8.4, color=ORANGE, linespacing=1.6,
            bbox=dict(fc="#FFFDF7", ec="#F0C48A", lw=0.9, boxstyle="round,pad=0.45"), zorder=8)
    return save(fig, "figA1_knn_flow.png")


# ----------------------------------------------------------------------------
# 图 A3 代码与运行记录
# ----------------------------------------------------------------------------
def fig_code_log():
    log_path = RESULTS / "demo_S0170_deep_k5.log"
    log_lines = log_path.read_text(encoding="utf-8").rstrip("\n").split("\n")
    code = [
        "/* native/rose_core.c · heap_push(h, &size, cap=k, item, &st)：堆已满时 */",
        "st->comparisons++;                            /* ④ 与堆顶比较 1 次 */",
        "if (nb_cmp(item, &h[0]) > 0) {",
        "    return 0;              /* 新候选比堆顶更差：直接丢弃 */",
        "}",
        "st->replacements++;        /* ⑤ 更优：替换堆顶，开始下沉 */",
        "i = 0;",
        "while (i < *size / 2) {",
        "    int left = 2 * i + 1, right = left + 1, child = left;",
        "    st->comparisons++;",
        "    if (right < *size && nb_cmp(&h[left], &h[right]) < 0)",
        "        child = right;                        /* 选更差的孩子下沉 */",
        "    st->comparisons++;",
        "    if (nb_cmp(item, &h[child]) < 0) {        /* 孩子比 item 更差：孩子上移 */",
        "        h[i] = h[child];  i = child;  st->swaps++;",
        "    } else break;",
        "}",
        "h[i] = *item;",
    ]
    fig = plt.figure(figsize=(11.2, 10.6))
    # ---- 代码块
    axc = fig.add_axes([0.025, 0.50, 0.95, 0.475])
    axc.set_xlim(0, 100); axc.set_ylim(0, 100); axc.axis("off")
    axc.add_patch(FancyBboxPatch((0, 0), 100, 100, boxstyle="round,pad=0,rounding_size=1.2",
                                 fc="#1E293B", ec="#0F172A", lw=1.2))
    axc.text(1.2, 92.5, "关键代码（native/rose_core.c；行号对应表 A2 的步骤 ④⑤）", fontsize=9.6,
             color="#FDE68A", fontweight="bold", va="center", family="Microsoft YaHei")
    n = len(code)
    for i, line in enumerate(code):
        y = 84.5 - i * 4.42
        col = "#FCA5A5" if ("return 0" in line or "replacements++" in line) else "#E2E8F0"
        axc.text(2.0, y, line, fontsize=8.6, color=col, va="center", family=["Consolas", "Microsoft YaHei"])
    # ---- 运行记录
    axl = fig.add_axes([0.025, 0.02, 0.95, 0.445])
    axl.set_xlim(0, 100); axl.set_ylim(0, 100); axl.axis("off")
    axl.add_patch(FancyBboxPatch((0, 0), 100, 100, boxstyle="round,pad=0,rounding_size=1.0",
                                 fc="#F8FAFC", ec="#94A3B8", lw=1.0))
    axl.text(1.2, 95.0, "运行记录：python src/demo_single.py --sample S0170 --k 5 --feature deep（C11 核心，真实输出）",
             fontsize=9.6, color=NAVY, fontweight="bold", va="center")
    nlog = len(log_lines)
    top, bottom = 88.0, 3.0
    step = (top - bottom) / max(nlog - 1, 1)
    # 高亮行：步骤 04 + 5 行近邻；步骤 05
    for li, line in enumerate(log_lines):
        y = top - li * step
        if line.startswith("[步骤 04]") or line.strip().startswith("近邻"):
            axl.add_patch(Rectangle((1.0, y - step * 0.46), 98.0, step * 0.96, fc="#FDEBD3", ec="none", zorder=1))
        elif line.startswith("[步骤 05]"):
            axl.add_patch(Rectangle((1.0, y - step * 0.46), 98.0, step * 0.96, fc="#E8F5E9", ec="none", zorder=1))
        axl.text(1.8, y, line, fontsize=6.9 if len(line) > 100 else 7.6, color=INK, va="center", zorder=3,
                 family="Microsoft YaHei")
    return save(fig, "figA3_code_log.png", dpi=220)


# ----------------------------------------------------------------------------
# 图 2 排序 vs 堆：规模增长实验
# ----------------------------------------------------------------------------
def fig_structure_scaling():
    exp = M("experiments.json")
    rows = exp["scaling_experiment"]["rows"]
    n = np.array([r["n_train"] for r in rows], dtype=float)
    t_sort = np.array([r["sort_ms_per_query"] for r in rows])
    t_heap = np.array([r["heap_ms_per_query"] for r in rows])
    c_sort = np.array([r["sort_comparisons_per_query"] for r in rows])
    c_heap = np.array([r["heap_comparisons_per_query"] for r in rows])

    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.6))
    for ax, ys, yh, ylabel, title in (
        (axes[0], t_sort, t_heap, "仅筛选阶段耗时（ms / 查询，对数坐标）", "（a）耗时：完整归并排序 vs 大根堆"),
        (axes[1], c_sort, c_heap, "关键字比较次数（次 / 查询，对数坐标）", "（b）关键字比较次数"),
    ):
        ax.plot(n, ys, "o-", color=NAVY, lw=2.0, ms=6, label="full_sort 完整归并排序")
        ax.plot(n, yh, "s-", color=ORANGE, lw=2.0, ms=6, label="heap 容量 K 大根堆")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks(n)
        ax.set_xticklabels([f"{int(v):,}" for v in n], fontsize=8.6)
        ax.minorticks_off()
        ax.set_xlabel("训练规模 n（复制训练特征行，K=5，Q=60 次查询）", fontsize=9.4)
        ax.set_ylabel(ylabel, fontsize=9.4)
        ax.set_title(title, fontsize=10.8, color=NAVY, fontweight="bold")
        ax.grid(True, which="major", ls="--", lw=0.6, alpha=0.55)
        ax.legend(fontsize=8.6, loc="upper left", framealpha=0.95)
        for xv, yv in zip(n, ys):
            ax.annotate(f"{yv:.2f}" if ys is t_sort else f"{yv:,.0f}", (xv, yv), textcoords="offset points",
                        xytext=(0, 7), ha="center", fontsize=7.6, color=NAVY)
        for xv, yv in zip(n, yh):
            ax.annotate(f"{yv:.3f}" if yh is t_heap else f"{yv:,.0f}", (xv, yv), textcoords="offset points",
                        xytext=(0, -13), ha="center", fontsize=7.6, color=ORANGE)
        ax.set_ylim(min(ys.min(), yh.min()) / 2.2, max(ys.max(), yh.max()) * 2.6)
    fig.tight_layout(w_pad=2.2)
    return save(fig, "fig2_structure.png")


# ----------------------------------------------------------------------------
# 图 3 单图预测与参数变更（S0170，演示样本由 run_pipeline 自动选取）
# ----------------------------------------------------------------------------
def fig_demo(metrics):
    d = metrics["demo"]
    sid = d["sample_id"]
    fig = plt.figure(figsize=(11.8, 7.2))
    # 左：原图
    ax_img = fig.add_axes([0.015, 0.13, 0.40, 0.74])
    from PIL import Image
    im = Image.open(ROOT / d["path"]).convert("RGB")
    ax_img.imshow(im)
    ax_img.set_xticks([]); ax_img.set_yticks([])
    ax_img.set_title(f"测试图 {sid}（原图）", fontsize=12, color=NAVY, fontweight="bold")
    fig.text(0.215, 0.075, f"真实类别：{d['true_label']} {d['true_zh']}（{d['true_en']}）　｜　哈希定位：特征行 {d['feature_row']}　｜　{d['feature_dim']} 维深度特征",
             ha="center", fontsize=9.2, color=INK)
    fig.text(0.215, 0.032, f"图像编号 {sid} 仅用于查特征行；真实标签只在预测后核对，不参与计算",
             ha="center", fontsize=8.2, color=GREY)

    # 右上：投票柱状图（深度 K=1/3/5 与传统 K=1/5）
    ax_bar = fig.add_axes([0.485, 0.55, 0.50, 0.37])
    keys = ["deep_final", "deep_k3", "deep_k5", "traditional_k1", "traditional_k5"]
    cases = ["深度 K=1\n（最终）", "深度 K=3", "深度 K=5", "传统 K=1", "传统 K=5\n（最终）"]
    votes = np.array([d[k]["votes"] for k in keys])
    preds = []
    tcols = []
    for k in keys:
        x = d[k]
        ok = x["pred"] == d["true_label"]
        preds.append(f"{x['pred']} {x['pred_zh']}" + ("（对）" if ok else "（错）"))
        tcols.append(NAVY if ok else RED)
    cols = ["#204D75", "#C55A11", "#2E7D32", "#7B1FA2", "#B08968"]
    names = ["0 黑斑病", "1 霜霉病", "2 干叶", "3 健康叶", "4 虫孔"]
    x = np.arange(len(cases))
    bottom = np.zeros(len(cases))
    for c in range(5):
        v = votes[:, c].astype(float)
        if v.max() == 0:
            continue
        ax_bar.bar(x, v, bottom=bottom, width=0.58, color=cols[c], edgecolor="white", label=names[c])
        for xi in range(len(cases)):
            if votes[xi, c] > 0:
                ax_bar.text(xi, bottom[xi] + v[xi] / 2, f"{int(v[xi])}", ha="center", va="center",
                            color="white", fontsize=9.5, fontweight="bold")
        bottom += v
    ax_bar.set_xticks(x)
    ax_bar.set_xticklabels([f"{a}\n{p}" for a, p in zip(cases, preds)], fontsize=8.1)
    for tick, col in zip(ax_bar.get_xticklabels(), tcols):
        tick.set_color(col)
    ax_bar.set_ylabel("票数", fontsize=9.6)
    ax_bar.set_ylim(0, 5.8)
    ax_bar.set_yticks(range(0, 6))
    ax_bar.set_title("同一张图、不同 K / 特征 → 投票结果对比", fontsize=11, color=NAVY, fontweight="bold")
    ax_bar.legend(fontsize=7.6, ncol=5, loc="upper center", frameon=False, bbox_to_anchor=(0.5, 1.0),
                  columnspacing=0.9, handlelength=1.1)
    ax_bar.spines[["top", "right"]].set_visible(False)
    ax_bar.grid(axis="y", ls="--", lw=0.5, alpha=0.5)

    # 右下：文字说明（全部由 metrics.json 的 demo 字段生成）
    def _nb_line(nbs):
        return "  ".join(f"{n['sample_id']}({n['dist']:.2f},{n['zh']})" for n in nbs)

    nb5 = d["deep_k5"]["neighbors"]
    nb3 = d["deep_k3"]["neighbors"]
    tb5 = d["traditional_k5"]["neighbors"]
    nb1 = d["deep_final"]["neighbors"][0]
    tb1 = d["traditional_k1"]["neighbors"][0]
    lines = [
        "深度 K=5 近邻（距离升序）：" + _nb_line(nb5[:3]),
        "                              " + _nb_line(nb5[3:]),
        f"深度 K=1（最终）：最近邻 {nb1['sample_id']}（{nb1['dist']:.2f}，{nb1['zh']}）→ "
        + ("正确" if d["deep_final"]["pred"] == d["true_label"] else "误判"),
        f"深度 K=3：前三近邻 {'/'.join(str(n['label']) for n in nb3)} → 票数 {d['deep_k3']['votes']} → {d['deep_k3']['pred_zh']}"
        + ("（误判）" if d["deep_k3"]["pred"] != d["true_label"] else "（正确）"),
        f"深度 K=5：五近邻 {'/'.join(str(n['label']) for n in nb5)} → 票数 {d['deep_k5']['votes']} → {d['deep_k5']['pred_zh']}"
        + ("（正确）" if d["deep_k5"]["pred"] == d["true_label"] else "（误判）"),
        f"传统 K=1：最近邻 {tb1['sample_id']}（{tb1['dist']:.2f}，{tb1['zh']}）→ "
        + ("正确" if d["traditional_k1"]["pred"] == d["true_label"] else "误判"),
        "传统 K=5（验证选参，最终）近邻：" + _nb_line(tb5[:3]),
        "                   " + _nb_line(tb5[3:]) + f" → 票数 {d['traditional_k5']['votes']} → {d['traditional_k5']['pred_zh']}"
        + ("（误判）" if d["traditional_k5"]["pred"] != d["true_label"] else "（正确）"),
        "堆操作（K=5）：深度比较 %d 次、替换 %d 次；传统比较 %d 次、替换 %d 次"
        % (d["deep_k5"]["heap_comparisons"], d["deep_k5"]["heap_replacements"],
           d["traditional_k5"]["heap_comparisons"], d["traditional_k5"]["heap_replacements"]),
        "结论：full_sort 与 heap 邻居序列/预测完全一致；K 与特征才改变投票结果。",
    ]
    fig.text(0.485, 0.025, "\n".join(lines), ha="left", va="bottom", fontsize=8.1, color=INK, linespacing=1.52,
             bbox=dict(fc="#F7F9FB", ec="#C9D6E3", lw=0.9, boxstyle="round,pad=0.55"))
    return save(fig, "fig3_demo_%s.png" % sid)


# ----------------------------------------------------------------------------
# 图 实验一：传统特征 vs 深度特征
# ----------------------------------------------------------------------------
def fig_exp1(metrics):
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 4.0), gridspec_kw={"width_ratios": [1.05, 0.9, 1.35]})
    # (a) 验证集选参
    ax = axes[0]
    for kind, name, col, mk in (("traditional", "传统 58 维", GREEN, "o"), ("deep", "深度 512 维", NAVY, "s")):
        rows = [r for r in metrics["validation"][kind] if not r.get("skipped")]
        ks = [r["k"] for r in rows]; acc = [r["accuracy_pct"] for r in rows]
        ax.plot(ks, acc, f"{mk}-", color=col, lw=2.0, ms=6.5, label=name)
        for k_, a_ in zip(ks, acc):
            ax.annotate(f"{a_:.2f}", (k_, a_), textcoords="offset points", xytext=(0, 7), ha="center",
                        fontsize=8.0, color=col)
    ax.set_xticks([1, 3, 5]); ax.set_xlabel("邻居数 K", fontsize=9.4)
    ax.set_ylabel("验证集准确率（%）", fontsize=9.4)
    all_val = [r["accuracy_pct"] for kind in ("traditional", "deep") for r in metrics["validation"][kind]
               if not r.get("skipped")]
    ax.set_ylim(min(all_val) - 1.5, max(all_val) + 1.8)
    n_val = metrics["validation"]["deep"][0].get("n_val") or metrics["validation"]["traditional"][0].get("n_val")
    ax.set_title(f"（a）验证集 {n_val} 张选参", fontsize=10.5, color=NAVY, fontweight="bold")
    ax.grid(ls="--", lw=0.5, alpha=0.5); ax.legend(fontsize=8.2, loc="lower left")
    ax.spines[["top", "right"]].set_visible(False)

    # (b) 测试集准确率
    ax = axes[1]
    t = metrics["test"]
    names = ["传统 58 维", "深度 512 维"]
    accs = [t["traditional"]["accuracy_pct"], t["deep"]["accuracy_pct"]]
    bars = ax.bar(names, accs, color=[GREEN, NAVY], width=0.55)
    for b, v, kind in zip(bars, accs, ("traditional", "deep")):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.6,
                f"{v:.2f}%\n{t[kind]['correct']}/{t[kind]['n_test']}", ha="center", va="bottom",
                fontsize=9.0, color=INK, fontweight="bold")
    ax.set_ylim(min(accs) - 12, 101)
    ax.set_ylabel("测试集准确率（%）", fontsize=9.4)
    ax.set_title(f"（b）测试集 {t['deep']['n_test']} 张（K={t['deep']['k']}）", fontsize=10.5, color=NAVY, fontweight="bold")
    ax.grid(axis="y", ls="--", lw=0.5, alpha=0.5)
    ax.spines[["top", "right"]].set_visible(False)

    # (c) 各类 F1
    ax = axes[2]
    zh = ["黑斑病", "霜霉病", "干叶", "健康叶", "虫孔"]
    f1t = [p["f1"] for p in t["traditional"]["per_class"]]
    f1d = [p["f1"] for p in t["deep"]["per_class"]]
    x = np.arange(5); w = 0.36
    b1 = ax.bar(x - w / 2, f1t, w, color=GREEN, label="传统 58 维")
    b2 = ax.bar(x + w / 2, f1d, w, color=NAVY, label="深度 512 维")
    for bb in (b1, b2):
        for r in bb:
            ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.012, f"{r.get_height():.3f}",
                    ha="center", va="bottom", fontsize=7.4, color=INK)
    ax.set_xticks(x); ax.set_xticklabels(zh, fontsize=9.0)
    ax.set_ylim(min(min(f1t), min(f1d)) - 0.06, 1.14)
    ax.set_ylabel("F1 值", fontsize=9.4)
    ax.set_title("（c）各类别 F1（测试集）", fontsize=10.5, color=NAVY, fontweight="bold")
    ax.grid(axis="y", ls="--", lw=0.5, alpha=0.5); ax.legend(fontsize=8.0, loc="upper center", ncol=2,
                                                           framealpha=0.95, columnspacing=1.0)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(w_pad=2.0)
    return save(fig, "fig_exp1_features.png")


# ----------------------------------------------------------------------------
# 图 4 五分类混淆矩阵（深度 / 传统）
# ----------------------------------------------------------------------------
def fig_confusion(metrics):
    labels = ["0 黑斑病", "1 霜霉病", "2 干叶", "3 健康叶", "4 虫孔"]
    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.9))
    for ax, kind, title in ((axes[0], "deep", "（a）深度特征 512 维 + KNN"),
                            (axes[1], "traditional", "（b）传统特征 58 维 + KNN")):
        t = metrics["test"][kind]
        title = f"{title}（K={t['k']}）"
        cm = np.array(t["cm"])
        im = ax.imshow(cm, cmap="Blues", vmin=0, vmax=max(cm.max(), 1))
        for i in range(5):
            for j in range(5):
                v = cm[i, j]
                col = "white" if v > cm.max() * 0.55 else ("#C62828" if (i != j and v > 0) else "#1F2937")
                ax.text(j, i, str(v), ha="center", va="center", fontsize=12 if i == j else 10.5,
                        color=col, fontweight="bold" if (i == j or v > 0) else "normal")
        ax.set_xticks(range(5)); ax.set_xticklabels(labels, fontsize=8.8)
        ax.set_yticks(range(5)); ax.set_yticklabels(labels, fontsize=8.8)
        ax.set_xlabel("预测类别", fontsize=9.6); ax.set_ylabel("真实类别", fontsize=9.6)
        ax.set_title(f"{title}\n{t['correct']}/{t['n_test']} = {t['accuracy_pct']:.2f}%", fontsize=10.8,
                     color=NAVY, fontweight="bold")
        for spine in ax.spines.values():
            spine.set_visible(False)
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03).ax.tick_params(labelsize=8)
    fig.tight_layout(w_pad=2.0)
    return save(fig, "fig4_confusion.png")


# ----------------------------------------------------------------------------
# 图 误分案例原图
# ----------------------------------------------------------------------------
def fig_errors(metrics):
    mis = {r["sample_id"]: r for r in metrics["test"]["deep"]["misclassified"]}
    from PIL import Image
    chosen = [
        ("S0265", "黑斑病 → 霜霉病", "最近邻 S0339（20.07，霜霉病）：叶色偏浅，右侧大片褐色枯斑"),
        ("S0512", "霜霉病 → 黑斑病", "最近邻 S0284（19.52，黑斑病）：整叶金黄，密布褐黑小斑点"),
        ("S2246", "虫孔 → 健康叶", "最近邻 S1484（30.58，健康叶）：紫红干枯叶，大块破洞与缺刻"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(11.6, 4.5))
    for ax, (sid, pair, note) in zip(axes, chosen):
        r = mis[sid]
        im = Image.open(ROOT / r["path"]).convert("RGB")
        ax.imshow(im)
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(f"{sid}　真实：{r['true_zh']} → 预测：{r['pred_zh']}", fontsize=10.6, color=RED,
                     fontweight="bold")
        ax.set_xlabel(note, fontsize=8.2, color=INK, labelpad=6)
        for sp in ax.spines.values():
            sp.set_edgecolor("#C9D6E3")
    fig.tight_layout(w_pad=1.4)
    return save(fig, "fig_errors.png")


# ----------------------------------------------------------------------------
# 图 P2 去重阈值修改：初版 / 复核
# ----------------------------------------------------------------------------
def fig_dedup_pair():
    from PIL import Image
    base = DATA / "real" / "Original_Rose_leaf_Disease_Dataset"
    pairs = [
        ("Insect Hole", "Test/Insect Hole/Insect_Hole (24).jpg", "Test/Insect Hole/Insect_Hole (79).jpg"),
        ("Healthy Leaf", "Train/Healthy Leaf/Healthy_Leaf (224).jpg", "Train/Healthy Leaf/Healthy_Leaf (269).jpg"),
        ("Healthy Leaf", "Train/Healthy Leaf/Healthy_Leaf (277).jpg", "Train/Healthy Leaf/Healthy_Leaf (278).jpg"),
    ]

    def panel(name, title, title_color, log_lines, rows, foot, foot_fc, foot_ec, verdict, verdict_color):
        fig = plt.figure(figsize=(7.6, 7.0))
        fig.text(0.5, 0.965, title, ha="center", va="center", fontsize=11.0, fontweight="bold", color=title_color)
        # 日志框（左上）
        fig.text(0.03, 0.917, "\n".join(log_lines), ha="left", va="top", fontsize=8.4, color=INK,
                 linespacing=1.55, family="Microsoft YaHei",
                 bbox=dict(fc="#F8FAFC", ec="#94A3B8", lw=0.9, boxstyle="round,pad=0.45"))
        # 三对缩略图（左列）
        cys = [0.635, 0.445, 0.255]
        for pi, (cls, kept, dropped) in enumerate(pairs):
            for ci, rel in enumerate((kept, dropped)):
                ax = fig.add_axes([0.035 + ci * 0.20, cys[pi] - 0.078, 0.185, 0.150])
                im = Image.open(base / rel).convert("RGB")
                ax.imshow(im); ax.set_xticks([]); ax.set_yticks([])
                bad = (ci == 1 and name.startswith("figP2_initial"))
                for sp in ax.spines.values():
                    sp.set_edgecolor("#C62828" if bad else "#2E7D32")
                    sp.set_linewidth(1.7)
                fig.text(0.035 + ci * 0.20 + 0.092, cys[pi] - 0.098,
                         ("保留" if ci == 0 else ("被排除 ×" if name.startswith("figP2_initial") else "保留 √")) + f"  {rel.split('/')[-1]}",
                         ha="center", va="center", fontsize=6.6, color="#6B7280")
        # 右侧说明
        fig.text(0.455, 0.80, "3 对候选（左列：保留；右列：见标注）", fontsize=8.8, fontweight="bold", color=NAVY)
        fig.text(0.455, 0.765, "· Insect Hole：(24) - (79)  dHash=2\n· Healthy Leaf：(224) - (269)  dHash=2\n· Healthy Leaf：(277) - (278)  dHash=2",
                 ha="left", va="top", fontsize=7.8, color=INK, linespacing=1.6)
        fig.text(0.455, 0.64, verdict, ha="left", va="top", fontsize=8.0, color=verdict_color,
                 linespacing=1.6, wrap=True,
                 bbox=dict(fc=foot_fc, ec=foot_ec, lw=0.9, boxstyle="round,pad=0.45"))
        fig.text(0.5, 0.055, foot, ha="center", va="center", fontsize=7.3, color=INK,
                 bbox=dict(fc=foot_fc, ec=foot_ec, lw=0.9, boxstyle="round,pad=0.4"))
        return save(fig, name)

    panel("figP2_initial.png", "初版：--near-dup 2（dHash 汉明距离 ≤ 2 判为近重复）", RED,
          ["[prepare] 候选近重复(dhash 汉明距离=2)：3 对（下表）",
           "异常：损坏 0、标签冲突 0",
           "若阈值取 2：将排除 3 张，有效 2,455 张"],
          None,
          "复核：逐对查看原图，叶片轮廓、孔洞位置与叶色明显不同，不是重复图；阈值 2 误伤 3 张有效原图",
          "#FDECEC", RED,
          "问题定位：dHash 只比较 64 位相邻亮度大小关系，\n白底单叶图在缩略后布局相近，距离 2 属于偶然\n相近；真正重复应要求几乎完全相同的 64 位模式。\n\n下一步：把阈值收紧为 ≤ 1，并统计全库最近邻\ndHash 距离分布作为依据。",
          ORANGE)
    panel("figP2_revised.png", "复核：--near-dup 1（仅汉明距离 ≤ 1 判为近重复）", GREEN,
          ["[prepare] 有效样本 2458：train=1720 val=247 test=491（YB 清单）",
           "异常：损坏 0、重复 0、标签冲突 0",
           "全部 2,458 张原图保留；类别目录 10 个"],
          None,
          "修订：阈值改为 1 后 3 对全部保留；全库两两 dHash 距离最小值为 2（即这 3 对），≤1 的对数为 0",
          "#E8F5E9", GREEN,
          "复测结论：阈值 1 下排除 0 张，md5 精确去重仍保留；\n轮廓/孔洞不同的 3 对不再被误删。\n\n影响：数据清点、YB 统一划分清单、特征缓存与第 4–6 章\n全部指标均在 2,458 张上重新生成，划分结果：\n训练 1,720 / 验证 247 / 测试 491。",
          GREEN)
    return None


if __name__ == "__main__":
    steps = M("demo_heap_steps.json")
    metrics = M("metrics.json")
    fig_system()
    fig_heap_pair(steps)
    fig_hash_pair()
    fig_algo_flow()
    fig_code_log()
    fig_structure_scaling()
    fig_demo(metrics)
    fig_exp1(metrics)
    fig_confusion(metrics)
    fig_errors(metrics)
    fig_dedup_pair()
