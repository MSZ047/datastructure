#!/usr/bin/env python3
"""End-to-end integration test suite for CHY modules (Plan 3 v2.0).

Dual-runner compatible:
  - ``python3 tests/test_integration.py -v``
  - ``python3 -m unittest tests/test_integration.py -v``
  - ``python3 -m unittest discover -s tests -v``
  - ``pytest tests/test_integration.py -v``

Coverage:
  1. Compiled C11 ``rose_engine`` CLI subcommands & invalid argument exit codes.
  2. Traditional 18-dim feature invariants, single-vs-batch identity, RFEAT001
     binary framing, and train-fitted zero-variance-safe normalization.
  3. Anti-leakage rename proof (API + CLI) & ``demo_cli.py`` parameter switches.
  4. ``demo_samples/`` end-to-end pipeline (synthetic 5-class fixture + real
     ``artifacts/demo_samples/`` whenever present).
  5. ``plots.py`` CJK font check, 300 DPI 7-figure template preview smoke test,
     anti-fabrication guard on ``outputs/``, and Experiment-1 flip-case analyzer.
  6. ``assemble_report.py`` release gate, D10 ``--audit-docx`` blocker checks,
     and ``--audit-data`` exact mathematical reconciliation.

All temporary fixtures are strictly confined to ``tempfile.TemporaryDirectory``;
real ``outputs/`` and workspace root are never modified.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from docx import Document
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src_py import assemble_report, demo_cli, extract_trad, plots  # noqa: E402

CANONICAL_CLASSES: tuple[tuple[int, str, str], ...] = (
    (0, "Black Spot", "黑斑病"),
    (1, "Downy Mildew", "霜霉病"),
    (2, "Dry Leaf", "干叶"),
    (3, "Healthy Leaf", "健康叶"),
    (4, "Insect Hole", "虫孔"),
)
VALID_ZH_LABELS: frozenset[str] = frozenset(c[2] for c in CANONICAL_CLASSES)
IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp"})


# ---------------------------------------------------------------------------
# Shared Helpers & Deterministic Synthetic Fixtures
# ---------------------------------------------------------------------------


def discover_rose_engine() -> Path:
    """Locate compiled rose_engine preferring build-debug (ASan) -> build -> Windows builds."""
    candidates = (
        REPO_ROOT / "build-debug" / "rose_engine",
        REPO_ROOT / "build-asan" / "rose_engine",
        REPO_ROOT / "build" / "rose_engine",
        REPO_ROOT / "build" / "Release" / "rose_engine.exe",
        REPO_ROOT / "build" / "rose_engine.exe",
        REPO_ROOT / "build-win" / "rose_engine.exe",
    )
    for cand in candidates:
        if cand.is_file():
            if sys.platform.startswith("win") or os.access(cand, os.X_OK):
                return cand.resolve()
    return demo_cli.discover_engine(repo_root=REPO_ROOT)


def run_cmd(
    cmd: Sequence[str | Path],
    cwd: Path = REPO_ROOT,
    timeout: float = 120.0,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess without a shell and decode stdout/stderr as UTF-8."""
    return subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )


