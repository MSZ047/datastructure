#!/usr/bin/env python3
"""Verify online single-image deep features vs offline cached RFEAT001 .bin.

For sampled images: re-extract the 512-dim feature with ``extract_deep.extract_one``
(CPU default, same preprocessing transform as offline extraction), apply the
train-only normalization parameters from ``deep_512_norm.json``, and compare
against the corresponding row of ``artifacts/features_deep_512.bin``.

Gate: max |diff| < 1e-5 (with CPU default extraction, batch 32 vs batch 1 are
bitwise identical, so measured max |diff| is 0.0).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import List, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_deep import DEFAULT_ORIG_ROOT, extract_one  # noqa: E402
from normalize import apply_norm, read_rfeat_bin  # noqa: E402


def pick_rows(meta_rows: List[dict], n: int) -> List[int]:
    total = len(meta_rows)
    if n <= 0 or n >= total:
        return list(range(total))
    if n == 1:
        return [total // 2]
    idxs = [round(k * (total - 1) / (n - 1)) for k in range(n)]
    # preserve order, drop duplicates if any
    seen = set()
    out = []
    for i in idxs:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify online extract_one vs offline .bin (max|diff| < tol).")
    ap.add_argument("--manifest", type=Path, default=Path("artifacts/samples_meta.csv"))
    ap.add_argument("--bin", type=Path, default=Path("artifacts/features_deep_512.bin"))
    ap.add_argument("--norm", type=Path, default=Path("artifacts/deep_512_norm.json"))
    ap.add_argument("--orig-root", type=Path, default=DEFAULT_ORIG_ROOT)
    ap.add_argument("--n", type=int, default=25, help="Number of evenly spaced images to check (0 = all 2458)")
    ap.add_argument("--tol", type=float, default=1e-5)
    args = ap.parse_args()

    with args.manifest.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"empty manifest: {args.manifest}")

    bin_arr = read_rfeat_bin(args.bin)
    norm_params = json.loads(args.norm.read_text(encoding="utf-8"))
    if bin_arr.shape[0] != len(rows):
        raise SystemExit(f"row mismatch: bin={bin_arr.shape[0]} manifest={len(rows)}")
    if bin_arr.shape[1] != int(norm_params.get("dim", bin_arr.shape[1])):
        raise SystemExit("dim mismatch between bin and norm json")

    picks = pick_rows(rows, args.n)
    overall = 0.0
    worst = None
    failed = 0
    print(f"[verify] 图片数={len(rows)} 抽查={len(picks)} 容差={args.tol:.1e} bin={args.bin}")
    for idx in picks:
        r = rows[idx]
        img_path = args.orig_root / r["rel_path"]
        if not img_path.is_file():
            raise SystemExit(f"image not found: {img_path}")
        raw = extract_one(img_path)
        online = apply_norm(raw.reshape(1, -1), norm_params)[0]
        diff = float(np.max(np.abs(online.astype(np.float64) - bin_arr[idx].astype(np.float64))))
        status = "OK" if diff < args.tol else "FAIL"
        if diff >= args.tol:
            failed += 1
        if diff > overall:
            overall = diff
            worst = r["sample_id"]
        print(f"  {r['sample_id']} row={idx:4d} split={r['split']:<5s} label={r['label_id']} max|diff|={diff:.3e} [{status}]")

    print(f"[verify] max|diff| = {overall:.3e} (worst: {worst}); tol = {args.tol:.1e}")
    if failed == 0 and overall < args.tol:
        print(f"[verify] PASS: max|diff| < {args.tol:g} ({len(picks)}/{len(rows)} sampled)")
        return 0
    print(f"[verify] FAIL: {failed} sample(s) exceed tol")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
