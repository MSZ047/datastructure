"""Cross-platform Python-to-C11 bridge & Anti-Leakage Tester for ``rose_engine``.

Responsibilities:
1. Auto-discover the compiled C11 ``rose_engine`` executable across Linux/WSL
   and Windows (or accept ``--engine <path>``).
2. Extract 18-dim traditional features on the fly (via ``extract_trad_single``)
   OR consume a pre-extracted 1-row ``RFEAT001`` ``.bin`` (e.g., ResNet18 512d),
   write temporary query vectors inside ``tempfile.TemporaryDirectory()`` so no
   stray files ever leak into the repository, and invoke ``rose_engine predict-one``
   via safe ``subprocess.run(..., shell=False)`` with explicit UTF-8 decoding.
3. Render clean Chinese/English defense-ready prediction reports, raw JSON
   (``--json``), and JSON export (``--save-json`` for ``plots.py`` Fig 3).
4. Provide a built-in Anti-Leakage Rename Test (``--anti-leak-test``) proving
   that copying an image to an adversarial misleading path
   (``<tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg``) yields a bit-identical JSON
   prediction from ``rose_engine``.
5. Provide clean passthrough execution for C11 defense subcommands
   (``--run-subcommand test-ae|test-ds|verify-equiv|bench|...``).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

# Support both `python -m src_py.demo_cli` and `python src_py/demo_cli.py`
try:
    from src_py.extract_trad import (
        extract_trad_single,
        load_norm_stats,
        read_rfeat_bin,
        write_rfeat_bin,
    )
except ImportError:  # pragma: no cover - direct script execution fallback
    _REPO_ROOT_FALLBACK = Path(__file__).resolve().parent.parent
    if str(_REPO_ROOT_FALLBACK) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT_FALLBACK))
    from src_py.extract_trad import (
        extract_trad_single,
        load_norm_stats,
        read_rfeat_bin,
        write_rfeat_bin,
    )


REPO_ROOT: Path = Path(__file__).resolve().parent.parent

CANONICAL_CLASSES: tuple[dict[str, Any], ...] = (
    {"id": 0, "en": "Black Spot", "zh": "黑斑病"},
    {"id": 1, "en": "Downy Mildew", "zh": "霜霉病"},
    {"id": 2, "en": "Dry Leaf", "zh": "干叶"},
    {"id": 3, "en": "Healthy Leaf", "zh": "健康叶"},
    {"id": 4, "en": "Insect Hole", "zh": "虫孔"},
)

PASSTHROUGH_SUBCOMMANDS: tuple[str, ...] = (
    "test-ae",
    "test-ds",
    "verify-equiv",
    "bench",
    "select-k",
    "predict-batch",
    "predict-one",
    "dump-vec",
    "graph-analyze",
)

REQUIRED_PREDICT_ONE_KEYS: tuple[str, ...] = (
    "pred_label_id",
    "pred_label_en",
    "pred_label_zh",
    "k",
    "backend",
    "lookup",
    "votes",
    "dist_sums",
    "neighbors",
)


def _configure_utf8_stdio() -> None:
    """Best-effort UTF-8 stdio reconfiguration for Windows terminals."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def discover_engine(
    engine_arg: str | Path | None = None,
    repo_root: Path | None = None,
) -> Path:
    """Locate the compiled ``rose_engine`` executable across Windows & Linux/WSL."""
    if engine_arg is not None:
        explicit = Path(engine_arg)
        if not explicit.is_file():
            raise FileNotFoundError(
                f"Specified --engine binary not found: {explicit}"
            )
        return explicit.resolve()

    root = (repo_root or REPO_ROOT).resolve()
    cwd = Path.cwd().resolve()

    if sys.platform.startswith("win"):
        rel_candidates = (
            Path("build/Release/rose_engine.exe"),
            Path("build/rose_engine.exe"),
            Path("build-debug/rose_engine.exe"),
            Path("build-win/rose_engine.exe"),
            Path("rose_engine.exe"),
            Path("build/rose_engine"),
            Path("build-debug/rose_engine"),
            Path("build-asan/rose_engine"),
            Path("rose_engine"),
        )
    else:
        rel_candidates = (
            Path("build/rose_engine"),
            Path("build-debug/rose_engine"),
            Path("build-asan/rose_engine"),
            Path("rose_engine"),
            Path("build/Release/rose_engine.exe"),
            Path("build/rose_engine.exe"),
            Path("build-win/rose_engine.exe"),
            Path("rose_engine.exe"),
        )

    searched: list[Path] = []
    seen: set[Path] = set()
    for base in (root, cwd):
        for rel in rel_candidates:
            cand = (base / rel).resolve()
            if cand in seen:
                continue
            seen.add(cand)
            searched.append(cand)
            if cand.is_file():
                if sys.platform.startswith("win") or os.access(cand, os.X_OK):
                    return cand

    # Fallback: if a candidate file exists without +x on mounted NTFS/WSL, return it
    for cand in searched:
        if cand.is_file():
            return cand

    searched_str = "\n  - ".join(str(p) for p in searched)
    raise FileNotFoundError(
        "Could not auto-discover compiled 'rose_engine' binary.\n"
        f"Searched paths:\n  - {searched_str}\n"
        "Please build it first (e.g., ./build.sh or build.bat) "
        "or pass --engine <path>."
    )


