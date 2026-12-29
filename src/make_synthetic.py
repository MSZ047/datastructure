# -*- coding: utf-8 -*-
"""合成示例数据集生成器（仅在未取得 Kaggle 真实数据时使用）。

按任务书的 5 个类别与数量（335/316/712/668/427，共 2,458 张）生成 256x256 的
玫瑰花叶片示意图：绿色叶片 + 背景 + 叶脉，再叠加类别相关的病斑/黄化/干枯/虫孔。
生成结果写入 data/raw/<英文类别名>/，并写 data/raw/SYNTHETIC_FLAG.json。
报告与结果中必须注明这些是合成示例数据，不代表真实数据集上的性能。
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from label_map import CLASSES

OUT = 256
SS = 384            # 超采样尺寸，下采样到 OUT 获得抗锯齿边缘
COUNTS = {0: 335, 1: 316, 2: 712, 3: 668, 4: 427}


# ----------------------------------------------------------------------------
# 基础工具
# ----------------------------------------------------------------------------
def hsv_to_rgb(h, s, v):
    """向量化 HSV -> RGB，输入范围 h∈[0,1), s,v∈[0,1]，输出 0-255。"""
    h = np.mod(h, 1.0)
    i = np.floor(h * 6.0).astype(np.int32) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    r = np.select([i == 0, i == 1, i == 2, i == 3, i == 4], [v, q, p, p, t], default=v)
    g = np.select([i == 0, i == 1, i == 2, i == 3, i == 4], [t, v, v, q, p], default=p)
    b = np.select([i == 0, i == 1, i == 2, i == 3, i == 4], [p, p, t, v, v], default=q)
    return np.stack([r, g, b], axis=-1) * 255.0


def _blend(img, mask, color, alpha):
    color = np.asarray(color, dtype=np.float32)
    img[mask] = img[mask] * (1.0 - alpha) + color * alpha


def _ellipse_mask(xx, yy, cx, cy, rx, ry, ang=0.0, wobble=0.0, phase=0.0):
    dx, dy = xx - cx, yy - cy
    c, s = math.cos(ang), math.sin(ang)
    u = dx * c + dy * s
    v = -dx * s + dy * c
    r = np.sqrt((u / rx) ** 2 + (v / ry) ** 2)
    if wobble > 0:
        theta = np.arctan2(v / ry, u / rx)
        r = r / (1.0 + wobble * np.sin(5 * theta + phase) + 0.6 * wobble * np.cos(3 * theta - phase))
    return r <= 1.0


def _polygon_mask(points, shape):
    img = Image.new("L", (shape[1], shape[0]), 0)
    ImageDraw.Draw(img).polygon([(float(x), float(y)) for x, y in points], fill=255)
    return np.asarray(img) > 0


def _sample_local(rng, a, b, limit=0.62, p=1.4):
    for _ in range(100):
        u = rng.uniform(-a, a)
        v = rng.uniform(-b, b)
        if abs(u / a) ** p + abs(v / b) ** p <= limit:
            return u, v
    return 0.0, 0.0


# ----------------------------------------------------------------------------
# 单张叶片渲染
# ----------------------------------------------------------------------------
def render_leaf(seed: int, cid: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    H = W = SS
    lin = np.linspace(0, OUT, H, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)

    # ---------------- 背景：浅灰/米白桌面，带光照渐变和噪声
    bg_base = rng.uniform(196, 238)
    tint = rng.uniform(-7, 7, size=3)
    grad = (xx / OUT) * rng.uniform(-14, 14) + (yy / OUT) * rng.uniform(-14, 14)
    bg = bg_base + tint[None, None, :] + grad[..., None] + rng.normal(0, 2.6, (H, W, 1))
    bg = np.clip(bg, 0, 255).astype(np.float32)

    # ---------------- 叶片几何：旋转的超椭圆，a>b 为长轴
    cx = 128 + rng.uniform(-7, 7)
    cy = 128 + rng.uniform(-7, 7)
    if cid == 2:
        a, b = rng.uniform(80, 102), rng.uniform(50, 67)
    else:
        a, b = rng.uniform(88, 106), rng.uniform(56, 72)
    theta = math.radians(rng.uniform(-58, 58))
    p = rng.uniform(1.25, 1.5)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    dx, dy = xx - cx, yy - cy
    u = dx * cos_t + dy * sin_t
    v = -dx * sin_t + dy * cos_t
    d = np.abs(u / a) ** p + np.abs(v / b) ** p
    inside = d <= 1.0

    # ---------------- 叶片底色
    if cid == 2:
        # 干叶：棕黄色；约 45% 为“边缘枯黄、中心残留黄绿”的双色叶
        two_tone = rng.random() < 0.45
        h0 = rng.uniform(0.065, 0.14)
        s0 = rng.uniform(0.32, 0.62)
        v0 = rng.uniform(0.46, 0.68)
        h_map = np.full((H, W), h0, dtype=np.float32)
        s_map = np.full((H, W), s0, dtype=np.float32)
        v_map = np.full((H, W), v0, dtype=np.float32)
        if two_tone:
            w = np.clip((d - 0.30) / 0.62, 0, 1) ** 0.8
            h_map = h_map * w + rng.uniform(0.17, 0.25) * (1 - w)
            s_map = s_map * w + rng.uniform(0.40, 0.62) * (1 - w)
            v_map = v_map * w + rng.uniform(0.50, 0.72) * (1 - w)
    else:
        h0 = float(np.clip(rng.normal(0.305, 0.022), 0.255, 0.365))
        if cid in (0, 1):
            h0 = float(np.clip(h0 - rng.uniform(0.0, 0.02), 0.25, 0.34))
        s0 = rng.uniform(0.46, 0.80)
        v0 = rng.uniform(0.48, 0.80)
        h_map = np.full((H, W), h0, dtype=np.float32)
        s_map = np.full((H, W), s0, dtype=np.float32)
        v_map = np.full((H, W), v0, dtype=np.float32)

    # 光照与细微色斑：让同一类内部也有明暗、黄绿变化
    shade = (0.90 + 0.14 * (1 - yy / OUT) + 0.05 * np.sin((xx + yy) / 70.0 + rng.uniform(0, 6))
             + rng.normal(0, 0.025, (H, W)))
    low_freq = rng.normal(0, 0.018, (H, W)).astype(np.float32)
    v_map = np.clip(v_map * shade + low_freq, 0.05, 0.97)
    h_map = h_map + 0.010 * np.sin(xx / 55.0 + rng.uniform(0, 6)) + 0.008 * np.cos(yy / 48.0)
    s_map = np.clip(s_map + 0.04 * np.sin(yy / 60.0 + rng.uniform(0, 6)), 0.05, 0.95)
    leaf = hsv_to_rgb(h_map, s_map, v_map)

    # ---------------- 叶脉：主脉 + 侧脉，略微压暗
    midrib = np.exp(-(v / 1.7) ** 2)
    period = 21.0
    phase = np.mod((u + a) - np.abs(v) / 0.58 + 3.0, period)
    dist_rib = np.minimum(phase, period - phase)
    ribs = np.exp(-(dist_rib / 1.25) ** 2) * (np.abs(v) < 0.86 * b)
    veins = np.clip(0.75 * midrib + 0.55 * ribs, 0, 1)
    leaf = leaf * (1.0 - 0.13 * veins[..., None])

    # ---------------- 类别相关叠加
    if cid == 0:            # 黑斑病
        mild = rng.random() < 0.30
        _blend(leaf, inside, (210, 200, 80), rng.uniform(0.04, 0.12))
        n = int(rng.integers(2, 6)) if mild else int(rng.integers(7, 20))
        for _ in range(n):
            lu, lv = _sample_local(rng, a, b, 0.66, p)
            sx = cx + lu * cos_t - lv * sin_t
            sy = cy + lu * sin_t + lv * cos_t
            rx = rng.uniform(2.0, 4.5) if mild else rng.uniform(3.0, 8.5)
            ry = rx * rng.uniform(0.72, 1.3)
            ang = rng.uniform(0, math.pi)
            if rng.random() < 0.65:
                halo = _ellipse_mask(xx, yy, sx, sy, rx * 1.55, ry * 1.55, ang, 0.12, rng.uniform(0, 6)) & inside
                _blend(leaf, halo, (188, 172, 62), rng.uniform(0.40, 0.62))
            spot = _ellipse_mask(xx, yy, sx, sy, rx, ry, ang, 0.14, rng.uniform(0, 6)) & inside
            col = (rng.uniform(28, 58), rng.uniform(20, 42), rng.uniform(10, 26))
            _blend(leaf, spot, col, rng.uniform(0.88, 0.97))
            # 病斑中心更深
            core = _ellipse_mask(xx, yy, sx, sy, rx * 0.55, ry * 0.55, ang) & inside
            _blend(leaf, core, (18, 12, 8), 0.85)

    elif cid == 1:          # 霜霉病：黄/黄绿色角状病斑
        mild = rng.random() < 0.30
        n = int(rng.integers(2, 5)) if mild else int(rng.integers(4, 9))
        for _ in range(n):
            lu, lv = _sample_local(rng, a, b, 0.60, p)
            sx = cx + lu * cos_t - lv * sin_t
            sy = cy + lu * sin_t + lv * cos_t
            rad = rng.uniform(8, 17) if mild else rng.uniform(11, 27)
            k = int(rng.integers(5, 9))
            base = rng.uniform(0, 2 * math.pi)
            pts = []
            for j in range(k):
                ang = base + 2 * math.pi * j / k + rng.uniform(-0.18, 0.18)
                rr = rad * rng.uniform(0.55, 1.30)
                pts.append((sx + rr * math.cos(ang), sy + rr * math.sin(ang)))
            patch = _polygon_mask(pts, (H, W)) & inside
            col = (rng.uniform(190, 232), rng.uniform(178, 212), rng.uniform(48, 100))
            _blend(leaf, patch, col, rng.uniform(0.42, 0.72))
            # 病斑中央略深/发褐
            if rng.random() < 0.5:
                core = _ellipse_mask(xx, yy, sx, sy, rad * 0.35, rad * 0.3, base) & patch
                _blend(leaf, core, (150, 128, 55), rng.uniform(0.2, 0.4))
        # 细小退绿斑点
        if rng.random() < 0.6:
            for _ in range(int(rng.integers(8, 26))):
                lu, lv = _sample_local(rng, a, b, 0.72, p)
                sx = cx + lu * cos_t - lv * sin_t
                sy = cy + lu * sin_t + lv * cos_t
                rr = rng.uniform(1.2, 2.8)
                m = _ellipse_mask(xx, yy, sx, sy, rr, rr, 0, 0.1, rng.uniform(0, 6)) & inside
                _blend(leaf, m, (214, 205, 96), rng.uniform(0.35, 0.6))

    elif cid == 2:          # 干叶：褐边、斑驳、干缩纹理
        # 边缘枯褐带
        edge = inside & (d > rng.uniform(0.78, 0.86))
        _blend(leaf, edge, (86, 56, 30), rng.uniform(0.35, 0.62))
        # 叶面褐色斑驳
        for _ in range(int(rng.integers(3, 9))):
            lu, lv = _sample_local(rng, a, b, 0.7, p)
            sx = cx + lu * cos_t - lv * sin_t
            sy = cy + lu * sin_t + lv * cos_t
            rx, ry = rng.uniform(5, 15), rng.uniform(4, 11)
            m = _ellipse_mask(xx, yy, sx, sy, rx, ry, rng.uniform(0, 3.14), 0.25, rng.uniform(0, 6)) & inside
            _blend(leaf, m, (rng.uniform(95, 135), rng.uniform(65, 95), rng.uniform(25, 50)), rng.uniform(0.22, 0.45))
        # 干脆裂纹：细的亮/暗纹理
        crack = (np.abs(np.sin((xx * 0.21 + yy * 0.13) + rng.uniform(0, 6))) < 0.035) & inside
        leaf = leaf * (1.0 - 0.10 * crack[..., None])

    elif cid == 3:          # 健康叶：均匀绿色，少量个体有极轻微瑕疵
        if rng.random() < 0.22:
            for _ in range(int(rng.integers(1, 4))):
                lu, lv = _sample_local(rng, a, b, 0.6, p)
                sx = cx + lu * cos_t - lv * sin_t
                sy = cy + lu * sin_t + lv * cos_t
                rr = rng.uniform(1.3, 2.6)
                m = _ellipse_mask(xx, yy, sx, sy, rr, rr * 0.8, 0, 0.1, rng.uniform(0, 6)) & inside
                _blend(leaf, m, (160, 150, 70), rng.uniform(0.35, 0.55))
        if rng.random() < 0.18:
            lu, lv = _sample_local(rng, a, b, 0.3, p)
            sx = cx + lu * cos_t - lv * sin_t
            sy = cy + lu * sin_t + lv * cos_t
            m = _ellipse_mask(xx, yy, sx, sy, rng.uniform(18, 30), rng.uniform(12, 20), rng.uniform(0, 3), 0.2) & inside
            _blend(leaf, m, (190, 200, 80), 0.16)

    elif cid == 4:          # 虫孔：咬穿叶片的孔洞，露出背景并带暗边
        mild = rng.random() < 0.25
        n = int(rng.integers(1, 4)) if mild else int(rng.integers(3, 11))
        for _ in range(n):
            near_edge = rng.random() < 0.28
            lu, lv = _sample_local(rng, a, b, 0.92 if near_edge else 0.62, p)
            sx = cx + lu * cos_t - lv * sin_t
            sy = cy + lu * sin_t + lv * cos_t
            rx = rng.uniform(2.6, 5.0) if mild else rng.uniform(3.5, 11.0)
            ry = rx * rng.uniform(0.72, 1.25)
            ang = rng.uniform(0, math.pi)
            ph = rng.uniform(0, 6)
            hole = _ellipse_mask(xx, yy, sx, sy, rx, ry, ang, 0.16, ph) & inside
            rim = _ellipse_mask(xx, yy, sx, sy, rx + 2.2, ry + 2.2, ang, 0.16, ph) & inside & (~hole)
            _blend(leaf, rim, (70, 52, 26), 0.45)
            img_tmp = leaf  # 孔洞处直接填背景色并略压暗
            shade_bg = bg * rng.uniform(0.86, 0.95)
            leaf[hole] = shade_bg[hole]

    # 叶片与背景合成
    img = bg.copy()
    img[inside] = leaf[inside]

    # 轻微整体模糊，模拟拍摄失焦
    if rng.random() < 0.35:
        pil = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(radius=float(rng.uniform(0.3, 0.7))))
    else:
        pil = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    pil = pil.resize((OUT, OUT), Image.LANCZOS)
    return pil


# ----------------------------------------------------------------------------
# 批量生成
# ----------------------------------------------------------------------------
def _gen_one(task):
    path, seed, cid = task
    render_leaf(seed, cid).save(path, quality=92, subsampling=0)
    return str(path)


def generate(out_dir: Path, per_class: int | None = None, seed: int = 20261228,
             overwrite: bool = False, workers: int = 12):
    out_dir.mkdir(parents=True, exist_ok=True)
    flag = out_dir / "SYNTHETIC_FLAG.json"
    if flag.exists() and not overwrite:
        print(f"[跳过] {out_dir} 已存在合成数据标记；如需重新生成请加 --overwrite")
        return
    meta = {
        "synthetic": True,
        "note": "合成示例数据，仅用于跑通流程与报告示例，不代表 Kaggle 真实数据集上的性能。",
        "seed": seed,
        "size": OUT,
        "counts": {},
        "classes": [c["en"] for c in CLASSES],
    }
    t0 = time.time()
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for c in CLASSES:
            cid, en = c["id"], c["en"]
            n = COUNTS[cid] if per_class is None else per_class
            cdir = out_dir / en
            cdir.mkdir(parents=True, exist_ok=True)
            base_seed = seed + cid * 100000
            tasks = [(str(cdir / f"{cid}_{i + 1:04d}.jpg"), base_seed + i, cid) for i in range(n)]
            list(ex.map(_gen_one, tasks, chunksize=8))
            meta["counts"][en] = n
            print(f"  {cid} {en:<14} 生成 {n} 张，用时 {time.time() - t0:.1f}s", flush=True)
    flag.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成：共 {sum(meta['counts'].values())} 张 -> {out_dir}，用时 {time.time() - t0:.1f}s")


def make_contact_sheet(raw_dir: Path, out_png: Path, per_class: int = 5):
    """生成各类别样例拼图，供报告/核查使用。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(CLASSES), per_class, figsize=(per_class * 1.9, len(CLASSES) * 2.0))
    for r, c in enumerate(CLASSES):
        files = sorted((raw_dir / c["en"]).glob("*.jpg"))[:per_class]
        for k in range(per_class):
            ax = axes[r, k]
            ax.axis("off")
            if k < len(files):
                ax.imshow(Image.open(files[k]))
            if k == 0:
                ax.set_title(f'{c["id"]} {c["en"]}', fontsize=9, loc="left")
    fig.tight_layout(pad=0.4)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--per-class", type=int, default=None, help="调试时每类只生成少量")
    ap.add_argument("--seed", type=int, default=20261228)
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()
    generate(Path(args.out), args.per_class, args.seed, args.overwrite, args.workers)
