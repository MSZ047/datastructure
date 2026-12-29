# -*- coding: utf-8 -*-
"""验收样例、边界测试与随机对拍（主测对象：C11 核心库；纯 Python 参考实现用于对拍）。

覆盖：
    * C11 哈希表：插入/查找/覆盖/删除、构造冲突键、真实特征库冲突对、不存在编号、统计量
    * C11 大根堆/归并排序：任务书 A-E 手算样例（K=3 与 K=1）、逐轮堆状态（参考实现记录，
      最终结果与 C 函数 rose_select 核对）、等距保留小编号、K 越界、随机数据对拍
    * C11 投票：并列规则；标准化零方差维度；单图与批量一致；C 与 Python 参考实现一致
产出：
    results/acceptance_tests.json
    results/demo_heap_steps.json
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from max_heap import MaxHeap, is_worse  # noqa: E402  (纯 Python 参考实现，用于逐轮状态记录与对拍)
from knn import KNNClassifier as PyKNN  # noqa: E402
from knn import select_full_sort as py_full_sort  # noqa: E402
from features import traditional_features  # noqa: E402
from rose_core import RoseHashTable, RoseKNN, load_library, rose_select, rose_vote  # noqa: E402
from scaler import Standardizer  # noqa: E402
from label_map import ID2EN, ID2ZH  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"


def _heap_property_ok(heap: MaxHeap) -> bool:
    h = heap.heap
    for i in range(len(h)):
        for c in (2 * i + 1, 2 * i + 2):
            if c < len(h) and is_worse(h[c], h[i]):
                return False
    return True


def test_acceptance_sample():
    """任务书验收样例 A-E：C11 核心计算结果 + 参考堆逐轮状态。"""
    rows = [("A", 4.0, 0, (4, 0)), ("B", 2.0, 1, (0, 2)), ("C", 1.0, 3, (1, 0)),
            ("D", 1.0, 1, (0, -1)), ("E", 2.0, 0, (2, 0))]
    ids = [r[0] for r in rows]
    dists = [r[1] for r in rows]
    label_of = {r[0]: r[2] for r in rows}

    # ---- 参考堆：逐轮记录（与 C 实现同一规则），用于 4.2 表格与图 S1
    steps = []
    heap = MaxHeap(3)
    for sid, dist, lab, feat in rows:
        before = [list(x) for x in heap.levels()]
        root_before = heap.top()
        accepted = heap.push(dist, sid)
        steps.append({
            "sample": sid, "feature": list(feat), "label": lab, "dist": dist,
            "heap_before_levels": before, "root_before": list(root_before) if root_before else None,
            "accepted": bool(accepted), "heap_after_levels": [list(x) for x in heap.levels()],
            "heap_after_sorted": [list(x) for x in heap.sorted_items()],
            "len_after": len(heap), "comparisons": heap.comparisons, "swaps": heap.swaps,
            "replacements": heap.replacements, "heap_ok": _heap_property_ok(heap),
        })
    ref_k3 = [s for _, s in heap.sorted_items()]

    # ---- C11 核心：堆筛选 K=3 / K=1
    c_k3, st3 = rose_select(dists, ids, 3, "heap")
    c_k3_pairs = [(d, sid) for d, _, sid in c_k3]
    v3 = rose_vote([label_of[sid] for _, _, sid in c_k3], [d for d, _, _ in c_k3])
    c_k1, st1 = rose_select(dists, ids, 1, "heap")
    c_k1_pairs = [(d, sid) for d, _, sid in c_k1]
    v1 = rose_vote([label_of[c_k1[0][2]]], [c_k1[0][0]])
    # 完整排序基准结果核对
    s_k3, _ = rose_select(dists, ids, 3, "full_sort")
    s_k3_pairs = [(d, sid) for d, _, sid in s_k3]

    ok = (c_k3_pairs == [(1.0, "C"), (1.0, "D"), (2.0, "B")] and ref_k3 == ["C", "D", "B"]
          and v3["pred"] == 1 and c_k3_pairs == s_k3_pairs
          and c_k1_pairs == [(1.0, "C")] and v1["pred"] == 3)
    e_step = steps[-1]
    return {
        "name": "任务书验收样例 A-E（查询原点）",
        "passed": bool(ok),
        "K3_neighbors": [[d, s] for d, s in c_k3_pairs], "K3_votes": v3["votes"],
        "K3_pred": v3["pred"], "K3_pred_zh": ID2ZH[v3["pred"]], "K3_stats": st3,
        "K1_neighbors": [[d, s] for d, s in c_k1_pairs], "K1_pred": v1["pred"],
        "K1_pred_zh": ID2ZH[v1["pred"]],
        "E_step": e_step,
        "explain_E": "E 与堆顶 B 距离同为 2；按 (距离,编号) 比较，编号 E>B 更差，E 不优于堆顶，"
                     "因此不替换、直接丢弃。",
    }, steps


def test_heap_edges():
    out = {}
    # 等距时保留编号较小者（C11）
    res, _ = rose_select([1.0, 1.0, 1.0, 0.5], ["C", "B", "A", "D"], 2, "heap")
    pairs = [(d, sid) for d, _, sid in res]
    out["tie_smaller_id"] = {"passed": pairs == [(0.5, "D"), (1.0, "A")], "result": pairs,
                             "reason": "容量 2，三个等距键中保留编号较小的 A、B；随后 D(0.5) 替换更差的 B"}
    # K 超过样本数：C 返回错误，Python 包装抛出 ValueError
    try:
        rose_select([1.0, 2.0], ["A", "B"], 3, "heap")
        ok = False
    except ValueError as exc:
        ok = "rose_select" in str(exc) or "K" in str(exc)
    out["k_too_large"] = {"passed": bool(ok), "exception": "ValueError（K=3 > n=2，C 端返回 -1）"}
    # K = n 时全部入堆
    res, _ = rose_select([3.0, 1.0, 2.0], ["A", "B", "C"], 3, "heap")
    pairs = [(d, sid) for d, _, sid in res]
    out["k_equals_n"] = {"passed": pairs == [(1.0, "B"), (2.0, "C"), (3.0, "A")], "result": pairs}
    # 非法 K=0
    try:
        rose_select([1.0], ["A"], 0, "heap"); ok = False
    except ValueError:
        ok = True
    out["invalid_k_zero"] = {"passed": ok}
    # 随机对拍：C heap vs C full_sort vs Python 参考排序（大量等距键）
    rng = np.random.default_rng(42)
    total, bad, bad_py = 500, 0, 0
    for _ in range(total):
        n = int(rng.integers(1, 80))
        k = int(rng.integers(1, n + 1))
        d = rng.integers(0, 4, size=n).astype(float) * 0.5   # 仅 4 个离散值，人为制造大量等距
        ids = [f"S{i:03d}" for i in rng.permutation(n)]
        c_heap, _ = rose_select(d, ids, k, "heap")
        c_sort, _ = rose_select(d, ids, k, "full_sort")
        a = [(dd, s) for dd, _, s in c_heap]
        b = [(dd, s) for dd, _, s in c_sort]
        py_ids = [f"S{i:03d}" for i in range(n)]
        ref_res, _ = rose_select(d.tolist(), py_ids, k, "heap")
        c_ref = [(dd, s) for dd, _, s in ref_res]
        py_ref = [(dd, s) for dd, s in py_full_sort(d.tolist(), py_ids, k)]
        if a != b:
            bad += 1
        if c_ref != py_ref:
            bad_py += 1
    out["random_differential_c_heap_vs_sort"] = {"passed": bad == 0 and bad_py == 0, "cases": total,
                                                "mismatch_c": bad, "mismatch_python_ref": bad_py,
                                                "note": "C 堆筛选、C 归并排序、Python 参考排序三方逐例一致"}
    # Python 参考堆的堆序不变量回归检查
    bad_inv = 0
    for _ in range(100):
        n = int(rng.integers(1, 60)); k = int(rng.integers(1, n + 1))
        d = rng.integers(0, 5, size=n).astype(float) * 0.25
        h = MaxHeap(k)
        for i, dd in enumerate(d):
            h.push(float(dd), f"S{i:03d}")
        if not _heap_property_ok(h):
            bad_inv += 1
    out["reference_heap_invariant"] = {"passed": bad_inv == 0, "cases": 100, "violations": bad_inv}
    return out


def test_hash_table():
    out = {}
    # ---------- 基本操作（C11）
    t = RoseHashTable(capacity=17, base=131)
    r1, r2, r3 = t.insert("S0001", 0), t.insert("S0002", 1), t.insert("S0003", 2)
    ok_basic = (r1 == 1 and r2 == 1 and r3 == 1 and t.search("S0002") == 1 and len(t) == 3
                and t.search("S9999") is None)
    r4 = t.insert("S0002", 99)   # 键重复：覆盖，返回 0
    ok_overwrite = (r4 == 0 and t.search("S0002") == 99 and len(t) == 3)
    ok_remove = (t.remove("S0001") is True and t.remove("S0001") is False and len(t) == 2)
    out["basic_ops"] = {"passed": bool(ok_basic and ok_overwrite and ok_remove),
                        "insert_search": ok_basic, "overwrite": ok_overwrite, "remove": ok_remove}
    # ---------- 构造两个冲突键（容量 17 下找同桶）
    collisions = None
    for i in range(1, 80):
        for j in range(i + 1, 80):
            a, b = f"S{i:04d}", f"S{j:04d}"
            ta, tb = t.search_ex(a), t.search_ex(b)
            if ta["bucket"] == tb["bucket"]:
                collisions = {"a": a, "b": b, "bucket": ta["bucket"]}
                break
        if collisions:
            break
    ta = RoseHashTable(capacity=17, base=131)
    ta.insert(collisions["a"], 111)
    ta.insert(collisions["b"], 222)
    ra, rb = ta.search_ex(collisions["a"]), ta.search_ex(collisions["b"])
    st = ta.stats()
    ok_col = (ra["found"] and rb["found"] and ra["value"] == 111 and rb["value"] == 222
              and ra["bucket"] == rb["bucket"] == collisions["bucket"]
              and st["max_chain"] == 2 and st["collisions_on_insert"] == 1)
    out["constructed_collision"] = {
        "passed": bool(ok_col), **collisions, "lookup_a": ra, "lookup_b": rb, "stats": st,
        "note": "容量 17 下搜索得到同桶键；后插入的 b 头插在链首（探测 1 次），a 位于链尾（探测 2 次）",
    }
    # ---------- 真实特征库（2458 条）：构造冲突对、查回、缺失键
    rows = list(csv.DictReader(open(DATA / "split.csv", encoding="utf-8-sig")))
    ids = [r["sample_id"] for r in rows]
    cap = load_library().rose_next_prime(2 * len(ids) + 1)
    lib = RoseHashTable(capacity=cap, base=131)
    for row, sid in enumerate(ids):
        lib.insert(sid, row)
    buckets = {}
    for sid in ids:
        tr = lib.search_ex(sid)
        buckets.setdefault(tr["bucket"], []).append(sid)
    pair = next(((b, ks) for b, ks in buckets.items() if len(ks) >= 2), None)
    bno, keys = pair
    traces = [lib.search_ex(k) for k in keys[:2]]
    miss = lib.search_ex("S9999")
    rec0 = lib.search(keys[0])
    ok_real = (lib.search(keys[0]) == ids.index(keys[0]) and lib.search(keys[1]) == ids.index(keys[1])
               and traces[0]["bucket"] == traces[1]["bucket"] == bno
               and all(tr["found"] for tr in traces) and miss["found"] is False and miss["probes"] == 0)
    out["real_library_collision"] = {
        "passed": bool(ok_real), "capacity": lib.capacity, "size": len(lib),
        "collision_bucket": bno, "chain_len": len(keys), "pair": keys[:2],
        "traces": traces, "missing_key": "S9999", "missing_trace": miss,
        "stats": lib.stats(), "record_of_key0": {"sample_id": keys[0], "row": rec0,
                                                  "path": rows[rec0]["path"]},
    }
    return out


def test_vote_and_scaler():
    out = {}
    # 票数相同 → 类内距离和较小者（C11 rose_vote）
    v = rose_vote([0, 0, 1, 1], [1.0, 2.0, 0.5, 0.6])
    out["tie_by_dist_sum"] = {"passed": v["pred"] == 1 and v["tied_on_votes"], "votes": v["votes"],
                              "dist_sums": v["dist_sums"], "pred": v["pred"]}
    # 距离和也相同 → 类别编号较小者
    v2 = rose_vote([2, 2, 1, 1], [1.0, 2.0, 1.5, 1.5])
    out["tie_by_class_id"] = {"passed": v2["pred"] == 1 and v2["tied_on_votes"], "votes": v2["votes"],
                              "dist_sums": v2["dist_sums"], "pred": v2["pred"]}
    # 票数多者胜
    v3 = rose_vote([4, 4, 0], [0.2, 0.3, 0.1])
    out["majority_votes"] = {"passed": v3["pred"] == 4 and not v3["tied_on_votes"], "pred": v3["pred"]}
    # 零方差维度：训练集常数维度置 0
    X = np.array([[1.0, 5.0, 2.0], [2.0, 5.0, 4.0], [3.0, 5.0, 6.0]])
    sc = Standardizer().fit(X)
    Z = sc.transform(X)
    Z2 = sc.transform(np.array([[10.0, 5.0, 0.0]]))
    ok_zero = (sc.zero_var_dims == [1] and np.allclose(Z[:, 1], 0.0)
               and np.allclose(Z2[:, 1], 0.0) and np.allclose(Z[:, 2].mean(), 0.0))
    out["zero_variance_dim"] = {"passed": bool(ok_zero), "zero_var_dims": sc.zero_var_dims,
                                "mean": sc.mean.tolist(), "std": sc.std.tolist(),
                                "constant_dim_transformed": Z[:, 1].tolist()}
    return out


def test_single_vs_batch():
    """单图特征/预测与批量结果一致；C11 核心与 Python 参考 KNN 对拍。"""
    if not (DATA / "features_deep.npz").exists():
        return {"skipped": True}
    from features import extract_deep_features
    zt = np.load(DATA / "features_traditional.npz")
    zd = np.load(DATA / "features_deep.npz")
    ids = [str(s) for s in zd["ids"].tolist()]
    y = zd["y"].astype(int)
    sp = np.asarray(zd["split"])
    rows = list(csv.DictReader(open(DATA / "split.csv", encoding="utf-8-sig")))
    path_by_id = {r["sample_id"]: r["path"] for r in rows}
    out = {}
    # 单图传统特征 vs 缓存矩阵（3 个不同类别样本）
    diffs = []
    for sid in [ids[0], ids[1000], ids[2400]]:
        i = ids.index(sid)
        f = traditional_features(ROOT / path_by_id[sid])
        diffs.append(float(np.max(np.abs(f - zt["X"][i]))))
    out["single_vs_batch_traditional"] = {"passed": max(diffs) < 1e-10, "max_abs_diff": diffs}
    # 单图深度特征 vs 缓存矩阵（重新提取 1 张测试样本；与当前划分/演示样本保持一致）
    pred_rows = {r["sample_id"]: r for r in csv.DictReader(
        open(RESULTS / "predictions_deep_test.csv", encoding="utf-8-sig"))}
    test_ids = [ids[j] for j in np.where(sp == "test")[0] if ids[j] in pred_rows]
    demo_sid = None
    metrics_path = RESULTS / "metrics.json"
    if metrics_path.exists():
        demo_sid = json.loads(metrics_path.read_text(encoding="utf-8")).get("demo", {}).get("sample_id")
    sid = demo_sid if demo_sid in pred_rows else (test_ids[0] if test_ids else ids[-1])
    i = ids.index(sid)
    X1, _ = extract_deep_features([str(ROOT / path_by_id[sid])], batch_size=1, progress=False)
    dmax = float(np.max(np.abs(X1[0] - zd["X"][i])))
    out["single_vs_batch_deep"] = {"passed": dmax < 1e-5, "max_abs_diff": dmax, "sample_id": sid}

    tr, te = sp == "train", sp == "test"
    X = np.asarray(zd["X"], dtype=np.float64)
    ids_tr = [ids[j] for j in np.where(tr)[0]]
    cknn = RoseKNN(k=1, method="heap").fit(X[tr], y[tr], ids_tr)
    r1 = cknn.predict_one(X[i], k=1, method="heap", return_detail=True)
    out["single_vs_batch_prediction"] = {
        "passed": int(pred_rows[sid]["pred_label"]) == r1["pred"], "sample_id": sid,
        "single_pred": r1["pred"], "batch_pred": int(pred_rows[sid]["pred_label"]),
    }
    # C11 与 Python 参考 KNN 对拍（测试集前 40 张；K=1、3、5；heap 与 full_sort）
    pids = [ids[j] for j in np.where(te)[0]][:40]
    Xte40 = X[te][:40]; yte40 = y[te][:40]
    pyk = PyKNN(k=5, method="heap").fit(X[tr], y[tr], ids_tr)
    mism = 0; cases = 0
    for kk in (1, 3, 5):
        for method in ("heap", "full_sort"):
            cp = cknn.predict_batch(Xte40, k=kk, method=method)
            pp = np.array([pyk.predict_one(q, k=kk, method=method)["pred"] for q in Xte40])
            cases += len(cp)
            mism += int((cp != pp).sum())
    out["c_vs_python_reference_knn"] = {"passed": mism == 0, "queries_compared": cases,
                                        "mismatch": mism, "k_values": [1, 3, 5],
                                        "methods": ["heap", "full_sort"]}
    return out


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    report = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
              "core_library": "C11 native/rose_core.c（ctypes 调用）"}
    acc, steps = test_acceptance_sample()
    report["acceptance_sample"] = acc
    report["heap_edges"] = test_heap_edges()
    report["hash_table"] = test_hash_table()
    report["vote_and_scaler"] = test_vote_and_scaler()
    report["single_vs_batch"] = test_single_vs_batch()
    (RESULTS / "acceptance_tests.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                                                   encoding="utf-8")
    (RESULTS / "demo_heap_steps.json").write_text(json.dumps(steps, ensure_ascii=False, indent=2), encoding="utf-8")

    def _walk(node, prefix=""):
        bad = []
        for key, val in node.items():
            if isinstance(val, dict):
                if "passed" in val:
                    print(f"  [{'通过' if val['passed'] else '未通过'}] {prefix}{key}")
                    if not val["passed"]:
                        bad.append(prefix + key)
                else:
                    bad += _walk(val, prefix + key + "/")
        return bad
    bad = _walk(report)
    print(f"[验收] 验收样例 K=3 邻居={acc['K3_neighbors']} 预测={acc['K3_pred']}（{acc['K3_pred_zh']}）；"
          f"K=1 预测={acc['K1_pred']}（{acc['K1_pred_zh']}）；结论={'通过' if acc['passed'] else '未通过'}")
    print(f"[验收] 未通过项：{bad if bad else '无'}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