def run_engine_command(
    engine_path: str | Path,
    args: Sequence[str],
    timeout: float | None = 120.0,
) -> subprocess.CompletedProcess[str]:
    """Invoke ``rose_engine`` safely without a shell and with UTF-8 decoding."""
    cmd = [str(Path(engine_path)), *[str(a) for a in args]]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )


def _parse_predict_one_json(
    proc: subprocess.CompletedProcess[str],
) -> dict[str, Any]:
    """Validate process status and parse UTF-8 JSON from ``rose_engine predict-one``."""
    if proc.returncode != 0:
        raise RuntimeError(
            f"rose_engine predict-one exited with code {proc.returncode}.\n"
            f"STDERR:\n{proc.stderr.strip()}\n"
            f"STDOUT:\n{proc.stdout.strip()}"
        )

    raw_out = proc.stdout.strip()
    if not raw_out:
        raise RuntimeError(
            "rose_engine predict-one returned empty stdout.\n"
            f"STDERR:\n{proc.stderr.strip()}"
        )

    try:
        parsed = json.loads(raw_out)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Failed to parse UTF-8 JSON from rose_engine predict-one: {exc}\n"
            f"RAW STDOUT:\n{raw_out}\n"
            f"STDERR:\n{proc.stderr.strip()}"
        ) from exc

    if not isinstance(parsed, dict):
        raise RuntimeError(
            f"Expected JSON object from rose_engine predict-one, got {type(parsed).__name__}"
        )

    missing = [k for k in REQUIRED_PREDICT_ONE_KEYS if k not in parsed]
    if missing:
        raise RuntimeError(
            f"rose_engine predict-one JSON missing required keys {missing}: {parsed}"
        )

    return parsed


def predict_one_image(
    *,
    engine_path: str | Path,
    feat_path: str | Path,
    meta_path: str | Path,
    image_path: str | Path | None = None,
    query_bin_path: str | Path | None = None,
    norm_stats_path: str | Path | None = None,
    k: int = 3,
    backend: str = "heap",
    lookup: str = "hash",
    timeout: float | None = 120.0,
) -> dict[str, Any]:
    """Run end-to-end single-sample prediction via C11 ``rose_engine predict-one``.

    Exactly one of ``image_path`` (extracts 18-dim traditional feature on the fly)
    or ``query_bin_path`` (pre-extracted 1-row ``RFEAT001`` ``.bin``, e.g. ResNet18
    512d) must be supplied.

    Anti-leakage guarantee: when ``image_path`` is supplied, ONLY raw decoded
    pixels are passed to ``extract_trad_single``, and ONLY an anonymous temporary
    ``query.bin`` (containing 18 float32 values) is passed to ``rose_engine``.
    """
    if (image_path is None) == (query_bin_path is None):
        raise ValueError(
            "Specify exactly one of 'image_path' or 'query_bin_path'."
        )
    if k <= 0:
        raise ValueError(f"k must be a positive integer, got {k}")
    if backend not in ("heap", "sort"):
        raise ValueError(f"Invalid backend {backend!r}; expected 'heap' or 'sort'")
    if lookup not in ("hash", "scan"):
        raise ValueError(f"Invalid lookup {lookup!r}; expected 'hash' or 'scan'")

    feat_p = Path(feat_path)
    meta_p = Path(meta_path)
    if not feat_p.is_file():
        raise FileNotFoundError(f"Reference feature binary not found: {feat_p}")
    if not meta_p.is_file():
        raise FileNotFoundError(f"Reference metadata CSV not found: {meta_p}")

    def _invoke(q_bin: Path) -> dict[str, Any]:
        args = [
            "predict-one",
            "--feat",
            str(feat_p),
            "--meta",
            str(meta_p),
            "--query",
            str(q_bin),
            "--k",
            str(k),
            "--backend",
            backend,
            "--lookup",
            lookup,
        ]
        proc = run_engine_command(engine_path, args, timeout=timeout)
        return _parse_predict_one_json(proc)

    if query_bin_path is not None:
        q_path = Path(query_bin_path)
        mat = read_rfeat_bin(q_path)
        if mat.shape[0] != 1:
            raise ValueError(
                f"--query-bin must contain exactly 1 query vector, got shape {mat.shape}: {q_path}"
            )
        return _invoke(q_path)

    # Image path mode: extract 18-dim vector into an anonymous temporary query.bin
    assert image_path is not None
    norm_stats = load_norm_stats(norm_stats_path) if norm_stats_path else None
    feat_vec = extract_trad_single(image_path, norm_stats=norm_stats)

    with tempfile.TemporaryDirectory(prefix="rose_query_") as tmp_dir:
        tmp_query_bin = Path(tmp_dir) / "query.bin"
        write_rfeat_bin(tmp_query_bin, feat_vec)
        return _invoke(tmp_query_bin)


