# -*- coding: utf-8 -*-
"""单图预测与逐步跟踪（C11 核心 + C11 哈希表）。

用法（项目根目录）：
    python src/demo_single.py                       # 默认：测试集演示样本 S0170，深度特征，K=5
    python src/demo_single.py --sample S0170 --k 5 --feature traditional
    python src/demo_single.py --image data/real/.../xxx.jpg      # 任意外部图片，仅用像素特征预测

预测过程中只使用“特征向量 + 训练集缓存”，样本编号仅用于在特征库中定位向量行；
真实标签只在预测完成后用于核对，不参与任何计算。
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from features import extract_deep_features, load_features, traditional_features  # noqa: E402
from label_map import ID2EN, ID2ZH  # noqa: E402
from rose_core import RoseHashTable, RoseKNN, load_library  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def build_hash_library(ids):
    """C11 链地址法哈希表：样本编号 -> 特征库行号（全量 2458 条）。"""
    cap = load_library().rose_next_prime(2 * len(ids) + 1)
    ht = RoseHashTable(capacity=cap, base=131)
    for row, sid in enumerate(ids):
        ht.insert(sid, row)
    return ht


def make_classifier(kind: str, k: int, data_dir: Path):
    X, ids, y, sp = load_features(data_dir, kind)
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.int32)
    sp = np.asarray(sp)
    ids = [str(s) for s in ids]
    tr, te = sp == "train", sp == "test"
    ids_arr = np.asarray(ids)
    clf = RoseKNN(k=k, method="heap").fit(X[tr], y[tr], ids_arr[tr].tolist())
    return clf, X, y, sp, ids


def demo_cached_sample(sample_id: str, kind: str, k: int, data_dir: Path):
    rows = list(csv.DictReader(open(data_dir / "split.csv", encoding="utf-8-sig")))
    meta = {r["sample_id"]: r for r in rows}
    ids = [r["sample_id"] for r in rows]
    true_lab = int(meta[sample_id]["label"])

    clf, X, y, sp, ids_all = make_classifier(kind, k, data_dir)
    # ---- 步骤 01-02：C11 哈希表按编号定位特征向量行（不使用标签）
    ht = build_hash_library(ids)
    trace = ht.search_ex(sample_id)
    row = trace["value"]
    print(f"[步骤 01] 输入样本 {sample_id}：哈希表 h({sample_id}) → 桶 {trace['bucket']}，"
          f"链上比较 {trace['probes']} 次，命中行号 {row}")
    q_raw = X[row]
    print(f"[步骤 02] 取特征行 {row}：{kind} 特征 {q_raw.shape[0]} 维（标签仅在最后核对）")

    t0 = time.perf_counter()
    det = clf.predict_one(q_raw, k=k, method="heap", return_detail=True)
    ms = (time.perf_counter() - t0) * 1000.0
    print(f"[步骤 03] 标准化 z=(x-μ)/σ（μ、σ 来自训练集 1720 条）→ 计算到 {clf.n} 个训练向量的欧氏距离")
    print(f"[步骤 04] C11 大根堆筛选 K={k}：关键字比较 {det['heap_comparisons']} 次，"
          f"堆顶替换 {det['heap_replacements']} 次，上浮/下沉移动 {det['heap_swaps']} 次，耗时 {ms:.3f} ms")
    for nb in det["neighbors"]:
        print(f"          近邻 {nb['rank']}: {nb['sample_id']}  距离={nb['dist']:.4f}  "
              f"类别={nb['label']} {nb['zh']}（训练行 {nb['index']}）")
    print(f"[步骤 05] 投票 rose_vote：票数 {det['votes']}；类内距离和 "
          f"{[round(v, 4) for v in det['dist_sums']]} → 预测 {det['pred']}（{det['pred_zh']} / {det['pred_en']}）")

    # ---- 步骤 06：保持向量不变，切换等价检索方法（完整归并排序）
    det_sort = clf.predict_one(q_raw, k=k, method="full_sort", return_detail=True)
    same_nb = ([(round(n["dist"], 9), n["sample_id"]) for n in det["neighbors"]] ==
               [(round(n["dist"], 9), n["sample_id"]) for n in det_sort["neighbors"]])
    print(f"[步骤 06] 切换 full_sort（归并排序，比较 {det_sort['heap_comparisons']} 次）："
          f"邻居序列一致={same_nb}，预测 {det['pred']} vs {det_sort['pred']} → 一致={det['pred'] == det_sort['pred']}")
    # ---- 步骤 07：不存在的编号
    miss = ht.search_ex("S9999")
    print(f"[步骤 07] 查不存在编号 S9999：桶 {miss['bucket']} 为空/无匹配，比较 {miss['probes']} 次，"
          f"返回 found={miss['found']}（None）")
    ht.close()
    print(f"[核对] {sample_id} 真实类别 = {true_lab}（{ID2ZH[true_lab]} / {ID2EN[true_lab]}）；"
          f"预测 = {det['pred']}（{det['pred_zh']}）→ {'正确' if det['pred'] == true_lab else '错误'}")
    return det


def demo_external_image(image_path: Path, k: int, data_dir: Path):
    """任意外部图片：读像素 → 提取特征 → 用训练集训练好的 KNN 预测（路径/文件名不进入模型）。"""
    print(f"[外部图片] 读取像素并提取特征（文件名不参与计算）：{image_path.name}")
    t0 = time.perf_counter()
    f_trad = traditional_features(image_path)
    f_deep, _ = extract_deep_features([str(image_path)], batch_size=1, progress=False)
    print(f"[外部图片] 传统特征 {f_trad.shape[0]} 维，深度特征 {f_deep.shape[0]} 维，"
          f"提取耗时 {time.perf_counter() - t0:.2f} s")
    for kind, f in (("traditional", f_trad), ("deep", f_deep[0])):
        clf, *_ = make_classifier(kind, k, data_dir)
        for kk in (1, k):
            det = clf.predict_one(f, k=kk, method="heap", return_detail=True)
            print(f"[外部图片] {kind:<11} K={kk}: 预测 {det['pred']}（{det['pred_zh']}），票数 {det['votes']}，"
                  f"最近邻 " + ", ".join(f"{n['sample_id']}({n['dist']:.4f},{n['zh']})" for n in det["neighbors"][:3]))


class _Tee:
    """把 stdout 同时写入 UTF-8 日志文件（避免控制台代码页把中文写坏）。"""

    def __init__(self, stream, fp):
        self.stream = stream
        self.fp = fp

    def write(self, s):
        self.stream.write(s)
        self.fp.write(s)

    def flush(self):
        self.stream.flush()
        self.fp.flush()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", default="S0170")
    ap.add_argument("--feature", default="deep", choices=["deep", "traditional"])
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--image", default=None, help="外部图片路径（提供时改为对外部图片预测）")
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--log", default=None, help="同时把运行记录以 UTF-8 写入该文件")
    args = ap.parse_args()
    if args.log:
        sys.stdout = _Tee(sys.stdout, open(args.log, "w", encoding="utf-8"))
    if args.image:
        demo_external_image(Path(args.image), args.k, Path(args.data))
    else:
        demo_cached_sample(args.sample, args.feature, args.k, Path(args.data))
    if args.log:
        sys.stdout.fp.close()
        sys.stdout = sys.stdout.stream
