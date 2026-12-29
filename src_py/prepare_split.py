#!/usr/bin/env python3
"""Clean Original_Rose_leaf_Disease_Dataset and build stratified 7:1:2 splits.

Outputs (UTF-8, LF, no BOM, POSIX '/' paths):
  - artifacts/split_manifest.csv
  - artifacts/excluded_samples.csv
  - artifacts/samples_meta.csv   (matches C11 RFEAT001 protocol)
  - outputs/split_summary.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}

CLASS_MAP: Dict[str, Tuple[int, str, str]] = {
    "black spot": (0, "Black Spot", "黑斑病"),
    "black sport": (0, "Black Spot", "黑斑病"),
    "downy mildew": (1, "Downy Mildew", "霜霉病"),
    "dry leaf": (2, "Dry Leaf", "干叶"),
    "healthy leaf": (3, "Healthy Leaf", "健康叶"),
    "insect hole": (4, "Insect Hole", "虫孔"),
}

ID_TO_EN = {
    0: "Black Spot",
    1: "Downy Mildew",
    2: "Dry Leaf",
    3: "Healthy Leaf",
    4: "Insect Hole",
}

ID_TO_CN = {
    0: "黑斑病",
    1: "霜霉病",
    2: "干叶",
    3: "健康叶",
    4: "虫孔",
}

DEFAULT_ORIG_ROOT = (
    Path.home()
    / "Documents"
    / "PracticeWeek"
    / "选题3-数据集"
    / "ros"
    / "Original_Rose_leaf_Disease_Dataset"
)


@dataclass
class RawSample:
    rel_path: str
    orig_split: str
    label_id: int
    label_en: str
    label_cn: str
    width: int
    height: int
    sha256: str
    dhash: int


def normalize_class(dir_name: str) -> Tuple[int, str, str]:
    key = dir_name.strip().lower()
    if key not in CLASS_MAP:
        raise ValueError(f"Unrecognized class directory name: {dir_name!r}")
    return CLASS_MAP[key]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_dhash(img: Image.Image) -> int:
    # 9x8 grayscale -> 64 horizontal gradient bits
    gray = ImageOps.exif_transpose(img).convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    pixels = list(gray.get_flattened_data())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return bits


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


THUMB_SIZE = 64
DEFAULT_NCC_THRESHOLD = 0.96


def compute_thumb64(img: Image.Image) -> np.ndarray:
    """64x64 grayscale thumbnail flattened to float32, used for NCC near-dup grouping."""
    gray = ImageOps.exif_transpose(img).convert("L").resize(
        (THUMB_SIZE, THUMB_SIZE), Image.Resampling.BILINEAR
    )
    return np.asarray(gray, dtype=np.float32).reshape(-1)


def cluster_by_ncc(
    thumbs: np.ndarray, threshold: float
) -> Tuple[List[int], List[Tuple[int, int]], np.ndarray]:
    """Group near-duplicate images by 64x64 grayscale normalized cross-correlation.

    Two images are linked when NCC >= threshold (no label restriction: near-duplicates
    with conflicting labels must still stay in the same split to avoid leakage).
    Returns (group_ids, linked_pairs, ncc_matrix).
    """
    n = thumbs.shape[0]
    arr = np.asarray(thumbs, dtype=np.float64)
    z = arr - arr.mean(axis=1, keepdims=True)
    norms = np.linalg.norm(z, axis=1, keepdims=True)
    zero_mask = norms[:, 0] < 1e-12
    norms_safe = np.where(zero_mask[:, None], 1.0, norms)
    z = z / norms_safe
    z[zero_mask] = 0.0

    ncc = z @ z.T
    np.fill_diagonal(ncc, -2.0)

    ii, jj = np.where(np.triu(ncc >= threshold, k=1))
    linked_pairs = list(zip(ii.tolist(), jj.tolist()))

    uf = UnionFind(n)
    for i, j in linked_pairs:
        uf.union(i, j)
    roots = [uf.find(i) for i in range(n)]
    root_to_gid: Dict[int, int] = {}
    gids: List[int] = []
    for r in roots:
        if r not in root_to_gid:
            root_to_gid[r] = len(root_to_gid)
        gids.append(root_to_gid[r])
    return gids, linked_pairs, ncc


def target_counts(n: int) -> Dict[str, int]:
    n_train = round(n * 0.7)
    n_val = round(n * 0.1)
    n_test = n - n_train - n_val
    return {"train": n_train, "val": n_val, "test": n_test}


def stratified_cluster_split(
    samples: List[RawSample],
    group_ids: List[int],
    seed: int,
) -> List[str]:
    groups: Dict[int, List[int]] = defaultdict(list)
    for idx, gid in enumerate(group_ids):
        groups[gid].append(idx)

    # Assign each cluster a primary class (majority label, tie -> smallest label_id)
    cls_to_groups: Dict[int, List[int]] = defaultdict(list)
    for gid, idxs in sorted(groups.items()):
        c = Counter(samples[i].label_id for i in idxs)
        primary_cls = min(c.keys(), key=lambda cid: (-c[cid], cid))
        cls_to_groups[primary_cls].append(gid)

    rng = random.Random(seed)
    splits = [""] * len(samples)

    for cid in sorted(cls_to_groups.keys()):
        glist = list(cls_to_groups[cid])
        # Deterministic shuffle of clusters inside each class
        rng.shuffle(glist)
        # Compute total samples for this primary class bucket
        total_cls = sum(len(groups[g]) for g in glist)
        targets = target_counts(total_cls)
        assigned = {"train": 0, "val": 0, "test": 0}

        # Largest clusters first for tighter fit to 7:1:2 targets
        glist.sort(key=lambda g: (-len(groups[g]), g))
        for gid in glist:
            gsize = len(groups[gid])
            # Pick split with largest remaining deficit; tie -> train, test, val
            best_split = max(
                ("train", "test", "val"),
                key=lambda s: (targets[s] - assigned[s], -assigned[s]),
            )
            for idx in groups[gid]:
                splits[idx] = best_split
            assigned[best_split] += gsize

    return splits


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare stratified 7:1:2 split from Original dataset.")
    parser.add_argument("--orig-root", type=Path, default=DEFAULT_ORIG_ROOT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ncc-thresh", type=float, default=DEFAULT_NCC_THRESHOLD)
    parser.add_argument(
        "--dhash-thresh",
        type=float,
        default=None,
        help="Deprecated and ignored; kept only for CLI backward compatibility.",
    )
    parser.add_argument("--artifacts-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--summary-out", type=Path, default=Path("outputs/split_summary.json"))
    args = parser.parse_args()

    if not args.orig_root.is_dir():
        raise FileNotFoundError(f"Original dataset dir not found: {args.orig_root}")

    excluded: List[Dict] = []
    received_by_class: Counter = Counter()
    valid_candidates: List[RawSample] = []
    thumbs_by_rel: Dict[str, np.ndarray] = {}

    # 1. Scan Original/ only, normalize labels, verify image integrity
    for split_dir in sorted(p for p in args.orig_root.iterdir() if p.is_dir()):
        orig_split = split_dir.name
        for cls_dir in sorted(p for p in split_dir.iterdir() if p.is_dir()):
            cid, label_en, label_cn = normalize_class(cls_dir.name)
            for f in sorted(cls_dir.iterdir()):
                if not f.is_file() or f.suffix.lower() not in IMAGE_EXTS:
                    continue
                rel = f.relative_to(args.orig_root).as_posix()
                received_by_class[cid] += 1
                try:
                    with Image.open(f) as im:
                        im.verify()
                    with Image.open(f) as im:
                        im.load()
                        w, h = im.size
                        dhash = compute_dhash(im)
                        thumb = compute_thumb64(im)
                    digest = sha256_file(f)
                except Exception as exc:
                    excluded.append(
                        {
                            "rel_path": rel,
                            "orig_split": orig_split,
                            "label_id": cid,
                            "label_en": label_en,
                            "reason": "corrupted",
                            "detail": str(exc),
                        }
                    )
                    continue

                valid_candidates.append(
                    RawSample(
                        rel_path=rel,
                        orig_split=orig_split,
                        label_id=cid,
                        label_en=label_en,
                        label_cn=label_cn,
                        width=w,
                        height=h,
                        sha256=digest,
                        dhash=dhash,
                    )
                )
                thumbs_by_rel[rel] = thumb

    # 2. Exact SHA256 deduplication + cross-split & label-conflict checks
    by_sha: Dict[str, List[RawSample]] = defaultdict(list)
    for s in valid_candidates:
        by_sha[s.sha256].append(s)

    kept: List[RawSample] = []
    cross_split_dups = 0
    label_conflict_groups = 0

    for digest in sorted(by_sha.keys()):
        group = sorted(by_sha[digest], key=lambda x: x.rel_path)
        unique_labels = {x.label_id for x in group}
        unique_orig_splits = {x.orig_split for x in group}
        if len(group) > 1 and len(unique_orig_splits) > 1:
            cross_split_dups += 1

        if len(unique_labels) > 1:
            label_conflict_groups += 1
            # Exclude all conflicting records (cannot assume ground truth)
            detail = f"sha256={digest} conflicts={[x.rel_path for x in group]}"
            for x in group:
                excluded.append(
                    {
                        "rel_path": x.rel_path,
                        "orig_split": x.orig_split,
                        "label_id": x.label_id,
                        "label_en": x.label_en,
                        "reason": "label_conflict",
                        "detail": detail,
                    }
                )
            continue

        # Keep first canonical path; exclude exact duplicates
        canonical = group[0]
        kept.append(canonical)
        for dup in group[1:]:
            excluded.append(
                {
                    "rel_path": dup.rel_path,
                    "orig_split": dup.orig_split,
                    "label_id": dup.label_id,
                    "label_en": dup.label_en,
                    "reason": "exact_duplicate",
                    "detail": f"dup_of={canonical.rel_path} sha256={digest}",
                }
            )

    kept.sort(key=lambda x: x.rel_path)

    # 3. Near-duplicate clustering by 64x64 grayscale NCC (replaces dHash thresholding,
    #    which missed rotated/re-saved near-duplicates and chained unrelated white-bg leaves)
    thumbs = np.stack([thumbs_by_rel[s.rel_path] for s in kept], axis=0)
    group_ids, linked_pairs, ncc = cluster_by_ncc(thumbs, threshold=args.ncc_thresh)
    group_counts = Counter(group_ids)
    multi_item_groups = sum(1 for c in group_counts.values() if c > 1)
    multi_item_samples = sum(c for c in group_counts.values() if c > 1)
    max_cluster_size = max(group_counts.values())

    # 4. Stratified 7:1:2 split keeping each cluster intact
    splits = stratified_cluster_split(kept, group_ids, seed=args.seed)

    # Check zero cross-split leakage within any dHash cluster
    cluster_to_splits: Dict[int, set] = defaultdict(set)
    cluster_cross_class = 0
    cluster_labels: Dict[int, set] = defaultdict(set)
    for s, gid, sp in zip(kept, group_ids, splits):
        cluster_to_splits[gid].add(sp)
        cluster_labels[gid].add(s.label_id)
    leaked_clusters = sum(1 for sps in cluster_to_splits.values() if len(sps) > 1)
    if leaked_clusters != 0:
        raise RuntimeError(f"Cluster leakage detected across splits: {leaked_clusters}")
    cluster_cross_class = sum(1 for ls in cluster_labels.values() if len(ls) > 1)

    # Hard gate: no NCC >= threshold near-duplicate pair may cross train/val/test
    cross_split_near_dup_pairs = sum(1 for i, j in linked_pairs if splits[i] != splits[j])
    if cross_split_near_dup_pairs != 0:
        raise RuntimeError(
            f"Near-duplicate leakage across splits: {cross_split_near_dup_pairs} pairs "
            f"with NCC >= {args.ncc_thresh}"
        )

    cross_class_cluster_members = []
    for gid in sorted(cluster_labels.keys()):
        if len(cluster_labels[gid]) > 1:
            idxs = [i for i, g in enumerate(group_ids) if g == gid]
            cross_class_cluster_members.append(
                {
                    "group_id": f"G{gid:05d}",
                    "members": [
                        {
                            "sample_id": f"R{i:05d}",
                            "rel_path": kept[i].rel_path,
                            "label_id": kept[i].label_id,
                        }
                        for i in idxs
                    ],
                    "pair_ncc": [
                        round(float(ncc[a][b]), 5)
                        for ai, a in enumerate(idxs)
                        for b in idxs[ai + 1:]
                    ],
                }
            )

    # 5. Build output tables with fixed-width sample_id R00000..R{n-1:05d}
    manifest_rows = []
    meta_rows = []
    for row_idx, (s, gid, sp) in enumerate(zip(kept, group_ids, splits)):
        sid = f"R{row_idx:05d}"
        manifest_rows.append(
            {
                "sample_id": sid,
                "rel_path": s.rel_path,
                "orig_split": s.orig_split,
                "label_id": s.label_id,
                "label_en": s.label_en,
                "label_cn": s.label_cn,
                "width": s.width,
                "height": s.height,
                "sha256": s.sha256,
                "dhash": f"{s.dhash:016x}",
                "group_id": f"G{gid:05d}",
                "split": sp,
            }
        )
        meta_rows.append(
            {
                "row_idx": row_idx,
                "sample_id": sid,
                "split": sp,
                "label_id": s.label_id,
                "label_en": s.label_en,
                "rel_path": s.rel_path,
            }
        )

    write_csv(
        args.artifacts_dir / "split_manifest.csv",
        [
            "sample_id", "rel_path", "orig_split", "label_id", "label_en",
            "label_cn", "width", "height", "sha256", "dhash", "group_id", "split",
        ],
        manifest_rows,
    )
    write_csv(
        args.artifacts_dir / "excluded_samples.csv",
        ["rel_path", "orig_split", "label_id", "label_en", "reason", "detail"],
        sorted(excluded, key=lambda r: (r["reason"], r["rel_path"])),
    )
    write_csv(
        args.artifacts_dir / "samples_meta.csv",
        ["row_idx", "sample_id", "split", "label_id", "label_en", "rel_path"],
        meta_rows,
    )

    # 6. Verify per-class accounting: received - excluded = train + val + test
    excluded_by_class: Counter = Counter(r["label_id"] for r in excluded)
    split_counts_by_class: Dict[int, Counter] = defaultdict(Counter)
    for row in manifest_rows:
        split_counts_by_class[row["label_id"]][row["split"]] += 1

    per_class = []
    for cid in range(5):
        recv = received_by_class[cid]
        excl = excluded_by_class[cid]
        tr = split_counts_by_class[cid]["train"]
        va = split_counts_by_class[cid]["val"]
        te = split_counts_by_class[cid]["test"]
        assert recv - excl == tr + va + te, f"Accounting mismatch for class {cid}"
        per_class.append(
            {
                "label_id": cid,
                "label_en": ID_TO_EN[cid],
                "label_cn": ID_TO_CN[cid],
                "received": recv,
                "excluded": excl,
                "train": tr,
                "val": va,
                "test": te,
            }
        )

    excluded_by_reason = dict(sorted(Counter(r["reason"] for r in excluded).items()))
    summary = {
        "orig_root": args.orig_root.as_posix(),
        "seed": args.seed,
        "near_dup_method": "ncc_64x64_gray",
        "near_dup_ncc_threshold": args.ncc_thresh,
        "near_dup_thumb_size": THUMB_SIZE,
        "total_received": sum(received_by_class.values()),
        "total_excluded": len(excluded),
        "excluded_by_reason": excluded_by_reason,
        "total_kept": len(kept),
        "total_train": sum(c["train"] for c in per_class),
        "total_val": sum(c["val"] for c in per_class),
        "total_test": sum(c["test"] for c in per_class),
        "sha256_cross_orig_split_dup_groups": cross_split_dups,
        "sha256_label_conflict_groups": label_conflict_groups,
        "near_dup_total_clusters": len(group_counts),
        "near_dup_multi_item_clusters": multi_item_groups,
        "near_dup_multi_item_samples": multi_item_samples,
        "near_dup_max_cluster_size": max_cluster_size,
        "near_dup_cross_class_clusters": cluster_cross_class,
        "near_dup_cross_class_cluster_members": cross_class_cluster_members,
        "near_dup_cross_split_pairs": cross_split_near_dup_pairs,
        "per_class": per_class,
    }

    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[OK] Kept {summary['total_kept']} / {summary['total_received']} (excluded {summary['total_excluded']}: {excluded_by_reason})")
    print(f"     Splits -> train={summary['total_train']} val={summary['total_val']} test={summary['total_test']}")
    print(f"     SHA256 cross-orig-split dup groups: {cross_split_dups}, label conflict groups: {label_conflict_groups}")
    print(
        f"     near-dup clusters (NCC>={args.ncc_thresh}): {len(group_counts)} "
        f"({multi_item_groups} multi-item covering {multi_item_samples} imgs, "
        f"max={max_cluster_size}, cross-class={cluster_cross_class}, "
        f"cross-split pairs={cross_split_near_dup_pairs})"
    )
    print("ID | Class        | Recv | Excl | Train | Val | Test")
    for c in per_class:
        print(f" {c['label_id']} | {c['label_en']:<12} | {c['received']:4d} | {c['excluded']:4d} | {c['train']:5d} | {c['val']:3d} | {c['test']:4d}")


if __name__ == "__main__":
    main()
