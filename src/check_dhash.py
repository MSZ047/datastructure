# -*- coding: utf-8 -*-
"""全库 dHash 两两汉明距离统计（复核近重复阈值 --near-dup 的依据）。

用法（项目根目录）：
    python src/check_dhash.py [--data data] [--max-dist 3]

读取 data/split.csv 的 64 位 dHash 十六进制串，统计所有样本对中汉明距离
不超过 max_dist 的组合，写出 results/dhash_pairs.txt 并在终端打印摘要。
"""
from __future__ import annotations

import argparse
import csv
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--max-dist", type=int, default=3)
    args = ap.parse_args()
    data_dir = Path(args.data)
    rows = list(csv.DictReader(open(data_dir / "split.csv", encoding="utf-8-sig")))
    hashes = [int(r["dhash"], 16) for r in rows]
    n = len(rows)
    t0 = time.time()
    hist = Counter()
    pairs = []
    min_dist = 64
    for i in range(n):
        hi = hashes[i]
        for j in range(i + 1, n):
            d = (hi ^ hashes[j]).bit_count()
            if d < min_dist:
                min_dist = d
            if d <= args.max_dist:
                hist[d] += 1
                if d <= 3:
                    pairs.append((d, rows[i]["sample_id"], rows[j]["sample_id"], rows[i]["label"], rows[j]["label"],
                                  rows[i]["split"], rows[j]["split"]))
    out_lines = [
        f"samples={n}  min_pairwise_hamming={min_dist}  elapsed_sec={time.time() - t0:.2f}",
        "counts by distance: " + ", ".join(f"d={d}: {hist[d]} pairs" for d in sorted(hist)),
    ]
    for p in sorted(pairs):
        out_lines.append(str(p))
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    (results / "dhash_pairs.txt").write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"samples={n} min={min_dist} " + " ".join(f"d{d}={hist[d]}" for d in sorted(hist)))
    print(f"[dhash] 已写出 {results / 'dhash_pairs.txt'}")


if __name__ == "__main__":
    main()
