# -*- coding: utf-8 -*-
"""特征提取：传统手工特征（58 维）与 ResNet18 深度特征（512 维）。

传统特征（TRAD_FEATURE_NAMES，共 58 维）：
    1. RGB 均值/标准差                         6
    2. HSV 均值/标准差                         6
    3. H(12)/S(6)/V(6) 直方图                  24
    4. 灰度共生矩阵 GLCM 4 方向 × 4 统计量     16
    5. 颜色区域占比（暗斑/黄/褐/绿/背景）       5
    6. 梯度边缘密度                            1

深度特征：
    ResNet18 (ImageNet-1K V1 权重)，推理模式，去掉最终全连接层，
    取 global average pooling 之后的 512 维向量；不重新训练、不使用分类输出。
    预处理：Resize(256) -> CenterCrop(224) -> ToTensor -> ImageNet Normalize。
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

# ----------------------------------------------------------------------------
# 传统特征
# ----------------------------------------------------------------------------
TRAD_DIM = 58
GLCM_OFFSETS = [(0, 1), (1, 0), (1, 1), (1, -1)]


def _glcm_features(gray_u8: np.ndarray, levels: int = 16) -> list[float]:
    """量化到 16 级灰度后的灰度共生矩阵统计量（4 个偏移方向）。"""
    q = np.minimum((gray_u8.astype(np.int32) * levels) // 256, levels - 1)
    h, w = q.shape
    feats = []
    for dy, dx in GLCM_OFFSETS:
        y0, y1 = (0, h - dy) if dy >= 0 else (-dy, h)
        x0, x1 = (0, w - dx) if dx >= 0 else (-dx, w)
        a = q[y0:y1, x0:x1]
        b = q[y0 + dy:y1 + dy, x0 + dx:x1 + dx]
        idx = (a * levels + b).ravel()
        counts = np.bincount(idx, minlength=levels * levels).reshape(levels, levels).astype(np.float64)
        p = counts + counts.T                        # 对称化
        p /= p.sum() + 1e-12
        i_idx = np.arange(levels).reshape(-1, 1)
        j_idx = np.arange(levels).reshape(1, -1)
        contrast = float((p * (i_idx - j_idx) ** 2).sum())
        homogeneity = float((p / (1.0 + np.abs(i_idx - j_idx))).sum())
        energy = float(np.sqrt((p ** 2).sum()))
        mu_i = float((p.sum(axis=1) * np.arange(levels)).sum())
        mu_j = float((p.sum(axis=0) * np.arange(levels)).sum())
        var_i = float((p.sum(axis=1) * (np.arange(levels) - mu_i) ** 2).sum())
        var_j = float((p.sum(axis=0) * (np.arange(levels) - mu_j) ** 2).sum())
        corr = float((p * (i_idx - mu_i) * (j_idx - mu_j)).sum() / (np.sqrt(var_i * var_j) + 1e-12))
        feats.extend([contrast, homogeneity, energy, corr])
    return feats


def traditional_features_from_pil(img: Image.Image) -> np.ndarray:
    """输入 PIL 图像，输出 58 维传统特征（float64）。单图与批量调用同一函数。"""
    im = img.convert("RGB").resize((256, 256), Image.BILINEAR)
    rgb = np.asarray(im, dtype=np.float64) / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]

    gray_f = 0.299 * r + 0.587 * g + 0.114 * b
    gray_u8 = np.clip(gray_f * 255.0, 0, 255).astype(np.uint8)

    hsv = np.asarray(im.convert("HSV"), dtype=np.float64) / 255.0
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]

    feats: list[float] = []
    # 1) RGB 均值、标准差
    for ch in (r, g, b):
        feats.extend([float(ch.mean()), float(ch.std())])
    # 2) HSV 均值、标准差（H 只在有彩色像素上统计，避免灰色背景的 H=0 干扰）
    chroma = (s > 0.15) & (v > 0.15)
    h_mean = float(h[chroma].mean()) if chroma.any() else 0.0
    h_std = float(h[chroma].std()) if chroma.any() else 0.0
    feats.extend([h_mean, h_std, float(s.mean()), float(s.std()), float(v.mean()), float(v.std())])
    # 3) 直方图：H 12 bin（有彩色像素），S 6 bin，V 6 bin（全部像素）
    hh, _ = np.histogram(h[chroma], bins=12, range=(0.0, 1.0)) if chroma.any() else (np.zeros(12), None)
    hs, _ = np.histogram(s, bins=6, range=(0.0, 1.0))
    hv, _ = np.histogram(v, bins=6, range=(0.0, 1.0))
    feats.extend((hh / max(chroma.sum(), 1)).tolist())
    feats.extend((hs / s.size).tolist())
    feats.extend((hv / v.size).tolist())
    # 4) GLCM 纹理
    feats.extend(_glcm_features(gray_u8))
    # 5) 颜色区域占比
    dark = float(((v < 0.30)).mean())
    yellow = float(((h >= 0.10) & (h <= 0.22) & (s > 0.25) & (v > 0.35)).mean())
    brown = float(((h >= 0.02) & (h < 0.12) & (s > 0.20) & (v >= 0.20) & (v <= 0.80)).mean())
    green = float(((h >= 0.20) & (h <= 0.45) & (s > 0.20) & (v > 0.20)).mean())
    background = float(((s < 0.14) & (v > 0.55)).mean())
    feats.extend([dark, yellow, brown, green, background])
    # 6) 梯度边缘密度
    gy, gx = np.gradient(gray_f)
    edge_density = float((np.sqrt(gx ** 2 + gy ** 2) > 0.08).mean())
    feats.append(edge_density)
    arr = np.asarray(feats, dtype=np.float64)
    assert arr.shape[0] == TRAD_DIM, arr.shape
    return arr


def traditional_features(path: str | Path) -> np.ndarray:
    with Image.open(path) as im:
        return traditional_features_from_pil(im)


def _trad_worker(path: str) -> np.ndarray:
    """多进程任务入口（顶层函数，兼容 Windows spawn 与 Linux fork）。"""
    return traditional_features(path)


def trad_feature_names() -> list[str]:
    names = []
    for ch in "RGB":
        names += [f"{ch}_mean", f"{ch}_std"]
    names += ["H_mean", "H_std", "S_mean", "S_std", "V_mean", "V_std"]
    names += [f"H_hist{j}" for j in range(12)] + [f"S_hist{j}" for j in range(6)] + [f"V_hist{j}" for j in range(6)]
    for dy, dx in GLCM_OFFSETS:
        tag = f"{dy}_{dx}"
        names += [f"GLCM{tag}_contrast", f"GLCM{tag}_homogeneity", f"GLCM{tag}_energy", f"GLCM{tag}_corr"]
    names += ["ratio_dark", "ratio_yellow", "ratio_brown", "ratio_green", "ratio_background", "edge_density"]
    return names


# ----------------------------------------------------------------------------
# 深度特征
# ----------------------------------------------------------------------------
DEEP_DIM = 512
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def _build_resnet18_extractor():
    import torch
    from torch import nn
    from torchvision.models import ResNet18_Weights, resnet18

    weights_enum = ResNet18_Weights.IMAGENET1K_V1
    model = resnet18(weights=weights_enum)
    # 用 Identity 替换最终全连接层：输出 avgpool 后的 512 维特征，而非 1000 类分类结果
    model.fc = nn.Identity()
    model.eval()
    for p in model.parameters():
        p.requires_grad_(False)
    return model, weights_enum


def extract_deep_features(paths: list[str], batch_size: int = 32, progress: bool = True,
                          weights_dir: str | None = None):
    """按 split.csv 顺序批量提取 ResNet18 512 维深度特征。返回 (特征矩阵, 元信息)。"""
    import torch
    from torch.utils.data import DataLoader
    from torchvision import transforms

    if weights_dir:
        os.environ["TORCH_HOME"] = weights_dir
    torch.set_num_threads(max(1, min(os.cpu_count() or 8, 20)))
    model, weights_enum = _build_resnet18_extractor()
    preprocess = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])

    class _DS(torch.utils.data.Dataset):
        def __len__(self):
            return len(paths)

        def __getitem__(self, i):
            with Image.open(paths[i]) as im:
                try:
                    # 原图多为 3000x3000 以上的 JPEG：按 1/8 比例解码（约 400px）后再缩放到 256，
                    # 与权重要求的 Resize(256)/CenterCrop(224) 一致，且显著减少解码时间与内存
                    im.draft("RGB", (320, 320))
                except Exception:
                    pass
                return preprocess(im.convert("RGB"))

    loader = DataLoader(_DS(), batch_size=batch_size, shuffle=False, num_workers=0)
    feats = []
    t0 = time.time()
    with torch.inference_mode():
        for bi, batch in enumerate(loader):
            out = model(batch)                 # (B, 512)
            feats.append(out.numpy().astype(np.float32))
            if progress and ((bi + 1) % 10 == 0 or (bi + 1) == len(loader)):
                done = min((bi + 1) * batch_size, len(paths))
                print(f"  深度特征 {done}/{len(paths)}，已用时 {time.time() - t0:.1f}s", flush=True)
    elapsed = time.time() - t0
    X = np.concatenate(feats, axis=0) if feats else np.zeros((0, DEEP_DIM), dtype=np.float32)
    meta = {
        "model": "ResNet18",
        "weights": str(weights_enum),
        "weights_url": weights_enum.url,
        "weights_version": "IMAGENET1K_V1（torchvision 官方权重）",
        "output_layer": "avgpool 之后、原 fc 层之前（fc 已替换为 Identity）",
        "pooling": "global average pooling（ResNet18 内置）",
        "dim": int(X.shape[1]),
        "preprocess": "PIL JPEG draft 1/8 解码（目标 320x320）-> RGB -> Resize(256, bilinear) -> "
                      "CenterCrop(224) -> ToTensor -> "
                      f"Normalize(mean={IMAGENET_MEAN}, std={IMAGENET_STD})",
        "pretrained_frozen": True,
        "eval_mode": True,
        "torch_version": torch.__version__,
        "torchvision_version": __import__("torchvision").__version__,
        "device": "cpu",
        "batch_size": batch_size,
        "num_images": int(X.shape[0]),
        "elapsed_sec": round(elapsed, 2),
        "sec_per_image": round(elapsed / max(len(paths), 1), 4),
        "extracted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "offline_cache": "data/features_deep.npz",
        "row_order": "与 data/split.csv 的数据行顺序一致",
    }
    return X, meta


def load_split(data_dir: Path):
    """读取 split.csv，返回 (records, paths)。"""
    import csv
    records, paths = [], []
    with open(data_dir / "split.csv", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row["label"] = int(row["label"])
            records.append(row)
            paths.append(row["path"])
    return records, paths


def extract_all_features(data_dir: Path, force: bool = False, which: str = "both"):
    """提取并缓存两套特征；已存在且样本数一致时直接复用。"""
    records, paths = load_split(data_dir)
    ids = np.array([r["sample_id"] for r in records])
    y = np.array([r["label"] for r in records], dtype=np.int64)
    split = np.array([r["split"] for r in records])
    n = len(records)

    # ---------------- 传统特征
    trad_npz = data_dir / "features_traditional.npz"
    if which in ("both", "trad"):
        if trad_npz.exists() and not force:
            z = np.load(trad_npz, allow_pickle=False)
            same_ids = len(z["ids"]) == n and [str(s) for s in z["ids"]] == [str(s) for s in ids]
            if len(z["ids"]) == n and same_ids:
                if not np.array_equal(z["split"].astype(str), split):
                    np.savez_compressed(trad_npz, X=z["X"], ids=z["ids"], y=z["y"], split=split)
                    print(f"[特征] 复用传统特征缓存 {trad_npz}，形状 {z['X'].shape}，并按新 split.csv 刷新 split 标注")
                else:
                    print(f"[特征] 复用传统特征缓存 {trad_npz}，形状 {z['X'].shape}")
            elif len(z["ids"]) == n:
                # 样本顺序/编号变了（如换了划分清单）：按 split.csv 重排缓存行
                pos = {str(s): i for i, s in enumerate(z["ids"])}
                if all(str(s) in pos for s in ids):
                    order = np.array([pos[str(s)] for s in ids], dtype=np.int64)
                    Xr = z["X"][order]
                    np.savez_compressed(trad_npz, X=Xr, ids=ids, y=y, split=split)
                    print(f"[特征] 复用传统特征缓存 {trad_npz}，按新 split.csv 重排样本并刷新 split 标注")
                else:
                    force = True
            else:
                force = True
        if not trad_npz.exists() or force:
            from concurrent.futures import ProcessPoolExecutor
            t0 = time.time()
            X = np.zeros((n, TRAD_DIM), dtype=np.float64)
            workers = max(1, min(12, (os.cpu_count() or 4) - 2))
            print(f"  传统特征：{n} 张图，{workers} 个进程并行提取……", flush=True)
            with ProcessPoolExecutor(max_workers=workers) as ex:
                for i, feat in enumerate(ex.map(_trad_worker, [str(p) for p in paths], chunksize=16)):
                    X[i] = feat
                    if (i + 1) % 500 == 0:
                        print(f"  传统特征 {i + 1}/{n}，已用时 {time.time() - t0:.1f}s", flush=True)
            np.savez_compressed(trad_npz, X=X, ids=ids, y=y, split=split)
            meta = {
                "dim": TRAD_DIM, "feature_names": trad_feature_names(),
                "count": n, "elapsed_sec": round(time.time() - t0, 2),
                "extracted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "preprocess": "RGB 转换 -> resize 256x256 (bilinear) -> 数值归一化到 [0,1]",
            }
            (data_dir / "trad_feature_meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[特征] 传统特征提取完成：{X.shape}，用时 {time.time() - t0:.1f}s")

    # ---------------- 深度特征
    deep_npz = data_dir / "features_deep.npz"
    if which in ("both", "deep"):
        if deep_npz.exists() and not force:
            z = np.load(deep_npz, allow_pickle=False)
            same_ids = len(z["ids"]) == n and [str(s) for s in z["ids"]] == [str(s) for s in ids]
            if len(z["ids"]) == n and same_ids:
                if not np.array_equal(z["split"].astype(str), split):
                    np.savez_compressed(deep_npz, X=z["X"], ids=z["ids"], y=z["y"], split=split)
                    print(f"[特征] 复用深度特征缓存 {deep_npz}，形状 {z['X'].shape}，并按新 split.csv 刷新 split 标注")
                else:
                    print(f"[特征] 复用深度特征缓存 {deep_npz}，形状 {z['X'].shape}")
            elif len(z["ids"]) == n:
                pos = {str(s): i for i, s in enumerate(z["ids"])}
                if all(str(s) in pos for s in ids):
                    order = np.array([pos[str(s)] for s in ids], dtype=np.int64)
                    Xr = z["X"][order]
                    np.savez_compressed(deep_npz, X=Xr, ids=ids, y=y, split=split)
                    print(f"[特征] 复用深度特征缓存 {deep_npz}，按新 split.csv 重排样本并刷新 split 标注")
                else:
                    force = True
            else:
                force = True
        if not deep_npz.exists() or force:
            print(f"[特征] 开始用 ResNet18 提取深度特征（{n} 张，CPU 推理）……", flush=True)
            X, meta = extract_deep_features([str(Path(p)) for p in paths])
            np.savez_compressed(deep_npz, X=X, ids=ids, y=y, split=split)
            (data_dir / "deep_feature_meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[特征] 深度特征提取完成：{X.shape}，用时 {meta['elapsed_sec']}s")
    return records


def load_features(data_dir: Path, kind: str):
    fn = "features_traditional.npz" if kind == "traditional" else "features_deep.npz"
    z = np.load(data_dir / fn, allow_pickle=False)
    return z["X"], z["ids"].tolist(), z["y"].astype(int), z["split"].tolist()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--which", choices=["both", "trad", "deep"], default="both")
    args = ap.parse_args()
    extract_all_features(Path(args.data), args.force, args.which)
