# -*- coding: utf-8 -*-
"""主流程（C11 核心 + Python 编排）：
数据准备 -> 特征提取 -> 验证集选 K -> 测试集批量预测 -> 单图演示 -> 指标落盘。

用法（项目根目录）：
    python native/build.py            # 首次运行前编译 C11 核心库
    python src/run_pipeline.py        # 全流程（特征缓存存在时自动复用）
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from features import extract_all_features, load_features  # noqa: E402
from label_map import CLASSES, ID2EN, ID2ZH  # noqa: E402
from metrics import accuracy, confusion_matrix, per_class_metrics, save_predictions  # noqa: E402
from prepare_data import prepare  # noqa: E402
from rose_core import RoseHashTable, RoseKNN, load_library  # noqa: E402

K_CANDIDATES = [1, 3, 5]
SELECTION_RULE = ("在验证集上比较 K=1、3、5（只采用不超过训练样本数的 K）；取验证准确率最高者；"
                  "准确率并列时取较大的 K，使投票更平滑、方差更小。测试集不参与选参。")


def _read_split(data_dir: Path):
    with open(data_dir / "split.csv", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build_library(ids, paths):
    """C11 哈希表：样本编号 -> 特征库行号（全量 2458 条）。"""
    cap = load_library().rose_next_prime(2 * len(ids) + 1)
    table = RoseHashTable(capacity=cap, base=131)
    for row, sid in enumerate(ids):
        table.insert(str(sid), int(row))
    return table


def vectorized_lookup_trace(table: RoseHashTable, key: str) -> dict:
    """用 C 哈希表查找并返回桶号/探测次数；不存在时 found=False。"""
    return table.search_ex(key)


def run(data_dir: Path, results_dir: Path, force_features: bool = False):
    results_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = data_dir / "raw"
    if not (data_dir / "split.csv").exists():
        prepare(raw_dir, data_dir)
    inventory = json.loads((data_dir / "inventory.json").read_text(encoding="utf-8"))
    extract_all_features(data_dir, force=force_features)

    feat_meta = {
        "traditional": json.loads((data_dir / "trad_feature_meta.json").read_text(encoding="utf-8")),
        "deep": json.loads((data_dir / "deep_feature_meta.json").read_text(encoding="utf-8")),
    }
    split_rows = _read_split(data_dir)
    path_by_id = {r["sample_id"]: r["path"] for r in split_rows}

    record = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
              "synthetic": bool(inventory.get("synthetic", False)),
              "selection_rule": SELECTION_RULE, "k_candidates": K_CANDIDATES,
              "core_language": "C11（native/rose_core.c）+ Python（数据准备/特征/报告）"}
    validation, final_k, test_block, demo = {}, {}, {}, {}
    libraries = {}
    splits_cache = {}

    for kind in ("traditional", "deep"):
        X, ids, y, sp = load_features(data_dir, kind)
        X = np.asarray(X, dtype=np.float64)
        y = np.asarray(y, dtype=np.int32)
        sp = np.asarray(sp)
        ids = [str(s) for s in ids]
        ids_all = np.asarray(ids)
        tr, va, te = sp == "train", sp == "val", sp == "test"
        n_train, n_val, n_test = int(tr.sum()), int(va.sum()), int(te.sum())
        Xtr, ytr, idstr = X[tr], y[tr], ids_all[tr].tolist()
        Xva, yva = X[va], y[va]
        Xte, yte, idste = X[te], y[te], ids_all[te].tolist()
        splits_cache[kind] = (X, y, sp, ids, tr, va, te)

        # ---------------- C11 哈希表特征库：编号 -> 特征行
        idx = np.where(tr | va | te)[0]
        lib = build_library(ids, [path_by_id[i] for i in ids])
        libraries[kind] = lib

        # ---------------- 验证集选 K（C11 核心：距离 + 堆筛选 + 投票）
        base = RoseKNN(k=1, method="heap").fit(Xtr, ytr, idstr)
        val_rows = []
        for k in K_CANDIDATES:
            if k > n_train:
                val_rows.append({"k": k, "skipped": True, "reason": "K 超过训练样本数"})
                continue
            t0 = time.perf_counter()
            pv, st = base.predict_batch(Xva, k=k, method="heap", return_stats=True)
            ms = (time.perf_counter() - t0) * 1000.0
            corr = int((pv == yva).sum())
            val_rows.append({
                "k": k, "n_val": n_val, "correct": corr, "accuracy": round(corr / n_val, 6),
                "accuracy_pct": round(100 * corr / n_val, 2),
                "predict_ms": round(ms, 2), "ms_per_query": round(ms / n_val, 4),
                "heap_comparisons": st["comparisons"], "heap_swaps": st["swaps"],
                "heap_replacements": st["replacements"],
            })
            print(f"[验证] {kind:<11} K={k}: {corr}/{n_val} = {100 * corr / n_val:.2f}% ({ms:.1f} ms)")
        valid = [r for r in val_rows if not r.get("skipped")]
        best_acc = max(r["accuracy"] for r in valid)
        k_final = max(r["k"] for r in valid if abs(r["accuracy"] - best_acc) < 1e-12)
        validation[kind] = val_rows
        final_k[kind] = k_final
        print(f"[选参] {kind:<11} 最终 K={k_final}（验证最高 {100 * best_acc:.2f}%；并列取较大 K）")

        # ---------------- 测试集最终模型（C11 核心，heap 方法）
        t0 = time.perf_counter()
        clf = RoseKNN(k=k_final, method="heap").fit(Xtr, ytr, idstr)
        fit_ms = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        pred_heap, stats_heap = clf.predict_batch(Xte, k=k_final, method="heap", return_stats=True)
        predict_ms = (time.perf_counter() - t0) * 1000.0
        cm = confusion_matrix(yte, pred_heap)
        rows = []
        for j, sid in enumerate(idste):
            t_lab, p_lab = int(yte[j]), int(pred_heap[j])
            rows.append({
                "sample_id": sid, "split": "test", "true_label": t_lab, "true_en": ID2EN[t_lab],
                "true_zh": ID2ZH[t_lab], "pred_label": p_lab, "pred_en": ID2EN[p_lab],
                "pred_zh": ID2ZH[p_lab], "correct": int(t_lab == p_lab), "k": k_final,
                "method": "heap", "path": path_by_id[sid],
            })
        pred_csv = results_dir / f"predictions_{kind}_test.csv"
        save_predictions(pred_csv, rows)

        # ---------------- 等价性：同批查询用 full_sort 重跑，逐样本比较近邻序列与预测
        det_heap, st_heap_all = clf.predict_raw_details(Xte, k=k_final, method="heap")
        det_sort, st_sort_all = clf.predict_raw_details(Xte, k=k_final, method="full_sort")
        same_pred = 0
        same_nb = 0
        for a, b in zip(det_heap, det_sort):
            if a["pred"] == b["pred"]:
                same_pred += 1
            na = [(round(n["dist"], 12), n["sample_id"]) for n in a["neighbors"]]
            nb = [(round(n["dist"], 12), n["sample_id"]) for n in b["neighbors"]]
            if na == nb:
                same_nb += 1
        n_correct = int((pred_heap == yte).sum())
        test_block[kind] = {
            "feature_dim": int(X.shape[1]), "k": k_final, "n_train": n_train, "n_test": n_test,
            "correct": n_correct, "accuracy": round(n_correct / n_test, 6),
            "accuracy_pct": round(100 * n_correct / n_test, 2), "cm": cm.tolist(),
            "per_class": per_class_metrics(cm),
            "fit_ms": round(fit_ms, 2), "predict_ms_heap": round(predict_ms, 2),
            "ms_per_query_heap": round(predict_ms / n_test, 3),
            "heap_stats": stats_heap,
            "consistent_pred": same_pred, "consistent_neighbor_set": same_nb,
            "full_sort_stats": st_sort_all,
            "predictions_csv": pred_csv.relative_to(data_dir.parent).as_posix(),
            "misclassified": [r for r in rows if not r["correct"]],
        }
        print(f"[测试] {kind:<11} K={k_final}: {n_correct}/{n_test} = {100 * n_correct / n_test:.2f}%；"
              f"排序/堆预测一致 {same_pred}/{n_test}，近邻一致 {same_nb}/{n_test}")

        # ---------------- 单图演示与参数变更（在 deep 分支统一整理，传统特征结果也已算出）
        if kind == "traditional":
            trad_rows, trad_idste, trad_clf, trad_Xte = rows, idste, clf, Xte
            trad_tclf_k = k_final
        else:
            deep_rows, deep_clf, deep_Xte = rows, clf, Xte
            cand = [i for i in range(n_test) if deep_rows[i]["correct"] and not trad_rows[i]["correct"]]
            pick = cand[0] if cand else 0
            sid = str(deep_rows[pick]["sample_id"])
            true_lab = int(yte[pick])
            row_id = lib.search(sid)                    # C11 哈希表按编号定位特征行
            if row_id is None:
                raise RuntimeError(f"哈希表查不到编号 {sid}")
            q_raw = X[row_id]

            def _deep_detail(kk, method):
                return deep_clf.predict_one(q_raw, k=kk, method=method, return_detail=True)

            trad_lib = libraries["traditional"]
            t_row = trad_lib.search(sid)
            Xt, yt, spt, idt, trt, vat, tet = splits_cache["traditional"]

            def _trad_detail(kk, method="heap"):
                return trad_clf.predict_one(Xt[t_row], k=kk, method=method, return_detail=True)

            # 哈希冲突对：遍历全部真实编号，按桶号分组找第一个冲突桶
            buckets = {}
            for kk in ids:
                tr_ = lib.search_ex(kk)
                buckets.setdefault(tr_["bucket"], []).append(kk)
            pair = None
            for b, ks in buckets.items():
                if len(ks) >= 2:
                    pair = {"bucket": b, "keys": ks[:2], "chain_len": len(ks)}
                    break
            collision_traces = [lib.search_ex(kk) for kk in (pair["keys"] if pair else [])]
            missing = lib.search_ex("S9999")
            demo = {
                "sample_id": sid, "true_label": true_lab, "true_en": ID2EN[true_lab],
                "true_zh": ID2ZH[true_lab], "path": path_by_id[sid], "feature_row": int(row_id),
                "feature_dim": int(len(q_raw)),
                "deep_final": _deep_detail(k_final, "heap"),
                "deep_full_sort": _deep_detail(k_final, "full_sort"),
                "deep_k3": _deep_detail(3, "heap"),
                "deep_k5": _deep_detail(5, "heap"),
                "traditional_final": _trad_detail(int(final_k["traditional"])),
                "traditional_k1": _trad_detail(1, "heap"),
                "traditional_k5": _trad_detail(5),
                "n_candidates_deep_correct_trad_wrong": len(cand),
                "hash_collision_pair": pair, "hash_collision_traces": collision_traces,
                "hash_missing_trace": missing,
            }
            print(f"[单图] 演示样本 {sid}（真实 {ID2ZH[true_lab]}，特征行 {row_id}）：深度 K={k_final} 预测 "
                  f"{demo['deep_final']['pred_zh']}，传统 K={final_k['traditional']} 预测 "
                  f"{demo['traditional_final']['pred_zh']}")

    # ---------------- 落盘
    record["inventory_summary"] = {k: inventory["totals"][k] for k in inventory["totals"]}
    record["inventory_stats"] = inventory["stats"]
    record["dataset_note"] = inventory.get("synthetic_note", "")
    record["inventory"] = {k: inventory[k] for k in (
        "dataset", "synthetic", "raw_dir", "dedup_mode", "split_rule", "source_layout",
        "anomaly_counts", "anomalies", "augmentation", "prepared_at") if k in inventory}
    record["feature_meta"] = feat_meta
    record["validation"] = validation
    record["final_k"] = final_k
    record["test"] = test_block
    record["demo"] = demo
    record["hash_library"] = {kind: libraries[kind].stats() for kind in ("traditional", "deep")}
    record["hash_library"]["deep"]["bucket_map"] = {
        "collision_pair": demo.get("hash_collision_pair"),
        "missing_key": "S9999",
    }
    (results_dir / "metrics.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[完成] 指标已写入 {results_dir / 'metrics.json'}")
    return record


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--results", default="results")
    ap.add_argument("--force-features", action="store_true")
    args = ap.parse_args()
    run(Path(args.data), Path(args.results), args.force_features)
