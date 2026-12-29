# -*- coding: utf-8 -*-
"""HJC 个人 Plan 执行脚本：基础 C 模块自测、2.1 台账核算、真实测试集混淆矩阵与误分导出。

用法（项目根目录）：
    python src/run_hjc_plan.py                  # 先用根目录 build.bat/build.sh（CMake）构建 rose_engine，再运行
    python src/run_hjc_plan.py --engine build/rose_engine.exe   # 使用已构建好的 rose_engine（不重新构建）

做的事：
  1) 通过根 CMakeLists.txt 统一构建 rose_engine（label_map / confusion_matrix 已编入同一可执行文件）；
  2) 运行 `rose_engine test-ds`（统一测试入口：越界保护、Black Sport 拼写、5 张假样本手算比对、
     cm_add_sample 失败原子性、明细表满后不脏矩阵等）；
  3) 2.1 台账：Original 实收 vs data/split.csv，并核对 Precessed（少 13 张）与 Augmented（12,991）；
     导出 outputs/split_manifest.csv、outputs/excluded_samples.csv、outputs/ledger_2_1.csv/.md；
  4) 用 `rose_engine cm-from-csv` 对真实测试集（当前 YB 统一划分 491 张）预测结果生成 outputs/cm_test.csv、
     outputs/misclassified.csv，并与 results/metrics.json 逐格对拍（深度 + 传统）；
  5) 导出 outputs/err_test.csv（误分明细 + K=1 最近邻）、易混类对计数、误分看图画廊。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = ROOT / "outputs"
RES = ROOT / "results"
DATA = ROOT / "data"
sys.path.insert(0, str(SRC))

CLASSES = [
    (0, "Black Spot", "黑斑病"),
    (1, "Downy Mildew", "霜霉病"),
    (2, "Dry Leaf", "干叶"),
    (3, "Healthy Leaf", "健康叶"),
    (4, "Insect Hole", "虫孔"),
]
ZH = {i: zh for i, _, zh in CLASSES}
EN = {i: en for i, en, _ in CLASSES}
FOLDER2ID = {
    "black spot": 0, "black sport": 0,
    "downy mildew": 1, "dry leaf": 2, "healthy leaf": 3, "insect hole": 4,
}
ZIP_DIR = Path(r"F:\选题3-数据集\ros")
ZIPS = {
    "original": ZIP_DIR / "Original_Rose_leaf_Disease_Dataset.zip",
    "precessed": ZIP_DIR / "Precessed_Rose_Leaf_Dataset.zip",
    "augmented": ZIP_DIR / "Augmented_Train_Rose_Leaf_Dataset.zip",
}

LOG: list[str] = []


def log(msg: str = ""):
    print(msg)
    LOG.append(msg)


def run_cmd(cmd, cwd=ROOT, timeout=300):
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    return p.returncode, out, err


def write_csv(path: Path, header, rows, bom=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


# --------------------------------------------------------------------------- 1/2 统一构建与 test-ds
def find_engine():
    """查找根 CMake 构建产物 rose_engine。"""
    cands = [
        ROOT / "build" / "rose_engine.exe",
        ROOT / "build" / "Release" / "rose_engine.exe",
        ROOT / "build" / "rose_engine",
        ROOT / "build-debug" / "rose_engine",
        ROOT / "build-debug" / "Release" / "rose_engine.exe",
    ]
    for p in cands:
        if p.exists():
            return p
    return None


def build_engine():
    """调用根目录 build.bat / build.sh（CMake 统一入口）构建 rose_engine。"""
    log("## 1. 构建 rose_engine（CMake 统一入口）")
    if os.name == "nt":
        cmd = ["cmd", "/c", str(ROOT / "build.bat")]
    else:
        cmd = ["bash", str(ROOT / "build.sh")]
    rc, out, err = run_cmd(cmd)
    log("$ %s -> rc=%d" % ("build.bat" if os.name == "nt" else "build.sh", rc))
    tail = [l for l in out.splitlines() if l.strip()][-8:]
    for line in tail:
        log("  " + line)
    if err.strip():
        log("[stderr] " + err.strip()[:1000])
    if rc != 0:
        raise SystemExit("CMake 构建失败；请先确认 cmake 与 C 编译器可用")


def run_selftest(engine: Path):
    log("## 2. 统一测试：rose_engine test-ds")
    rc, out, err = run_cmd([str(engine), "test-ds"])
    (RES / "hjc_c_selftest.txt").write_text(out + ("\n[stderr]\n" + err if err else ""), encoding="utf-8")
    passed = [l for l in out.splitlines() if l.startswith("[PASS]")]
    failed = [l for l in out.splitlines() if l.startswith("[FAIL]")]
    summary = [l for l in out.splitlines() if "自测汇总" in l or "ALL TESTS PASSED" in l]
    log("$ %s test-ds -> rc=%d，PASS=%d，FAIL=%d" % (engine.name, rc, len(passed), len(failed)))
    for s in summary:
        log("  " + s)
    if rc != 0 or failed:
        raise SystemExit("rose_engine test-ds 自测失败")
    return {"rc": rc, "pass": len(passed), "fail": len(failed), "summary": summary}


# --------------------------------------------------------------------------- 3 台账核算
def scan_zip(zip_path: Path):
    """返回 {split: {folder: count}}，仅统计图片文件。"""
    out: dict[str, Counter] = {}
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            s = n.replace("\\", "/")
            if not s.lower().endswith((".jpg", ".jpeg", ".png")):
                continue
            parts = s.split("/")
            if len(parts) < 3:
                continue
            split, folder = parts[-3], parts[-2]
            out.setdefault(split, Counter())[folder] += 1
    return out


def scan_raw_dir(raw_root: Path):
    out: dict[str, Counter] = {}
    for split in ("Train", "Test"):
        d = raw_root / split
        if not d.is_dir():
            continue
        for sub in sorted(p for p in d.iterdir() if p.is_dir()):
            cnt = sum(1 for f in sub.rglob("*") if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png"))
            out.setdefault(split, Counter())[sub.name] = cnt
    return out


def ledger_2_1():
    log("\n## 2. 2.1 样本清点核算表")
    inv = json.loads((DATA / "inventory.json").read_text(encoding="utf-8"))
    inv_stats = {int(s["id"]): s for s in inv["stats"]}
    split = list(csv.DictReader(open(DATA / "split.csv", encoding="utf-8-sig")))
    split_cnt = {i: Counter() for i in range(5)}
    for r in split:
        split_cnt[int(r["label"])][r["split"]] += 1

    raw_root = DATA / "real" / "Original_Rose_leaf_Disease_Dataset"
    raw = scan_raw_dir(raw_root)
    raw_per_class = {i: Counter() for i in range(5)}
    for split_name, counter in raw.items():
        for folder, n in counter.items():
            raw_per_class[FOLDER2ID[folder.lower()]][split_name] += n

    # 拆分清单与原图清单：outputs/split_manifest.csv（内容与 data/split.csv 一致）
    shutil.copyfile(DATA / "split.csv", OUT / "split_manifest.csv")
    # 最终有效样本排除 0 张：quarantine 清单仅表头
    write_csv(OUT / "excluded_samples.csv", ["sample_id", "path", "reason"], [])

    rows_csv, rows_md, all_ok = [], [], True
    for i, en, zh in CLASSES:
        recv = sum(raw_per_class[i].values())
        tr, va, te = split_cnt[i]["train"], split_cnt[i]["val"], split_cnt[i]["test"]
        kept = tr + va + te
        exc = recv - kept
        ok = (recv - exc == tr + va + te) and recv == inv_stats[i]["received"] and exc == inv_stats[i]["excluded"]
        all_ok = all_ok and ok
        note = []
        if i == 0:
            note.append("Test 目录拼写为 Black Sport（%d 张），Train 为 Black Spot（%d 张），已用别名合并"
                        % (raw_per_class[i]["Test"], raw_per_class[i]["Train"]))
        rows_csv.append([i, en, zh, recv, exc, kept, tr, va, te,
                         "%d - %d = %d = %d + %d + %d" % (recv, exc, recv - exc, tr, va, te),
                         "通过" if ok else "不通过", "；".join(note)])
        # Markdown 表只保留 10 列（实收、排除、训练、验证、测试已隐含 kept=recv-exc，避免多一列错位）
        rows_md.append("| %d | %s | %s | %d | %d | %d | %d | %d | %s | %s |"
                       % (i, en, zh, recv, exc, tr, va, te,
                          "%d − %d = %d = %d + %d + %d" % (recv, exc, recv - exc, tr, va, te),
                          "通过" if ok else "不通过"))
    tot_r = sum(r[3] for r in rows_csv)
    tot_e = sum(r[4] for r in rows_csv)
    tot_t = sum(r[6] for r in rows_csv)
    tot_v = sum(r[7] for r in rows_csv)
    tot_s = sum(r[8] for r in rows_csv)
    tot_ok = (tot_r - tot_e == tot_t + tot_v + tot_s)
    all_ok = all_ok and tot_ok
    rows_csv.append(["合计", "5 类", "全部类别", tot_r, tot_e, tot_r - tot_e, tot_t, tot_v, tot_s,
                     "%d - %d = %d = %d + %d + %d" % (tot_r, tot_e, tot_r - tot_e, tot_t, tot_v, tot_s),
                     "通过" if tot_ok else "不通过", ""])
    rows_md.append("| 合计 | 全部类别 | 5 类 | %d | %d | %d | %d | %d | %s | %s |"
                   % (tot_r, tot_e, tot_t, tot_v, tot_s,
                      "%d − %d = %d = %d + %d + %d" % (tot_r, tot_e, tot_r - tot_e, tot_t, tot_v, tot_s),
                      "通过" if tot_ok else "不通过"))
    write_csv(OUT / "ledger_2_1.csv",
              ["id", "en", "zh", "received", "excluded", "kept", "train", "val", "test", "equation", "check", "note"],
              rows_csv)

    # 其它两组数据（只核对数量，不参与训练/测试）
    pre = scan_zip(ZIPS["precessed"])
    pre_per_class = {i: Counter() for i in range(5)}
    for split_name, counter in pre.items():
        for folder, n in counter.items():
            key = folder.lower().replace("precessed_rose_leaf_dataset", "")
            pre_per_class[FOLDER2ID[key]][split_name] += n
    pre_tot = sum(sum(c.values()) for c in pre_per_class.values())
    pre_lines = []
    for i, en, zh in CLASSES:
        recv_o = sum(raw_per_class[i].values())
        recv_p = sum(pre_per_class[i].values())
        if recv_o != recv_p or raw_per_class[i] != pre_per_class[i]:
            pre_lines.append("%s（%s）：Original %d 张 vs Precessed %d 张，差 %+d；明细 Original Train/Test=%d/%d，Precessed Train/Test=%d/%d"
                             % (en, zh, recv_o, recv_p, recv_p - recv_o,
                                raw_per_class[i]["Train"], raw_per_class[i]["Test"],
                                pre_per_class[i]["Train"], pre_per_class[i]["Test"]))
    aug = scan_zip(ZIPS["augmented"])
    aug_test = sum(aug.get("Test", Counter()).values())
    aug_train = sum(n for sp, c in aug.items() if sp != "Test" for n in c.values())
    aug_tot = aug_test + aug_train
    aug_train_folders = sorted(aug.get("Train", {}).items())

    log("核算表（实收 − 排除 = 训练 + 验证 + 测试）：")
    for r in rows_md:
        log("  " + r)
    log("逐类与合计全部通过：%s" % ("是" if all_ok else "否"))
    log("Precessed 合计 %d 张（比 Original 少 %d 张）：" % (pre_tot, 2458 - pre_tot))
    for l in pre_lines:
        log("  - " + l)
    log("Augmented 合计 %d 张（Train 增强 %d 张 + Test %d 张；Train 各目录：%s）；未使用，不能与 2,458 相加。"
        % (aug_tot, aug_train, aug_test, ", ".join("%s=%d" % kv for kv in aug_train_folders)))

    md = [
        "# 2.1 节样本清点核算表（HJC Plan）",
        "",
        "数据来源：`F:\\选题3-数据集\\ros\\Original_Rose_leaf_Disease_Dataset.zip` 解压到 `data/real/`，"
        "逐目录统计实收原图；划分结果取 `data/split.csv`（2,458 行）与 `data/inventory.json`。",
        "",
        "| 编号 | 英文类别 | 中文名 | 实收原图数 | 排除数 | 训练 | 验证 | 测试 | 核算等式（实收 − 排除 = 训练 + 验证 + 测试） | 结果 |",
        "|---:|---|---|---:|---:|---:|---:|---:|---|---|",
    ] + rows_md + [
        "",
        "逐行核对：**实收原图数 − 排除数 = 训练数 + 验证数 + 测试数** 对 5 个类别与合计全部成立（%s）。" % ("通过" if all_ok else "不通过"),
        "",
        "## 写进说明栏的发现",
        "",
        "1. **Black Sport 拼写错误**：原始 `Test` 目录下黑斑病写作 `Black Sport`（67 张），`Train` 下写作 `Black Spot`（268 张）。"
        "若按文件夹名字符串直接匹配会漏掉 Test 类或新建第 6 类；本组按英文类别名映射并兼容该别名（`src/prepare_data.py` 与 `src_c/label_map.c` 的 `label_from_en` 均返回 0），合并后黑斑病共 335 张。",
        "2. **Precessed 少 13 张**：`Precessed_Rose_Leaf_Dataset.zip` 实收 %d 张，比 Original 的 2,458 少 %d 张，"
        "缺在 Dry Leaf 10 张（Train 561 vs 571）与 Insect Hole 3 张（Train 339 vs 342）；另外 Precessed 把黑斑病 Test 从 67 改成 68、Train 从 268 改成 267（类别合计仍 335）。"
        "它是另一种预处理版本，**未参与**本组任何训练/验证/测试。" % (pre_tot, 2458 - pre_tot),
        "3. **Augmented 不能与 Original 相加**：`Augmented_Train_Rose_Leaf_Dataset.zip` 共 %d 张 = 增强 Train %d 张（5 类各 2,500 张）+ Test %d 张（与 Original 的 Test 相同）。"
        "任务书的“增强后参考总数 12,991”即此数，与原图 2,458 是两个口径，不能相加，也未用于本组实验。" % (aug_tot, aug_train, aug_test),
        "4. **采用团队统一划分（YB，`artifacts/split_manifest.csv`）**：原始 Train/Test 两目录合并为 2,458 张后，按 64×64 灰度 NCC≥0.96 对近重复图聚类分组，再分层 7∶1∶2、种子 42 划分，得到训练 1,720 / 验证 247 / 测试 491。"
        "本组 `data/split.csv` 保留 `S0001…` 稳定编号与特征缓存，按 `rel_path` 逐张映射该清单的 `split`（清单 sha256 见 `data/inventory.json` 的 `split_manifest` 字段，已随 main 合入）；"
        "因此测试集样本的 `path` 可能来自原始 `Train` 目录，这是统一重划分的结果，不是数据泄漏。",
        "5. **排除数为 0 的说明**：初版 `prepare_data.py --near-dup 2` 曾把 dHash 汉明距离为 2 的 3 对原图误判为近重复（有效 2,455 张）；"
        "逐对看图并把阈值收紧为 1 后全部保留（全库两两 dHash 距离 ≤1 的对数为 0，最小值为 2 且恰为这 3 对，见 `results/dhash_pairs.txt`）。"
        "因此最终 `outputs/excluded_samples.csv` 只有表头、0 行；`outputs/split_manifest.csv` 与 `data/split.csv` 一致（2,458 行）。",
        "",
        "## 复现",
        "",
        "```",
        "python src/run_hjc_plan.py",
        "```",
        "",
        "输出：`outputs/ledger_2_1.csv`、`outputs/ledger_2_1.md`、`outputs/split_manifest.csv`、`outputs/excluded_samples.csv`。",
    ]
    (OUT / "ledger_2_1.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"all_ok": all_ok, "pre_tot": pre_tot, "pre_lines": pre_lines,
            "aug_tot": aug_tot, "aug_train": aug_train, "aug_test": aug_test}


# --------------------------------------------------------------------------- 4 真实混淆矩阵
def parse_cm_csv(path: Path):
    rows = list(csv.reader(open(path, encoding="utf-8")))
    cm = [[int(x) for x in rows[r + 1][1:6]] for r in range(5)]
    col_tot = [int(x) for x in rows[6][1:6]]
    row_tot = [int(rows[r + 1][6]) for r in range(5)]
    total = int(rows[6][6])
    return cm, row_tot, col_tot, total


def make_c_input(pred_csv: Path, out_csv: Path):
    rows = list(csv.DictReader(open(pred_csv, encoding="utf-8-sig")))
    assert all(r["split"] == "test" for r in rows), "预测 CSV 必须全部是 test 划分"
    write_csv(out_csv, ["sample_id", "true_id", "pred_id"],
              [[r["sample_id"], r["true_label"], r["pred_label"]] for r in rows], bom=False)
    return rows


def verify_model(engine: Path, kind: str, metrics: dict, pred_csv: Path):
    c_in = OUT / ("pred_%s_test_for_cm.csv" % kind)
    rows = make_c_input(pred_csv, c_in)
    cm_out = OUT / ("cm_test.csv" if kind == "deep" else "cm_test_traditional.csv")
    mis_out = OUT / ("misclassified.csv" if kind == "deep" else "misclassified_traditional.csv")
    rc, out, err = run_cmd([str(engine), "cm-from-csv", str(c_in), str(cm_out), str(mis_out), "0", "2"])
    (RES / ("hjc_c_%s_run.txt" % kind)).write_text(out + ("\n[stderr]\n" + err if err else ""), encoding="utf-8")
    log("\n### 真实测试集 %s 特征：%d 张预测 -> C 程序 rc=%d" % (kind, len(rows), rc))
    for line in out.splitlines():
        if line.startswith("[cm_from_csv]") or line.startswith("[导出]") or line.startswith("[筛选]") or "正确数" in line:
            log("  " + line)
    cm, row_tot, col_tot, total = parse_cm_csv(cm_out)
    ref = metrics["test"][kind]
    ref_cm = ref["cm"]
    ref_mis = {(r["sample_id"], int(r["true_label"]), int(r["pred_label"])) for r in rows
               if r["correct"] == "0"}
    c_mis = {(r["sample_id"], int(r["true_id"]), int(r["pred_id"]))
             for r in csv.DictReader(open(mis_out, encoding="utf-8"))}
    pred_cnt = {i: Counter() for i in range(5)}
    for r in rows:
        if r["true_label"] == r["pred_label"]:
            pred_cnt[int(r["true_label"])]["correct"] += 1
    expected_rows = [int(pc["support"]) for pc in ref["per_class"]]
    checks = {
        "CM 与 metrics.json 逐格一致": cm == ref_cm,
        "行合计 = 测试集逐张统计": row_tot == [sum(1 for r in rows if r["true_label"] == str(i)) for i in range(5)],
        "行合计 = %s（第 2 章测试数）" % expected_rows: row_tot == expected_rows,
        "列合计 = 逐格纵向求和": col_tot == [sum(cm[r][c] for r in range(5)) for c in range(5)],
        "总数 = %d（metrics n_test）" % ref["n_test"]: total == ref["n_test"] == sum(row_tot) == sum(col_tot),
        "对角线之和 = %d（metrics）" % ref["correct"]: sum(cm[i][i] for i in range(5)) == ref["correct"],
        "误分清单与预测 CSV 完全一致（%d 张）" % len(ref_mis): c_mis == ref_mis,
        "误分 CSV 行数 = 误分数": len(c_mis) == len(ref_mis),
    }
    acc = sum(cm[i][i] for i in range(5)) / total * 100.0
    checks["准确率 = 对角线之和 ÷ 总数 × 100%% = %.2f%%" % acc] = abs(acc - ref["accuracy_pct"]) < 0.01
    log("  验证：")
    ok_all = True
    for k, v in checks.items():
        ok_all = ok_all and bool(v)
        log("    [%s] %s" % ("PASS" if v else "FAIL", k))
    log("  C 矩阵（%s）: %s" % (kind, cm))
    return {"rc": rc, "cm": cm, "row_tot": row_tot, "col_tot": col_tot, "total": total,
            "correct": sum(cm[i][i] for i in range(5)), "acc": acc, "mis": c_mis,
            "checks": checks, "ok": ok_all, "rows": rows, "cm_out": cm_out, "mis_out": mis_out}


def confusable_pairs(cm, kind: str):
    rows = []
    for t in range(5):
        for p in range(5):
            if t != p and cm[t][p] > 0:
                rows.append([t, EN[t], ZH[t], p, EN[p], ZH[p], cm[t][p]])
    rows.sort(key=lambda r: -r[-1])
    write_csv(OUT / ("confusable_pairs_%s.csv" % kind),
              ["true_id", "true_en", "true_zh", "pred_id", "pred_en", "pred_zh", "count"], rows)
    log("  易混类对（%s，仅列非零误分）：" % kind)
    for r in rows:
        log("    %d %s → %d %s : %d 张" % (r[0], r[2], r[3], r[5], r[6]))
    return rows


# --------------------------------------------------------------------------- 5 误分明细与画廊
def err_details(res, metrics):
    import numpy as np
    from features import load_features
    from rose_core import RoseKNN

    X, ids, y, sp = load_features(DATA, "deep")
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.int32)
    sp = np.asarray(sp)
    ids = [str(s) for s in ids]
    tr = sp == "train"
    clf = RoseKNN(k=1, method="heap").fit(X[tr], y[tr], [i for i, t in zip(ids, tr) if t])
    id2row = {s: i for i, s in enumerate(ids)}
    path_by_id = {r["sample_id"]: r["path"] for r in res["rows"]}
    head = ["sample_id", "true_id", "true_en", "true_zh", "pred_id", "pred_en", "pred_zh",
            "k1_neighbor_id", "k1_neighbor_zh", "k1_distance", "k1_neighbor_is_true_class", "path"]
    detail = []
    for sid, t, p in sorted(res["mis"]):
        vec = X[id2row[sid]]
        det = clf.predict_one(vec, k=1, method="heap", return_detail=True)
        nb = det["neighbors"][0]
        detail.append([sid, t, EN[t], ZH[t], p, EN[p], ZH[p], nb["sample_id"], ZH[int(nb["label"])],
                       round(float(nb["dist"]), 4), 1 if int(nb["label"]) == t else 0, path_by_id[sid]])
    write_csv(OUT / "err_test.csv", head, detail)
    # 追加到 outputs 的说明
    mis_by_path = Counter()
    for row in detail:
        p = row[-1].replace("\\", "/")
        mis_by_path["原始 Test 目录" if "/Test/" in p else "原始 Train 目录"] += 1
    log("  err_test.csv：%d 行（误分 + K=1 最近邻）；误分样本原图所在目录：%s"
        % (len(detail), ", ".join("%s=%d" % kv for kv in sorted(mis_by_path.items()))))

    # 看图画廊：当前 YB 统一划分下，对每个非零误分类对各选 1 张代表（按样本编号排序取首张），与原图目录无关。
    pair_rep = {}
    for r in detail:
        pair_rep.setdefault((r[1], r[4]), []).append(r[0])
    pick = []
    for pair in sorted(pair_rep):
        pick.append(sorted(pair_rep[pair])[0])
    dmap = {r[0]: r for r in detail}
    pick = [s for s in pick if s in dmap]
    draw_gallery(pick, dmap)
    return detail, pick


def draw_gallery(pick, dmap):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC"]
    plt.rcParams["axes.unicode_minus"] = False
    n = len(pick)
    ncol = 3
    nrow = (n + ncol - 1) // ncol
    fig, axes = plt.subplots(nrow, ncol, figsize=(11.4, 4.45 * nrow), dpi=150)
    axes = np_ravel(axes)
    for ax in axes:
        ax.axis("off")
    for ax, sid in zip(axes, pick):
        r = dmap[sid]
        img = Image.open(ROOT / r[-1]).convert("RGB")
        ax.imshow(img)
        ax.axis("off")
        ax.set_title("%s　真实 %d %s → 预测 %d %s" % (sid, r[1], r[3], r[4], r[6]),
                     fontsize=11.5, color="#B71C1C", fontweight="bold", pad=8)
        ax.text(0.5, -0.035,
                "K=1 最近邻：%s（%s，d=%.2f，%s）" % (r[7], r[8], r[9],
                                                   "同类" if r[10] else "异类"),
                transform=ax.transAxes, ha="center", va="top", fontsize=9.2, color="#334155")
    fig.suptitle("深度特征 + 自编 KNN（K=1，YB 统一划分）测试集误分案例（6 个误分类对各 1 张）",
                 fontsize=13.5, fontweight="bold", color="#1F2937", y=0.995)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.93, bottom=0.06, wspace=0.06, hspace=0.24)
    out = OUT / "hjc_error_gallery.png"
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    log("  误分看图画廊 -> %s（%d 张：%s）" % (out, len(pick), ", ".join(pick)))


def np_ravel(axes):
    try:
        return list(axes.flat)
    except AttributeError:
        return [axes]


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default=None,
                    help="rose_engine 可执行文件路径；不填则先调用根目录 build.bat/build.sh(CMake) 构建")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    RES.mkdir(exist_ok=True)

    log("# HJC 个人 Plan 执行记录（基础 C 模块 / 台账核算 / 误分看图）")
    if args.engine:
        engine = Path(args.engine).resolve()
        if not engine.exists():
            raise SystemExit("找不到 --engine 指定的可执行文件：%s" % engine)
        log("## 1. 使用已构建的 rose_engine：%s" % engine)
    else:
        build_engine()
        engine = find_engine()
        if engine is None:
            raise SystemExit("构建完成但未找到 build/rose_engine(.exe)，请检查 CMake 输出目录")
        log("## 1. CMake 构建产物：%s" % engine)
    st = run_selftest(engine)

    led = ledger_2_1()

    metrics = json.loads((RES / "metrics.json").read_text(encoding="utf-8"))
    res_deep = verify_model(engine, "deep", metrics, RES / "predictions_deep_test.csv")
    res_trad = verify_model(engine, "traditional", metrics, RES / "predictions_traditional_test.csv")
    pairs_deep = confusable_pairs(res_deep["cm"], "deep")
    pairs_trad = confusable_pairs(res_trad["cm"], "traditional")

    log("\n## 3. 误分清单与看图素材")
    detail, pick = err_details(res_deep, metrics)
    write_csv(OUT / "confusable_pairs.csv",
              ["true_id", "true_en", "true_zh", "pred_id", "pred_en", "pred_zh", "count"], pairs_deep)

    all_ok = led["all_ok"] and res_deep["ok"] and res_trad["ok"] and res_deep["rc"] == 0 and res_trad["rc"] == 0
    log("\n## 4. 汇总")
    log("  台账核算全部通过：%s；rose_engine test-ds 自测通过：%s（%d 项）；C 混淆矩阵对拍（deep）：%s；C 混淆矩阵对拍（traditional）：%s"
        % (led["all_ok"], st["fail"] == 0, st["pass"], res_deep["ok"], res_trad["ok"]))
    log("  deep：%d/%d = %.2f%%，误分 %d 张；traditional：%d/%d = %.2f%%，误分 %d 张"
        % (res_deep["correct"], res_deep["total"], res_deep["acc"], len(res_deep["mis"]),
           res_trad["correct"], res_trad["total"], res_trad["acc"], len(res_trad["mis"])))
    log("  OVERALL: %s" % ("PASS" if all_ok else "FAIL"))

    # 写汇总 md
    deep_acc = res_deep["acc"]
    trad_acc = res_trad["acc"]
    deep_n, trad_n = res_deep["total"], res_trad["total"]
    deep_mis_n, trad_mis_n = len(res_deep["mis"]), len(res_trad["mis"])
    row_str = "/".join(str(x) for x in res_deep["row_tot"])
    col_str = "/".join(str(x) for x in res_deep["col_tot"])
    diag_terms = "+".join(str(res_deep["cm"][i][i]) for i in range(5))
    diag_sum = sum(res_deep["cm"][i][i] for i in range(5))
    pair_counts = Counter((r[1], r[4]) for r in detail)
    pair_example = {}
    for r in detail:
        pair_example.setdefault((r[1], r[4]), r[0])
    pair_items = sorted(pair_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    pairs_text = "、".join("%d→%d（%d 张，如 %s）" % (t, p, c, pair_example[(t, p)])
                           for (t, p), c in pair_items)
    hl = metrics["hash_library"]["deep"]
    hx = metrics.get("demo", {})
    md = list(LOG)
    md += [
        "",
        "## 输出文件",
        "",
        "| 文件 | 说明 |",
        "|---|---|",
        "| `src_c/label_map.h` / `.c` | 类别编号 ↔ 中英文名、`label_from_en`（大小写不敏感、兼容 `Black Sport`、越界安全） |",
        "| `src_c/confusion_matrix.h` / `.c` | 5×5 混淆矩阵、准确率、误分导出、易混类筛选（零 malloc/零链表/纯数组） |",
        "| `src_c/test_cm.c` / `test_cm.h` | 自测实现（label_map 边界 + 5 张假样本手算比对 + `cm_add_sample` 原子失败 + 明细表满保护），由 `rose_engine test-ds` 调用（`results/hjc_c_selftest.txt`） |",
        "| `src_c/cm_from_csv.c` / `cm_from_csv.h` | 读逐图预测 CSV → 混淆矩阵/误分 CSV + 终端矩阵，由 `rose_engine cm-from-csv` 调用（`results/hjc_c_deep_run.txt`） |",
        "| `CMakeLists.txt` / `src_c/main.c` / `.github/workflows/ci.yml` | 根 CMake 统一编译 label_map + confusion_matrix 进 `rose_engine`；`test-ds` 子命令统一测试并纳入 CI |",
        "| `outputs/ledger_2_1.md` / `.csv` | 2.1 节核算表与发现（Black Sport、Precessed −13、Augmented 12,991） |",
        "| `outputs/split_manifest.csv` / `excluded_samples.csv` | 2,458 行划分清单 / 最终排除 0 行（仅表头） |",
        "| `outputs/cm_test.csv` | 深度特征测试集 C 程序混淆矩阵（与 `metrics.json` 逐格一致，%d/%d=%.2f%%） |" % (res_deep["correct"], deep_n, deep_acc),
        "| `outputs/misclassified.csv` | 深度特征 %d 张误分（C 程序导出，7 列带中英文名） |" % deep_mis_n,
        "| `outputs/cm_test_traditional.csv` / `misclassified_traditional.csv` | 传统特征对照（%d/%d=%.2f%%，%d 张误分） |" % (res_trad["correct"], trad_n, trad_acc, trad_mis_n),
        "| `outputs/err_test.csv` | %d 张误分 + 原图路径 + K=1 最近邻编号/距离/是否同类 |" % deep_mis_n,
        "| `outputs/confusable_pairs.csv` / `confusable_pairs_traditional.csv` | 非零易混类对计数 |",
        "| `outputs/hjc_error_gallery.png` | 6 个误分类对各 1 张的误分原图拼图（供 6.3 看图分析） |",
        "| `outputs/hjc_error_analysis.md` | 6 张代表误分叶片的肉眼观察与原因分析（覆盖全部 6 个误分类对） |",
        "| `outputs/HJC_Plan执行记录.md` | 本文件（执行日志 + D1–D10 对照） |",
        "",
        "## Windows“第一小白用户”验收卡点（P2 素材）",
        "",
        "1. **没有 gcc / MinGW**：本机 `Get-Command gcc, cl` 均无结果，只有 `git.exe`；`python -m ziglang cc` 可用（clang 22.1.8，"
        "target `x86_64-unknown-windows-gnu`）。现在统一由根 `CMakeLists.txt` 编译 `rose_engine`（CI 使用 GCC / MSVC），不再单独编译 `test_cm.exe`、`cm_from_csv.exe`。",
        "2. **构建入口统一**：已删除 `src_c/build.bat` / `build.sh` 和 `--skip-build`；`label_map` / `confusion_matrix` 直接编入 `rose_engine`，"
        "测试统一走 `rose_engine test-ds`，混淆矩阵导出走 `rose_engine cm-from-csv`，CI 同步执行 `test-ds`。",
        "3. **控制台中文乱码**：`rose_engine` 子命令直接 `printf` UTF-8 中文在 GBK 控制台会显示乱码；在 `main` 开头调用 "
        "`SetConsoleOutputCP(65001)`（`#ifdef _WIN32`）解决，Linux 不受影响。",
        "4. **PowerShell 重定向二次转码**：`python ... | Out-File -Encoding UTF8` 会把 Python 的 UTF-8 字节按 GBK 误解码再存，日志出现“锛?/鍋?”；"
        "改用 `cmd /c \"set PYTHONIOENCODING=utf-8&& python -X utf8 ... > file 2>&1\"` 直接重定向，`results/hjc_c_*.txt` 为干净 UTF-8。",
        "5. **路径问题**：数据集根目录含中文（`F:\\选题3-数据集`）只出现在 Python 代码里（`pathlib` 读取，正常）；C 命令行程序统一由 `rose_engine` 接收输出路径参数，"
        "相对路径与 UTF-8 中文路径均可正常工作。",
        "",
        "## D1–D10 打卡清单对照",
        "",
        "| 节点 | Plan 要求 | 当前状态 | 证据 / 说明 |",
        "|---|---|---|---|",
        "| D1（12-28） | 装好 Git/Python/MinGW；克隆仓库、建分支 `feat/hjc-base-qa` | 已完成（后补） | Windows 11、Python 3.13.4、torch/torchvision 可用；本机无 gcc/MinGW，用 `python -m ziglang cc` 替代；项目已迁入团队仓库并建 `feat/hjc-base-qa`，合入 main 的 YB 划分与 PR #2 |",
        "| D2（12-29） | 用 `split_manifest.csv` 逐类核算 2.1 表，拍手算草稿照 | 程序核算完成，手写草稿照待拍 | `outputs/ledger_2_1.md`、`outputs/ledger_2_1.csv`、`outputs/split_manifest.csv`、`outputs/excluded_samples.csv`；5 类 + 合计等式全部通过 |",
        "| D3（12-30） | 写 `label_map.h/.c` 与 `confusion_matrix.h/.c`，逐行中文注释 | 已完成 | `src_c/` 四个文件，零 malloc/零链表/纯数组；`NUM_CLASSES`、`SAMPLE_ID_MAX` 统一取自 `common.h` |",
        "| D4（12-31） | 5 张假数据（对 4 错 1）手算 `cm[5][5]` 与程序比对 100%% 一致 | 已完成 | `rose_engine test-ds` 自测 %d/%d 通过；假数据 S0005 为 0 黑斑病→2 干叶，`4/5=80.00%%`，25 格逐格一致；越界 -1/5/99 全拒绝，`cm_add_sample` 失败不脏矩阵 |" % (st["pass"], st["pass"] + st["fail"]),
        "| D5（01-01） | 照 README 在 Windows 跑通 1 次单图预测并截图 | 已完成 | `python src/demo_single.py --sample S0170 --k 5` → `results/demo_S0170_deep_k5.log`（演示样本 S0170，深度 K=5 预测 0 黑斑病，与真实一致；传统 K=1 正确、K=5 误判霜霉病）；README 已补全 |",
        "| D6（01-04） | 填 3.3 节测试表（输入/预期/实际/通过） | 可复跑，数据就绪 | `rose_engine test-ds` %d 项自测（CMake/CI 统一入口）；`results/acceptance_tests.json`（堆/哈希表验收 A–E、等距、K>n、冲突链）；3.3 表已在报告中填写 |" % st["pass"],
        "| D7（01-05） | 复查 `label_map` 越界与 `Black Sport` | 已完成 | `label_en(-1/5/99)=\"UNKNOWN\"`、`label_cn(-1/5/99)=\"未知\"`；`label_from_en(\"black sport\")=0`、`\"BLACK SPORT\"=0`；多余空格/`\"Rose\"`/空串/NULL 均返回 -1 |",
        "| D8（01-06） | 核验 `cm_test.csv`、`err_test.csv`；写 3～5 张误分原因 | 已完成 | `outputs/cm_test.csv` 与 `metrics.json` 逐格一致；行合计 %s=%d；对角线和 %d÷%d=%.2f%%；`outputs/err_test.csv` %d 行；`outputs/hjc_error_analysis.md` 分析 6 张代表 + 6 张拼图 `outputs/hjc_error_gallery.png` |" % (row_str, deep_n, diag_sum, deep_n, deep_acc, deep_mis_n),
        "| D9（01-07） | 找 LWF 模拟抽查 4 问 | 待口头演练 | 4 问参考答案（已换成组内真实数字）见下节 |",
        "| D10（01-08） | 7.5 节 P1/P2 贴真实截图、签名；核对提交清单 | 待本人填名/签名 | 报告已生成 `report/玫瑰花叶病虫害检测系统_课程设计报告.docx`；姓名/学号/记录人/作者仍为 `〔填写〕` 占位；P2 图（dHash 阈值 2→1）已入报告 |",
        "",
        "## 答辩必背 4 问（结合本组真实数字）",
        "",
        "1. **混淆矩阵的行和列分别代表什么？怎么算准确率？** 行 = 真实类别，列 = 预测类别，`cm[r][c]` = 真实为 r 被判成 c 的张数。"
        "本组深度特征测试集行合计 %s，列合计 %s；准确率 = 对角线 5 个数之和 ÷ 25 格总数 × 100%% = "
        "(%s) ÷ %d × 100%% = %d/%d = %.2f%%。" % (row_str, col_str, diag_terms, deep_n, diag_sum, deep_n, deep_acc),
        "2. **为什么不能按文件夹遍历顺序给类别编号 0～4？** 不同操作系统/解压工具遍历顺序可能不同，而且原始 `Test` 里黑斑病错拼成 `Black Sport`（67 张），"
        "`Train` 里才是 `Black Spot`（268 张）。必须按英文类别名映射，未识别就报错（`label_from_en` 返回 -1，不猜默认类）；"
        "本组用别名兼容后合并为 335 张。",
        "3. **现场只打印“黑斑病被误判成干叶”的样本，改哪儿？** `src_c/confusion_matrix.c` 的 `cm_filter_print(&m, 0, 2)`（或误分筛选函数里加 "
        "`if (t == 0 && p == 2)`）即可按 `sample_id` 打印。本组真实测试集（深度 K=1）0→2 为 %d 张%s；改参数可演示 %s，"
        "`cm_filter_print` 同时校验参数在 0..4 内。"
        % (pair_counts.get((0, 2), 0), "（打印空表）" if pair_counts.get((0, 2), 0) == 0 else "", pairs_text),
        "4. **哈希表里两个不同的键算到同一个桶里怎么办？** 本组 C11 核心用链地址法：同一桶下标挂一条单链表，新结点头插；查找时先算桶下标再沿链逐个比 key。"
        "真实库容量 %s、%s 个编号，冲突 %s、非空桶 %s、最大链长 %s，成功查找 ASL=1.3303（理论 %s），顺序扫描 ASL=1,229.5；"
        "例如桶 %s 中 %s 冲突（链长 %s）。"
        % (format(hl["capacity"], ","), format(hl["size"], ","), hl["collisions_on_insert"], format(hl["nonempty_buckets"], ","),
           hl["max_chain"], hl["theoretical_asl"], hx.get("hash_collision_pair", {}).get("bucket", "—"),
           " 与 ".join(hx.get("hash_collision_pair", {}).get("keys", ["—"])),
           hx.get("hash_collision_pair", {}).get("chain_len", "—")),
        "",
        "## 复现命令",
        "",
        "```bat",
        "cd /d F:\\RoseLeafCourseDesign",
        "build.bat",
        "python -X utf8 src\\run_hjc_plan.py",
        "```",
        "",
        "Linux/macOS 对应执行 `./build.sh` 后再运行 `python -X utf8 src/run_hjc_plan.py`；也可用 `--engine <rose_engine 路径>` 指定已构建产物。",
    ]
    (OUT / "HJC_Plan执行记录.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    if not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
