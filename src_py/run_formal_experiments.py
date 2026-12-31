#!/usr/bin/env python3
"""正式实验一键复现脚本（Stage 3：冻结 K、实验一/二、在线与防泄漏、trace、出图、对账）。

运行顺序严格为：验证集选 K → 冻结 K → verify-equiv → 测试集 predict-batch（6 组配置）
→ bench（3 次中位数）→ dump-vec 核验 → 在线单图与防泄漏 → 参数变更 → S1/S2 trace 与
A–E → 辅助图 → plots 全套 7 图 → assemble_report --audit-data 对账 → formal_manifest.json。

用法：
  python src_py/run_formal_experiments.py --dataset-root "<Original 根目录>" --engine build/rose_engine
  python src_py/run_formal_experiments.py --engine build/rose_engine --skip-online-image   # 无原图/无 torch 的队友
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PY = sys.executable
CLASS_NAMES = ["Black Spot", "Downy Mildew", "Dry Leaf", "Healthy Leaf", "Insect Hole"]
K_CANDIDATES = [3, 5, 7, 9]

CANONICAL_FIGS = [
    "fig1_system_architecture.png",
    "figS1_hash_collision.png",
    "figS2_maxheap_siftdown.png",
    "figA1_knn_heap_flowchart.png",
    "fig2_bench_comparison.png",
    "fig3_single_predict_demo.png",
    "cm_dual_comparison.png",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def read_cm_csv(path: Path) -> List[List[int]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or [c.strip() for c in rows[0]] != ["true_label"] + CLASS_NAMES:
        raise AssertionError(f"{path}: 表头不是 6 列契约格式: {rows[0] if rows else None}")
    data = [r for r in rows[1:] if any(c.strip() for c in r)]
    if len(data) != 5:
        raise AssertionError(f"{path}: 期望 5 行数据，实际 {len(data)}")
    mat: List[List[int]] = []
    for i, r in enumerate(data):
        if len(r) != 6 or r[0].strip() != CLASS_NAMES[i]:
            raise AssertionError(f"{path}: 第 {i + 1} 行格式/类名不符: {r}")
        mat.append([int(x.strip()) for x in r[1:]])
    return mat


def git_commit() -> str:
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT),
                          capture_output=True, text=True, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else ""


class Runner:
    def __init__(self, log_dir: Path) -> None:
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.steps: List[Dict[str, Any]] = []

    def run(self, name: str, argv: Sequence[Any], *, allow_fail: bool = False) -> subprocess.CompletedProcess:
        cmd = [str(a) for a in argv]
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=False)
        log_path = self.log_dir / f"{name}.log"
        log_path.write_text(
            f"$ {shlex.join(cmd)}\n"
            f"exit_code: {proc.returncode}\n"
            f"--- stdout ---\n{proc.stdout}"
            f"--- stderr ---\n{proc.stderr}",
            encoding="utf-8",
        )
        self.steps.append({
            "name": name,
            "cmd": cmd,
            "returncode": proc.returncode,
            "log": str(log_path.relative_to(ROOT)),
        })
        if proc.returncode != 0 and not allow_fail:
            raise RuntimeError(
                f"步骤 {name} 失败 (rc={proc.returncode})\n"
                f"STDOUT:\n{proc.stdout[-3000:]}\nSTDERR:\n{proc.stderr[-3000:]}"
            )
        return proc

    def run_json(self, name: str, argv: Sequence[Any]) -> Dict[str, Any]:
        proc = self.run(name, argv)
        try:
            data = json.loads(proc.stdout.strip())
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"步骤 {name} 的 stdout 不是合法 JSON: {exc}\n{proc.stdout[:2000]}") from exc
        return data


# ---------------------------------------------------------------------------
# 步骤 1：验证集选 K 并冻结
# ---------------------------------------------------------------------------

def step_select_k(runner: Runner, engine: str, k_override: Optional[int]) -> int:
    deep = runner.run_json("select_k_deep", [
        engine, "select-k", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--ks", "3,5,7,9",
        "--out", "outputs/select_k_deep.csv",
    ])
    trad = runner.run_json("select_k_trad", [
        engine, "select-k", "--feat", "artifacts/features_trad_18.bin",
        "--meta", "artifacts/samples_meta.csv", "--ks", "3,5,7,9",
        "--out", "outputs/select_k_trad.csv",
    ])
    deep_all = runner.run_json("select_k_all_deep", [
        engine, "select-k", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--ks", "1,3,5,7,9",
        "--out", "outputs/select_k_all_deep.csv",
    ])
    trad_all = runner.run_json("select_k_all_trad", [
        engine, "select-k", "--feat", "artifacts/features_trad_18.bin",
        "--meta", "artifacts/samples_meta.csv", "--ks", "1,3,5,7,9",
        "--out", "outputs/select_k_all_trad.csv",
    ])
    for nm, d in (("select_k_deep", deep), ("select_k_trad", trad),
                  ("select_k_all_deep", deep_all), ("select_k_all_trad", trad_all)):
        if d.get("stub_mode") is not False:
            raise AssertionError(f"{nm}: stub_mode 不是 false: {d}")

    best_deep = int(deep["best_k"])
    best_trad = int(trad["best_k"])
    rule_used = "both_best_k_equal"
    if k_override is not None:
        k = int(k_override)
        rule_used = "k_override"
    elif best_deep == best_trad:
        k = best_deep
    else:
        rule_used = "sum_val_correct_max_then_larger_k"
        sums: Dict[int, int] = {}
        for kk in K_CANDIDATES:
            c_d = next((int(s["correct"]) for s in deep_all["scores"] if int(s["k_requested"]) == kk), 0)
            c_t = next((int(s["correct"]) for s in trad_all["scores"] if int(s["k_requested"]) == kk), 0)
            sums[kk] = c_d + c_t
        best_sum = max(sums.values())
        k = max(kk for kk, v in sums.items() if v == best_sum)

    cfg_path = ROOT / "configs" / "default.json"
    cfg = read_json(cfg_path)
    cfg["k_candidates"] = [1, 3, 5, 7, 9]
    cfg["k_reference_only"] = [1]
    cfg["selection_rule"] = "max_val_accuracy_then_larger_k"
    cfg["frozen_k"] = k
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    write_json(ROOT / "outputs" / "frozen_params.json", {
        "frozen_k": k,
        "k_candidates": [1, 3, 5, 7, 9],
        "k_reference_only": [1],
        "selection_rule": "max_val_accuracy_then_larger_k",
        "rule_used": rule_used,
        "best_k_deep_candidates": best_deep,
        "best_k_trad_candidates": best_trad,
        "n_train": 1720,
        "n_val": 247,
        "n_test": 491,
        "backend": "heap",
        "lookup": "hash",
        "generated_at": now_iso(),
        "git_commit": git_commit(),
    })
    shutil.copyfile(ROOT / "outputs" / "select_k_deep.csv", ROOT / "outputs" / "select_k.csv")
    print(f"[STEP1] best_k_deep={best_deep} best_k_trad={best_trad} -> frozen K={k} ({rule_used})")
    return k


# ---------------------------------------------------------------------------
# 步骤 2：verify-equiv
# ---------------------------------------------------------------------------

def step_verify_equiv(runner: Runner, engine: str, k: int) -> None:
    for tag, feat in (("deep", "artifacts/features_deep_512.bin"), ("trad", "artifacts/features_trad_18.bin")):
        out = runner.run_json(f"verify_equiv_{tag}", [
            engine, "verify-equiv", "--feat", feat, "--meta", "artifacts/samples_meta.csv", "--k", str(k),
        ])
        write_json(ROOT / "outputs" / f"verify_equiv_{tag}.json", out)
        if out.get("stub_mode") is not False:
            raise AssertionError(f"verify-equiv {tag}: stub_mode != false")
        if not out.get("equivalent") or int(out.get("errors", 1)) != 0:
            raise AssertionError(f"verify-equiv {tag} 未通过: {out}")
        if int(out.get("queries_checked", 0)) != 491 or int(out.get("prediction_mismatch", 1)) != 0 \
                or int(out.get("neighbor_mismatch", 1)) != 0:
            raise AssertionError(f"verify-equiv {tag} 计数不符: {out}")
    print(f"[STEP2] verify-equiv deep/trad K={k} 491/491 equivalent=true")


# ---------------------------------------------------------------------------
# 步骤 3：6 组 predict-batch + 交叉一致性
# ---------------------------------------------------------------------------

PRED_GROUPS = [
    ("trad", "artifacts/features_trad_18.bin", "heap", "hash"),
    ("deep", "artifacts/features_deep_512.bin", "heap", "hash"),
    ("trad_sort", "artifacts/features_trad_18.bin", "sort", "hash"),
    ("deep_sort", "artifacts/features_deep_512.bin", "sort", "hash"),
    ("deep_scan", "artifacts/features_deep_512.bin", "heap", "scan"),
    ("trad_scan", "artifacts/features_trad_18.bin", "heap", "scan"),
]


def step_predict_batch(runner: Runner, engine: str, k: int) -> Dict[str, Any]:
    for name, feat, backend, lookup in PRED_GROUPS:
        out = runner.run_json(f"predict_batch_{name}", [
            engine, "predict-batch", "--feat", feat, "--meta", "artifacts/samples_meta.csv",
            "--split", "test", "--k", str(k), "--backend", backend, "--lookup", lookup,
            "--out-pred", f"outputs/pred_{name}.csv",
            "--out-cm", f"outputs/cm_{name}.csv",
            "--out-err", f"outputs/err_{name}.csv",
        ])
        if out.get("stub_mode") is not False or int(out.get("n_samples", 0)) != 491:
            raise AssertionError(f"predict-batch {name} 摘要异常: {out}")

    preds: Dict[str, Dict[str, Dict[str, str]]] = {}
    for name, *_ in PRED_GROUPS:
        rows = read_csv_rows(ROOT / "outputs" / f"pred_{name}.csv")
        if len(rows) != 491:
            raise AssertionError(f"pred_{name}.csv 行数 {len(rows)} != 491")
        preds[name] = {r["sample_id"]: r for r in rows}

    base_ids = set(preds["deep"].keys())
    for name in preds:
        if set(preds[name].keys()) != base_ids:
            raise AssertionError(f"pred_{name}.csv 的 sample_id 集合与 pred_deep 不一致")
    for name in preds:
        for sid in base_ids:
            if preds[name][sid]["true_label_id"] != preds["deep"][sid]["true_label_id"]:
                raise AssertionError(f"true_label_id 不一致: {name} {sid}")

    def same_count(a: str, b: str, field: str) -> int:
        return sum(1 for sid in base_ids if preds[a][sid][field] == preds[b][sid][field])

    summary = {
        "deep_heap_vs_sort": {
            "pred_same": same_count("deep", "deep_sort", "pred_label_id"),
            "top1_same": same_count("deep", "deep_sort", "top1_neighbor_id"),
            "total": 491,
        },
        "trad_heap_vs_sort": {
            "pred_same": same_count("trad", "trad_sort", "pred_label_id"),
            "top1_same": same_count("trad", "trad_sort", "top1_neighbor_id"),
            "total": 491,
        },
        "deep_hash_vs_scan": {"pred_same": same_count("deep", "deep_scan", "pred_label_id"), "total": 491},
        "trad_hash_vs_scan": {"pred_same": same_count("trad", "trad_scan", "pred_label_id"), "total": 491},
        "groups": {},
        "cm_row_sums": {},
    }
    for key in ("deep_heap_vs_sort", "trad_heap_vs_sort", "deep_hash_vs_scan", "trad_hash_vs_scan"):
        if summary[key]["pred_same"] != 491:
            raise AssertionError(f"{key} 预测一致数不是 491: {summary[key]}")
    if summary["deep_heap_vs_sort"]["top1_same"] != 491 or summary["trad_heap_vs_sort"]["top1_same"] != 491:
        raise AssertionError("top1 近邻一致数不是 491/491")

    expected_row_sums = [67, 63, 143, 133, 85]
    for name, *_ in PRED_GROUPS:
        mat = read_cm_csv(ROOT / "outputs" / f"cm_{name}.csv")
        row_sums = [sum(r) for r in mat]
        if row_sums != expected_row_sums:
            raise AssertionError(f"cm_{name}.csv 行和 {row_sums} != {expected_row_sums}")
        correct = sum(mat[i][i] for i in range(5))
        total = sum(row_sums)
        summary["groups"][name] = {"correct": correct, "total": total, "accuracy": correct / total}
        if name in ("trad", "deep"):
            summary["cm_row_sums"][name] = row_sums
    write_json(ROOT / "outputs" / "equivalence_summary.json", summary)
    print(
        "[STEP3] 6 组 predict-batch 全过；"
        f"trad={summary['groups']['trad']['correct']}/491 ({summary['groups']['trad']['accuracy']:.4%}) "
        f"deep={summary['groups']['deep']['correct']}/491 ({summary['groups']['deep']['accuracy']:.4%})"
    )
    return summary


# ---------------------------------------------------------------------------
# 步骤 4：bench
# ---------------------------------------------------------------------------

def step_bench(runner: Runner, engine: str, k: int) -> Dict[str, Any]:
    runner.run("bench_deep", [
        engine, "bench", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--k", str(k), "--trials", "3",
        "--out", "outputs/bench.json",
    ])
    bench = read_json(ROOT / "outputs" / "bench.json")
    if bench.get("meta", {}).get("mock_knn") is not False:
        raise AssertionError("bench.json meta.mock_knn 不是 false")
    if int(bench["k"]) != k or int(bench["n_train"]) != 1720 or int(bench["n_test"]) != 491 \
            or int(bench["dim"]) != 512 or int(bench["trials"]) != 3:
        raise AssertionError(f"bench.json 顶层字段异常: { {x: bench.get(x) for x in ('k','n_train','n_test','dim','trials')} }")
    for sec in ("sort", "heap"):
        if len(bench["knn"][sec]["trials_ms"]) != 3:
            raise AssertionError(f"bench.json knn.{sec}.trials_ms 长度不是 3")
    if len(bench["lookup"]["scan"]["trials_ms"]) != 3 or len(bench["lookup"]["hash"]["trials_ms"]) != 3:
        raise AssertionError("bench.json lookup trials_ms 长度不是 3")

    runner.run("bench_trad", [
        engine, "bench", "--feat", "artifacts/features_trad_18.bin",
        "--meta", "artifacts/samples_meta.csv", "--k", str(k), "--trials", "3",
        "--out", "outputs/bench_trad.json",
    ])
    bench_trad = read_json(ROOT / "outputs" / "bench_trad.json")
    if bench_trad.get("meta", {}).get("mock_knn") is not False:
        raise AssertionError("bench_trad.json meta.mock_knn 不是 false")
    print(
        f"[STEP4] bench: sort={bench['knn']['sort']['median_ms']:.3f}ms "
        f"heap={bench['knn']['heap']['median_ms']:.3f}ms "
        f"(mock_knn=false, n_test=491)"
    )
    return bench


# ---------------------------------------------------------------------------
# demo 样本与 flip 统计
# ---------------------------------------------------------------------------

def compute_flip_and_demo() -> Dict[str, Any]:
    pred_trad = {r["sample_id"]: r for r in read_csv_rows(ROOT / "outputs" / "pred_trad.csv")}
    pred_deep = {r["sample_id"]: r for r in read_csv_rows(ROOT / "outputs" / "pred_deep.csv")}
    sids = sorted(pred_trad.keys())
    flip_td: List[str] = []
    flip_dt: List[str] = []
    for sid in sids:
        t = pred_trad[sid]
        d = pred_deep[sid]
        true_id = int(t["true_label_id"])
        t_ok = int(t["pred_label_id"]) == true_id
        d_ok = int(d["pred_label_id"]) == true_id
        if (not t_ok) and d_ok:
            flip_td.append(sid)
        elif t_ok and (not d_ok):
            flip_dt.append(sid)
    if flip_td:
        demo_sid = flip_td[0]
    else:
        correct_deep = [sid for sid in sids if int(pred_deep[sid]["pred_label_id"]) == int(pred_deep[sid]["true_label_id"])]
        if not correct_deep:
            raise AssertionError("没有深度预测正确的 test 样本，无法选主演示样本")
        demo_sid = correct_deep[0]
    return {
        "demo_sid": demo_sid,
        "flip_td": flip_td,
        "flip_dt": flip_dt,
        "pred_trad": pred_trad,
        "pred_deep": pred_deep,
    }


def find_manifest_and_meta(demo_sid: str) -> Tuple[str, int]:
    manifest_rows = {r["sample_id"]: r for r in read_csv_rows(ROOT / "artifacts" / "split_manifest.csv")}
    meta_rows = {r["sample_id"]: r for r in read_csv_rows(ROOT / "artifacts" / "samples_meta.csv")}
    if demo_sid not in manifest_rows or demo_sid not in meta_rows:
        raise AssertionError(f"demo_sid {demo_sid} 在 manifest/meta 中找不到")
    rel_path = manifest_rows[demo_sid]["rel_path"]
    row_idx = int(meta_rows[demo_sid]["row_idx"])
    return rel_path, row_idx


# ---------------------------------------------------------------------------
# 步骤 5：dump-vec 核验
# ---------------------------------------------------------------------------

def step_dump_vec(runner: Runner, engine: str, sample_ids: Sequence[str]) -> Dict[str, Any]:
    audit: Dict[str, Any] = {"samples": {}, "missing": {}}
    for sid in sample_ids:
        entry: Dict[str, Any] = {}
        for lookup in ("hash", "scan"):
            out = runner.run_json(f"dump_vec_{sid}_{lookup}", [
                engine, "dump-vec", "--feat", "artifacts/features_deep_512.bin",
                "--meta", "artifacts/samples_meta.csv", "--sample-id", sid,
                "--lookup", lookup, "--head", "8",
            ])
            if out.get("found") is not True or out.get("stub_mode") is not False:
                raise AssertionError(f"dump-vec {sid} {lookup}: found/stub 异常: {out}")
            entry[lookup] = out
        if entry["hash"]["row_idx"] != entry["scan"]["row_idx"]:
            raise AssertionError(f"dump-vec {sid}: hash/scan row_idx 不一致")
        if entry["hash"]["values"] != entry["scan"]["values"]:
            raise AssertionError(f"dump-vec {sid}: hash/scan values 不一致")
        entry["values_equal"] = True
        entry["row_idx"] = entry["hash"]["row_idx"]
        audit["samples"][sid] = entry
    miss = runner.run_json("dump_vec_R99999", [
        engine, "dump-vec", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--sample-id", "R99999", "--lookup", "hash",
    ])
    if miss.get("found") is not False:
        raise AssertionError(f"dump-vec R99999 应返回 found=false: {miss}")
    audit["missing"]["R99999"] = miss
    write_json(ROOT / "outputs" / "dump_vec_audit.json", audit)
    print(f"[STEP5] dump-vec 核验通过: {', '.join(sample_ids)} (hash==scan), R99999 found=false")
    return audit


# ---------------------------------------------------------------------------
# 步骤 6：在线单图、防泄漏与参数变更
# ---------------------------------------------------------------------------

def _online_common_args(engine: str, orig_img: Path, k: int) -> List[str]:
    return ["--image", str(orig_img)]


def step_online_and_antileak(runner: Runner, engine: str, k: int, demo_sid: str,
                             demo_row_idx: int, orig_img: Path, preds: Dict[str, Any]) -> None:
    # ---- 传统在线单图（demo_cli.py） ----
    trad_save = runner.run("online_trad_json", [
        PY, "src_py/demo_cli.py", "--engine", engine, "--image", str(orig_img),
        "--norm-stats", "artifacts/norm_stats_trad_18.json",
        "--feat", "artifacts/features_trad_18.bin", "--meta", "artifacts/samples_meta.csv",
        "--k", str(k), "--backend", "heap", "--lookup", "hash",
        "--save-json", "outputs/predict_one_trad.json", "--json",
    ])
    trad_json = json.loads(trad_save.stdout.strip())
    if int(trad_json["pred_label_id"]) != int(preds["pred_trad"][demo_sid]["pred_label_id"]):
        raise AssertionError("传统在线单图预测与批量 pred_trad.csv 不一致")
    runner.run("online_trad_readable", [
        PY, "src_py/demo_cli.py", "--engine", engine, "--image", str(orig_img),
        "--norm-stats", "artifacts/norm_stats_trad_18.json",
        "--feat", "artifacts/features_trad_18.bin", "--meta", "artifacts/samples_meta.csv",
        "--k", str(k), "--backend", "heap", "--lookup", "hash",
    ])
    trad_anti = runner.run_json("anti_leak_trad", [
        PY, "src_py/demo_cli.py", "--engine", engine, "--image", str(orig_img),
        "--norm-stats", "artifacts/norm_stats_trad_18.json",
        "--feat", "artifacts/features_trad_18.bin", "--meta", "artifacts/samples_meta.csv",
        "--k", str(k), "--anti-leak-test", "--json",
    ])
    if trad_anti.get("passed") is not True:
        raise AssertionError(f"传统防泄漏测试未通过: {trad_anti}")
    write_json(ROOT / "outputs" / "anti_leak_trad.json", trad_anti)

    # ---- 深度在线单图（query_deep.py） ----
    runner.run("online_deep_json", [
        PY, "src_py/query_deep.py", "--image", str(orig_img),
        "--norm", "artifacts/deep_512_norm.json", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--engine", engine,
        "--k", str(k), "--backend", "heap", "--lookup", "hash",
        "--sample-id", demo_sid, "--verify-row-idx", str(demo_row_idx),
        "--save-json", "outputs/predict_one.json",
    ])
    deep_json = read_json(ROOT / "outputs" / "predict_one.json")
    if int(deep_json["pred_label_id"]) != int(preds["pred_deep"][demo_sid]["pred_label_id"]):
        raise AssertionError("深度在线单图预测与批量 pred_deep.csv 不一致")
    runner.run("online_deep_readable", [
        PY, "src_py/query_deep.py", "--image", str(orig_img),
        "--norm", "artifacts/deep_512_norm.json", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--engine", engine,
        "--k", str(k), "--backend", "heap", "--lookup", "hash",
        "--sample-id", demo_sid, "--print-report",
    ])
    runner.run("anti_leak_deep", [
        PY, "src_py/query_deep.py", "--image", str(orig_img),
        "--norm", "artifacts/deep_512_norm.json", "--feat", "artifacts/features_deep_512.bin",
        "--meta", "artifacts/samples_meta.csv", "--engine", engine,
        "--k", str(k), "--anti-leak", "--save-json", "outputs/anti_leak_deep.json",
    ])
    deep_anti = read_json(ROOT / "outputs" / "anti_leak_deep.json")
    if deep_anti.get("passed") is not True:
        raise AssertionError(f"深度防泄漏测试未通过: {deep_anti}")
    write_json(ROOT / "outputs" / "anti_leak_report.json", {
        "feature_trad_18": trad_anti,
        "feature_deep_512": deep_anti,
        "all_passed": True,
    })
    print(f"[STEP6] 在线单图与防泄漏通过（demo_sid={demo_sid}）")


def step_param_change(runner: Runner, engine: str, k: int, demo_sid: str, orig_img: Path) -> None:
    from src_py.normalize import read_rfeat_bin, write_rfeat_bin
    from src_py.query_deep import extract_deep_normalized, run_predict_one

    norm_path = ROOT / "artifacts" / "deep_512_norm.json"
    feat_path = ROOT / "artifacts" / "features_deep_512.bin"
    meta_path = ROOT / "artifacts" / "samples_meta.csv"
    vec = extract_deep_normalized(orig_img, norm_path)

    def one(kk: int, backend: str, lookup: str) -> Dict[str, Any]:
        res = run_predict_one(engine=ROOT / engine if not Path(engine).is_absolute() else Path(engine),
                              feat_path=feat_path, meta_path=meta_path, vec=vec,
                              k=kk, backend=backend, lookup=lookup)
        return {
            "k": kk,
            "backend": backend,
            "lookup": lookup,
            "pred_label_id": res["pred_label_id"],
            "pred_label_zh": res["pred_label_zh"],
            "votes": res["votes"],
            "neighbors": res["neighbors"],
            "ops_comparisons": res["ops"]["comparisons"],
            "ops": res["ops"],
        }

    configs = [
        {"label": "baseline_k_heap_hash", **one(k, "heap", "hash")},
        {"label": "switch_backend_sort", **one(k, "sort", "hash")},
        {"label": "switch_lookup_scan", **one(k, "heap", "scan")},
        {"label": "switch_k_1", **one(1, "heap", "hash")},
        {"label": "switch_k_3", **one(3, "heap", "hash")},
    ]

    # 找 K 变化导致预测翻转的样本（先试 K=1，再试 K=3、K=5）
    pred_deep = {r["sample_id"]: r for r in read_csv_rows(ROOT / "outputs" / "pred_deep.csv")}
    meta_rows = {r["sample_id"]: r for r in read_csv_rows(meta_path)}
    feat_matrix = read_rfeat_bin(feat_path)

    flip_case: Dict[str, Any] = {"found": False}
    for k_alt in (1, 3, 5):
        if k_alt == k:
            continue
        with tempfile.TemporaryDirectory(prefix="rose_kflip_") as td:
            td_p = Path(td)
            proc = runner.run(f"predict_batch_deep_k{k_alt}", [
                engine, "predict-batch", "--feat", "artifacts/features_deep_512.bin",
                "--meta", "artifacts/samples_meta.csv", "--split", "test",
                "--k", str(k_alt), "--backend", "heap", "--lookup", "hash",
                "--out-pred", str(td_p / "pred.csv"),
                "--out-cm", str(td_p / "cm.csv"),
                "--out-err", str(td_p / "err.csv"),
            ])
            del proc
            alt_rows = {r["sample_id"]: r for r in read_csv_rows(td_p / "pred.csv")}
        differing = sorted(sid for sid in pred_deep
                           if alt_rows[sid]["pred_label_id"] != pred_deep[sid]["pred_label_id"])
        if differing:
            sid = differing[0]
            row_idx = int(meta_rows[sid]["row_idx"])
            v = feat_matrix[row_idx]
            res_a = run_predict_one(
                engine=ROOT / engine if not Path(engine).is_absolute() else Path(engine),
                feat_path=feat_path, meta_path=meta_path, vec=v, k=k, backend="heap", lookup="hash")
            res_b = run_predict_one(
                engine=ROOT / engine if not Path(engine).is_absolute() else Path(engine),
                feat_path=feat_path, meta_path=meta_path, vec=v, k=k_alt, backend="heap", lookup="hash")
            flip_case = {
                "found": True,
                "sample_id": sid,
                "true_label_id": int(pred_deep[sid]["true_label_id"]),
                "k_a": k,
                "at_k_a": {
                    "pred_label_id": res_a["pred_label_id"], "pred_label_zh": res_a["pred_label_zh"],
                    "votes": res_a["votes"], "neighbors": res_a["neighbors"],
                    "ops_comparisons": res_a["ops"]["comparisons"],
                },
                "k_b": k_alt,
                "at_k_b": {
                    "pred_label_id": res_b["pred_label_id"], "pred_label_zh": res_b["pred_label_zh"],
                    "votes": res_b["votes"], "neighbors": res_b["neighbors"],
                    "ops_comparisons": res_b["ops"]["comparisons"],
                },
                "total_differing_samples": len(differing),
            }
            break

    write_json(ROOT / "outputs" / "param_change_demo.json", {
        "demo_sample": {
            "sample_id": demo_sid,
            "orig_image": str(orig_img),
            "configs": configs,
        },
        "k_flip_case": flip_case,
    })
    print(f"[STEP6b] 参数变更演示已生成（k_flip_found={flip_case.get('found')}）")


# ---------------------------------------------------------------------------
# 步骤 7：trace / A-E / 辅助图
# ---------------------------------------------------------------------------

def step_traces(runner: Runner, engine: str, skip_online_image: bool, dataset_root: Optional[Path]) -> None:
    runner.run("test_ds", [
        engine, "test-ds", "--verbose",
        "--s1-log-out", "outputs/s1_trace.json",
        "--s2-log-out", "outputs/s2_trace.json",
    ])
    for name in ("s1_trace.json", "s2_trace.json"):
        read_json(ROOT / "outputs" / name)  # 必须为合法 JSON

    ae_default = runner.run_json("test_ae_default", [engine, "test-ae"])
    write_json(ROOT / "outputs" / "test_ae_default.json", ae_default)
    ae_15 = runner.run_json("test_ae_e1_5", [engine, "test-ae", "--e-dist", "1.5", "--trace"])
    write_json(ROOT / "outputs" / "test_ae_e1_5.json", ae_15)
    if int(ae_default["k3"]["predicted_label"]) != 1 or int(ae_15["k3"]["predicted_label"]) != 1:
        raise AssertionError("test-ae K=3 预测应为 1（霜霉病）")
    steps = ae_15.get("trace_steps", [])
    if not steps:
        raise AssertionError("test-ae --e-dist 1.5 --trace 没有 trace_steps")
    trace_log = ROOT / "outputs" / "formal_logs" / "test_ae_1_5_trace_steps.log"
    trace_log.parent.mkdir(parents=True, exist_ok=True)
    trace_log.write_text("\n".join(str(s) for s in steps) + "\n", encoding="utf-8")

    aux_argv = [PY, "src_py/make_aux_figures.py", "--outputs-dir", "outputs"]
    if skip_online_image:
        aux_argv.append("--skip-err-gallery")
        print("[STEP7] --skip-online-image: 跳过 err_gallery 原图重绘（已有的保留）")
    else:
        if dataset_root is None:
            raise SystemExit("缺少 --dataset-root（或使用 --skip-online-image）")
        aux_argv += ["--dataset-root", str(dataset_root)]
    runner.run("make_aux_figures", aux_argv)
    print("[STEP7] trace/aux figures 完成")


# ---------------------------------------------------------------------------
# 步骤 8-10
# ---------------------------------------------------------------------------

def step_plots(runner: Runner, skip_online_image: bool, orig_img: Optional[Path]) -> None:
    if skip_online_image:
        imgs = sorted((ROOT / "artifacts" / "demo_samples").glob("*.jpg"))
        if not imgs:
            raise AssertionError("artifacts/demo_samples 为空")
        image_arg = str(imgs[0])
    else:
        if orig_img is None:
            raise SystemExit("缺少 --dataset-root（或使用 --skip-online-image）")
        image_arg = str(orig_img)
    proc = runner.run("plots_all", [
        PY, "src_py/plots.py", "--all-from-outputs", "--outputs-dir", "outputs", "--image", image_arg,
    ])
    if not skip_online_image and "[SKIP]" in proc.stdout:
        raise AssertionError(f"plots.py 输出包含 [SKIP]:\n{proc.stdout}")
    for fig in CANONICAL_FIGS:
        p = ROOT / "outputs" / "figures" / fig
        if not p.is_file() or p.stat().st_size <= 10000:
            if skip_online_image and fig == "fig3_single_predict_demo.png":
                print(f"[WARN] skip 模式缺少 {fig}（无 predict_one.json），继续")
                continue
            raise AssertionError(f"缺少或过小的正式图: {p}")
    need = ["flip_cases.csv"]
    for rel in need:
        p = ROOT / "outputs" / rel
        if not p.is_file():
            raise AssertionError(f"缺少 {p}")
    for rel in ("figures/err_gallery.png", "figures/figA3_code_log.png"):
        p = ROOT / "outputs" / rel
        if not p.is_file() and not skip_online_image:
            raise AssertionError(f"缺少 {p}")
    print("[STEP8] plots 7 图 + flip_cases 完成")


def step_audit(runner: Runner) -> None:
    proc = runner.run("assemble_audit_data", [
        PY, "src_py/assemble_report.py", "--audit-data",
        "--meta", "artifacts/samples_meta.csv", "--outputs-dir", "outputs",
    ])
    if "[AUDIT PASS]" not in proc.stdout:
        raise AssertionError(f"assemble_report --audit-data 未输出 [AUDIT PASS]:\n{proc.stdout}\n{proc.stderr}")
    print("[STEP9] assemble_report --audit-data PASS")


FORMAL_FILES = [
    "cm_trad.csv", "cm_deep.csv", "cm_trad_sort.csv", "cm_deep_sort.csv", "cm_deep_scan.csv", "cm_trad_scan.csv",
    "pred_trad.csv", "pred_deep.csv", "pred_trad_sort.csv", "pred_deep_sort.csv", "pred_deep_scan.csv", "pred_trad_scan.csv",
    "err_trad.csv", "err_deep.csv", "err_trad_sort.csv", "err_deep_sort.csv", "err_deep_scan.csv", "err_trad_scan.csv",
    "select_k.csv", "select_k_deep.csv", "select_k_trad.csv", "select_k_all_deep.csv", "select_k_all_trad.csv",
    "frozen_params.json",
    "verify_equiv_deep.json", "verify_equiv_trad.json", "equivalence_summary.json", "dump_vec_audit.json",
    "bench.json", "bench_trad.json",
    "predict_one.json", "predict_one_trad.json", "anti_leak_trad.json", "anti_leak_deep.json", "anti_leak_report.json",
    "param_change_demo.json", "s1_trace.json", "s2_trace.json", "test_ae_default.json", "test_ae_e1_5.json",
    "flip_cases.csv", "dataset_audit.json", "split_summary.json",
    "figures/fig1_system_architecture.png", "figures/figS1_hash_collision.png", "figures/figS2_maxheap_siftdown.png",
    "figures/figA1_knn_heap_flowchart.png", "figures/fig2_bench_comparison.png", "figures/fig3_single_predict_demo.png",
    "figures/cm_dual_comparison.png", "figures/err_gallery.png", "figures/figA3_code_log.png",
]


def step_manifest(runner: Runner, engine: str, k: int, flip_summary: Optional[Dict[str, Any]],
                  equiv_summary: Dict[str, Any]) -> None:
    ver = subprocess.run([engine, "--version"], cwd=str(ROOT), capture_output=True, text=True, check=False).stdout.strip()
    artifacts: Dict[str, Dict[str, Any]] = {}
    for rel in FORMAL_FILES:
        p = ROOT / "outputs" / rel
        if p.is_file():
            artifacts[f"outputs/{rel}"] = {"size_bytes": p.stat().st_size, "sha256": sha256_file(p)}
    groups = equiv_summary.get("groups", {})
    manifest = {
        "generated_at": now_iso(),
        "git_commit": git_commit(),
        "engine": {"path": str(engine), "version": ver},
        "frozen_k": k,
        "test_accuracy": {
            "trad": groups.get("trad"),
            "deep": groups.get("deep"),
        },
        "flip_summary": flip_summary,
        "all_steps": runner.steps,
        "artifacts_sha256": artifacts,
    }
    write_json(ROOT / "outputs" / "formal_manifest.json", manifest)
    print(f"[STEP10] formal_manifest.json 写出（{len(artifacts)} 个产物）")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="正式实验一键复现（Stage 3）")
    p.add_argument("--dataset-root", type=Path, default=None,
                   help="Original_Rose_leaf_Disease_Dataset 根目录（在线单图/误分拼图需要）")
    p.add_argument("--engine", default="build/rose_engine", help="Release 编译的 rose_engine 路径")
    p.add_argument("--k-override", type=int, default=None, help="可选：手动指定 K（默认按验证集规则自动选）")
    p.add_argument("--skip-online-image", action="store_true",
                   help="无 13GB 原图 / 无 PyTorch 的队友复现模式：跳过读原图的在线单图步骤")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    engine = str(args.engine)
    if not (ROOT / engine).is_file() and not Path(engine).is_file():
        raise SystemExit(f"找不到 rose_engine: {engine}（先 ./build.sh）")

    runner = Runner(ROOT / "outputs" / "formal_logs")
    k = step_select_k(runner, engine, args.k_override)
    step_verify_equiv(runner, engine, k)
    step_predict_batch(runner, engine, k)
    step_bench(runner, engine, k)

    demo = compute_flip_and_demo()
    demo_sid = demo["demo_sid"]
    rel_path, demo_row_idx = find_manifest_and_meta(demo_sid)
    if args.dataset_root is not None:
        orig_img = Path(args.dataset_root) / rel_path
        if not orig_img.is_file():
            raise SystemExit(f"demo 原图不存在: {orig_img}")
    else:
        orig_img = None

    step_dump_vec(runner, engine, ["R00042", demo_sid])

    if not args.skip_online_image:
        if args.dataset_root is None or orig_img is None:
            raise SystemExit("在线单图步骤需要 --dataset-root（或加 --skip-online-image）")
        step_online_and_antileak(runner, engine, k, demo_sid, demo_row_idx, orig_img, demo)
        step_param_change(runner, engine, k, demo_sid, orig_img)
        print(f"[INFO] demo_sid={demo_sid} rel_path={rel_path} row_idx={demo_row_idx}")
    else:
        print("[SKIP] --skip-online-image：跳过在线单图、防泄漏与参数变更（保留已有产物）")

    step_traces(runner, engine, args.skip_online_image, args.dataset_root)
    step_plots(runner, args.skip_online_image, orig_img)
    step_audit(runner)

    from src_py import plots as rose_plots
    flip_summary = rose_plots.find_flip_cases(
        ROOT / "outputs" / "pred_trad.csv", ROOT / "outputs" / "pred_deep.csv",
        ROOT / "outputs" / "flip_cases.csv",
    )
    equiv_summary = read_json(ROOT / "outputs" / "equivalence_summary.json")
    step_manifest(runner, engine, k, flip_summary, equiv_summary)
    print("ALL FORMAL EXPERIMENTS COMPLETED SUCCESSFULLY")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
