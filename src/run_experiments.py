# -*- coding: utf-8 -*-
"""第 5 章对照实验（C11 核心 + Python 编排）：

实验一（特征对比）：固定样本、C11 KNN 分类器、验证集选出的 K，对传统特征（58 维）与深度特征
                    （512 维）在同一测试集上比较准确率、混淆矩阵与误分案例（结果见 results/metrics.json）。
实验二（结构对比）：固定深度特征、K=5 与投票规则，比较 C11 完整归并排序 full_sort 与大根堆 heap：
                    先核对邻居序列与预测完全一致，再对同一批查询重复计时 3 次取中位数；
                    统计关键操作次数（C 端计数器）、额外空间（C 端堆分配字节数）与复杂度。
补充实验：特征库顺序扫描 vs C11 哈希查找；训练规模扩大时的排序/堆筛选对比（用于图 2）；
          参数变更（K、检索结构）对测试集预测的影响。

产出：results/experiments.json、results/scaling_structure.csv
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from features import load_features  # noqa: E402
from label_map import ID2ZH  # noqa: E402
from rose_core import (ID_MAX, METHOD_HEAP, METHOD_SORT, RoseKNN, RoseNeighbor,  # noqa: E402
                       RoseHashTable, RoseSelectStats, ids_to_array, load_library)

# 结构对照实验固定 K=5：使堆的筛选/替换行为充分体现；最终分类模型仍采用验证集选出的 K。
STRUCT_K = 5


def _median(xs):
    return float(np.median(np.asarray(xs, dtype=float)))


def _sizeof_neighbor() -> int:
    return int(ctypes.sizeof(RoseNeighbor))


def _select_raw(lib, dists_arr: np.ndarray, ids_arr: np.ndarray, k: int, method_int: int,
                out) -> RoseSelectStats:
    """直接调用 C11 rose_select（ids 已预先编码，避免把重复转换计入计时）。"""
    st = RoseSelectStats()
    rc = lib.rose_select(
        dists_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ids_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_char)),
        ID_MAX, int(dists_arr.shape[0]), int(k), int(method_int), out, ctypes.byref(st))
    if rc != 0:
        raise RuntimeError("rose_select 调用失败")
    return st


def _time_batch_selection(lib, dists_matrix: np.ndarray, ids_arr: np.ndarray, k: int,
                          method_int: int, out) -> float:
    """对 Q×n 距离矩阵逐行调用 C11 近邻筛选，返回 Q 个查询的总耗时（ms）。"""
    t0 = time.perf_counter()
    for q in range(dists_matrix.shape[0]):
        _select_raw(lib, np.ascontiguousarray(dists_matrix[q]), ids_arr, k, method_int, out)
    return (time.perf_counter() - t0) * 1000.0


def _dist_matrix(X: np.ndarray, Q: np.ndarray) -> np.ndarray:
    """欧氏距离矩阵（仅用于“筛选阶段单独计时”，两种方法共用；不用于结果核对）。"""
    out = np.empty((Q.shape[0], X.shape[0]), dtype=np.float64)
    for i in range(Q.shape[0]):
        diff = X - Q[i]
        out[i] = np.sqrt(np.einsum("ij,ij->i", diff, diff))
    return out


# ----------------------------------------------------------------------------
# 实验二：完整归并排序与大根堆（C11 核心）
# ----------------------------------------------------------------------------
def experiment_structure(data_dir: Path, results_dir: Path, metrics: dict, repeats: int = 3,
                         k: int = STRUCT_K):
    kind = "deep"
    X, ids, y, sp = load_features(data_dir, kind)
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.int32)
    sp = np.asarray(sp)
    ids = [str(s) for s in ids]
    tr, te = sp == "train", sp == "test"
    Xtr, Xte = X[tr], X[te]
    ytr, yte = y[tr], y[te]
    ids_tr = [ids[i] for i in np.where(tr)[0]]
    ids_te = [ids[i] for i in np.where(te)[0]]
    n_train, n_test = int(tr.sum()), int(te.sum())
    d = X.shape[1]
    lib = load_library()

    # ---------- 建索引时间（训练集标准化 + 训练特征整理），重复 3 次，取中位数
    fit_times = []
    clf = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        clf = RoseKNN(k=k, method="heap").fit(Xtr, ytr, ids_tr)
        fit_times.append((time.perf_counter() - t0) * 1000.0)
    fit_median = _median(fit_times)

    # ---------- 特征库哈希表构建时间（全量 2458 条编号 -> 行号），单列
    cap = lib.rose_next_prime(2 * len(ids) + 1)
    hash_build_times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        ht = RoseHashTable(capacity=cap, base=131)
        for row, sid in enumerate(ids):
            ht.insert(sid, row)
        hash_build_times.append((time.perf_counter() - t0) * 1000.0)
        ht.close()

    # ---------- 等价性核对：测试集逐样本比较邻居序列（距离, 编号）与预测
    heap_det, heap_stats = clf.predict_raw_details(Xte, k=k, method="heap")
    sort_det, sort_stats = clf.predict_raw_details(Xte, k=k, method="full_sort")
    neighbor_mismatch, pred_mismatch = [], []
    for sid, a, b in zip(ids_te, heap_det, sort_det):
        na = [(round(nb["dist"], 12), nb["sample_id"]) for nb in a["neighbors"]]
        nb_ = [(round(nb["dist"], 12), nb["sample_id"]) for nb in b["neighbors"]]
        if na != nb_:
            neighbor_mismatch.append({"sample_id": sid, "heap": na, "full_sort": nb_})
        if a["pred"] != b["pred"]:
            pred_mismatch.append({"sample_id": sid, "heap": a["pred"], "full_sort": b["pred"]})

    # ---------- 重复计时 repeats 次（同一批 n_test 个测试查询；每轮两种方法各跑一次整批任务）
    query_times = {"full_sort": [], "heap": []}
    for _ in range(repeats):
        t0 = time.perf_counter()
        clf.predict_batch(Xte, k=k, method="full_sort")
        query_times["full_sort"].append((time.perf_counter() - t0) * 1000.0)
        t0 = time.perf_counter()
        clf.predict_batch(Xte, k=k, method="heap")
        query_times["heap"].append((time.perf_counter() - t0) * 1000.0)

    # ---------- 仅近邻筛选阶段（预计算标准化查询与距离矩阵，两种方法共用距离，不计入计时）
    Q = clf._prepare_query(Xte)
    dists_matrix = _dist_matrix(clf.X, Q)
    ids_tr_arr = ids_to_array(ids_tr)
    out_buf = (RoseNeighbor * k)()
    selection_times = {"full_sort": [], "heap": []}
    for _ in range(repeats):
        selection_times["full_sort"].append(
            _time_batch_selection(lib, dists_matrix, ids_tr_arr, k, METHOD_SORT, out_buf))
        selection_times["heap"].append(
            _time_batch_selection(lib, dists_matrix, ids_tr_arr, k, METHOD_HEAP, out_buf))

    # ---------- 关键操作次数（C11 计数器，全部 n_test 个查询累计）
    sort_comparisons = int(sort_stats["comparisons"])
    heap_comparisons = int(heap_stats["comparisons"])
    heap_swaps = int(heap_stats["swaps"])
    heap_replacements = int(heap_stats["replacements"])

    # ---------- 额外空间：C11 筛选函数内部 malloc 的候选数组（不含共用的距离数组）
    nb_size = _sizeof_neighbor()
    extra = {
        "sizeof_neighbor_bytes": nb_size,
        "full_sort_bytes": 2 * n_train * nb_size,
        "heap_bytes": (n_train + k) * nb_size,
        "shared_dists_bytes": n_train * 8,
        "note": "按 rose_select 源码中的堆分配精确计算：归并排序分配 arr+tmp 共 2n 个 RoseNeighbor；"
                "堆方法分配候选数组 n 个 + 容量 K 的堆；两种方法共用 n 个 double 距离数组"
                f"（{n_train * 8 / 1024:.1f} KB，单列）。",
    }

    # ---------- 哈希查找 vs 顺序扫描（特征库 2458 条记录，全部真实编号各查一遍）
    ht = RoseHashTable(capacity=cap, base=131)
    for row, sid in enumerate(ids):
        ht.insert(sid, row)
    # 等距/正确性核对：哈希表查回的行号与列表位置一致
    ok_hash = all(ht.search(sid) == i for i, sid in enumerate(ids))
    # 精确探测次数（每键查一次）
    probes_once = [ht.search_ex(sid)["probes"] for sid in ids]
    hash_probes = int(sum(probes_once))
    hash_asl = hash_probes / len(ids)
    scan_probes = sum(i + 1 for i in range(len(ids)))          # 顺序扫描：命中位置 i 需 i+1 次比较
    scan_asl = scan_probes / len(ids)
    hash_times, scan_times = [], []
    for _ in range(repeats):
        t0 = time.perf_counter()
        found = 0
        for sid in ids:
            found += 1 if ht.search(sid) is not None else 0
        hash_times.append((time.perf_counter() - t0) * 1000.0)
        t0 = time.perf_counter()
        found2 = 0
        for sid in ids:
            for i, rec_id in enumerate(ids):
                if rec_id == sid:
                    found2 += 1
                    break
        scan_times.append((time.perf_counter() - t0) * 1000.0)
    ht_stats = ht.stats()                       # 此时统计含上面的查找计数；再建一个干净表取纯插入统计
    ht_clean = RoseHashTable(capacity=cap, base=131)
    for row, sid in enumerate(ids):
        ht_clean.insert(sid, row)
    ht_stats = ht_clean.stats()
    ht_miss = ht.search_ex("S9999")

    result = {
        "setup": {
            "feature": "deep", "dim": d, "k": k, "n_train": n_train, "n_test": n_test,
            "repeats": repeats, "device": "CPU",
            "note": f"测试集 {n_test} 个查询；两组均由 C11 rose_knn/predict 系列函数完成距离、近邻筛选与投票，"
                    "Python 只做标准化与调用；计时为同一批任务总耗时（ms），取 3 次中位数。",
        },
        "index_build": {
            "fit_ms_runs": [round(x, 3) for x in fit_times], "fit_ms_median": round(fit_median, 3),
            "content": f"训练集标准化（均值/标准差只从训练集估计，Python/NumPy）+ 训练特征矩阵整理（{n_train}×{d} double），"
                       "供 C11 核心直接使用；对应报告中“建索引/训练准备”",
            "feature_library": "C11 链地址法哈希表（样本编号 -> 特征库行号，全量 2458 条）",
            "hash_build_ms_runs": [round(x, 3) for x in hash_build_times],
            "hash_build_ms_median": round(_median(hash_build_times), 3),
        },
        "offline_feature_extraction": metrics["feature_meta"]["deep"],
        "consistency": {
            "n_queries": n_test, "neighbor_sequence_consistent": n_test - len(neighbor_mismatch),
            "prediction_consistent": n_test - len(pred_mismatch),
            "neighbor_mismatch": neighbor_mismatch[:10], "prediction_mismatch": pred_mismatch[:10],
        },
        "query_total_ms": {
            "full_sort": {"runs": [round(x, 2) for x in query_times["full_sort"]],
                          "median": round(_median(query_times["full_sort"]), 2),
                          "per_query_median": round(_median(query_times["full_sort"]) / n_test, 4)},
            "heap": {"runs": [round(x, 2) for x in query_times["heap"]],
                     "median": round(_median(query_times["heap"]), 2),
                     "per_query_median": round(_median(query_times["heap"]) / n_test, 4)},
            "content": "单查询全流程：标准化（Python）+ 欧氏距离 + 近邻筛选 + 投票（C11）",
        },
        "selection_only_ms": {
            "full_sort": {"runs": [round(x, 2) for x in selection_times["full_sort"]],
                          "median": round(_median(selection_times["full_sort"]), 2),
                          "per_query_median": round(_median(selection_times["full_sort"]) / n_test, 4)},
            "heap": {"runs": [round(x, 2) for x in selection_times["heap"]],
                     "median": round(_median(selection_times["heap"]), 2),
                     "per_query_median": round(_median(selection_times["heap"]) / n_test, 4)},
            "content": "仅 C11 rose_select 近邻筛选阶段（距离矩阵预计算、不计入计时；另加等量 ctypes 调用开销）",
        },
        "operations": {
            "n_queries": n_test,
            "full_sort_comparisons_total": sort_comparisons,
            "full_sort_comparisons_per_query": round(sort_comparisons / n_test, 1),
            "heap_comparisons_total": heap_comparisons,
            "heap_comparisons_per_query": round(heap_comparisons / n_test, 1),
            "heap_swaps_total": heap_swaps, "heap_swaps_per_query": round(heap_swaps / n_test, 2),
            "heap_replacements_total": heap_replacements,
            "heap_replacements_per_query": round(heap_replacements / n_test, 2),
            "comparison_ratio_sort_over_heap": round(sort_comparisons / heap_comparisons, 2),
            "note": "关键字比较次数由 C11 内核计数器累计（关键字为 (距离, 编号)，等距时编号小者优先）；"
                    "heap_swaps 为堆上浮/下沉移动次数，heap_replacements 为堆顶被替换次数。",
        },
        "extra_space": extra,
        "hash_vs_scan": {
            "n_records": len(ids), "n_lookups": len(ids), "consistent": bool(ok_hash),
            "hash_runs_ms": [round(x, 3) for x in hash_times], "hash_median_ms": round(_median(hash_times), 3),
            "scan_runs_ms": [round(x, 3) for x in scan_times], "scan_median_ms": round(_median(scan_times), 3),
            "hash_probes_total": hash_probes, "hash_asl": round(hash_asl, 4),
            "scan_probes_total": int(scan_probes), "scan_asl": round(scan_asl, 2),
            "hash_stats": ht_stats, "missing_trace": ht_miss,
            "note": "对全部 2458 个真实编号各查一次（C11 哈希表 vs Python 顺序扫描列表）；"
                    "哈希表容量 4919（>=2n 的最小素数），装填因子 0.4997，链地址法头插。哈希查找含 ctypes 调用开销。",
        },
    }
    ht.close()
    ht_clean.close()
    return result, clf, Xte, yte, ids_te


# ----------------------------------------------------------------------------
# 补充：扩大训练规模 n（复制训练特征行）观察排序/堆筛选的增长趋势
# ----------------------------------------------------------------------------
def experiment_scaling(clf: RoseKNN, Xte_raw: np.ndarray, results_dir: Path, k: int = STRUCT_K,
                       q_count: int = 60, repeats: int = 3):
    Xtr = clf.X_raw
    n0 = Xtr.shape[0]
    Qn = clf._prepare_query(Xte_raw[:q_count])
    lib = load_library()
    factors = [1, 2, 4, 8, 16]
    rows = []
    out_buf = (RoseNeighbor * k)()
    for f in factors:
        n = n0 * f
        X_rep = np.tile(Xtr, (f, 1))
        ids_rep = ids_to_array([f"{sid}#{c}" for c in range(f) for sid in clf.ids])
        assert ids_rep.shape[0] == n
        dists = _dist_matrix(X_rep, Qn)
        t_sort, t_heap = [], []
        for _ in range(repeats):
            t_sort.append(_time_batch_selection(lib, dists, ids_rep, k, METHOD_SORT, out_buf))
            t_heap.append(_time_batch_selection(lib, dists, ids_rep, k, METHOD_HEAP, out_buf))
        h_comp = 0
        for q in range(q_count):
            st = _select_raw(lib, dists[q], ids_rep, k, METHOD_HEAP, out_buf)
            h_comp += st.comparisons
        s_comp = 0
        for q in range(q_count):
            st = _select_raw(lib, dists[q], ids_rep, k, METHOD_SORT, out_buf)
            s_comp += st.comparisons
        rows.append({
            "factor": f, "n_train": n, "n_queries": q_count, "k": k,
            "sort_ms_runs": [round(x, 2) for x in t_sort], "sort_ms_median": round(_median(t_sort), 2),
            "heap_ms_runs": [round(x, 2) for x in t_heap], "heap_ms_median": round(_median(t_heap), 2),
            "sort_ms_per_query": round(_median(t_sort) / q_count, 4),
            "heap_ms_per_query": round(_median(t_heap) / q_count, 4),
            "heap_comparisons_per_query": round(h_comp / q_count, 1),
            "sort_comparisons_per_query": round(s_comp / q_count, 1),
        })
        print(f"[规模] n={n:<6} 排序 {rows[-1]['sort_ms_per_query']:.4f} ms/查询，堆 "
              f"{rows[-1]['heap_ms_per_query']:.4f} ms/查询；比较次数 排序 "
              f"{rows[-1]['sort_comparisons_per_query']:.0f} vs 堆 {rows[-1]['heap_comparisons_per_query']:.0f}",
              flush=True)
        del X_rep, dists
    csv_path = results_dir / "scaling_structure.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return {"k": k, "query_count": q_count, "repeats": repeats, "rows": rows,
            "note": f"把 {n0} 条训练特征整份复制 1/2/4/8/16 份构造 n={n0}…{n0 * 16}（编号加 #份号 保持唯一），"
                    f"仅用于观察规模增长趋势；距离矩阵预计算且不计入筛选计时；Q={q_count} 个测试查询。",
            "csv": "results/scaling_structure.csv"}


# ----------------------------------------------------------------------------
# 参数变更统计（测试集上）
# ----------------------------------------------------------------------------
def parameter_change_stats(data_dir: Path, metrics: dict):
    out = {}
    for kind in ("traditional", "deep"):
        X, ids, y, sp = load_features(data_dir, kind)
        X = np.asarray(X, dtype=np.float64)
        y = np.asarray(y, dtype=np.int32)
        sp = np.asarray(sp)
        tr, te = sp == "train", sp == "test"
        ids = [str(s) for s in ids]
        ids_arr = np.asarray(ids)
        k = int(metrics["final_k"][kind])
        base = RoseKNN(k=k, method="heap").fit(X[tr], y[tr], ids_arr[tr].tolist())
        ref_pred = base.predict_batch(X[te], method="heap")
        res = {"final_k": k}
        for kk in (1, 3, 5, 7):
            if kk == k:
                continue
            pp = base.predict_batch(X[te], k=kk, method="heap")
            changed = ref_pred != pp
            res[f"k{kk}"] = {
                "k": kk,
                "changed": int(changed.sum()),
                "wrong_to_right": int((changed & (pp == y[te]) & (ref_pred != y[te])).sum()),
                "right_to_wrong": int((changed & (pp != y[te]) & (ref_pred == y[te])).sum()),
                "correct": int((pp == y[te]).sum()),
                "accuracy_pct": round(100 * float((pp == y[te]).mean()), 2),
            }
        # 同一 K 下切换检索结构：逐样本比较预测与近邻序列
        dh, _ = base.predict_raw_details(X[te], k=k, method="heap")
        ds, _ = base.predict_raw_details(X[te], k=k, method="full_sort")
        same_nb = sum(
            [(round(nb["dist"], 12), nb["sample_id"]) for nb in a["neighbors"]] ==
            [(round(nb["dist"], 12), nb["sample_id"]) for nb in b["neighbors"]]
            for a, b in zip(dh, ds))
        res["full_sort_vs_heap"] = {
            "k": k, "changed_pred": int(sum(a["pred"] != b["pred"] for a, b in zip(dh, ds))),
            "same_neighbors": int(same_nb), "n_test": int(te.sum()),
        }
        # 检索方法取反（不改变 K）：最终模型在测试集上的 K 与结构统一记录
        out[kind] = res
    # 演示样本的参数切换：深度与传统特征下 K=1/3/5、heap/full_sort 的预测变化
    demo = metrics["demo"]
    out["demo_sample"] = {
        "sample_id": demo["sample_id"], "true_zh": demo["true_zh"],
        "deep_final": {"k": demo["deep_final"]["k"], "pred_zh": demo["deep_final"]["pred_zh"]},
        "deep_k3": {"k": 3, "pred_zh": demo["deep_k3"]["pred_zh"]},
        "deep_k5": {"k": 5, "pred_zh": demo["deep_k5"]["pred_zh"]},
        "traditional_final": {"k": demo["traditional_final"]["k"],
                               "pred_zh": demo["traditional_final"]["pred_zh"]},
        "traditional_k5": {"k": 5, "pred_zh": demo["traditional_k5"]["pred_zh"]},
        "note": (f"演示测试图 {demo['sample_id']}（真实 {demo['true_label']} {demo['true_zh']}）："
                 f"深度特征 K={demo['deep_final']['k']} 预测 {demo['deep_final']['pred_zh']}，"
                 f"K=3 预测 {demo['deep_k3']['pred_zh']}，K=5 预测 {demo['deep_k5']['pred_zh']}；"
                 f"传统特征 K={demo['traditional_final']['k']} 预测 {demo['traditional_final']['pred_zh']}，"
                 f"K=5 预测 {demo['traditional_k5']['pred_zh']}。"),
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--results", default="results")
    ap.add_argument("--repeats", type=int, default=3)
    args = ap.parse_args()
    data_dir, results_dir = Path(args.data), Path(args.results)
    results_dir.mkdir(parents=True, exist_ok=True)
    metrics = json.loads((results_dir / "metrics.json").read_text(encoding="utf-8"))

    exp, clf, Xte, yte, ids_te = experiment_structure(data_dir, results_dir, metrics, repeats=args.repeats)
    print("[结构] 一致性：邻居序列一致 {}/{}，预测一致 {}；查询总耗时中位数 排序 {:.2f}ms vs 堆 {:.2f}ms；"
          "仅筛选阶段 排序 {:.2f}ms vs 堆 {:.2f}ms".format(
              exp["consistency"]["neighbor_sequence_consistent"], exp["consistency"]["n_queries"],
              exp["consistency"]["prediction_consistent"],
              exp["query_total_ms"]["full_sort"]["median"], exp["query_total_ms"]["heap"]["median"],
              exp["selection_only_ms"]["full_sort"]["median"], exp["selection_only_ms"]["heap"]["median"]),
          flush=True)
    print("[操作] 排序比较/查询 {:.1f} vs 堆比较/查询 {:.1f}（堆替换/查询 {:.2f}）".format(
        exp["operations"]["full_sort_comparisons_per_query"],
        exp["operations"]["heap_comparisons_per_query"],
        exp["operations"]["heap_replacements_per_query"]), flush=True)
    print("[哈希] 2458 次查找：哈希 {:.3f}ms（ASL {:.3f}） vs 顺序扫描 {:.3f}ms（ASL {:.1f}）".format(
        exp["hash_vs_scan"]["hash_median_ms"], exp["hash_vs_scan"]["hash_asl"],
        exp["hash_vs_scan"]["scan_median_ms"], exp["hash_vs_scan"]["scan_asl"]), flush=True)

    scaling = experiment_scaling(clf, Xte, results_dir, k=STRUCT_K, repeats=args.repeats)
    pchange = parameter_change_stats(data_dir, metrics)

    deep_mis = metrics["test"]["deep"]["misclassified"]
    trad_mis = metrics["test"]["traditional"]["misclassified"]
    confused_pairs, trad_pairs = {}, {}
    for r in deep_mis:
        key = f"{r['true_label']}->{r['pred_label']}"
        confused_pairs[key] = confused_pairs.get(key, 0) + 1
    for r in trad_mis:
        key = f"{r['true_label']}->{r['pred_label']}"
        trad_pairs[key] = trad_pairs.get(key, 0) + 1

    out = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "synthetic": metrics.get("synthetic", False),
        "core_language": "C11（native/rose_core.c）+ Python（编排/计时）",
        "structure_experiment": exp,
        "scaling_experiment": scaling,
        "parameter_change": pchange,
        "misclassified_summary": {
            "deep": {"total": len(deep_mis), "by_pair": confused_pairs},
            "traditional": {"total": len(trad_mis), "by_pair": trad_pairs},
        },
    }
    (results_dir / "experiments.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[完成] 实验数据写入 {results_dir / 'experiments.json'}", flush=True)
    return out


if __name__ == "__main__":
    main()
