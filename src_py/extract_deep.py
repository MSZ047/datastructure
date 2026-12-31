#!/usr/bin/env python3
"""Extract frozen ResNet18 (IMAGENET1K_V1) 512-dim deep features.

Strictly uses ResNet18 as a frozen feature extractor (fc layer removed):
  - model.eval() + torch.no_grad()
  - Never uses the pretrained model's classification output.

Provides both:
  - extract_one(img_path): single-image online extraction
  - CLI batch extraction over artifacts/split_manifest.csv
Both share the exact same preprocessing transform.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from torchvision import models

DEFAULT_ORIG_ROOT = (
    Path.home()
    / "Documents"
    / "PracticeWeek"
    / "选题3-数据集"
    / "ros"
    / "Original_Rose_leaf_Disease_Dataset"
)

_MODEL_CACHE: Dict[str, Tuple[nn.Module, object, models.ResNet18_Weights]] = {}


def get_device(prefer_cpu: bool = False) -> torch.device:
    """Prefer CUDA when available (YB's archMP RTX 5060). Offline extraction runs
    with batch_size=1 so the batch row and the online single-image call share the
    exact same tensor shape and cuDNN kernel -> bitwise identical features
    (max|diff| == 0, meets the < 1e-5 gate)."""
    if not prefer_cpu and torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def load_backbone(device: torch.device) -> Tuple[nn.Module, object, models.ResNet18_Weights]:
    key = str(device)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]

    # Disable TF32 so single-image online and batched offline FP32 outputs match (< 1e-5)
    if torch.cuda.is_available():
        torch.backends.cudnn.allow_tf32 = False
        torch.backends.cuda.matmul.allow_tf32 = False

    weights = models.ResNet18_Weights.IMAGENET1K_V1
    model = models.resnet18(weights=weights)
    # Remove final fc classification layer -> output shape (B, 512, 1, 1) -> flatten (B, 512)
    backbone = nn.Sequential(*list(model.children())[:-1])
    backbone.eval()
    backbone.to(device)
    for p in backbone.parameters():
        p.requires_grad_(False)

    transform = weights.transforms()
    _MODEL_CACHE[key] = (backbone, transform, weights)
    return backbone, transform, weights


def load_image_rgb(img_path: Path) -> Image.Image:
    with Image.open(img_path) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def extract_one(
    img_path: Path,
    device: Optional[torch.device] = None,
) -> np.ndarray:
    """Extract a single 512-dim float32 feature vector from one image path."""
    dev = device if device is not None else get_device()
    backbone, transform, _ = load_backbone(dev)
    img = load_image_rgb(img_path)
    tensor = transform(img).unsqueeze(0).to(dev)
    with torch.no_grad():
        feat = backbone(tensor).reshape(-1).cpu().numpy().astype(np.float32)
    if feat.shape != (512,):
        raise RuntimeError(f"Expected 512-dim feature, got {feat.shape}")
    return feat


def extract_batch(
    manifest_csv: Path,
    orig_root: Path,
    batch_size: int = 1,
    prefer_cpu: bool = False,
) -> Tuple[np.ndarray, List[Dict[str, str]], Dict]:
    device = get_device(prefer_cpu=prefer_cpu)
    backbone, transform, weights = load_backbone(device)

    with manifest_csv.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    n = len(rows)
    if n == 0:
        raise ValueError(f"No rows found in {manifest_csv}")

    feats = np.zeros((n, 512), dtype=np.float32)
    for start in range(0, n, batch_size):
        end = min(start + batch_size, n)
        tensors = []
        for r in rows[start:end]:
            img_path = orig_root / r["rel_path"]
            if not img_path.is_file():
                raise FileNotFoundError(f"Image not found: {img_path}")
            tensors.append(transform(load_image_rgb(img_path)))
        batch_tensor = torch.stack(tensors, dim=0).to(device)
        with torch.no_grad():
            out = backbone(batch_tensor).reshape(end - start, 512).cpu().numpy().astype(np.float32)
        feats[start:end] = out
        if end % 512 == 0 or end == n:
            print(f"  [extract_deep] {end}/{n} ({device})")

    if not np.isfinite(feats).all():
        raise RuntimeError("Non-finite values (NaN/Inf) found in extracted deep features!")

    meta = {
        "feature_name": "resnet18_512",
        "model": "torchvision.models.resnet18",
        "weights": "ResNet18_Weights.IMAGENET1K_V1",
        "weights_url": weights.url,
        "torch_version": torch.__version__,
        "extract_layer": "avgpool output (all children[:-1], fc removed)",
        "mode": "eval + no_grad + frozen",
        "dim": 512,
        "dtype": "float32",
        "n_samples": n,
        "transform": str(transform),
        "device_used": str(device),
        "gpu_name": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        "raw_sha256": hashlib.sha256(feats.tobytes()).hexdigest(),
    }
    return feats, rows, meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract frozen ResNet18 512d features.")
    parser.add_argument("--manifest", type=Path, default=Path("artifacts/split_manifest.csv"))
    parser.add_argument("--orig-root", type=Path, default=DEFAULT_ORIG_ROOT)
    parser.add_argument("--batch-size", type=int, default=1, help="Default 1: offline row shares exact shape/kernel with online single-image extraction (bitwise equal)")
    parser.add_argument("--raw-out", type=Path, default=Path("outputs/raw_deep_512.npy"))
    parser.add_argument("--meta-out", type=Path, default=Path("artifacts/feature_meta.json"))
    parser.add_argument("--cpu", action="store_true", help="Force CPU mode")
    parser.add_argument("--gpu", action="store_true", help="Force CUDA when available (default on archMP; kept for explicitness)")
    args = parser.parse_args()

    feats, _, meta = extract_batch(
        manifest_csv=args.manifest,
        orig_root=args.orig_root,
        batch_size=args.batch_size,
        prefer_cpu=args.cpu and not args.gpu,
    )

    args.raw_out.parent.mkdir(parents=True, exist_ok=True)
    np.save(args.raw_out, feats)

    args.meta_out.parent.mkdir(parents=True, exist_ok=True)
    args.meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[OK] Saved raw features: {args.raw_out} shape={feats.shape} dtype={feats.dtype}")
    print(f"[OK] Saved feature meta: {args.meta_out}")


if __name__ == "__main__":
    main()
