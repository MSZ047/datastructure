#!/usr/bin/env python3
"""Audit Rose Leaf Disease Dataset across Original / Precessed / Augmented.

Exports outputs/dataset_audit.json for report section 2.1, including the exact
diff between Original and Precessed (13 missing files + any Train/Test moves)
and folder spelling anomalies ("Black Sport").
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}

CLASS_MAP: Dict[str, Tuple[int, str, str]] = {
    "black spot": (0, "Black Spot", "黑斑病"),
    "black sport": (0, "Black Spot", "黑斑病"),
    "downy mildew": (1, "Downy Mildew", "霜霉病"),
    "dry leaf": (2, "Dry Leaf", "干叶"),
    "healthy leaf": (3, "Healthy Leaf", "健康叶"),
    "insect hole": (4, "Insect Hole", "虫孔"),
}

DEFAULT_ROS_ROOT = Path.home() / "Documents" / "PracticeWeek" / "选题3-数据集" / "ros"


def normalize_class(dir_name: str, allow_augmented_suffix: bool = False) -> Tuple[int, str, str]:
    key = dir_name.strip().lower()
    if allow_augmented_suffix and key.endswith("_augmented"):
        key = key[: -len("_augmented")].strip()
    if key not in CLASS_MAP:
        raise ValueError(f"Unrecognized class folder name: {dir_name!r}")
    return CLASS_MAP[key]


def scan_version(version_dir: Path, allow_augmented_suffix: bool = False) -> Dict:
    if not version_dir.is_dir():
        raise FileNotFoundError(f"Dataset directory not found: {version_dir}")

    counts_total = defaultdict(int)
    counts_by_split: Dict[str, Dict[str, int]] = {}
    spelling_anomalies: List[Dict[str, str]] = []
    # Map (label_en, filename) -> list of (split, raw_dir_name, rel_path)
    file_index: Dict[Tuple[str, str], List[Dict[str, str]]] = defaultdict(list)

    for split_dir in sorted(p for p in version_dir.iterdir() if p.is_dir()):
        split_name = split_dir.name
        split_counts = defaultdict(int)
        for cls_dir in sorted(p for p in split_dir.iterdir() if p.is_dir()):
            cid, label_en, _ = normalize_class(cls_dir.name, allow_augmented_suffix=allow_augmented_suffix)
            if cls_dir.name.strip().lower() != label_en.lower():
                spelling_anomalies.append(
                    {
                        "split": split_name,
                        "raw_dir": cls_dir.name,
                        "normalized_to": label_en,
                        "label_id": str(cid),
                    }
                )
            for f in sorted(cls_dir.iterdir()):
                if f.is_file() and f.suffix.lower() in IMAGE_EXTS:
                    rel = f.relative_to(version_dir).as_posix()
                    split_counts[label_en] += 1
                    counts_total[label_en] += 1
                    file_index[(label_en, f.name)].append(
                        {"split": split_name, "raw_dir": cls_dir.name, "rel_path": rel}
                    )
        counts_by_split[split_name] = dict(sorted(split_counts.items()))

    return {
        "dir": version_dir.name,
        "total": sum(counts_total.values()),
        "counts_total": dict(sorted(counts_total.items())),
        "counts_by_split": counts_by_split,
        "spelling_anomalies": spelling_anomalies,
        "_file_index": file_index,
    }


def diff_original_vs_precessed(orig: Dict, proc: Dict) -> Dict:
    idx_orig = orig["_file_index"]
    idx_proc = proc["_file_index"]

    missing_in_precessed = []
    for key in sorted(idx_orig.keys()):
        if key not in idx_proc:
            label_en, fname = key
            for entry in idx_orig[key]:
                missing_in_precessed.append(
                    {
                        "label_en": label_en,
                        "filename": fname,
                        "orig_split": entry["split"],
                        "orig_rel_path": entry["rel_path"],
                    }
                )

    extra_in_precessed = []
    for key in sorted(idx_proc.keys()):
        if key not in idx_orig:
            label_en, fname = key
            for entry in idx_proc[key]:
                extra_in_precessed.append(
                    {
                        "label_en": label_en,
                        "filename": fname,
                        "proc_split": entry["split"],
                        "proc_rel_path": entry["rel_path"],
                    }
                )

    moved_between_splits = []
    for key in sorted(set(idx_orig.keys()) & set(idx_proc.keys())):
        orig_splits = sorted(e["split"] for e in idx_orig[key])
        proc_splits = sorted(e["split"] for e in idx_proc[key])
        if orig_splits != proc_splits:
            label_en, fname = key
            moved_between_splits.append(
                {
                    "label_en": label_en,
                    "filename": fname,
                    "orig_splits": orig_splits,
                    "proc_splits": proc_splits,
                    "orig_paths": [e["rel_path"] for e in idx_orig[key]],
                    "proc_paths": [e["rel_path"] for e in idx_proc[key]],
                }
            )

    missing_by_class = defaultdict(int)
    for item in missing_in_precessed:
        missing_by_class[item["label_en"]] += 1

    return {
        "total_delta": proc["total"] - orig["total"],
        "missing_count": len(missing_in_precessed),
        "missing_by_class": dict(sorted(missing_by_class.items())),
        "missing_in_precessed": missing_in_precessed,
        "extra_in_precessed": extra_in_precessed,
        "moved_between_splits": moved_between_splits,
    }


def _split_counts_lower(version: Dict, split_name: str) -> Dict[str, int]:
    for key, value in version["counts_by_split"].items():
        if key.strip().lower() == split_name:
            return value
    return {}


def count_diff_by_label_and_split(orig: Dict, proc: Dict) -> Dict:
    """Accurate Precessed-vs-Original diff based on (class, split) directory counts.

    The filename-based diff above is unreliable because Precessed Train/Test were
    renumbered independently (duplicate file names across splits) and use
    underscores instead of spaces; this function only relies on directory counts.
    """
    class_names = [
        "Black Spot",
        "Downy Mildew",
        "Dry Leaf",
        "Healthy Leaf",
        "Insect Hole",
    ]
    orig_train = _split_counts_lower(orig, "train")
    orig_test = _split_counts_lower(orig, "test")
    proc_train = _split_counts_lower(proc, "train")
    proc_test = _split_counts_lower(proc, "test")

    by_class = []
    tot_ot = tot_pt = tot_ots = tot_pts = 0
    for name in class_names:
        ot = int(orig_train.get(name, 0))
        ots = int(orig_test.get(name, 0))
        pt = int(proc_train.get(name, 0))
        pts = int(proc_test.get(name, 0))
        tot_ot += ot
        tot_ots += ots
        tot_pt += pt
        tot_pts += pts
        td = pt - ot
        tsd = pts - ots
        by_class.append(
            {
                "label_en": name,
                "orig_train": ot,
                "proc_train": pt,
                "train_delta": td,
                "orig_test": ots,
                "proc_test": pts,
                "test_delta": tsd,
                "orig_total": ot + ots,
                "proc_total": pt + pts,
                "total_delta": td + tsd,
            }
        )

    return {
        "orig_train": tot_ot,
        "proc_train": tot_pt,
        "train_delta": tot_pt - tot_ot,
        "orig_test": tot_ots,
        "proc_test": tot_pts,
        "test_delta": tot_pts - tot_ots,
        "total_delta": (tot_pt + tot_pts) - (tot_ot + tot_ots),
        "by_class": by_class,
        "method_note": (
            "Precessed 图像经过重新编码/处理，且 Train/Test 各自从 1 重新编号（两目录存在重名文件），"
            "文件名还存在空格与下划线差异，因此本审计以 (类别, split) 目录清点为准；"
            "按原始 filename 字符串比对的 missing_count / extra_in_precessed / moved_between_splits "
            "仅反映文件名字符串差异，不代表真实图像缺失张数，不应写入报告。"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit Rose Leaf Disease Dataset versions.")
    parser.add_argument("--ros-root", type=Path, default=DEFAULT_ROS_ROOT)
    parser.add_argument("--out", type=Path, default=Path("outputs/dataset_audit.json"))
    args = parser.parse_args()

    orig = scan_version(args.ros_root / "Original_Rose_leaf_Disease_Dataset")
    proc = scan_version(args.ros_root / "Precessed_Rose_Leaf_Dataset")
    aug = scan_version(
        args.ros_root / "Augmented_Train_Rose_Leaf_Dataset",
        allow_augmented_suffix=True,
    )

    diff = diff_original_vs_precessed(orig, proc)
    count_diff = count_diff_by_label_and_split(orig, proc)
    diff["count_diff_by_label_and_split"] = count_diff

    for d in (orig, proc, aug):
        d.pop("_file_index", None)

    report = {
        "ros_root": args.ros_root.as_posix(),
        "versions": {
            "original": orig,
            "precessed": proc,
            "augmented": aug,
        },
        "diff_original_vs_precessed": diff,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[OK] Saved audit to {args.out}")
    print(f"Original : {orig['total']} images | anomalies: {orig['spelling_anomalies']}")
    print(f"Precessed: {proc['total']} images | anomalies: {proc['spelling_anomalies']}")
    print(f"Augmented: {aug['total']} images | anomalies: {aug['spelling_anomalies']}")
    print(f"Diff (Precessed - Original): {diff['total_delta']} images")
    print(
        "Directory-count diff (accurate): "
        f"train {count_diff['orig_train']} -> {count_diff['proc_train']} ({count_diff['train_delta']:+d}), "
        f"test {count_diff['orig_test']} -> {count_diff['proc_test']} ({count_diff['test_delta']:+d}), "
        f"total {count_diff['total_delta']:+d}"
    )
    for row in count_diff["by_class"]:
        print(
            f"  {row['label_en']}: train {row['orig_train']}->{row['proc_train']} ({row['train_delta']:+d}), "
            f"test {row['orig_test']}->{row['proc_test']} ({row['test_delta']:+d})"
        )
    print(f"Filename-based diff (unreliable, filename collisions): missing_count={diff['missing_count']}")
    print(f"Moved between Train/Test by filename ({len(diff['moved_between_splits'])}):")
    for m in diff["moved_between_splits"]:
        print(f"  - {m['label_en']}/{m['filename']}: {m['orig_splits']} -> {m['proc_splits']}")


if __name__ == "__main__":
    main()