def _format_dict_diff(
    a: Mapping[str, Any], b: Mapping[str, Any]
) -> str:
    """Format a compact field-by-field diff when two prediction dicts disagree."""
    keys = sorted(set(a.keys()) | set(b.keys()))
    diffs: list[str] = []
    for key in keys:
        va = a.get(key, "<MISSING>")
        vb = b.get(key, "<MISSING>")
        if va != vb:
            diffs.append(f"  - {key}: original={va!r} != renamed={vb!r}")
    return "\n".join(diffs) if diffs else "  (unknown difference)"


def run_anti_leakage_test(
    *,
    engine_path: str | Path,
    feat_path: str | Path,
    meta_path: str | Path,
    image_path: str | Path,
    norm_stats_path: str | Path | None = None,
    k: int = 3,
    backend: str = "heap",
    lookup: str = "hash",
    timeout: float | None = 120.0,
) -> dict[str, Any]:
    """Verify zero path/filename leakage by renaming the image to an adversarial fake path.

    Mechanism:
    - Copies ``image_path`` into a temporary directory as
      ``<tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg`` via byte-exact ``shutil.copy2``.
    - Pillow identifies image formats by file-header magic bytes rather than
      filename extension, so ``shutil.copy2`` preserves 100% byte-identical
      decoded pixels even when the source image is ``.png``, ``.bmp``, or ``.webp``.
    - Runs ``predict_one_image`` on both the original path and the adversarial
      fake path, asserting exact equality across the full parsed JSON responses
      (prediction, label, votes, dist_sums, neighbors, ops).
    """
    src_path = Path(image_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Image file not found for anti-leakage test: {src_path}")

    norm_stats = load_norm_stats(norm_stats_path) if norm_stats_path else None
    vec_orig = extract_trad_single(src_path, norm_stats=norm_stats)

    res_orig = predict_one_image(
        engine_path=engine_path,
        feat_path=feat_path,
        meta_path=meta_path,
        image_path=src_path,
        norm_stats_path=norm_stats_path,
        k=k,
        backend=backend,
        lookup=lookup,
        timeout=timeout,
    )

    with tempfile.TemporaryDirectory(prefix="rose_antileak_") as tmp_dir:
        fake_dir = Path(tmp_dir) / "Healthy Leaf"
        fake_dir.mkdir(parents=True, exist_ok=True)
        fake_path = fake_dir / "0_fake_HealthyLeaf.jpg"
        # Byte-exact copy: Pillow decodes by header magic bytes, NOT extension,
        # so pixel values stay 100% identical even for PNG/BMP/WEBP sources.
        shutil.copy2(src_path, fake_path)

        vec_fake = extract_trad_single(fake_path, norm_stats=norm_stats)
        feature_l2_diff = float(np.linalg.norm(vec_orig.astype(np.float64) - vec_fake.astype(np.float64)))

        res_fake = predict_one_image(
            engine_path=engine_path,
            feat_path=feat_path,
            meta_path=meta_path,
            image_path=fake_path,
            norm_stats_path=norm_stats_path,
            k=k,
            backend=backend,
            lookup=lookup,
            timeout=timeout,
        )
        fake_rel_label = "Healthy Leaf/0_fake_HealthyLeaf.jpg"

    if feature_l2_diff != 0.0:
        raise AssertionError(
            f"ANTI-LEAKAGE TEST FAILED: 18-dim feature vector changed after renaming "
            f"image to '{fake_rel_label}' (L2_diff={feature_l2_diff:.12e} != 0.0)!"
        )

    if res_orig != res_fake:
        diff_text = _format_dict_diff(res_orig, res_fake)
        raise AssertionError(
            "ANTI-LEAKAGE TEST FAILED: prediction changed after renaming image to "
            f"'{fake_rel_label}'!\nDifferences:\n{diff_text}"
        )

    return {
        "passed": True,
        "original_path": str(src_path),
        "adversarial_fake_path": fake_rel_label,
        "feature_l2_diff": feature_l2_diff,
        "prediction": res_orig,
    }


def format_prediction_report(
    result: Mapping[str, Any],
    source_desc: str | None = None,
) -> str:
    """Format a ``predict-one`` JSON response into a crisp Chinese/English report."""
    lines: list[str] = [
        "=" * 74,
        "  玫瑰叶病害单图预测报告 (Rose Leaf Disease Single-Image Prediction)",
        "=" * 74,
    ]
    if source_desc:
        lines.append(f"输入来源 (仅展示): {source_desc}")
    if result.get("stub_mode"):
        lines.append(
            "[提示] 当前 rose_engine 运行于 CHY 独立联调 STUB 模式 (stub_mode=true)，非正式模型结果。"
        )

    lines.extend(
        [
            (
                f"预测类别        : {result['pred_label_zh']} "
                f"({result['pred_label_en']}, label_id={result['pred_label_id']})"
            ),
            (
                f"推理参数        : K={result['k']} | "
                f"KNN后端={result['backend']} | 索引方式={result['lookup']}"
            ),
            "-" * 74,
            "Top-K 最近邻详情:",
            f"{'Rank':>4} | {'Sample ID':<10} | {'Row':>5} | {'类别 (中/英)':<24} | {'欧氏距离':>12}",
            "-" * 74,
        ]
    )

    for nb in result.get("neighbors", []):
        cls_text = f"{nb.get('label_zh', '?')} ({nb.get('label_en', '?')})"
        lines.append(
            f"{int(nb['rank']):>4} | {str(nb['sample_id']):<10} | "
            f"{int(nb['row_idx']):>5} | {cls_text:<22} | {float(nb['dist']):>12.6f}"
        )

    lines.extend(
        [
            "-" * 74,
            "各类别投票与距离和 (Tie-Break: 票数多优先 -> 距离和最小 -> label_id 最小):",
            f"{'ID':>2} | {'类别 (中/英)':<24} | {'票数':>6} | {'距离和':>14}",
            "-" * 74,
        ]
    )

    votes = result.get("votes", [])
    dist_sums = result.get("dist_sums", [])
    n_cls = max(len(CANONICAL_CLASSES), len(votes), len(dist_sums))
    for cid in range(n_cls):
        if cid < len(CANONICAL_CLASSES):
            cls_info = CANONICAL_CLASSES[cid]
            cls_label = f"{cls_info['zh']} ({cls_info['en']})"
        else:
            cls_label = f"Class {cid}"
        v_cnt = int(votes[cid]) if cid < len(votes) else 0
        d_sum = float(dist_sums[cid]) if cid < len(dist_sums) else 0.0
        lines.append(f"{cid:>2} | {cls_label:<22} | {v_cnt:>6} | {d_sum:>14.6f}")

    ops = result.get("ops")
    if isinstance(ops, Mapping):
        lines.extend(
            [
                "-" * 74,
                "C11 算法操作计数 (OpsCounter):",
                (
                    f"  dist_calcs={ops.get('dist_calcs', 0)} | "
                    f"comparisons={ops.get('comparisons', 0)} | "
                    f"swaps_or_moves={ops.get('swaps_or_moves', 0)} | "
                    f"extra_bytes={ops.get('extra_bytes', 0)} B"
                ),
            ]
        )

    lines.append("=" * 74)
    return "\n".join(lines)


def _save_json_file(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="demo_cli",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Cross-platform Python-to-C11 bridge & Anti-Leakage Tester for rose_engine.\n"
            "Default mode predicts a single image (18d traditional feature) or pre-extracted\n"
            "1-row RFEAT001 query binary (e.g., 512d ResNet18)."
        ),
        epilog=(
            "Examples:\n"
            "  # Single-image prediction (18-dim traditional feature):\n"
            "  python src_py/demo_cli.py --image sample.jpg --feat data/feat_trad_18.bin "
            "--meta data/samples_meta.csv --k 3 --backend heap --lookup hash\n\n"
            "  # Anti-leakage rename proof (copies to <tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg):\n"
            "  python src_py/demo_cli.py --image sample.jpg --feat data/feat_trad_18.bin "
            "--meta data/samples_meta.csv --anti-leak-test\n\n"
            "  # Passthrough C11 defense subcommands (all trailing args forwarded verbatim):\n"
            "  python src_py/demo_cli.py --run-subcommand test-ae --e-dist 1.5 --trace\n"
            "  python src_py/demo_cli.py --run-subcommand test-ds --verbose\n"
            "  python src_py/demo_cli.py --run-subcommand verify-equiv --feat f.bin --meta m.csv --k 3\n"
            "  python src_py/demo_cli.py --run-subcommand bench --feat f.bin --meta m.csv --k 3 --trials 3\n"
        ),
    )

    parser.add_argument(
        "--engine",
        type=Path,
        default=None,
        help="Path to compiled rose_engine executable (auto-discovered if omitted).",
    )
    parser.add_argument(
        "--run-subcommand",
        choices=PASSTHROUGH_SUBCOMMANDS,
        default=None,
        help=(
            "Passthrough mode: invoke rose_engine <subcommand> and forward all "
            "trailing arguments verbatim (ideal for test-ae / test-ds / verify-equiv / bench)."
        ),
    )

    src_group = parser.add_mutually_exclusive_group(required=False)
    src_group.add_argument(
        "--image",
        type=Path,
        default=None,
        help="Input leaf image path (extracts 18-dim traditional feature on the fly).",
    )
    src_group.add_argument(
        "--query-bin",
        type=Path,
        default=None,
        help="Pre-extracted 1-row RFEAT001 query .bin (e.g., for ResNet18 512d online demo).",
    )

    parser.add_argument(
        "--feat",
        type=Path,
        default=None,
        help="Reference feature library RFEAT001 .bin path.",
    )
    parser.add_argument(
        "--meta",
        type=Path,
        default=None,
        help="Reference samples_meta.csv path.",
    )
    parser.add_argument(
        "--norm-stats",
        type=Path,
        default=None,
        help="Optional train-fitted normalization stats (.json or .npz) for --image mode.",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=3,
        help="Number of nearest neighbors K (default: 3).",
    )
    parser.add_argument(
        "--backend",
        choices=("heap", "sort"),
        default="heap",
        help="KNN selection backend: heap (O(N log K)) or sort (O(N log N)). Default: heap.",
    )
    parser.add_argument(
        "--lookup",
        choices=("hash", "scan"),
        default="hash",
        help="Sample ID lookup backend: hash (O(1) avg) or scan (O(N)). Default: hash.",
    )
    parser.add_argument(
        "--anti-leak-test",
        action="store_true",
        help=(
            "Run built-in anti-leakage rename proof: copy --image into "
            "<tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg and assert exact JSON equality."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print raw UTF-8 JSON output instead of human-readable Chinese report.",
    )
    parser.add_argument(
        "--save-json",
        type=Path,
        default=None,
        help="Optional output path to save the predict-one JSON (feeds plots.py Fig 3).",
    )
    return parser


def _try_parse_passthrough(
    argv_list: list[str],
) -> tuple[str | None, str | None, list[str]] | None:
    """Detect ``--run-subcommand`` early so trailing flags pass through without collision."""
    idx = -1
    inline_subcmd: str | None = None
    for i, token in enumerate(argv_list):
        if token in ("-h", "--help"):
            return None
        if token == "--run-subcommand":
            idx = i
            break
        if token.startswith("--run-subcommand="):
            idx = i
            inline_subcmd = token.split("=", 1)[1]
            break

    if idx < 0:
        return None

    before = argv_list[:idx]
    if inline_subcmd is not None:
        subcmd = inline_subcmd
        after = argv_list[idx + 1 :]
    else:
        if idx + 1 >= len(argv_list):
            raise SystemExit("error: --run-subcommand requires a subcommand name")
        subcmd = argv_list[idx + 1]
        after = argv_list[idx + 2 :]

    if subcmd not in PASSTHROUGH_SUBCOMMANDS:
        allowed = ", ".join(PASSTHROUGH_SUBCOMMANDS)
        raise SystemExit(
            f"error: invalid --run-subcommand {subcmd!r} (choose from: {allowed})"
        )

    pre_parser = argparse.ArgumentParser(add_help=False)
    pre_parser.add_argument("--engine", type=str, default=None)
    pre_args, unknown_before = pre_parser.parse_known_args(before)
    if unknown_before:
        raise SystemExit(
            f"error: unexpected arguments before --run-subcommand: {' '.join(unknown_before)}"
        )

    if after and after[0] == "--":
        after = after[1:]

    return pre_args.engine, subcmd, after


def main(argv: Sequence[str] | None = None) -> int:
    _configure_utf8_stdio()
    argv_list = list(sys.argv[1:] if argv is None else argv)

    # 1. Handle --run-subcommand passthrough cleanly before predict-mode argparse
    passthrough = _try_parse_passthrough(argv_list)
    if passthrough is not None:
        engine_arg, subcmd, forward_args = passthrough
        assert subcmd is not None
        engine_path = discover_engine(engine_arg)
        proc = run_engine_command(engine_path, [subcmd, *forward_args])
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        return int(proc.returncode)

    # 2. Allow optional leading 'predict' submode token
    if argv_list and argv_list[0] == "predict":
        argv_list = argv_list[1:]

    parser = _build_arg_parser()
    args = parser.parse_args(argv_list)

    if args.image is None and args.query_bin is None:
        parser.error("Provide --image <path> or --query-bin <path> (or use --run-subcommand).")
    if args.feat is None or args.meta is None:
        parser.error("Predict mode requires both --feat <path> and --meta <path>.")
    if args.anti_leak_test and args.image is None:
        parser.error("--anti-leak-test requires --image <path> (cannot be combined with --query-bin).")

    engine_path = discover_engine(args.engine)

    if args.anti_leak_test:
        proof = run_anti_leakage_test(
            engine_path=engine_path,
            feat_path=args.feat,
            meta_path=args.meta,
            image_path=args.image,
            norm_stats_path=args.norm_stats,
            k=args.k,
            backend=args.backend,
            lookup=args.lookup,
        )
        result = proof["prediction"]
        if args.save_json is not None:
            _save_json_file(args.save_json, result)

        if args.json:
            print(json.dumps(proof, ensure_ascii=False, indent=2))
        else:
            print(format_prediction_report(result, source_desc=str(args.image)))
            print(
                "[PASS] 防路径/文件名泄露重命名测试通过 (Anti-Leakage Rename Test PASSED)\n"
                f"       原始路径 : {proof['original_path']}\n"
                f"       伪装路径 : <tmp>/{proof['adversarial_fake_path']}\n"
                f"       特征偏差 : L2_diff = {proof['feature_l2_diff']:.1f}\n"
                f"       校验结果 : pred_label={result['pred_label_zh']} ({result['pred_label_en']}), "
                f"votes={result['votes']}, Top-K neighbors 与全字段 JSON 100% 字节级一致！"
            )
            if args.save_json is not None:
                print(f"[OK] Saved predict-one JSON -> {args.save_json}")
        return 0

    result = predict_one_image(
        engine_path=engine_path,
        feat_path=args.feat,
        meta_path=args.meta,
        image_path=args.image,
        query_bin_path=args.query_bin,
        norm_stats_path=args.norm_stats,
        k=args.k,
        backend=args.backend,
        lookup=args.lookup,
    )

    if args.save_json is not None:
        _save_json_file(args.save_json, result)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        src_desc = str(args.image if args.image is not None else args.query_bin)
        print(format_prediction_report(result, source_desc=src_desc))
        if args.save_json is not None:
            print(f"[OK] Saved predict-one JSON -> {args.save_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
