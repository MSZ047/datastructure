#!/usr/bin/env python3
"""Train-only standardization and RFEAT001 binary writer/reader.

Shared by both deep (512d) and traditional (18d) features so both follow the
exact same normalization rule:
  - Fit mean/std ONLY on split == "train".
  - Zero-variance dims (std < 1e-12) have mean/std recorded and output set to 0.0.
  - Export RFEAT001 little-endian IEEE-754 float32 binary (24-byte header).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

RFEAT_MAGIC = b"RFEAT001"
RFEAT_VERSION = 1
RFEAT_DTYPE_FLOAT32 = 1
RFEAT_HEADER_FMT = "<8sIIII"  # 24 bytes total
ZERO_VAR_EPS = 1e-12


def write_rfeat_bin(path: Path, data: np.ndarray) -> int:
    arr = np.ascontiguousarray(data, dtype="<f4")
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D array, got shape {arr.shape}")
    n_samples, dim = arr.shape
    header = struct.pack(RFEAT_HEADER_FMT, RFEAT_MAGIC, RFEAT_VERSION, n_samples, dim, RFEAT_DTYPE_FLOAT32)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(header)
        f.write(arr.tobytes())
    total_bytes = len(header) + arr.nbytes
    return total_bytes


def read_rfeat_bin(path: Path) -> np.ndarray:
    raw = path.read_bytes()
    if len(raw) < 24:
        raise ValueError(f"File too short for RFEAT001 header: {path}")
    magic, version, n_samples, dim, dtype = struct.unpack(RFEAT_HEADER_FMT, raw[:24])
    if magic != RFEAT_MAGIC:
        raise ValueError(f"Bad magic: {magic!r}")
    if version != RFEAT_VERSION:
        raise ValueError(f"Unsupported version: {version}")
    if dtype != RFEAT_DTYPE_FLOAT32:
        raise ValueError(f"Unsupported dtype code: {dtype}")
    expected = 24 + n_samples * dim * 4
    if len(raw) != expected:
        raise ValueError(f"Size mismatch: got {len(raw)} bytes, expected {expected}")
    return np.frombuffer(raw[24:], dtype="<f4").reshape(n_samples, dim).copy()


def fit_norm_params(raw_feats: np.ndarray, splits: List[str], eps: float = ZERO_VAR_EPS) -> Dict:
    if raw_feats.ndim != 2:
        raise ValueError(f"Expected 2D raw_feats, got {raw_feats.shape}")
    if len(splits) != raw_feats.shape[0]:
        raise ValueError("splits length does not match raw_feats rows")

    train_mask = np.array([s == "train" for s in splits], dtype=bool)
    n_train = int(train_mask.sum())
    if n_train == 0:
        raise ValueError("No train samples found for fitting normalization params!")

    x_train = raw_feats[train_mask].astype(np.float64)
    mean = x_train.mean(axis=0)
    std = x_train.std(axis=0)
    zero_var_dims = [int(i) for i in np.where(std < eps)[0]]

    return {
        "dim": int(raw_feats.shape[1]),
        "n_train": n_train,
        "eps": eps,
        "zero_var_dims": zero_var_dims,
        "mean": mean.tolist(),
        "std": std.tolist(),
    }


def apply_norm(raw_feats: np.ndarray, norm_params: Dict) -> np.ndarray:
    arr = np.asarray(raw_feats, dtype=np.float64)
    mean = np.asarray(norm_params["mean"], dtype=np.float64)
    std = np.asarray(norm_params["std"], dtype=np.float64)
    eps = float(norm_params.get("eps", ZERO_VAR_EPS))

    zero_mask = std < eps
    std_safe = np.where(zero_mask, 1.0, std)
    normed = (arr - mean) / std_safe
    if normed.ndim == 1:
        normed[zero_mask] = 0.0
    else:
        normed[:, zero_mask] = 0.0
    if not np.isfinite(normed).all():
        raise RuntimeError("Non-finite values produced after normalization!")
    return normed.astype(np.float32)


def fit_and_export(
    raw_path: Path,
    meta_csv: Path,
    bin_out: Path,
    norm_out: Path,
    eps: float = ZERO_VAR_EPS,
) -> Tuple[np.ndarray, Dict]:
    raw_feats = np.load(raw_path)
    with meta_csv.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    splits = [r["split"] for r in rows]

    norm_params = fit_norm_params(raw_feats, splits, eps=eps)
    normed = apply_norm(raw_feats, norm_params)
    n_bytes = write_rfeat_bin(bin_out, normed)

    # Round-trip check
    reloaded = read_rfeat_bin(bin_out)
    if not np.array_equal(normed, reloaded):
        raise RuntimeError("RFEAT001 round-trip verification failed!")

    norm_params["bin_path"] = bin_out.as_posix()
    norm_params["bin_bytes"] = n_bytes
    norm_params["bin_sha256"] = hashlib.sha256(bin_out.read_bytes()).hexdigest()

    norm_out.parent.mkdir(parents=True, exist_ok=True)
    norm_out.write_text(json.dumps(norm_params, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[OK] Wrote {bin_out} ({n_bytes} bytes, shape={normed.shape}, zero_var={len(norm_params['zero_var_dims'])})")
    print(f"[OK] Wrote {norm_out}")
    return normed, norm_params


def main() -> None:
    parser = argparse.ArgumentParser(description="Fit train-only mean/std and export RFEAT001 .bin.")
    parser.add_argument("--raw", type=Path, required=True, help="Input .npy raw feature matrix")
    parser.add_argument("--meta", type=Path, default=Path("artifacts/samples_meta.csv"))
    parser.add_argument("--bin-out", type=Path, required=True, help="Output RFEAT001 .bin path")
    parser.add_argument("--norm-out", type=Path, required=True, help="Output *_norm.json path")
    parser.add_argument("--eps", type=float, default=ZERO_VAR_EPS)
    args = parser.parse_args()

    fit_and_export(
        raw_path=args.raw,
        meta_csv=args.meta,
        bin_out=args.bin_out,
        norm_out=args.norm_out,
        eps=args.eps,
    )


if __name__ == "__main__":
    main()
