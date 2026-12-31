#!/usr/bin/env python3
"""深度特征单图在线查询桥接器（query_deep.py）。

用途：对单张原图用 ``extract_deep.extract_one`` 在线提取 ResNet18 512 维冻结特征
→ 用训练集拟合的 ``artifacts/deep_512_norm.json`` 做与离线库完全相同的标准化
→ 写入临时 1 行 RFEAT001 ``.bin`` → 用 ``subprocess.run(..., shell=False)`` 调
``rose_engine predict-one`` → 输出 JSON 或人类可读报告，可选保存 JSON。

防泄漏：传给引擎的只有匿名临时 query.bin 的路径（里面只有 512 个 float），
不会把原图路径、文件名或真实标签传给分类器。

用法：
  python src_py/query_deep.py --image <原图路径> [--k 7] [--backend heap] [--lookup hash]
  python src_py/query_deep.py --image <原图路径> --print-report
  python src_py/query_deep.py --image <原图路径> --anti-leak
  python src_py/query_deep.py --image <原图路径> --verify-row-idx 42 --save-json out.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional, Sequence

import numpy as np

try:
    from src_py.demo_cli import discover_engine, format_prediction_report
    from src_py.extract_deep import extract_one
    from src_py.normalize import apply_norm, read_rfeat_bin, write_rfeat_bin
except ImportError:  # 直接脚本执行时把仓库根加入 sys.path
    _REPO_ROOT_FALLBACK = Path(__file__).resolve().parent.parent
    if str(_REPO_ROOT_FALLBACK) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT_FALLBACK))
    from src_py.demo_cli import discover_engine, format_prediction_report
    from src_py.extract_deep import extract_one
    from src_py.normalize import apply_norm, read_rfeat_bin, write_rfeat_bin

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
CONSISTENCY_TOL = 1e-5
FEATURE_NAME = "deep_512"


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def extract_deep_normalized(image_path: Path, norm_path: Path) -> np.ndarray:
    """在线提取 ResNet18 512 维特征并按训练集 norm 标准化（float32, shape (512,)）。"""
    raw = extract_one(image_path)
    norm_params = json.loads(norm_path.read_text(encoding="utf-8"))
    normed = apply_norm(np.asarray(raw, dtype=np.float32), norm_params)
    return np.asarray(normed, dtype=np.float32).reshape(-1)


def run_predict_one(
    *,
    engine: Path,
    feat_path: Path,
    meta_path: Path,
    vec: np.ndarray,
    k: int,
    backend: str,
    lookup: str,
) -> dict[str, Any]:
    """把 1 行特征写进临时 RFEAT001 .bin 并调用 rose_engine predict-one，返回 JSON dict。"""
    with tempfile.TemporaryDirectory(prefix="rose_deep_query_") as tmp_dir:
        q_bin = Path(tmp_dir) / "query_deep.bin"
        write_rfeat_bin(q_bin, np.asarray(vec, dtype=np.float32).reshape(1, -1))
        args = [
            str(engine),
            "predict-one",
            "--feat",
            str(feat_path),
            "--meta",
            str(meta_path),
            "--query",
            str(q_bin),
            "--k",
            str(k),
            "--backend",
            backend,
            "--lookup",
            lookup,
        ]
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    if proc.returncode != 0:
        raise RuntimeError(
            f"rose_engine predict-one 退出码 {proc.returncode}\nSTDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}"
        )
    out = proc.stdout.strip()
    if not out:
        raise RuntimeError(f"rose_engine predict-one 无 stdout 输出\nSTDERR:\n{proc.stderr}")
    try:
        parsed = json.loads(out)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"解析 predict-one JSON 失败: {exc}\nRAW:\n{out}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError(f"predict-one 输出不是 JSON 对象: {type(parsed).__name__}")
    return parsed


def verify_cached_row(vec: np.ndarray, feat_path: Path, row_idx: int) -> float:
    """把在线标准化向量与离线 .bin 的第 row_idx 行比较，返回 max|diff|。"""
    cached = read_rfeat_bin(feat_path)
    if row_idx < 0 or row_idx >= cached.shape[0]:
        raise IndexError(f"--verify-row-idx {row_idx} 超出缓存行数 {cached.shape[0]}")
    cached_row = np.asarray(cached[row_idx], dtype=np.float32)
    return float(np.max(np.abs(cached_row.astype(np.float64) - vec.astype(np.float64))))


def run_anti_leak(
    *,
    image_path: Path,
    engine: Path,
    feat_path: Path,
    meta_path: Path,
    norm_path: Path,
    k: int,
    backend: str,
    lookup: str,
) -> dict[str, Any]:
    """深度特征防泄漏黑盒测试：把原图字节级复制到 <tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg 再预测。"""
    fake_rel = "Healthy Leaf/0_fake_HealthyLeaf.jpg"
    with tempfile.TemporaryDirectory(prefix="rose_deep_antileak_") as tmp_dir:
        fake_dir = Path(tmp_dir) / "Healthy Leaf"
        fake_dir.mkdir(parents=True, exist_ok=True)
        fake_path = fake_dir / "0_fake_HealthyLeaf.jpg"
        shutil.copy2(image_path, fake_path)
        vec_fake = extract_deep_normalized(fake_path, norm_path)
        res_fake = run_predict_one(
            engine=engine, feat_path=feat_path, meta_path=meta_path,
            vec=vec_fake, k=k, backend=backend, lookup=lookup,
        )
    vec_orig = extract_deep_normalized(image_path, norm_path)
    res_orig = run_predict_one(
        engine=engine, feat_path=feat_path, meta_path=meta_path,
        vec=vec_orig, k=k, backend=backend, lookup=lookup,
    )
    passed = bool(res_orig == res_fake) and bool(np.array_equal(vec_orig, vec_fake))
    return {
        "passed": passed,
        "feature": FEATURE_NAME,
        "orig_image": str(image_path),
        "adversarial_fake_path": fake_rel,
        "prediction": res_orig,
        "k": k,
        "backend": backend,
        "lookup": lookup,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ResNet18 512d 深度特征单图在线查询（调用 rose_engine predict-one）"
    )
    p.add_argument("--image", type=Path, required=True, help="待预测原图路径")
    p.add_argument("--norm", type=Path, default=Path("artifacts/deep_512_norm.json"))
    p.add_argument("--feat", type=Path, default=Path("artifacts/features_deep_512.bin"))
    p.add_argument("--meta", type=Path, default=Path("artifacts/samples_meta.csv"))
    p.add_argument("--engine", type=Path, default=None, help="rose_engine 路径（默认自动查找 build/rose_engine）")
    p.add_argument("--k", type=int, default=7)
    p.add_argument("--backend", choices=("heap", "sort"), default="heap")
    p.add_argument("--lookup", choices=("hash", "scan"), default="hash")
    p.add_argument("--save-json", type=Path, default=None)
    p.add_argument("--print-report", action="store_true")
    p.add_argument("--verify-row-idx", type=int, default=None,
                   help="纯离线自检：与 .bin 第 row_idx 行比较 max|diff|（不传给引擎）")
    p.add_argument("--sample-id", type=str, default=None, help="仅用于展示的样本编号（不传给引擎）")
    p.add_argument("--anti-leak", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_utf8_stdio()
    args = build_arg_parser().parse_args(argv)
    if args.k <= 0:
        raise SystemExit("--k 必须为正整数")

    image_path = Path(args.image)
    if not image_path.is_file():
        raise SystemExit(f"图片不存在: {image_path}")

    norm_path = Path(args.norm)
    feat_path = Path(args.feat)
    meta_path = Path(args.meta)
    engine = discover_engine(args.engine, repo_root=REPO_ROOT)

    if args.anti_leak:
        result = run_anti_leak(
            image_path=image_path, engine=engine, feat_path=feat_path,
            meta_path=meta_path, norm_path=norm_path,
            k=args.k, backend=args.backend, lookup=args.lookup,
        )
        text = json.dumps(result, ensure_ascii=False, indent=2)
        print(text)
        if args.save_json is not None:
            args.save_json.parent.mkdir(parents=True, exist_ok=True)
            args.save_json.write_text(text + "\n", encoding="utf-8")
        return 0 if result["passed"] else 1

    vec = extract_deep_normalized(image_path, norm_path)

    if args.verify_row_idx is not None:
        max_diff = verify_cached_row(vec, feat_path, args.verify_row_idx)
        print(
            f"max_abs_diff_vs_cached_row = {max_diff:.3e} (row_idx={args.verify_row_idx}, tol={CONSISTENCY_TOL:.0e})",
            file=sys.stderr,
        )
        if max_diff >= CONSISTENCY_TOL:
            print("在线/离线一致性门禁失败: max|diff| >= 1e-5", file=sys.stderr)
            return 1

    result = run_predict_one(
        engine=engine, feat_path=feat_path, meta_path=meta_path,
        vec=vec, k=args.k, backend=args.backend, lookup=args.lookup,
    )

    if args.save_json is not None:
        args.save_json.parent.mkdir(parents=True, exist_ok=True)
        args.save_json.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    if args.print_report:
        desc = f"{args.sample_id} | {image_path}" if args.sample_id else str(image_path)
        print(format_prediction_report(result, source_desc=desc))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
