# -*- coding: utf-8 -*-
"""样本组织：扫描原图目录 -> 标签映射 -> 校验/去重 -> 分层划分 -> 写清单。

支持两种原始目录布局：
    1) raw/<英文类别>/*.jpg                     （扁平布局，或合成示例数据）
    2) raw/<数据集>/{Train,Test}/<类别>/*.jpg   （Kaggle 原始压缩包解压后的布局，递归查找类别目录）

产出
----
data/split.csv           每张有效图片一行：sample_id,label,en,zh,split,path,md5,dhash,width,height
data/inventory.json      清点结果、异常记录、划分参数（报告第 2 章直接引用）
data/class_inventory.csv 分类别统计表
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import time
from collections import defaultdict
from pathlib import Path

from PIL import Image

from label_map import CLASSES, ID2EN, ID2ZH, folder_to_id

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dhash(img: Image.Image, size: int = 8) -> int:
    """差值哈希：灰度缩放到 (size+1)x size，比较相邻像素亮度，得到 64 位整数。"""
    g = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = list(g.tobytes())
    bits = 0
    for row in range(size):
        base = row * (size + 1)
        for col in range(size):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _hex64(x: int) -> str:
    return f"{x:016x}"


def find_class_dirs(raw_dir: Path):
    """递归查找所有“目录名可映射为 0-4”的类别目录，返回 [(路径, 类别编号), ...]。"""
    found = []
    for dirpath, dirnames, _filenames in os.walk(raw_dir):
        dirnames.sort()
        cid = folder_to_id(Path(dirpath).name)
        if cid is not None and Path(dirpath).resolve() != raw_dir.resolve():
            found.append((Path(dirpath), cid))
            dirnames[:] = []          # 类别目录下不再继续
    found.sort(key=lambda x: str(x[0]))
    return found


def scan_raw(raw_dir: Path, near_dup_threshold: int = 1, use_dhash: bool = True):
    """扫描 raw_dir 下的类别目录，返回有效样本、异常记录与统计。

    use_dhash=False 时只做 md5 精确去重（合成示例数据版式相近，dHash 会误伤）。
    """
    anomalies = {
        "unresolved_dirs": [],       # 无法映射到 0-4 的目录（不参与任何类别）
        "unresolved_files": [],      # 根目录下未归类文件
        "corrupted": [],             # 损坏/无法解码
        "duplicates": [],            # 后续重复项（保留首项，其余排除）
        "label_conflicts": [],       # 相同图像哈希出现在不同类别目录
    }
    records = []
    per_class = {c["id"]: 0 for c in CLASSES}
    raw_counts = {c["id"]: 0 for c in CLASSES}
    layout = []

    if not raw_dir.exists():
        raise FileNotFoundError(f"原始数据目录不存在：{raw_dir}")

    # 根目录直接放的图片：无法确定类别，单独登记
    for p in sorted(raw_dir.iterdir(), key=lambda x: x.name):
        if p.is_file() and p.suffix.lower() in IMG_EXT:
            anomalies["unresolved_files"].append({"path": str(p), "reason": "根目录图片无类别目录"})

    class_dirs = find_class_dirs(raw_dir)
    if not class_dirs:
        raise RuntimeError(f"在 {raw_dir} 下没有找到可映射的类别目录（如 'Black Spot'、'Healthy Leaf'）")

    candidates = []
    for d, cid in class_dirs:
        files = sorted([f for f in d.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT],
                       key=lambda p: p.name)
        raw_counts[cid] += len(files)
        layout.append({"dir": d.relative_to(raw_dir).as_posix(), "label": cid, "count": len(files)})
        for f in files:
            try:
                with Image.open(f) as im:
                    im.verify()                       # 校验文件完整性
                with Image.open(f) as im:
                    w, h = im.size
                    try:
                        im.draft("RGB", (128, 128))   # JPEG 按 1/8 比例解码，仅用于 dHash 与尺寸读取
                    except Exception:
                        pass
                    rgb = im.convert("RGB")
                    dh = dhash(rgb)
            except Exception as exc:                  # 损坏或不是图像
                anomalies["corrupted"].append({"path": str(f), "reason": repr(exc)[:120]})
                continue
            candidates.append({
                "path": f, "label": cid, "md5": _md5(f), "dhash_int": dh,
                "dhash": _hex64(dh), "size": [w, h],
            })

    # 第二遍：精确重复（md5）与近重复（dhash 汉明距离 <= 阈值）
    seen_md5: dict[str, dict] = {}
    seen_dhash: list[dict] = []
    for c in candidates:
        dup_of = None
        reason = ""
        if c["md5"] in seen_md5:
            dup_of = seen_md5[c["md5"]]
            reason = "内容完全相同(md5)"
        elif use_dhash:
            for s in seen_dhash:
                if hamming(c["dhash_int"], s["dhash_int"]) <= near_dup_threshold:
                    dup_of = s
                    reason = f"近重复(dhash 汉明距离={hamming(c['dhash_int'], s['dhash_int'])})"
                    break
        if dup_of is not None:
            if dup_of["label"] != c["label"]:
                anomalies["label_conflicts"].append({
                    "kept": str(dup_of["path"]), "kept_label": dup_of["label"],
                    "dropped": str(c["path"]), "dropped_label": c["label"], "reason": reason,
                })
            anomalies["duplicates"].append({
                "kept": str(dup_of["path"]), "kept_label": dup_of["label"],
                "dropped": str(c["path"]), "dropped_label": c["label"], "reason": reason,
            })
            continue
        seen_md5[c["md5"]] = c
        seen_dhash.append(c)
        records.append(c)
        per_class[c["label"]] += 1

    return records, anomalies, per_class, raw_counts, layout


def stratified_split(records: list[dict], seed: int = 42, ratios=(0.7, 0.1, 0.2)):
    """按类别分层划分 7:1:2。每类先按文件名/相对路径排序，再用种子 42 洗牌。

    数量规则：test = round(0.2n)，val = round(0.1n)（Python 银行家舍入），其余为 train。
    """
    rng = random.Random(seed)
    by_class = defaultdict(list)
    for r in records:
        by_class[r["label"]].append(r)
    for cid in by_class:
        by_class[cid].sort(key=lambda r: (r["path"].parent.as_posix(), r["path"].name))
        rng.shuffle(by_class[cid])
        n = len(by_class[cid])
        n_test = int(round(ratios[2] * n))
        n_val = int(round(ratios[1] * n))
        n_train = n - n_val - n_test
        for i, r in enumerate(by_class[cid]):
            r["split"] = "train" if i < n_train else ("val" if i < n_train + n_val else "test")
    # 统一编号：按类别、再按相对路径排序，编号连续且与所属集合无关
    records.sort(key=lambda r: (r["label"], r["path"].parent.as_posix(), r["path"].name))
    for i, r in enumerate(records, start=1):
        r["sample_id"] = f"S{i:04d}"
    return records


def prepare(raw_dir: Path, data_dir: Path, seed: int = 42, near_dup_threshold: int = 1,
            project_root: Path | None = None):
    t0 = time.time()
    data_dir.mkdir(parents=True, exist_ok=True)
    project_root = project_root or Path.cwd()
    flag = raw_dir / "SYNTHETIC_FLAG.json"
    synthetic = flag.exists()
    use_dhash = not synthetic
    records, anomalies, kept_counts, raw_counts, layout = scan_raw(raw_dir, near_dup_threshold, use_dhash)
    records = stratified_split(records, seed=seed)

    # 写 split.csv
    split_csv = data_dir / "split.csv"
    with open(split_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["sample_id", "label", "en", "zh", "split", "path", "md5", "dhash", "width", "height"])
        for r in records:
            try:
                rel = r["path"].resolve().relative_to(project_root.resolve()).as_posix()
            except ValueError:
                rel = r["path"].resolve().as_posix()
            w.writerow([r["sample_id"], r["label"], ID2EN[r["label"]], ID2ZH[r["label"]],
                        r["split"], rel, r["md5"], r["dhash"], r["size"][0], r["size"][1]])

    # 统计表
    stats = []
    for c in CLASSES:
        cid = c["id"]
        rs = [r for r in records if r["label"] == cid]
        excluded = raw_counts[cid] - kept_counts[cid]
        stats.append({
            "id": cid, "en": c["en"], "zh": c["zh"],
            "received": raw_counts[cid], "excluded": excluded,
            "kept": kept_counts[cid],
            "train": sum(r["split"] == "train" for r in rs),
            "val": sum(r["split"] == "val" for r in rs),
            "test": sum(r["split"] == "test" for r in rs),
        })
    totals = {k: sum(s[k] for s in stats) for k in ("received", "excluded", "kept", "train", "val", "test")}
    with open(data_dir / "class_inventory.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ID", "English", "Chinese", "received", "excluded", "kept", "train", "val", "test"])
        for s in stats:
            w.writerow([s["id"], s["en"], s["zh"], s["received"], s["excluded"], s["kept"],
                        s["train"], s["val"], s["test"]])
        w.writerow(["合计", "5 类", "全部类别", totals["received"], totals["excluded"], totals["kept"],
                    totals["train"], totals["val"], totals["test"]])

    inventory = {
        "dataset": "Rose Leaf Disease Dataset（合成示例数据）" if synthetic else "Rose Leaf Disease Dataset（Kaggle 原图）",
        "synthetic": synthetic,
        "synthetic_note": ("当前 data/raw 为 make_synthetic.py 生成的合成示例数据，数量按任务书配置，"
                           "仅用于跑通流程；不代表 Kaggle 真实数据集上的性能。") if synthetic else "",
        "raw_dir": str(raw_dir),
        "source_layout": layout,
        "prepared_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "split_seed": seed,
        "split_ratios": {"train": 0.7, "val": 0.1, "test": 0.2},
        "near_dup_threshold": near_dup_threshold if use_dhash else None,
        "dedup_mode": ("md5 精确去重 + dHash 汉明距离<=%d 近重复检查" % near_dup_threshold)
                      if use_dhash else "仅 md5 精确去重（合成示例数据各图由不同随机种子生成，不做 dHash 近重复判定）",
        "split_rule": "按类别分层：每类按相对路径排序后以 random.Random(42).shuffle 洗牌；"
                      "test=round(0.2n)，val=round(0.1n)，其余为 train。原始目录自带的 Train/Test 划分不作为本课程划分，"
                      "合并全部原图后重新按 7:1:2 划分。",
        "stats": stats,
        "totals": totals,
        "anomalies": anomalies,
        "anomaly_counts": {k: len(v) for k, v in anomalies.items()},
        "augmentation": "未使用图像增强；增强训练集（Augmented_Train_Rose_Leaf_Dataset，12,991 张）未纳入，"
                        "仅使用 Original 原图。",
        "elapsed_sec": round(time.time() - t0, 2),
    }
    (data_dir / "inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[prepare] 有效样本 {len(records)}：train={totals['train']} val={totals['val']} test={totals['test']}；"
          f"异常：损坏 {len(anomalies['corrupted'])}、重复 {len(anomalies['duplicates'])}、"
          f"标签冲突 {len(anomalies['label_conflicts'])}")
    print(f"[prepare] 实收 {totals['received']}，排除 {totals['excluded']}；类别目录 {len(layout)} 个")
    return inventory, records


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--near-dup", type=int, default=1)
    args = ap.parse_args()
    prepare(Path(args.raw), Path(args.out), args.seed, args.near_dup)
