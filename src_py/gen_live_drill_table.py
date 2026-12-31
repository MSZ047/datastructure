#!/usr/bin/env python3
"""生成《答辩必背与现场改参指南》第二部分“换一个输入，先预测再运行”实测训练表。

所有“实测程序输出”列都由本脚本真实调用 ./build/rose_engine 后从 JSON 提取，绝不手写预想值。
输出：docs/process_logs/live_drill_table.md
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "build" / "rose_engine"
sys.path.insert(0, str(ROOT / "src_py"))
from normalize import read_rfeat_bin, write_rfeat_bin  # noqa: E402
import numpy as np  # noqa: E402

CLASS_ZH = ["黑斑病", "霜霉病", "干叶", "健康叶", "虫孔"]


def run_json(args: List[str]) -> Dict[str, Any]:
    proc = subprocess.run([str(ENGINE), *args], cwd=str(ROOT), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"命令失败: {args}\n{proc.stderr}")
    return json.loads(proc.stdout)


def nbrs(k: Dict[str, Any]) -> str:
    return ", ".join(f"{n['sample_id']}({n['label_id']},{float(n['dist']):g})" for n in k["neighbors"])


def votes(k: Dict[str, Any]) -> str:
    return "[" + ",".join(str(v) for v in k["votes"]) + "]"


def sums(k: Dict[str, Any]) -> str:
    return "[" + ",".join(f"{float(x):g}" for x in k["dist_sums"]) + "]"


def make_ae_fixture(tmp: Path):
    feats = np.array([[4.0, 0.0], [0.0, 2.0], [1.0, 0.0], [0.0, -1.0], [2.0, 0.0]], dtype=np.float32)
    labels = [0, 1, 3, 1, 0]
    ids = ["A", "B", "C", "D", "E"]
    write_rfeat_bin(tmp / "ae_feat.bin", feats)
    write_rfeat_bin(tmp / "ae_query.bin", np.array([[0.0, 0.0]], dtype=np.float32))
    with (tmp / "ae_meta.csv").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("row_idx,sample_id,split,label_id,label_en,rel_path\n")
        for i, (sid, lab) in enumerate(zip(ids, labels)):
            fh.write(f"{i},{sid},train,{lab},X,\n")
    return tmp / "ae_feat.bin", tmp / "ae_meta.csv", tmp / "ae_query.bin"


def main() -> int:
    if not ENGINE.is_file():
        raise SystemExit("需要先 ./build.sh 编译 build/rose_engine")
    rows: List[List[str]] = []

    # 1. A-E 改 E 距离系列
    for e in ["0", "0.5", "1.0", "1.5", "2.0", "3.0"]:
        d = run_json(["test-ae", "--e-dist", e])
        k3, k1 = d["k3"], d["k1"]
        rows.append([
            f"E1-{e}",
            f"`test-ae --e-dist {e}`（K=3）",
            "____（先猜）",
            f"`./build/rose_engine test-ae --e-dist {e}`",
            f"近邻 {nbrs(k3)}；votes={votes(k3)}，dist_sums={sums(k3)}；predicted_label={k3['predicted_label']}"
            f"（{CLASS_ZH[k3['predicted_label']]}）；K=1→{k1['predicted_label']}",
            _why_e(e),
        ])

    # 2. A-E 改 K 系列（真实 predict-one）
    with tempfile.TemporaryDirectory(prefix="drill_ae_") as td:
        td_p = Path(td)
        feat, meta, query = make_ae_fixture(td_p)
        for kk in [2, 3, 4, 5, 10]:
            d = run_json(["predict-one", "--feat", str(feat), "--meta", str(meta),
                          "--query", str(query), "--k", str(kk), "--backend", "heap", "--lookup", "hash"])
            rows.append([
                f"K-{kk}",
                f"A–E 五样本上 `predict-one --k {kk}`（K 可大于 n=5）",
                "____（先猜）",
                f"`./build/rose_engine predict-one --feat <A–E 5 行 2 维 .bin> --meta <meta> --query <(0,0)> --k {kk} --backend heap --lookup hash`",
                f"k={d['k']}, k_used={d['k_used']}；近邻 {nbrs(d)}；votes={votes(d)}；predicted_label={d['pred_label_id']}"
                f"（{d['pred_label_zh']}）",
                _why_k(kk, d),
            ])

    # 3. 双后端切换等价（深度 test 样本 R00589）
    feats = read_rfeat_bin(ROOT / "artifacts" / "features_deep_512.bin")
    meta_path = ROOT / "artifacts" / "samples_meta.csv"
    row_idx = 589
    with tempfile.TemporaryDirectory(prefix="drill_backend_") as td:
        q = Path(td) / "q.bin"
        write_rfeat_bin(q, feats[row_idx:row_idx + 1])
        for kk in [3, 7]:
            dh = run_json(["predict-one", "--feat", str(ROOT / "artifacts/features_deep_512.bin"),
                           "--meta", str(meta_path), "--query", str(q), "--k", str(kk),
                           "--backend", "heap", "--lookup", "hash"])
            ds = run_json(["predict-one", "--feat", str(ROOT / "artifacts/features_deep_512.bin"),
                           "--meta", str(meta_path), "--query", str(q), "--k", str(kk),
                           "--backend", "sort", "--lookup", "hash"])
            rows.append([
                f"B-{kk}",
                f"深度 test 样本 R00589 固定 K={kk}，切 `--backend heap` / `sort`",
                "____（先猜）",
                f"`./build/rose_engine predict-one --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --query <R00589 行> --k {kk} --backend heap|sort --lookup hash`",
                f"heap: pred={dh['pred_label_id']}({dh['pred_label_zh']}), votes={dh['votes']}, comparisons={dh['ops']['comparisons']}；"
                f"sort: pred={ds['pred_label_id']}({ds['pred_label_zh']}), votes={ds['votes']}, comparisons={ds['ops']['comparisons']}；"
                f"近邻相同={'是' if dh['neighbors'] == ds['neighbors'] else '否'}",
                "两后端共用同一比较器与欧氏距离，结果严格等价；变化的是 ops.comparisons（sort 走全排序更多）与 swaps/extra_bytes",
            ])

    # 4. dump-vec 查找比较次数与不存在键
    for sid, lookup in [("R00001", "hash"), ("R00001", "scan"), ("R02457", "hash"), ("R02457", "scan")]:
        d = run_json(["dump-vec", "--feat", "artifacts/features_deep_512.bin", "--meta", "artifacts/samples_meta.csv",
                      "--sample-id", sid, "--lookup", lookup, "--head", "4"])
        rows.append([
            f"D-{sid}-{lookup}",
            f"`dump-vec --sample-id {sid} --lookup {lookup}`",
            "____（先猜）",
            f"`./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id {sid} --lookup {lookup} --head 4`",
            f"found={str(d['found']).lower()}, row_idx={d['row_idx']}, comparisons={d['comparisons']}",
            "哈希按 FNV-1a 定位桶后沿链比较（通常 1~几次）；顺序扫描从头逐条 strcmp，R00001 约 2 次、R02457 约 2,458 次",
        ])
    dm = run_json(["dump-vec", "--feat", "artifacts/features_deep_512.bin", "--meta", "artifacts/samples_meta.csv",
                   "--sample-id", "R99999", "--lookup", "hash"])
    rows.append([
        "D-miss",
        "`dump-vec --sample-id R99999 --lookup hash`（不存在的编号）",
        "____（先猜）",
        "`./build/rose_engine dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --sample-id R99999 --lookup hash`",
        f"found={str(dm['found']).lower()}, comparisons={dm['comparisons']}，stderr 打印中文未找到提示，退出码 0",
        "不存在键不是程序崩溃：返回 found=false 且退出码 0（哈希到空桶时比较 0 次）",
    ])

    # 5. label_map 现场问答变体（来自 test-ds 的真实自测）
    test_ds = subprocess.run([str(ENGINE), "test-ds"], cwd=str(ROOT), capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stdout
    lm_rows = [
        ("L-1", 'label_from_en("BLACK SPORT")', "== 0", "label_from_en(\"BLACK SPORT\") == 0"),
        ("L-2", 'label_from_en("black sport")', "== 0", "label_from_en(\"black sport\") == 0"),
        ("L-3", 'label_from_en("Black Sport ")（尾空格）', "== -1", "label_from_en(\"Black Sport \") == -1"),
        ("L-4", "label_en(-1) / label_cn(5)", '"UNKNOWN" / "未知"', "label_en(-1) == \"UNKNOWN\"（越界保护）"),
    ]
    for rid, q, expect, needle in lm_rows:
        ok = needle in test_ds
        rows.append([
            rid, q, "____（先猜）", "`./build/rose_engine test-ds`（HJC 48 项 label_map 段）",
            f"[PASS] {needle}" if ok else "（未在 test-ds 输出中找到对应 PASS 行，请人工复核）",
            "按英文类名映射，忽略大小写并兼容 black sport；多余空格/未知名/空串返回 -1，绝不猜默认类别",
        ])

    lines = [
        "| 编号 | 老师现场怎么改 | 你先口头预测（队友先填再看答案） | 运行命令 | 实测程序输出（真实摘要） | 为什么是这个结果 |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append("| " + " | ".join(x.replace("|", "\\|") for x in r) + " |")
    out = "\n".join(lines) + "\n"
    out_path = ROOT / "docs" / "process_logs" / "live_drill_table.md"
    out_path.write_text(out, encoding="utf-8")
    print(f"[OK] wrote {out_path} ({len(rows)} rows)")
    return 0


def _why_e(e: str) -> str:
    return {
        "0": "E 落在查询点（d=0），成为最近邻（label 0）；三类各 1 票，类 0 距离和 0 最小 → 预测 0（黑斑病）；K=1 也选 E→0",
        "0.5": "E 仍最近（0.5<1.0）；三类各 1 票，类 0 距离和 0.5 最小 → 预测 0；K=1 选 E→0",
        "1.0": "E=C=D=1.0，同距按 sample_id 排序 C<D<E；三类各 1 票且距离和均为 1.0（平局），取小类号 0 → 预测 0",
        "1.5": "E=1.5 替换 B；三类各 1 票；类 0 距离和 1.5 出局；类 1 与类 3 距离和均 1.0 平局，取小类号 1 → 预测 1（霜霉病）",
        "2.0": "E 与堆顶 B 等距（2.0），\"E\">\"B\"，不严格优于堆顶被丢弃；近邻 C,D,B → 类 1 两票 → 预测 1",
        "3.0": "E=3.0 > B=2.0，同样被丢弃；结果与 E=2.0 相同（近邻 C,D,B，预测 1）",
    }[e]


def _why_k(kk: int, d: Dict[str, Any]) -> str:
    if kk == 2:
        return "K=2：最近邻 C(1)、D(1)（同距 C<D）；票数 1 与 3 各 1，距离和均为 1.0 平局取小类号 1 → 预测 1"
    if kk == 3:
        return "K=3：C、D、B；类 1 两票 → 预测 1"
    if kk == 4:
        return "K=4：C、D、B、E(2.0)；类 1 票数 2（D、B）仍最多 → 预测 1"
    if kk == 5:
        return "K=5：全部 5 个样本入选；类 0（A、E）2 票、类 1（B、D）2 票；类 0 距离和 6.0 > 类 1 距离和 3.0 → 预测 1"
    if kk == 10:
        return "K=10 > n_train=5：截断为 k_used=5，结果与 K=5 相同 → 预测 1（绝不报错、不越界）"
    return ""


if __name__ == "__main__":
    raise SystemExit(main())