def make_synthetic_leaf_image(
    class_id: int,
    variant: int = 0,
    size: tuple[int, int] = (160, 140),
) -> Image.Image:
    """Create a deterministic synthetic RGB leaf image with distinct visual cues."""
    w, h = size
    shift = (variant % 5) * 4

    if class_id == 0:
        # Black Spot: green leaf with pronounced dark necrotic spots (luma < 0.20)
        img = Image.new("RGB", (w, h), (58, 132 + shift, 56))
        draw = ImageDraw.Draw(img)
        for i in range(6):
            cx = int(w * (0.20 + 0.12 * i))
            cy = int(h * (0.25 + 0.10 * ((i + variant) % 5)))
            r = max(8, min(w, h) // 10)
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(12, 10, 10))
        return img

    if class_id == 1:
        # Downy Mildew: pale greyish-yellow mottled leaf
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        yy, xx = np.mgrid[0:h, 0:w]
        patch = (((xx // 12) + (yy // 12) + variant) % 2 == 0)
        arr[:, :, 0] = np.where(patch, 185, 118 + shift)
        arr[:, :, 1] = np.where(patch, 192, 148 + shift)
        arr[:, :, 2] = np.where(patch, 165, 98)
        return Image.fromarray(arr, mode="RGB")

    if class_id == 2:
        # Dry Leaf: warm brown low-ExG wrinkled leaf
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        yy, xx = np.mgrid[0:h, 0:w]
        stripe = ((xx + yy + variant * 3) % 7) * 5
        arr[:, :, 0] = np.clip(162 + shift + stripe, 0, 255).astype(np.uint8)
        arr[:, :, 1] = np.clip(108 + (stripe // 2), 0, 255).astype(np.uint8)
        arr[:, :, 2] = np.clip(58 + (stripe // 3), 0, 255).astype(np.uint8)
        return Image.fromarray(arr, mode="RGB")

    if class_id == 3:
        # Healthy Leaf: vibrant green high-ExG smooth leaf
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        arr[:, :, 0] = 36 + shift
        arr[:, :, 1] = 202 - shift
        arr[:, :, 2] = 44 + shift
        return Image.fromarray(arr, mode="RGB")

    # Insect Hole: green leaf with sharp high-contrast bright holes
    img = Image.new("RGB", (w, h), (52, 155 + shift, 54))
    draw = ImageDraw.Draw(img)
    for i in range(4):
        cx = int(w * (0.22 + 0.18 * i))
        cy = int(h * (0.30 + 0.14 * ((i + variant) % 3)))
        r = max(7, min(w, h) // 11)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(245, 245, 245), outline=(25, 25, 25), width=2)
    return img


def build_synthetic_reference_fixture(tmp_dir: Path) -> dict[str, Any]:
    """Build a self-contained 20-sample (10 train / 5 val / 5 test) RFEAT001 + meta fixture."""
    img_root = tmp_dir / "dataset"
    img_root.mkdir(parents=True, exist_ok=True)

    meta_rows: list[dict[str, Any]] = []
    image_paths: list[Path] = []
    sample_idx = 0

    split_plan = ("train", "train", "val", "test")
    for cid, en_name, _zh_name in CANONICAL_CLASSES:
        cls_dir = img_root / en_name
        cls_dir.mkdir(parents=True, exist_ok=True)
        for v_idx, split in enumerate(split_plan):
            sid = f"R{sample_idx:05d}"
            ext = ".png" if (v_idx % 2 == 0) else ".jpg"
            img_path = cls_dir / f"{sid}{ext}"
            img = make_synthetic_leaf_image(cid, variant=v_idx, size=(128 + 16 * v_idx, 120 + 8 * v_idx))
            if ext == ".jpg":
                img.save(img_path, format="JPEG", quality=92)
            else:
                img.save(img_path, format="PNG")
            rel_path = f"{en_name}/{sid}{ext}"
            meta_rows.append(
                {
                    "sample_id": sid,
                    "rel_path": rel_path,
                    "label_id": cid,
                    "label_en": en_name,
                    "split": split,
                }
            )
            image_paths.append(img_path)
            sample_idx += 1

    meta_csv = tmp_dir / "samples_meta.csv"
    with meta_csv.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["sample_id", "rel_path", "label_id", "label_en", "split"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(meta_rows)

    feats = extract_trad.extract_trad_batch(image_paths)
    feat_bin = tmp_dir / "feat_trad_18.bin"
    extract_trad.write_rfeat_bin(feat_bin, feats)

    query_bin = tmp_dir / "query_18.bin"
    extract_trad.write_rfeat_bin(query_bin, feats[0])

    cm_csv = tmp_dir / "cm_fixture.csv"
    cm_csv.write_text(
        "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
        "Black Spot,10,1,0,0,1\n"
        "Downy Mildew,1,8,1,0,0\n"
        "Dry Leaf,0,1,13,1,0\n"
        "Healthy Leaf,0,0,1,13,0\n"
        "Insect Hole,1,0,0,0,8\n",
        encoding="utf-8",
    )

    return {
        "img_root": img_root,
        "meta_csv": meta_csv,
        "feat_bin": feat_bin,
        "query_bin": query_bin,
        "cm_csv": cm_csv,
        "image_paths": image_paths,
        "meta_rows": meta_rows,
        "feats": feats,
    }


def assert_predict_one_schema(testcase: unittest.TestCase, payload: dict[str, Any], expected_k: int) -> None:
    """Assert required predict-one JSON contract fields from docs/CONTRACTS_CHY.md §3."""
    for key in (
        "pred_label_id",
        "pred_label_en",
        "pred_label_zh",
        "k",
        "backend",
        "lookup",
        "votes",
        "dist_sums",
        "neighbors",
    ):
        testcase.assertIn(key, payload, f"Missing required key '{key}' in predict-one JSON")

    testcase.assertIn(payload["pred_label_id"], (0, 1, 2, 3, 4))
    testcase.assertIn(payload["pred_label_zh"], VALID_ZH_LABELS)
    testcase.assertEqual(payload["k"], expected_k)
    testcase.assertEqual(len(payload["votes"]), 5)
    testcase.assertEqual(len(payload["dist_sums"]), 5)
    testcase.assertEqual(sum(payload["votes"]), expected_k)
    testcase.assertEqual(len(payload["neighbors"]), expected_k)
    for idx, nb in enumerate(payload["neighbors"], start=1):
        testcase.assertEqual(nb["rank"], idx)
        testcase.assertIn(nb["label_zh"], VALID_ZH_LABELS)
        testcase.assertTrue(math.isfinite(float(nb["dist"])))


# ---------------------------------------------------------------------------
# Test 1: Compiled rose_engine CLI & Subcommands
# ---------------------------------------------------------------------------


class TestRoseEngineCLI(unittest.TestCase):
    """Test 1: Compiled C11 rose_engine subcommands and CLI argument validation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = discover_rose_engine()
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="rose_t1_")
        cls.tmp = Path(cls._tmpdir.name)
        cls.fx = build_synthetic_reference_fixture(cls.tmp)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_engine_help_and_version(self) -> None:
        self.assertTrue(self.engine.is_file(), f"rose_engine not found at {self.engine}")
        p_help = run_cmd([self.engine, "--help"])
        self.assertEqual(p_help.returncode, 0, p_help.stderr)
        self.assertIn("predict-one", p_help.stdout)
        self.assertIn("test-ae", p_help.stdout)

        p_ver = run_cmd([self.engine, "--version"])
        self.assertEqual(p_ver.returncode, 0, p_ver.stderr)
        self.assertIn("rose_engine", p_ver.stdout)

    def test_test_ae_default_and_defense_live_check(self) -> None:
        # Default --e-dist 2.0
        p_def = run_cmd([self.engine, "test-ae"])
        self.assertEqual(p_def.returncode, 0, f"test-ae failed: {p_def.stderr}")
        self.assertTrue(p_def.stdout.strip(), "test-ae produced empty stdout")
        parsed_def = json.loads(p_def.stdout)
        self.assertFalse(parsed_def.get("stub_mode", True), "test-ae must not be served by CHY dev/test stubs")
        self.assertEqual(parsed_def["k3"]["predicted_label"], 1,
                         "A-E K=3 must predict Downy Mildew (class 1)")
        self.assertEqual(parsed_def["k1"]["predicted_label"], 3,
                         "A-E K=1 must predict Healthy Leaf (class 3)")

        # Defense live-check: --e-dist 1.5 --trace
        p_live = run_cmd([self.engine, "test-ae", "--e-dist", "1.5", "--trace"])
        self.assertEqual(p_live.returncode, 0, f"test-ae --e-dist 1.5 --trace failed: {p_live.stderr}")
        self.assertTrue(p_live.stdout.strip(), "test-ae --trace produced empty stdout")
        if p_live.stdout.lstrip().startswith("{"):
            parsed = json.loads(p_live.stdout)
            self.assertAlmostEqual(float(parsed["e_dist"]), 1.5, places=5)
            self.assertTrue(parsed["trace"])
            self.assertFalse(parsed.get("stub_mode", True), "test-ae --trace must use the real heap/KNN path")
            self.assertEqual(parsed["k3"]["predicted_label"], 1,
                             "A-E E=1.5 K=3 must still predict Downy Mildew (class 1)")
            self.assertTrue(parsed.get("trace_steps"), "test-ae --trace must contain real trace steps")

    def test_test_ds_subcommand(self) -> None:
        s1_out = self.tmp / "s1_trace.json"
        s2_out = self.tmp / "s2_trace.json"
        p = run_cmd([self.engine, "test-ds", "--verbose", "--s1-log-out", s1_out, "--s2-log-out", s2_out])
        self.assertEqual(p.returncode, 0, f"test-ds failed: {p.stderr}")
        self.assertTrue(p.stdout.strip())

    def test_verify_equiv_subcommand(self) -> None:
        p = run_cmd(
            [
                self.engine,
                "verify-equiv",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--k",
                "3",
            ]
        )
        self.assertEqual(p.returncode, 0, f"verify-equiv failed: {p.stderr}")
        self.assertTrue(p.stdout.strip())
        parsed = json.loads(p.stdout)
        self.assertFalse(parsed.get("stub_mode", True), "verify-equiv must not be served by CHY dev/test stubs")
        self.assertTrue(parsed.get("equivalent"), "verify-equiv must report heap==sort equivalence")
        self.assertGreater(parsed.get("queries_checked", 0), 0)

    def test_select_k_non_ascii_out_path_keeps_utf8_json(self) -> None:
        """Chinese --out path: CSV must be written and stdout JSON must stay valid UTF-8."""
        out_path = self.tmp / "选择结果_中文.csv"
        proc = subprocess.run(
            [
                str(self.engine),
                "select-k",
                "--feat",
                str(self.fx["feat_bin"]),
                "--meta",
                str(self.fx["meta_csv"]),
                "--ks",
                "1,3,5",
                "--out",
                str(out_path),
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            check=False,
            timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        payload = json.loads(proc.stdout.decode("utf-8"))
        self.assertFalse(payload.get("stub_mode", True))
        self.assertTrue(out_path.is_file(), "non-ASCII --out path must still write the CSV")
        self.assertEqual(payload.get("out_csv"), str(out_path))

    def test_select_k_default_candidates_match_formal_adoption_set(self) -> None:
        """Default --ks must be the formal adoption candidates 3,5,7,9 (K=1 reference only)."""
        p = run_cmd(
            [
                self.engine,
                "select-k",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
            ]
        )
        self.assertEqual(p.returncode, 0, f"select-k default candidates failed: {p.stderr}")
        parsed = json.loads(p.stdout)
        self.assertEqual([s["k_requested"] for s in parsed["scores"]], [3, 5, 7, 9])

    def test_select_k_duplicate_candidates_marks_single_selected_row(self) -> None:
        """Repeated --ks values must not mark multiple CSV rows as selected."""
        out_path = self.tmp / "select_k_duplicate.csv"
        p = run_cmd(
            [
                self.engine,
                "select-k",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--ks",
                "3,3",
                "--out",
                out_path,
            ]
        )
        self.assertEqual(p.returncode, 0, f"select-k duplicate --ks failed: {p.stderr}")
        payload = json.loads(p.stdout)
        self.assertEqual(payload["best_k"], 3)
        self.assertEqual([s["k_requested"] for s in payload["scores"]], [3, 3])
        with out_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual([row["selected"] for row in rows], ["1", "0"],
                         "only the first tied candidate may be marked selected")

    def test_select_k_unwritable_out_path_has_no_success_json(self) -> None:
        """If --out cannot be opened, fail before printing a success-shaped JSON."""
        out_path = self.tmp / "missing_dir" / "select_k.csv"
        p = run_cmd(
            [
                self.engine,
                "select-k",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--ks",
                "1,3,5",
                "--out",
                out_path,
            ]
        )
        self.assertNotEqual(p.returncode, 0, "unwritable --out must fail")
        self.assertEqual(p.stdout.strip(), "", "no success JSON may be emitted before fopen")
        self.assertIn("cannot write", p.stderr)

    def test_remaining_subcommands_select_k_predict_batch_bench_dump_vec_graph_analyze(self) -> None:
        # select-k
        p_sk = run_cmd(
            [
                self.engine,
                "select-k",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--ks",
                "1,3,5",
                "--out",
                self.tmp / "select_k.csv",
            ]
        )
        self.assertEqual(p_sk.returncode, 0, f"select-k failed: {p_sk.stderr}")
        parsed_sk = json.loads(p_sk.stdout)
        self.assertFalse(parsed_sk.get("stub_mode", True), "select-k must not be served by CHY dev/test stubs")
        self.assertIn("scores", parsed_sk)
        self.assertTrue((self.tmp / "select_k.csv").is_file(), "select-k --out must write the CSV file")

        # predict-batch
        p_pb = run_cmd(
            [
                self.engine,
                "predict-batch",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--split",
                "test",
                "--k",
                "3",
                "--backend",
                "heap",
                "--lookup",
                "hash",
                "--out-pred",
                self.tmp / "pred_test.csv",
                "--out-cm",
                self.tmp / "cm_test.csv",
                "--out-err",
                self.tmp / "err_test.csv",
            ]
        )
        self.assertEqual(p_pb.returncode, 0, f"predict-batch failed: {p_pb.stderr}")

        # bench (strictly redirected to tmp_dir, never outputs/)
        p_bench = run_cmd(
            [
                self.engine,
                "bench",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--k",
                "3",
                "--trials",
                "1",
                "--out",
                self.tmp / "bench.json",
            ]
        )
        self.assertEqual(p_bench.returncode, 0, f"bench failed: {p_bench.stderr}")

        # dump-vec
        p_dump = run_cmd(
            [
                self.engine,
                "dump-vec",
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--sample-id",
                "R00000",
                "--lookup",
                "hash",
                "--head",
                "6",
            ]
        )
        self.assertEqual(p_dump.returncode, 0, f"dump-vec failed: {p_dump.stderr}")

        # graph-analyze
        p_graph = run_cmd(
            [
                self.engine,
                "graph-analyze",
                "--cm-csv",
                self.fx["cm_csv"],
                "--top-m",
                "5",
                "--out",
                self.tmp / "graph.json",
            ]
        )
        self.assertEqual(p_graph.returncode, 0, f"graph-analyze failed: {p_graph.stderr}")

    def test_invalid_cli_arguments_return_usage_error_2(self) -> None:
        invalid_cases = [
            (
                "k=0",
                [
                    self.engine,
                    "predict-one",
                    "--feat",
                    self.fx["feat_bin"],
                    "--meta",
                    self.fx["meta_csv"],
                    "--query",
                    self.fx["query_bin"],
                    "--k",
                    "0",
                ],
            ),
            (
                "backend=bogus",
                [
                    self.engine,
                    "predict-one",
                    "--feat",
                    self.fx["feat_bin"],
                    "--meta",
                    self.fx["meta_csv"],
                    "--query",
                    self.fx["query_bin"],
                    "--backend",
                    "bogus",
                ],
            ),
            (
                "lookup=bogus",
                [
                    self.engine,
                    "predict-one",
                    "--feat",
                    self.fx["feat_bin"],
                    "--meta",
                    self.fx["meta_csv"],
                    "--query",
                    self.fx["query_bin"],
                    "--lookup",
                    "bogus",
                ],
            ),
            ("e-dist=-1", [self.engine, "test-ae", "--e-dist", "-1"]),
            ("unknown-subcommand", [self.engine, "nonexistent-subcmd"]),
            ("no-arguments", [self.engine]),
        ]
        for label, cmd in invalid_cases:
            with self.subTest(case=label):
                proc = run_cmd(cmd)
                self.assertEqual(
                    proc.returncode,
                    2,
                    f"Expected exit code 2 for {label}, got {proc.returncode} (stderr={proc.stderr!r})",
                )


# ---------------------------------------------------------------------------
# Test 2: Traditional 18-dim Feature Invariants & Single vs Batch Consistency
# ---------------------------------------------------------------------------


class TestExtractTradFeatures(unittest.TestCase):
    """Test 2: 18-dim feature invariants, RFEAT001 framing, and normalization."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="rose_t2_")
        self.tmp = Path(self._tmpdir.name)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_single_vs_batch_consistency_across_sizes_and_formats(self) -> None:
        paths: list[Path] = []
        specs = [
            (0, 0, (128, 96), "PNG", ".png"),
            (1, 1, (256, 256), "JPEG", ".jpg"),
            (2, 2, (311, 187), "PNG", ".png"),
            (3, 3, (190, 240), "JPEG", ".jpg"),
            (4, 4, (80, 80), "PNG", ".png"),
        ]
        for idx, (cid, var, size, fmt, ext) in enumerate(specs):
            p = self.tmp / f"leaf_{idx}{ext}"
            img = make_synthetic_leaf_image(cid, variant=var, size=size)
            if fmt == "JPEG":
                img.save(p, format="JPEG", quality=90)
            else:
                # Also verify RGBA PNG decodes cleanly to RGB
                if idx == 0:
                    img.convert("RGBA").save(p, format="PNG")
                else:
                    img.save(p, format="PNG")
            paths.append(p)

        batch_mat = extract_trad.extract_trad_batch(paths)
        self.assertEqual(batch_mat.shape, (len(paths), 18))
        self.assertEqual(batch_mat.dtype, np.float32)
        self.assertTrue(np.all(np.isfinite(batch_mat)))

        for i, p in enumerate(paths):
            single_vec = extract_trad.extract_trad_single(p)
            self.assertEqual(single_vec.shape, (18,))
            self.assertEqual(single_vec.dtype, np.float32)
            self.assertTrue(np.all(np.isfinite(single_vec)))
            max_diff = float(np.max(np.abs(single_vec - batch_mat[i])))
            self.assertLess(max_diff, 1e-5)
            self.assertEqual(max_diff, 0.0)

    def test_semantic_feature_sanity(self) -> None:
        idx_map = {name: i for i, name in enumerate(extract_trad.TRAD_FEATURE_NAMES)}

        # Healthy green vs dry brown -> exg_mean
        healthy_rgb = np.full((256, 256, 3), (35, 210, 40), dtype=np.uint8)
        dry_brown_rgb = np.full((256, 256, 3), (175, 115, 60), dtype=np.uint8)
        f_healthy = extract_trad.extract_trad_from_rgb_array(healthy_rgb)
        f_dry = extract_trad.extract_trad_from_rgb_array(dry_brown_rgb)
        self.assertGreater(f_healthy[idx_map["exg_mean"]], f_dry[idx_map["exg_mean"]])
        self.assertGreater(f_healthy[idx_map["exg_mean"]], 0.5)

        # Dark spotted vs bright green -> dark_pixel_ratio
        spotted_rgb = healthy_rgb.copy()
        spotted_rgb[40:200, 40:200, :] = (10, 12, 10)
        f_spotted = extract_trad.extract_trad_from_rgb_array(spotted_rgb)
        self.assertGreater(f_spotted[idx_map["dark_pixel_ratio"]], f_healthy[idx_map["dark_pixel_ratio"]])
        self.assertGreater(f_spotted[idx_map["dark_pixel_ratio"]], 0.30)

        # High-frequency checkerboard vs flat image -> sobel_mag_mean & edge_density & laplacian_var
        flat_rgb = np.full((256, 256, 3), (120, 140, 120), dtype=np.uint8)
        yy, xx = np.mgrid[0:256, 0:256]
        checker = ((xx // 4 + yy // 4) % 2 == 0)
        checker_rgb = np.where(checker[:, :, None], 235, 20).astype(np.uint8)
        checker_rgb = np.repeat(checker_rgb, 3, axis=2)

        f_flat = extract_trad.extract_trad_from_rgb_array(flat_rgb)
        f_checker = extract_trad.extract_trad_from_rgb_array(checker_rgb)
        self.assertGreater(f_checker[idx_map["sobel_mag_mean"]], f_flat[idx_map["sobel_mag_mean"]])
        self.assertGreater(f_checker[idx_map["edge_density"]], f_flat[idx_map["edge_density"]])
        self.assertGreater(f_checker[idx_map["laplacian_var"]], f_flat[idx_map["laplacian_var"]])
        self.assertAlmostEqual(float(f_flat[idx_map["sobel_mag_mean"]]), 0.0, places=6)

    def test_rfeat001_header_and_lossless_roundtrip(self) -> None:
        rng = np.random.default_rng(42)
        mat = rng.normal(loc=0.25, scale=0.75, size=(7, 18)).astype(np.float32)
        bin_path = self.tmp / "roundtrip.bin"

        extract_trad.write_rfeat_bin(bin_path, mat)
        raw = bin_path.read_bytes()
        self.assertEqual(len(raw), 24 + 7 * 18 * 4)

        magic, version, n_samples, dim, dtype_code = struct.unpack("<8sIIII", raw[:24])
        self.assertEqual(magic, b"RFEAT001")
        self.assertEqual(version, 1)
        self.assertEqual(n_samples, 7)
        self.assertEqual(dim, 18)
        self.assertEqual(dtype_code, 1)

        loaded = extract_trad.read_rfeat_bin(bin_path)
        self.assertEqual(loaded.dtype, np.float32)
        self.assertEqual(loaded.shape, (7, 18))
        self.assertTrue(np.array_equal(loaded, mat))

    def test_train_fitted_normalization_handles_zero_variance(self) -> None:
        mean = [float(i) * 0.1 for i in range(18)]
        std = [0.5] * 18
        std[0] = 0.0       # exact zero variance
        std[5] = 1e-15     # sub-eps near-zero variance
        std[17] = 0.0

        stats_json = self.tmp / "norm_stats.json"
        stats_json.write_text(
            json.dumps({"dim": 18, "mean": mean, "std": std, "eps": 1e-12}),
            encoding="utf-8",
        )
        loaded_stats = extract_trad.load_norm_stats(stats_json)
        self.assertEqual(loaded_stats["dim"], 18)

        vec = np.linspace(0.05, 0.95, 18, dtype=np.float32)
        norm_1d = extract_trad.apply_normalization(
            vec, loaded_stats["mean"], loaded_stats["std"], loaded_stats["eps"]
        )
        self.assertEqual(norm_1d.shape, (18,))
        self.assertEqual(norm_1d.dtype, np.float32)
        self.assertTrue(np.all(np.isfinite(norm_1d)))
        self.assertEqual(float(norm_1d[0]), 0.0)
        self.assertEqual(float(norm_1d[5]), 0.0)
        self.assertEqual(float(norm_1d[17]), 0.0)
        self.assertAlmostEqual(float(norm_1d[1]), (float(vec[1]) - mean[1]) / std[1], places=5)

        # Also verify integration through extract_trad_single
        img_path = self.tmp / "norm_img.png"
        make_synthetic_leaf_image(0, variant=1).save(img_path, format="PNG")
        norm_feat = extract_trad.extract_trad_single(img_path, norm_stats=loaded_stats)
        self.assertEqual(norm_feat.shape, (18,))
        self.assertTrue(np.all(np.isfinite(norm_feat)))
        self.assertEqual(float(norm_feat[0]), 0.0)
        self.assertEqual(float(norm_feat[5]), 0.0)
        self.assertEqual(float(norm_feat[17]), 0.0)


# ---------------------------------------------------------------------------
# Test 3: Anti-Leakage Rename Test & demo_cli.py Parameter Switches
# ---------------------------------------------------------------------------


class TestAntiLeakageAndDemoCLI(unittest.TestCase):
    """Test 3: Anti-leakage rename proof (CRITICAL RED LINE) and CLI switches."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = discover_rose_engine()
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="rose_t3_")
        cls.tmp = Path(cls._tmpdir.name)
        cls.fx = build_synthetic_reference_fixture(cls.tmp)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_anti_leakage_rename_api_and_cli_identical_json(self) -> None:
        # Use a Black Spot PNG image copied to <tmp>/Healthy Leaf/0_fake_HealthyLeaf.jpg
        src_img = self.fx["image_paths"][0]

        # 1. Direct API test via demo_cli.run_anti_leakage_test
        proof = demo_cli.run_anti_leakage_test(
            engine_path=self.engine,
            feat_path=self.fx["feat_bin"],
            meta_path=self.fx["meta_csv"],
            image_path=src_img,
            k=3,
            backend="heap",
            lookup="hash",
        )
        self.assertTrue(proof["passed"])
        self.assertIn("0_fake_HealthyLeaf.jpg", proof["adversarial_fake_path"])
        assert_predict_one_schema(self, proof["prediction"], expected_k=3)

        # 2. Explicit independent rename copy check asserting field-by-field 100% identity
        fake_dir = self.tmp / "fake_folder" / "Healthy Leaf"
        fake_dir.mkdir(parents=True, exist_ok=True)
        fake_img = fake_dir / "0_fake_HealthyLeaf.jpg"
        shutil.copy2(src_img, fake_img)

        res_orig = demo_cli.predict_one_image(
            engine_path=self.engine,
            feat_path=self.fx["feat_bin"],
            meta_path=self.fx["meta_csv"],
            image_path=src_img,
            k=3,
            backend="heap",
            lookup="hash",
        )
        res_fake = demo_cli.predict_one_image(
            engine_path=self.engine,
            feat_path=self.fx["feat_bin"],
            meta_path=self.fx["meta_csv"],
            image_path=fake_img,
            k=3,
            backend="heap",
            lookup="hash",
        )
        for field in ("pred_label_id", "pred_label_zh", "votes", "dist_sums", "neighbors"):
            self.assertEqual(res_orig[field], res_fake[field], f"Mismatch on field '{field}'")
        self.assertEqual(res_orig, res_fake)

        # 3. Subprocess CLI invocation: python3 -m src_py.demo_cli ... --anti-leak-test --json
        proc = run_cmd(
            [
                sys.executable,
                "-m",
                "src_py.demo_cli",
                "--engine",
                self.engine,
                "--image",
                src_img,
                "--feat",
                self.fx["feat_bin"],
                "--meta",
                self.fx["meta_csv"],
                "--k",
                "3",
                "--anti-leak-test",
                "--json",
            ]
        )
        self.assertEqual(proc.returncode, 0, f"demo_cli --anti-leak-test failed:\n{proc.stderr}")
        cli_payload = json.loads(proc.stdout)
        self.assertTrue(cli_payload["passed"])
        self.assertEqual(cli_payload["prediction"], res_orig)

    def test_demo_cli_switches_k_backend_and_lookup(self) -> None:
        src_img = self.fx["image_paths"][1]

        # Switch --k (1 vs 3 vs 5)
        for k_val in (1, 3, 5):
            with self.subTest(k=k_val):
                proc = run_cmd(
                    [
                        sys.executable,
                        "-m",
                        "src_py.demo_cli",
                        "--engine",
                        self.engine,
                        "--image",
                        src_img,
                        "--feat",
                        self.fx["feat_bin"],
                        "--meta",
                        self.fx["meta_csv"],
                        "--k",
                        str(k_val),
                        "--json",
                    ]
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                parsed = json.loads(proc.stdout)
                assert_predict_one_schema(self, parsed, expected_k=k_val)

        # Switch --backend heap vs sort
        res_heap = demo_cli.predict_one_image(
            engine_path=self.engine,
            feat_path=self.fx["feat_bin"],
            meta_path=self.fx["meta_csv"],
            image_path=src_img,
            k=3,
            backend="heap",
            lookup="hash",
        )
        res_sort = demo_cli.predict_one_image(
            engine_path=self.engine,
            feat_path=self.fx["feat_bin"],
            meta_path=self.fx["meta_csv"],
            image_path=src_img,
            k=3,
            backend="sort",
            lookup="hash",
        )
        self.assertEqual(res_heap["backend"], "heap")
        self.assertEqual(res_sort["backend"], "sort")
        self.assertEqual(res_heap["pred_label_id"], res_sort["pred_label_id"])
        self.assertEqual(res_heap["pred_label_zh"], res_sort["pred_label_zh"])
        self.assertEqual(res_heap["votes"], res_sort["votes"])
        self.assertEqual(res_heap["neighbors"], res_sort["neighbors"])

        # Switch --lookup hash vs scan
        res_scan = demo_cli.predict_one_image(
            engine_path=self.engine,
            feat_path=self.fx["feat_bin"],
            meta_path=self.fx["meta_csv"],
            image_path=src_img,
            k=3,
            backend="heap",
            lookup="scan",
        )
        self.assertEqual(res_heap["lookup"], "hash")
        self.assertEqual(res_scan["lookup"], "scan")
        self.assertEqual(res_heap["pred_label_id"], res_scan["pred_label_id"])
        self.assertEqual(res_heap["pred_label_zh"], res_scan["pred_label_zh"])
        self.assertEqual(res_heap["votes"], res_scan["votes"])
        self.assertEqual(res_heap["neighbors"], res_scan["neighbors"])


# ---------------------------------------------------------------------------
# Test 4: demo_samples/ End-to-End Run
# ---------------------------------------------------------------------------


class TestDemoSamplesEndToEnd(unittest.TestCase):
    """Test 4: End-to-end demo_samples run (synthetic 5-class + real if present)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = discover_rose_engine()
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="rose_t4_")
        cls.tmp = Path(cls._tmpdir.name)
        cls.fx = build_synthetic_reference_fixture(cls.tmp)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_synthetic_five_class_demo_samples_pipeline(self) -> None:
        demo_dir = self.tmp / "demo_samples"
        demo_dir.mkdir(parents=True, exist_ok=True)
        saved_json_dir = self.tmp / "demo_json"

        sample_files: list[Path] = []
        for cid, en_name, _zh_name in CANONICAL_CLASSES:
            slug = en_name.replace(" ", "_")
            dst = demo_dir / f"demo_{cid}_{slug}.png"
            make_synthetic_leaf_image(cid, variant=2, size=(200, 180)).save(dst, format="PNG")
            sample_files.append(dst)

        for img_path in sample_files:
            with self.subTest(sample=img_path.name):
                out_json = saved_json_dir / f"{img_path.stem}.json"
                proc = run_cmd(
                    [
                        sys.executable,
                        "-m",
                        "src_py.demo_cli",
                        "--engine",
                        self.engine,
                        "--image",
                        img_path,
                        "--feat",
                        self.fx["feat_bin"],
                        "--meta",
                        self.fx["meta_csv"],
                        "--k",
                        "3",
                        "--save-json",
                        out_json,
                        "--json",
                    ]
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                parsed = json.loads(proc.stdout)
                assert_predict_one_schema(self, parsed, expected_k=3)
                self.assertTrue(out_json.is_file())
                saved = json.loads(out_json.read_text(encoding="utf-8"))
                self.assertEqual(saved, parsed)

    def test_real_artifacts_demo_samples_when_available(self) -> None:
        real_demo_dir = REPO_ROOT / "artifacts" / "demo_samples"
        if not real_demo_dir.is_dir():
            return

        real_images = sorted(
            p for p in real_demo_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        )
        if not real_images:
            return

        # Use real reference library under artifacts/ if present, else fallback to synthetic fixture
        real_feat = REPO_ROOT / "artifacts" / "features_trad_18.bin"
        real_meta = REPO_ROOT / "artifacts" / "samples_meta.csv"
        real_norm = REPO_ROOT / "artifacts" / "norm_stats_trad_18.json"
        using_real_lib = real_feat.is_file() and real_meta.is_file()
        feat_to_use = real_feat if using_real_lib else self.fx["feat_bin"]
        meta_to_use = real_meta if using_real_lib else self.fx["meta_csv"]
        norm_to_use = real_norm if (using_real_lib and real_norm.is_file()) else None

        for img_path in real_images:
            with self.subTest(real_demo_sample=str(img_path.relative_to(real_demo_dir))):
                res = demo_cli.predict_one_image(
                    engine_path=self.engine,
                    feat_path=feat_to_use,
                    meta_path=meta_to_use,
                    image_path=img_path,
                    norm_stats_path=norm_to_use,
                    k=3,
                    backend="heap",
                    lookup="hash",
                )
                assert_predict_one_schema(self, res, expected_k=3)
                if using_real_lib:
                    self.assertFalse(res.get("stub_mode", True), "Real production rose_engine must report stub_mode=false")
                    self.assertEqual(res["ops"]["dist_calcs"], 1720)

    def test_real_production_engine_anti_leakage_and_trace_plots(self) -> None:
        """D4-D5 real-engine verification: real trad-18d anti-leakage + real S1/S2 trace plotting."""
        real_demo_dir = REPO_ROOT / "artifacts" / "demo_samples"
        real_feat = REPO_ROOT / "artifacts" / "features_trad_18.bin"
        real_meta = REPO_ROOT / "artifacts" / "samples_meta.csv"
        real_norm = REPO_ROOT / "artifacts" / "norm_stats_trad_18.json"
        if not (real_demo_dir.is_dir() and real_feat.is_file() and real_meta.is_file() and real_norm.is_file()):
            return

        real_images = sorted(
            p for p in real_demo_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        )
        self.assertGreater(len(real_images), 0)
        sample_img = real_images[0]

        # 1. Anti-leakage rename check on real production rose_engine + real 2,458-sample trad-18d library
        proof = demo_cli.run_anti_leakage_test(
            engine_path=self.engine,
            feat_path=real_feat,
            meta_path=real_meta,
            image_path=sample_img,
            norm_stats_path=real_norm,
            k=3,
            backend="heap",
            lookup="hash",
        )
        self.assertTrue(proof["passed"])
        self.assertEqual(proof["feature_l2_diff"], 0.0)
        pred = proof["prediction"]
        assert_predict_one_schema(self, pred, expected_k=3)
        self.assertFalse(pred.get("stub_mode", True))
        self.assertEqual(pred["ops"]["dist_calcs"], 1720)

        # 2. Verify heap vs sort exact equivalence on the same real sample
        pred_sort = demo_cli.predict_one_image(
            engine_path=self.engine,
            feat_path=real_feat,
            meta_path=real_meta,
            image_path=sample_img,
            norm_stats_path=real_norm,
            k=3,
            backend="sort",
            lookup="hash",
        )
        self.assertFalse(pred_sort.get("stub_mode", True))
        self.assertEqual(pred["pred_label_id"], pred_sort["pred_label_id"])
        self.assertEqual(pred["votes"], pred_sort["votes"])
        self.assertEqual(pred["neighbors"], pred_sort["neighbors"])

        # 3. Real test-ds S1/S2 trace export -> plots.py 300 DPI rendering check
        s1_json = self.tmp / "real_s1_trace.json"
        s2_json = self.tmp / "real_s2_trace.json"
        proc_ds = run_cmd([self.engine, "test-ds", "--s1-log-out", s1_json, "--s2-log-out", s2_json])
        self.assertEqual(proc_ds.returncode, 0, proc_ds.stderr)
        self.assertTrue(s1_json.is_file() and s2_json.is_file())

        s1_png = plots.plot_figS1_hash_collision(s1_json, self.tmp / "real_figS1.png")
        s2_png = plots.plot_figS2_maxheap_siftdown(s2_json, self.tmp / "real_figS2.png")
        for png_path in (s1_png, s2_png):
            self.assertTrue(png_path.is_file())
            with Image.open(png_path) as im:
                im.load()
                dpi = im.info.get("dpi")
                self.assertIsNotNone(dpi)
                self.assertGreaterEqual(dpi[0], 299.0)


# ---------------------------------------------------------------------------
# Test 5: plots.py 300 DPI Smoke & Flip-Case Test
# ---------------------------------------------------------------------------


class TestPlotsSmokeAndFlipCases(unittest.TestCase):
    """Test 5: CJK font config, 300 DPI 7-figure template preview, anti-fabrication, flip cases."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="rose_t5_")
        self.tmp = Path(self._tmpdir.name)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_active_zh_font_is_real_cjk_font(self) -> None:
        font = plots.get_active_zh_font()
        self.assertTrue(bool(font), "Active Chinese font must be non-empty")
        self.assertNotEqual(
            font,
            "DejaVu Sans",
            f"Expected a real CJK font, got fallback {font!r}",
        )

    def test_render_templates_preview_all_7_pngs_300dpi(self) -> None:
        preview_dir = self.tmp / "preview_plots"
        proc = run_cmd(
            [
                sys.executable,
                str(REPO_ROOT / "src_py" / "plots.py"),
                "--render-templates-preview",
                "--out-dir",
                preview_dir,
            ]
        )
        self.assertEqual(proc.returncode, 0, f"plots.py --render-templates-preview failed:\n{proc.stderr}")

        expected_files = (
            "fig1_system_architecture.png",
            "figA1_knn_heap_flowchart.png",
            "figS1_hash_collision.png",
            "figS2_maxheap_siftdown.png",
            "fig2_bench_comparison.png",
            "fig3_single_predict_demo.png",
            "cm_dual_comparison.png",
        )
        for fname in expected_files:
            fpath = preview_dir / fname
            with self.subTest(figure=fname):
                self.assertTrue(fpath.is_file(), f"Missing generated preview figure: {fpath}")
                self.assertGreater(fpath.stat().st_size, 10_000, f"Suspiciously small PNG: {fpath}")
                with Image.open(fpath) as im:
                    im.load()
                    w, h = im.size
                    self.assertGreaterEqual(w, 800, f"Width too small for 300 DPI figure: {w}")
                    self.assertGreaterEqual(h, 500, f"Height too small for 300 DPI figure: {h}")
                    dpi = im.info.get("dpi")
                    self.assertIsNotNone(dpi, f"Missing DPI metadata in {fname}")
                    self.assertGreaterEqual(float(dpi[0]), 299.0, f"X DPI < 299 in {fname}: {dpi}")
                    self.assertGreaterEqual(float(dpi[1]), 299.0, f"Y DPI < 299 in {fname}: {dpi}")

    def test_refuses_template_preview_into_outputs_directory(self) -> None:
        for forbidden in (self.tmp / "outputs", self.tmp / "outputs" / "figures"):
            with self.subTest(target=str(forbidden)):
                with self.assertRaises(ValueError):
                    plots.render_templates_preview(forbidden)

    def test_find_flip_cases_all_four_categories(self) -> None:
        pred_trad = self.tmp / "pred_trad.csv"
        pred_deep = self.tmp / "pred_deep.csv"
        out_csv = self.tmp / "flip_cases.csv"

        pred_trad.write_text(
            "sample_id,true_label_id,pred_label_id,top1_neighbor_id,top1_dist,rel_path\n"
            "R00001,0,1,R00101,0.42,Black Spot/R00001.jpg\n"   # trad wrong -> deep right
            "R00002,2,4,R00102,0.55,Dry Leaf/R00002.jpg\n"     # trad wrong -> deep right
            "R00003,1,1,R00103,0.31,Downy Mildew/R00003.jpg\n" # trad right -> deep wrong
            "R00004,3,3,R00104,0.19,Healthy Leaf/R00004.jpg\n" # both right
            "R00005,4,4,R00105,0.22,Insect Hole/R00005.jpg\n"  # both right
            "R00006,0,2,R00106,0.77,Black Spot/R00006.jpg\n",  # both wrong
            encoding="utf-8",
        )
        pred_deep.write_text(
            "sample_id,true_label_id,pred_label_id,top1_neighbor_id,top1_dist,rel_path\n"
            "R00001,0,0,R00201,0.12,Black Spot/R00001.jpg\n"
            "R00002,2,2,R00202,0.15,Dry Leaf/R00002.jpg\n"
            "R00003,1,2,R00203,0.48,Downy Mildew/R00003.jpg\n"
            "R00004,3,3,R00204,0.09,Healthy Leaf/R00004.jpg\n"
            "R00005,4,4,R00205,0.11,Insect Hole/R00005.jpg\n"
            "R00006,0,4,R00206,0.65,Black Spot/R00006.jpg\n",
            encoding="utf-8",
        )

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            summary = plots.find_flip_cases(pred_trad, pred_deep, out_csv)

        self.assertEqual(summary["total"], 6)
        self.assertEqual(summary["trad_wrong_deep_right"], 2)
        self.assertEqual(summary["trad_right_deep_wrong"], 1)
        self.assertEqual(summary["both_right"], 2)
        self.assertEqual(summary["both_wrong"], 1)
        self.assertEqual(summary["net_flip_gain"], 1)
        self.assertAlmostEqual(summary["trad_accuracy"], 3.0 / 6.0, places=9)
        self.assertAlmostEqual(summary["deep_accuracy"], 4.0 / 6.0, places=9)

        with out_csv.open("r", encoding="utf-8", newline="") as fh:
            rows = {r["sample_id"]: r for r in csv.DictReader(fh)}
        self.assertEqual(rows["R00001"]["category"], "trad_wrong_deep_right")
        self.assertEqual(rows["R00002"]["category"], "trad_wrong_deep_right")
        self.assertEqual(rows["R00003"]["category"], "trad_right_deep_wrong")
        self.assertEqual(rows["R00004"]["category"], "both_right")
        self.assertEqual(rows["R00005"]["category"], "both_right")
        self.assertEqual(rows["R00006"]["category"], "both_wrong")


# ---------------------------------------------------------------------------
# Test 6: assemble_report.py D10 Audit & Data Reconciliation Test
# ---------------------------------------------------------------------------


class TestAssembleReportAuditAndGate(unittest.TestCase):
    """Test 6: Release gate, --audit-docx blockers, and --audit-data reconciliation."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="rose_t6_")
        self.tmp = Path(self._tmpdir.name)
        self.config_path = REPO_ROOT / "configs" / "default.json"

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_release_gate_blocks_when_real_outputs_missing(self) -> None:
        empty_outputs = self.tmp / "empty_outputs"
        empty_outputs.mkdir()
        out_docx = self.tmp / "should_not_exist.docx"

        err_buf = io.StringIO()
        out_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = assemble_report.main(
                [
                    "--drafts-dir",
                    str(REPO_ROOT / "docs" / "report_drafts"),
                    "--logs-dir",
                    str(REPO_ROOT / "docs" / "process_logs"),
                    "--outputs-dir",
                    str(empty_outputs),
                    "--figures-dir",
                    str(empty_outputs / "figures"),
                    "--config",
                    str(self.config_path),
                    "--out",
                    str(out_docx),
                ]
            )
        self.assertNotEqual(rc, 0, "Release gate must refuse assembly when real outputs/ are missing")
        self.assertFalse(out_docx.exists(), "Blocked release build must not create output .docx")
        self.assertIn("RELEASE GATE BLOCKED", err_buf.getvalue())

    def test_audit_docx_blocks_forbidden_markers_and_passes_clean_doc(self) -> None:
        # 1. Forbidden 〔提示语〕 in paragraph
        doc_hint = Document()
        doc_hint.add_heading("1.1 摘要", level=1)
        doc_hint.add_paragraph("此处残留模板〔提示语〕，不可通过 D10 审计。")
        p_hint = self.tmp / "bad_hint.docx"
        doc_hint.save(str(p_hint))

        # 2. Forbidden 方案一专页 inside a table cell
        doc_plan1 = Document()
        tbl = doc_plan1.add_table(rows=1, cols=2)
        tbl.rows[0].cells[0].text = "章节"
        tbl.rows[0].cells[1].text = "方案一专页模板残留"
        p_plan1 = self.tmp / "bad_plan1.docx"
        doc_plan1.save(str(p_plan1))

        # 3. Forbidden {{BIND:...}} token in header & body
        doc_bind = Document()
        doc_bind.sections[0].header.paragraphs[0].text = "实验准确率 {{BIND:deep_accuracy_pct}}"
        doc_bind.add_paragraph("正文正常。")
        p_bind = self.tmp / "bad_bind.docx"
        doc_bind.save(str(p_bind))

        # 4. Clean release-ready .docx
        doc_clean = Document()
        doc_clean.sections[0].header.paragraphs[0].text = "玫瑰叶片病害检测系统实验报告（方案三 v2.0）"
        doc_clean.add_heading("1.1 摘要", level=1)
        doc_clean.add_paragraph("本系统基于纯 C11 最大堆 KNN 与链地址哈希表实现高效病害检测。")
        clean_tbl = doc_clean.add_table(rows=2, cols=2)
        clean_tbl.rows[0].cells[0].text = "特征方案"
        clean_tbl.rows[0].cells[1].text = "测试集准确率"
        clean_tbl.rows[1].cells[0].text = "ResNet18 512 维"
        clean_tbl.rows[1].cells[1].text = "90.00%"
        p_clean = self.tmp / "clean.docx"
        doc_clean.save(str(p_clean))

        for label, bad_path in (
            ("prompt_marker", p_hint),
            ("plan1_page", p_plan1),
            ("unbound_bind_token", p_bind),
        ):
            with self.subTest(bad_docx=label):
                out_buf, err_buf = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                    rc = assemble_report.main(["--audit-docx", str(bad_path)])
                self.assertNotEqual(rc, 0, f"--audit-docx unexpectedly passed on {label}")
                self.assertIn("AUDIT FAIL", err_buf.getvalue())

        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc_clean = assemble_report.main(["--audit-docx", str(p_clean)])
        self.assertEqual(rc_clean, 0, f"--audit-docx failed on clean docx:\n{err_buf.getvalue()}")
        self.assertIn("AUDIT PASS", out_buf.getvalue())

    def test_audit_data_reconciliation_passes_and_catches_plus_one_corruption(self) -> None:
        out_dir = self.tmp / "verified_outputs"
        out_dir.mkdir()

        # Per-class test counts: [12, 10, 15, 14, 9] -> total = 60
        test_counts = [12, 10, 15, 14, 9]
        meta_csv = self.tmp / "samples_meta.csv"
        with meta_csv.open("w", encoding="utf-8", newline="\n") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(["sample_id", "rel_path", "label_id", "label_en", "split"])
            sid = 0
            # Include train/val rows as well to ensure only split=='test' is counted
            for cid, en_name, _ in CANONICAL_CLASSES:
                writer.writerow([f"R{sid:05d}", f"{en_name}/tr_{cid}.jpg", cid, en_name, "train"])
                sid += 1
                writer.writerow([f"R{sid:05d}", f"{en_name}/va_{cid}.jpg", cid, en_name, "val"])
                sid += 1
                for k in range(test_counts[cid]):
                    writer.writerow([f"R{sid:05d}", f"{en_name}/te_{cid}_{k}.jpg", cid, en_name, "test"])
                    sid += 1

        cm_trad_csv = out_dir / "cm_trad.csv"
        cm_trad_csv.write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,8,1,1,1,1\n"       # sum = 12
            "Downy Mildew,1,7,1,1,0\n"     # sum = 10
            "Dry Leaf,1,1,11,1,1\n"        # sum = 15
            "Healthy Leaf,0,1,1,11,1\n"    # sum = 14
            "Insect Hole,1,0,1,1,6\n",     # sum = 9  -> correct = 43 / 60
            encoding="utf-8",
        )
        cm_deep_csv = out_dir / "cm_deep.csv"
        cm_deep_csv.write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,11,0,0,0,1\n"      # sum = 12
            "Downy Mildew,0,9,1,0,0\n"     # sum = 10
            "Dry Leaf,0,1,14,0,0\n"        # sum = 15
            "Healthy Leaf,0,0,1,13,0\n"    # sum = 14
            "Insect Hole,1,0,0,0,8\n",     # sum = 9  -> correct = 55 / 60
            encoding="utf-8",
        )
        bench_json = out_dir / "bench.json"
        bench_json.write_text(
            json.dumps(
                {
                    "k": 3,
                    "trials": 3,
                    "n_train": 5,
                    "n_test": 60,
                    "dim": 512,
                    "knn": {
                        "sort": {"median_ms": 10.5, "trials_ms": [10.1, 10.5, 10.9], "comparisons": 1000, "dist_calcs": 300, "extra_bytes": 4000},
                        "heap": {"median_ms": 2.1, "trials_ms": [2.0, 2.1, 2.2], "comparisons": 200, "dist_calcs": 300, "extra_bytes": 120},
                    },
                    "lookup": {
                        "scan": {"median_ms": 0.50, "trials_ms": [0.48, 0.50, 0.52], "comparisons": 500, "extra_bytes": 0, "build_ms": 0.0},
                        "hash": {"median_ms": 0.05, "trials_ms": [0.04, 0.05, 0.06], "comparisons": 15, "extra_bytes": 2048, "build_ms": 0.02},
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        # 1. Clean data reconciliation must PASS (exit code 0)
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc_pass = assemble_report.main(
                [
                    "--audit-data",
                    "--outputs-dir",
                    str(out_dir),
                    "--meta",
                    str(meta_csv),
                    "--config",
                    str(self.config_path),
                ]
            )
        self.assertEqual(rc_pass, 0, f"--audit-data failed on valid data:\n{err_buf.getvalue()}")
        self.assertIn("AUDIT PASS", out_buf.getvalue())

        # Verify exact correct/total == accuracy reconciliation API
        verified_ok = assemble_report.load_and_verify_outputs(
            outputs_dir=out_dir,
            expected_test_counts=test_counts,
            config_path=self.config_path,
            reported_accuracies={"trad": 43.0 / 60.0, "deep": 55.0 / 60.0},
        )
        self.assertEqual(verified_ok.errors, [])
        assert verified_ok.cm_trad is not None and verified_ok.cm_deep is not None
        self.assertEqual(verified_ok.cm_trad.correct, 43)
        self.assertEqual(verified_ok.cm_trad.total, 60)
        self.assertTrue(math.isclose(verified_ok.cm_trad.correct / verified_ok.cm_trad.total, verified_ok.cm_trad.accuracy, abs_tol=1e-12))
        self.assertEqual(verified_ok.cm_deep.correct, 55)
        self.assertEqual(verified_ok.cm_deep.total, 60)
        self.assertTrue(math.isclose(verified_ok.cm_deep.correct / verified_ok.cm_deep.total, verified_ok.cm_deep.accuracy, abs_tol=1e-12))

        # 2. Corrupt cm_deep.csv row 0 by +1 -> row sum becomes 13 != 12 -> MUST FAIL
        cm_deep_csv.write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,12,0,0,0,1\n"      # CORRUPTED +1: sum = 13 != 12
            "Downy Mildew,0,9,1,0,0\n"
            "Dry Leaf,0,1,14,0,0\n"
            "Healthy Leaf,0,0,1,13,0\n"
            "Insect Hole,1,0,0,0,8\n",
            encoding="utf-8",
        )
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc_fail = assemble_report.main(
                [
                    "--audit-data",
                    "--outputs-dir",
                    str(out_dir),
                    "--meta",
                    str(meta_csv),
                    "--config",
                    str(self.config_path),
                ]
            )
        self.assertNotEqual(rc_fail, 0, "--audit-data must fail when cm row sum is corrupted by +1")
        self.assertIn("AUDIT FAIL", err_buf.getvalue())
        self.assertIn("row sums", err_buf.getvalue())

    def test_full_release_pipeline_plots_sections_and_audit_pass(self) -> None:
        """M1: End-to-end contract lock across plots.py -> CHY_sections.md -> assemble_report.py (NO --allow-draft)."""
        tmp_outputs = self.tmp / "release_outputs"
        tmp_figs = tmp_outputs / "figures"
        tmp_drafts = self.tmp / "release_drafts"
        tmp_logs = self.tmp / "release_logs"
        tmp_outputs.mkdir(parents=True, exist_ok=True)
        tmp_drafts.mkdir(parents=True, exist_ok=True)
        tmp_logs.mkdir(parents=True, exist_ok=True)

        # 1. Write consistent synthetic real-schema outputs/ files in tmp_outputs
        test_counts = [4, 4, 4, 4, 4]
        meta_csv = self.tmp / "release_meta.csv"
        meta_lines = ["row_idx,sample_id,split,label_id,label_en,rel_path"]
        row_i = 0
        for cls_id, cnt in enumerate(test_counts):
            en_name = CANONICAL_CLASSES[cls_id][1]
            for j in range(cnt):
                meta_lines.append(
                    f"{row_i},R{row_i:05d},test,{cls_id},{en_name},test/{en_name}/{j}.jpg"
                )
                row_i += 1
        meta_csv.write_text("\n".join(meta_lines) + "\n", encoding="utf-8")

        (tmp_outputs / "cm_trad.csv").write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,3,1,0,0,0\n"
            "Downy Mildew,0,3,1,0,0\n"
            "Dry Leaf,0,0,3,1,0\n"
            "Healthy Leaf,0,0,0,3,1\n"
            "Insect Hole,1,0,0,0,3\n",
            encoding="utf-8",
        )
        (tmp_outputs / "cm_deep.csv").write_text(
            "true_label,Black Spot,Downy Mildew,Dry Leaf,Healthy Leaf,Insect Hole\n"
            "Black Spot,4,0,0,0,0\n"
            "Downy Mildew,0,4,0,0,0\n"
            "Dry Leaf,0,0,4,0,0\n"
            "Healthy Leaf,0,0,0,4,0\n"
            "Insect Hole,0,0,0,0,4\n",
            encoding="utf-8",
        )
        (tmp_outputs / "bench.json").write_text(
            json.dumps(
                {
                    "k": 3,
                    "trials": 3,
                    "n_train": 70,
                    "n_test": 20,
                    "dim": 512,
                    "knn": {
                        "sort": {"median_ms": 10.0, "trials_ms": [9.8, 10.0, 10.2], "comparisons": 1000, "dist_calcs": 1400, "extra_bytes": 5600},
                        "heap": {"median_ms": 2.5, "trials_ms": [2.4, 2.5, 2.6], "comparisons": 250, "dist_calcs": 1400, "extra_bytes": 120},
                    },
                    "lookup": {
                        "scan": {"median_ms": 1.2, "trials_ms": [1.1, 1.2, 1.3], "comparisons": 1400, "extra_bytes": 0, "build_ms": 0.0},
                        "hash": {"median_ms": 0.1, "trials_ms": [0.09, 0.1, 0.11], "comparisons": 24, "extra_bytes": 4096, "build_ms": 0.05},
                    },
                }
            ),
            encoding="utf-8",
        )
        (tmp_outputs / "predict_one.json").write_text(
            json.dumps(
                {
                    "pred_label_id": 0,
                    "pred_label_en": "Black Spot",
                    "pred_label_zh": "黑斑病",
                    "k": 3,
                    "backend": "heap",
                    "lookup": "hash",
                    "votes": [3, 0, 0, 0, 0],
                    "dist_sums": [1.5, 0.0, 0.0, 0.0, 0.0],
                    "neighbors": [
                        {"rank": 1, "row_idx": 0, "sample_id": "R00000", "label_id": 0, "label_en": "Black Spot", "label_zh": "黑斑病", "dist": 0.4},
                        {"rank": 2, "row_idx": 1, "sample_id": "R00001", "label_id": 0, "label_en": "Black Spot", "label_zh": "黑斑病", "dist": 0.5},
                        {"rank": 3, "row_idx": 2, "sample_id": "R00002", "label_id": 0, "label_en": "Black Spot", "label_zh": "黑斑病", "dist": 0.6},
                    ],
                    "ops": {"dist_calcs": 70, "comparisons": 120, "swaps_or_moves": 5, "extra_bytes": 120},
                    "stub_mode": False,
                }
            ),
            encoding="utf-8",
        )

        # 2. Generate figures via plots.py --all-from-outputs into tmp_outputs/figures
        query_img = self.tmp / "release_query.png"
        make_synthetic_leaf_image(0, variant=0).save(query_img, format="PNG")
        rendered = plots.render_all_from_outputs(tmp_outputs, image_path=query_img)
        rendered_names = {p.name for p in rendered}
        for req_fig in (
            "fig1_system_architecture.png",
            "figA1_knn_heap_flowchart.png",
            "fig2_bench_comparison.png",
            "fig3_single_predict_demo.png",
            "cm_dual_comparison.png",
        ):
            self.assertIn(req_fig, rendered_names)

        # 3. Copy REAL CHY_sections.md & CHY P1/P2 + minimal clean teammate sections to test full release gate
        shutil.copy2(REPO_ROOT / "docs" / "report_drafts" / "CHY_sections.md", tmp_drafts / "CHY_sections.md")
        shutil.copy2(REPO_ROOT / "docs" / "process_logs" / "CHY_P1_log.md", tmp_logs / "CHY_P1_log.md")
        shutil.copy2(REPO_ROOT / "docs" / "process_logs" / "CHY_P2_reflection.md", tmp_logs / "CHY_P2_reflection.md")
        teammate_sections = {
            "YB_sections.md": "## 1.2 课题背景\n背景内容。\n## 1.3 技术路线\n路线内容。\n## 2.2.2 深度视觉特征\n深度特征说明。\n## 4.1 环境配置\n环境说明。\n## 7.3 系统总结\n总结说明。\n",
            "HJC_sections.md": "## 2.1 数据集核算\n数据核算内容。\n## 3.3 测试表\n测试表内容。\n## 6.2 混淆矩阵\n矩阵分析。\n## 6.3 误分分析\n误分分析。\n",
            "XDH_sections.md": "## 3.1 链地址哈希表\n哈希表内容。\n## 5.1 基准测试\n基准内容。\n## 5.2 复杂度对比\n对比内容。\n",
            "LWF_sections.md": "## 3.2 定容大根堆\n大根堆内容。\n## 4.2 算法设计\n算法内容。\n## 4.4 公共核心验证\nA-E 验收内容。\n## 5.3 算法分析\n分析内容。\n",
        }
        for fname, body in teammate_sections.items():
            (tmp_drafts / fname).write_text(body, encoding="utf-8")
        for member in ("YB", "XDH", "LWF", "HJC"):
            (tmp_logs / f"{member}_P1_log.md").write_text(f"# {member} P1 过程记录\n已记录。\n", encoding="utf-8")
            (tmp_logs / f"{member}_P2_reflection.md").write_text(f"# {member} P2 个人总结\n已总结。\n", encoding="utf-8")

        # 4. Run assemble_report.py WITHOUT --allow-draft (STRICT RELEASE GATE) -> MUST PASS (exit 0)
        release_docx = self.tmp / "Rose_Release_Test.docx"
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc_rel = assemble_report.main(
                [
                    "--drafts-dir",
                    str(tmp_drafts),
                    "--logs-dir",
                    str(tmp_logs),
                    "--outputs-dir",
                    str(tmp_outputs),
                    "--figures-dir",
                    str(tmp_figs),
                    "--config",
                    str(self.config_path),
                    "--meta",
                    str(meta_csv),
                    "--out",
                    str(release_docx),
                ]
            )
        self.assertEqual(
            rc_rel,
            0,
            f"Strict release gate failed with real CHY_sections.md!\nSTDOUT:\n{out_buf.getvalue()}\nSTDERR:\n{err_buf.getvalue()}",
        )
        self.assertTrue(release_docx.is_file())

        # 5. Audit generated release .docx -> MUST PASS (exit 0)
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc_aud = assemble_report.main(["--audit-docx", str(release_docx)])
        self.assertEqual(rc_aud, 0, f"Release docx audit failed:\n{err_buf.getvalue()}")
        self.assertIn("AUDIT PASS", out_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
