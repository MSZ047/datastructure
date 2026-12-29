"""Traditional 18-dimensional interpretable feature extractor for Rose Leaf Disease Detection.

Pure NumPy + Pillow implementation (zero OpenCV/PyTorch dependency) so it runs
out-of-the-box on both Windows and Linux/WSL with ``requirements-core.txt``.

Anti-leakage design:
- ``extract_trad_from_rgb_array`` ONLY accepts an ``(H, W, 3)`` uint8 RGB pixel
  array; it NEVER receives file paths, filenames, directory names, or labels.
- ``extract_trad_batch`` strictly invokes ``extract_trad_single`` per image so
  batch extraction and online single-image inference execute the exact same code
  path (guaranteeing ``max|diff| == 0.0 < 1e-5``).

Contract alignment: ``docs/CONTRACTS_CHY.md`` Sections 1 & 2, ``configs/default.json``.
"""

from __future__ import annotations

import argparse
import csv
import json
import struct
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence, Union

import numpy as np
from PIL import Image

# ---------------------------------------------------------------------------
# Frozen constants aligned with docs/CONTRACTS_CHY.md & configs/default.json
# ---------------------------------------------------------------------------

TRAD_FEATURE_DIM: int = 18
TRAD_RESIZE: tuple[int, int] = (256, 256)
EDGE_GRAD_THRESHOLD: float = 0.15
DARK_GRAY_THRESHOLD: float = 0.20
ZERO_STD_EPS: float = 1e-12

# Cross-language binary feature container contract (RFEAT001, little-endian)
RFEAT_MAGIC: bytes = b"RFEAT001"
RFEAT_VERSION: int = 1
RFEAT_DTYPE_F32: int = 1
RFEAT_HEADER_FMT: str = "<8sIIII"
RFEAT_HEADER_SIZE: int = struct.calcsize(RFEAT_HEADER_FMT)  # 24 bytes

TRAD_FEATURE_NAMES: tuple[str, ...] = (
    "rgb_r_mean",
    "rgb_g_mean",
    "rgb_b_mean",
    "rgb_r_std",
    "rgb_g_std",
    "rgb_b_std",
    "hsv_h_mean",
    "hsv_s_mean",
    "hsv_v_mean",
    "hsv_h_std",
    "hsv_s_std",
    "hsv_v_std",
    "sobel_mag_mean",
    "sobel_mag_std",
    "laplacian_var",
    "edge_density",
    "dark_pixel_ratio",
    "exg_mean",
)

TRAD_FEATURE_META: list[dict[str, Any]] = [
    {
        "idx": 0,
        "name": "rgb_r_mean",
        "zh_name": "RGB红通道均值",
        "group": "RGB颜色统计",
        "formula_note": "mean(R), R in [0, 1]",
        "pathology_meaning": "刻画叶片发黄/褐化/枯萎时的红色分量整体水平",
    },
    {
        "idx": 1,
        "name": "rgb_g_mean",
        "zh_name": "RGB绿通道均值",
        "group": "RGB颜色统计",
        "formula_note": "mean(G), G in [0, 1]",
        "pathology_meaning": "反映叶绿素丰度，健康叶显著偏高而干叶/病叶偏低",
    },
    {
        "idx": 2,
        "name": "rgb_b_mean",
        "zh_name": "RGB蓝通道均值",
        "group": "RGB颜色统计",
        "formula_note": "mean(B), B in [0, 1]",
        "pathology_meaning": "辅助区分背景反射与灰白霜霉斑块",
    },
    {
        "idx": 3,
        "name": "rgb_r_std",
        "zh_name": "RGB红通道标准差",
        "group": "RGB颜色统计",
        "formula_note": "std(R)",
        "pathology_meaning": "衡量叶面红通道空间不均匀度，病斑/焦边会增大离散度",
    },
    {
        "idx": 4,
        "name": "rgb_g_std",
        "zh_name": "RGB绿通道标准差",
        "group": "RGB颜色统计",
        "formula_note": "std(G)",
        "pathology_meaning": "衡量叶绿素分布均匀性，斑驳失绿与虫孔会提升标准差",
    },
    {
        "idx": 5,
        "name": "rgb_b_std",
        "zh_name": "RGB蓝通道标准差",
        "group": "RGB颜色统计",
        "formula_note": "std(B)",
        "pathology_meaning": "刻画蓝通道对比波动，辅助捕捉局部反光或灰白霉斑",
    },
    {
        "idx": 6,
        "name": "hsv_h_mean",
        "zh_name": "HSV色相均值",
        "group": "HSV颜色统计",
        "formula_note": "mean(H), H in [0, 1)",
        "pathology_meaning": "对光照不敏感的主色调指标，区分绿叶、黄化霜霉与褐化干叶",
    },
    {
        "idx": 7,
        "name": "hsv_s_mean",
        "zh_name": "HSV饱和度均值",
        "group": "HSV颜色统计",
        "formula_note": "mean(S), S in [0, 1]",
        "pathology_meaning": "反映叶色鲜艳程度，霜霉灰白斑和干叶枯灰会降低饱和度",
    },
    {
        "idx": 8,
        "name": "hsv_v_mean",
        "zh_name": "HSV明度均值",
        "group": "HSV颜色统计",
        "formula_note": "mean(V), V = max(R, G, B)",
        "pathology_meaning": "刻画整体明暗，黑斑大面积坏死会拉低明度均值",
    },
    {
        "idx": 9,
        "name": "hsv_h_std",
        "zh_name": "HSV色相标准差",
        "group": "HSV颜色统计",
        "formula_note": "std(H)",
        "pathology_meaning": "衡量色相混杂度，健康叶色相集中而病叶常出现绿/黄/褐混杂",
    },
    {
        "idx": 10,
        "name": "hsv_s_std",
        "zh_name": "HSV饱和度标准差",
        "group": "HSV颜色统计",
        "formula_note": "std(S)",
        "pathology_meaning": "反映叶面鲜艳区与灰暗病斑区的饱和度对比",
    },
    {
        "idx": 11,
        "name": "hsv_v_std",
        "zh_name": "HSV明度标准差",
        "group": "HSV颜色统计",
        "formula_note": "std(V)",
        "pathology_meaning": "衡量叶面明暗对比度，黑斑与虫孔穿孔会显著增大明度波动",
    },
    {
        "idx": 12,
        "name": "sobel_mag_mean",
        "zh_name": "Sobel梯度幅值均值",
        "group": "纹理与边缘",
        "formula_note": "mean(hypot(Gx, Gy)) on BT.601 luma (edge-padded 3x3 Sobel)",
        "pathology_meaning": "刻画叶脉、病斑轮廓与虫咬缺口带来的平均局部边缘强度",
    },
    {
        "idx": 13,
        "name": "sobel_mag_std",
        "zh_name": "Sobel梯度幅值标准差",
        "group": "纹理与边缘",
        "formula_note": "std(hypot(Gx, Gy)) on BT.601 luma",
        "pathology_meaning": "衡量边缘分布离散度，局灶性锐利病斑或虫孔边缘会增大该值",
    },
    {
        "idx": 14,
        "name": "laplacian_var",
        "zh_name": "拉普拉斯响应方差",
        "group": "纹理与边缘",
        "formula_note": "var(L), 4-neighbor discrete Laplacian on BT.601 luma",
        "pathology_meaning": "衡量高频细节与表面粗糙度，区分干叶褶皱/霉层与光滑健康叶",
    },
    {
        "idx": 15,
        "name": "edge_density",
        "zh_name": "显著边缘像素占比",
        "group": "纹理与边缘",
        "formula_note": "mean(sobel_mag > 0.15)",
        "pathology_meaning": "统计强边缘像素比例，捕捉虫孔锯齿、干裂纹理与密集病斑边界",
    },
    {
        "idx": 16,
        "name": "dark_pixel_ratio",
        "zh_name": "暗像素占比",
        "group": "病理先验特征",
        "formula_note": "mean(gray < 0.20), gray = 0.299R + 0.587G + 0.114B",
        "pathology_meaning": "黑斑病关键线索：量化深色坏死斑点及暗影孔洞的面积比例",
    },
    {
        "idx": 17,
        "name": "exg_mean",
        "zh_name": "超绿指数均值(ExG)",
        "group": "病理先验特征",
        "formula_note": "mean(2G - R - B)",
        "pathology_meaning": "经典植物遥感健康指数：健康绿叶显著为正，干叶/黄化/黑斑明显下降",
    },
]

assert len(TRAD_FEATURE_NAMES) == TRAD_FEATURE_DIM
assert len(TRAD_FEATURE_META) == TRAD_FEATURE_DIM
assert tuple(item["name"] for item in TRAD_FEATURE_META) == TRAD_FEATURE_NAMES

ImageSource = Union[str, Path, Image.Image]


def _configure_utf8_stdio() -> None:
    """Best-effort UTF-8 stdio reconfiguration for Windows terminals."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Pure pixel-array feature extraction (strictly zero path/filename/label input)
# ---------------------------------------------------------------------------


def _rgb_to_hsv_vectorized(
    r: np.ndarray, g: np.ndarray, b: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Convert normalized float64 RGB channels in [0, 1] to HSV in [0, 1]."""
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    v = cmax
    s = np.zeros_like(cmax)
    np.divide(delta, cmax, out=s, where=cmax > 0.0)

    h = np.zeros_like(cmax)
    nonzero_delta = delta > 0.0
    if np.any(nonzero_delta):
        mask_r = (cmax == r) & nonzero_delta
        mask_g = (cmax == g) & nonzero_delta & (~mask_r)
        mask_b = nonzero_delta & (~mask_r) & (~mask_g)

        if np.any(mask_r):
            h[mask_r] = np.mod((g[mask_r] - b[mask_r]) / delta[mask_r], 6.0) / 6.0
        if np.any(mask_g):
            h[mask_g] = (((b[mask_g] - r[mask_g]) / delta[mask_g]) + 2.0) / 6.0
        if np.any(mask_b):
            h[mask_b] = (((r[mask_b] - g[mask_b]) / delta[mask_b]) + 4.0) / 6.0
        # Guard against rare float64 rounding producing exact 1.0
        h = np.mod(h, 1.0)

    return h, s, v


def extract_trad_from_rgb_array(rgb_u8: np.ndarray) -> np.ndarray:
    """Compute the 18-dim interpretable feature vector from an RGB uint8 pixel array.

    Anti-leakage invariant: accepts ONLY raw pixel intensities ``(H, W, 3)``
    with dtype ``np.uint8``. Never accepts file paths, filenames, or labels.

    Parameters
    ----------
    rgb_u8:
        Array of shape ``(H, W, 3)`` and dtype ``np.uint8`` in RGB channel order.

    Returns
    -------
    np.ndarray
        Contiguous ``np.float32`` vector of shape ``(18,)`` with finite values.
    """
    arr = np.asarray(rgb_u8)
    if arr.ndim != 3 or arr.shape[2] != 3 or arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(
            f"Expected non-empty RGB array with shape (H, W, 3), got {arr.shape}"
        )
    if arr.dtype != np.uint8:
        raise TypeError(
            f"Expected uint8 RGB pixel array in [0, 255], got dtype={arr.dtype}"
        )

    rgb = arr.astype(np.float64) / 255.0
    r = rgb[:, :, 0]
    g = rgb[:, :, 1]
    b = rgb[:, :, 2]

    # 1. RGB mean & std (dims 0..5)
    rgb_r_mean = float(np.mean(r))
    rgb_g_mean = float(np.mean(g))
    rgb_b_mean = float(np.mean(b))
    rgb_r_std = float(np.std(r))
    rgb_g_std = float(np.std(g))
    rgb_b_std = float(np.std(b))

    # 2. Vectorized HSV in [0, 1] mean & std (dims 6..11)
    h, s, v = _rgb_to_hsv_vectorized(r, g, b)
    hsv_h_mean = float(np.mean(h))
    hsv_s_mean = float(np.mean(s))
    hsv_v_mean = float(np.mean(v))
    hsv_h_std = float(np.std(h))
    hsv_s_std = float(np.std(s))
    hsv_v_std = float(np.std(v))

    # 3. ITU-R BT.601 luma
    gray = 0.299 * r + 0.587 * g + 0.114 * b

    # 4. Edge-padded 3x3 Sobel Gx/Gy magnitude & 4-neighbor Laplacian (dims 12..15)
    padded = np.pad(gray, pad_width=1, mode="edge")
    tl = padded[:-2, :-2]
    tc = padded[:-2, 1:-1]
    tr = padded[:-2, 2:]
    ml = padded[1:-1, :-2]
    mc = padded[1:-1, 1:-1]
    mr = padded[1:-1, 2:]
    bl = padded[2:, :-2]
    bc = padded[2:, 1:-1]
    br = padded[2:, 2:]

    gx = (-tl + tr) + (-2.0 * ml + 2.0 * mr) + (-bl + br)
    gy = (-tl - 2.0 * tc - tr) + (bl + 2.0 * bc + br)
    sobel_mag = np.hypot(gx, gy)

    sobel_mag_mean = float(np.mean(sobel_mag))
    sobel_mag_std = float(np.std(sobel_mag))

    laplacian = (tc + bc + ml + mr) - 4.0 * mc
    laplacian_var = float(np.var(laplacian))

    edge_density = float(np.mean(sobel_mag > EDGE_GRAD_THRESHOLD))

    # 5. Domain-specific pathology cues (dims 16..17)
    dark_pixel_ratio = float(np.mean(gray < DARK_GRAY_THRESHOLD))
    exg_mean = float(np.mean(2.0 * g - r - b))

    feat = np.array(
        [
            rgb_r_mean,
            rgb_g_mean,
            rgb_b_mean,
            rgb_r_std,
            rgb_g_std,
            rgb_b_std,
            hsv_h_mean,
            hsv_s_mean,
            hsv_v_mean,
            hsv_h_std,
            hsv_s_std,
            hsv_v_std,
            sobel_mag_mean,
            sobel_mag_std,
            laplacian_var,
            edge_density,
            dark_pixel_ratio,
            exg_mean,
        ],
        dtype=np.float32,
    )

    if feat.shape != (TRAD_FEATURE_DIM,):
        raise RuntimeError(f"Unexpected feature shape {feat.shape}")
    if not np.all(np.isfinite(feat)):
        raise ValueError(f"Non-finite feature value detected: {feat}")

    return feat


def load_and_resize_rgb(
    image_source: ImageSource,
    size: tuple[int, int] = TRAD_RESIZE,
) -> np.ndarray:
    """Load an image via Pillow, convert to RGB, resize with BILINEAR, return uint8 array."""
    if len(size) != 2 or size[0] <= 0 or size[1] <= 0:
        raise ValueError(f"Invalid resize target {size}; expected positive (W, H)")

    if isinstance(image_source, Image.Image):
        rgb_img = image_source.convert("RGB")
        resized = rgb_img.resize(size, resample=Image.Resampling.BILINEAR)
        return np.asarray(resized, dtype=np.uint8)

    img_path = Path(image_source)
    if not img_path.is_file():
        raise FileNotFoundError(f"Image file not found: {img_path}")

    with Image.open(img_path) as img:
        rgb_img = img.convert("RGB")
        resized = rgb_img.resize(size, resample=Image.Resampling.BILINEAR)
        return np.asarray(resized, dtype=np.uint8)


# ---------------------------------------------------------------------------
# Normalization helpers (aligned with YB's normalize.py & CONTRACTS_CHY.md)
# ---------------------------------------------------------------------------


def load_norm_stats(path: Union[str, Path]) -> dict[str, Any]:
    """Load z-score normalization statistics from ``.json`` or ``.npz``."""
    stats_path = Path(path)
    if not stats_path.is_file():
        raise FileNotFoundError(f"Normalization stats file not found: {stats_path}")

    suffix = stats_path.suffix.lower()
    if suffix == ".json":
        with stats_path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if "mean" not in raw or "std" not in raw:
            raise ValueError(
                f"JSON norm stats missing required 'mean'/'std' keys: {stats_path}"
            )
        mean = np.asarray(raw["mean"], dtype=np.float64)
        std = np.asarray(raw["std"], dtype=np.float64)
        eps = float(raw.get("eps", ZERO_STD_EPS))
        declared_dim = raw.get("dim")
    elif suffix == ".npz":
        with np.load(stats_path) as data:
            if "mean" not in data or "std" not in data:
                raise ValueError(
                    f"NPZ norm stats missing required 'mean'/'std' arrays: {stats_path}"
                )
            mean = np.asarray(data["mean"], dtype=np.float64)
            std = np.asarray(data["std"], dtype=np.float64)
            eps = float(data["eps"].item()) if "eps" in data else ZERO_STD_EPS
            declared_dim = int(data["dim"].item()) if "dim" in data else None
    else:
        raise ValueError(
            f"Unsupported norm stats extension '{suffix}'; expected '.json' or '.npz'"
        )

    if mean.ndim != 1 or std.ndim != 1 or mean.shape != std.shape:
        raise ValueError(
            f"Invalid norm stats shapes: mean={mean.shape}, std={std.shape}"
        )
    if declared_dim is not None and int(declared_dim) != mean.shape[0]:
        raise ValueError(
            f"Norm stats dim mismatch: declared={declared_dim}, len(mean)={mean.shape[0]}"
        )
    if not (np.all(np.isfinite(mean)) and np.all(np.isfinite(std))):
        raise ValueError(f"Non-finite values in norm stats: {stats_path}")

    return {
        "dim": int(mean.shape[0]),
        "mean": mean,
        "std": std,
        "eps": eps,
    }


def apply_normalization(
    vec_or_mat: np.ndarray,
    mean: Union[np.ndarray, Sequence[float]],
    std: Union[np.ndarray, Sequence[float]],
    eps: float = ZERO_STD_EPS,
) -> np.ndarray:
    """Apply z-score normalization; dimensions with ``std <= eps`` are set to 0.0.

    Supports both 1D vectors ``(D,)`` and 2D matrices ``(N, D)``.
    Returns ``np.float32`` with guaranteed finite values.
    """
    arr = np.asarray(vec_or_mat, dtype=np.float64)
    if arr.ndim not in (1, 2):
        raise ValueError(f"Expected 1D or 2D feature array, got shape {arr.shape}")

    mean_arr = np.asarray(mean, dtype=np.float64)
    std_arr = np.asarray(std, dtype=np.float64)
    if mean_arr.ndim != 1 or std_arr.ndim != 1 or mean_arr.shape != std_arr.shape:
        raise ValueError(
            f"mean and std must be 1D arrays of equal length, got {mean_arr.shape} vs {std_arr.shape}"
        )

    dim = arr.shape[-1]
    if dim != mean_arr.shape[0]:
        raise ValueError(
            f"Feature dimension {dim} does not match norm stats dimension {mean_arr.shape[0]}"
        )

    if not np.all(np.isfinite(arr)):
        raise ValueError("Input features contain NaN or Inf before normalization")

    valid_std = std_arr > float(eps)
    safe_std = np.where(valid_std, std_arr, 1.0)
    normalized = np.where(valid_std, (arr - mean_arr) / safe_std, 0.0)
    out = np.asarray(normalized, dtype=np.float32)

    if not np.all(np.isfinite(out)):
        raise ValueError("Non-finite value produced during normalization")
    return out


# ---------------------------------------------------------------------------
# Unified single & batch extraction (shared code path)
# ---------------------------------------------------------------------------


def extract_trad_single(
    image_source: ImageSource,
    norm_stats: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """Extract 18-dim traditional feature for a single image (path or PIL Image)."""
    rgb_u8 = load_and_resize_rgb(image_source, size=TRAD_RESIZE)
    feat = extract_trad_from_rgb_array(rgb_u8)
    if norm_stats is not None:
        feat = apply_normalization(
            feat,
            mean=norm_stats["mean"],
            std=norm_stats["std"],
            eps=float(norm_stats.get("eps", ZERO_STD_EPS)),
        )
    return feat


def extract_trad_batch(
    image_paths: Iterable[ImageSource],
    norm_stats: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """Extract 18-dim traditional features for a batch of images.

    Strictly loops over ``extract_trad_single`` for every image so batch and
    online single-image extraction share the exact same execution path
    (``max|diff| == 0.0``).
    """
    rows: list[np.ndarray] = [
        extract_trad_single(src, norm_stats=norm_stats) for src in image_paths
    ]
    if not rows:
        return np.empty((0, TRAD_FEATURE_DIM), dtype=np.float32)
    return np.ascontiguousarray(np.stack(rows, axis=0), dtype=np.float32)


# ---------------------------------------------------------------------------
# RFEAT001 Binary Feature I/O (docs/CONTRACTS_CHY.md Section 1)
# ---------------------------------------------------------------------------


def write_rfeat_bin(path: Union[str, Path], features: np.ndarray) -> Path:
    """Write a 1D ``(D,)`` or 2D ``(N, D)`` float32 feature array in ``RFEAT001`` format."""
    arr = np.asarray(features)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    elif arr.ndim != 2:
        raise ValueError(f"Expected 1D or 2D array for RFEAT001, got shape {arr.shape}")

    n_samples, dim = int(arr.shape[0]), int(arr.shape[1])
    if dim <= 0:
        raise ValueError(f"Feature dimension must be > 0, got {dim}")

    arr_f32 = np.ascontiguousarray(arr, dtype="<f4")
    if not np.all(np.isfinite(arr_f32)):
        raise ValueError("Cannot write RFEAT001 containing NaN or Inf values")

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    header = struct.pack(
        RFEAT_HEADER_FMT,
        RFEAT_MAGIC,
        RFEAT_VERSION,
        n_samples,
        dim,
        RFEAT_DTYPE_F32,
    )
    with out_path.open("wb") as fh:
        fh.write(header)
        fh.write(arr_f32.tobytes())

    return out_path


def read_rfeat_bin(path: Union[str, Path]) -> np.ndarray:
    """Read and validate an ``RFEAT001`` binary feature file into ``(N, D)`` float32."""
    in_path = Path(path)
    if not in_path.is_file():
        raise FileNotFoundError(f"RFEAT001 binary file not found: {in_path}")

    raw = in_path.read_bytes()
    if len(raw) < RFEAT_HEADER_SIZE:
        raise ValueError(
            f"File too small for RFEAT001 header ({len(raw)} < {RFEAT_HEADER_SIZE} bytes): {in_path}"
        )

    magic, version, n_samples, dim, dtype_code = struct.unpack(
        RFEAT_HEADER_FMT, raw[:RFEAT_HEADER_SIZE]
    )
    if magic != RFEAT_MAGIC:
        raise ValueError(
            f"Invalid RFEAT001 magic {magic!r} (expected {RFEAT_MAGIC!r}): {in_path}"
        )
    if version != RFEAT_VERSION:
        raise ValueError(
            f"Unsupported RFEAT001 version {version} (expected {RFEAT_VERSION}): {in_path}"
        )
    if dtype_code != RFEAT_DTYPE_F32:
        raise ValueError(
            f"Unsupported RFEAT001 dtype code {dtype_code} (expected {RFEAT_DTYPE_F32} float32): {in_path}"
        )
    if dim == 0:
        raise ValueError(f"Invalid RFEAT001 dim=0: {in_path}")

    expected_bytes = RFEAT_HEADER_SIZE + n_samples * dim * 4
    if len(raw) != expected_bytes:
        raise ValueError(
            f"RFEAT001 byte size mismatch for {in_path}: got {len(raw)}, expected {expected_bytes} "
            f"(n_samples={n_samples}, dim={dim})"
        )

    payload = np.frombuffer(raw, dtype="<f4", offset=RFEAT_HEADER_SIZE)
    mat = payload.reshape((n_samples, dim)).astype(np.float32, copy=True)
    if not np.all(np.isfinite(mat)):
        raise ValueError(f"RFEAT001 payload contains NaN or Inf values: {in_path}")

    return mat


# ---------------------------------------------------------------------------
# Manifest CSV helpers & CLI
# ---------------------------------------------------------------------------


def _resolve_manifest_paths(
    manifest_path: Path,
    dataset_root: Path,
    path_col: str = "rel_path",
) -> list[Path]:
    """Read relative image paths from a manifest CSV using POSIX `/` normalization."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest CSV not found: {manifest_path}")
    if not dataset_root.exists():
        raise FileNotFoundError(f"Dataset root not found: {dataset_root}")

    resolved: list[Path] = []
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or path_col not in reader.fieldnames:
            raise ValueError(
                f"Manifest {manifest_path} missing column '{path_col}' "
                f"(found columns: {reader.fieldnames})"
            )
        for row_idx, row in enumerate(reader):
            rel_raw = (row.get(path_col) or "").strip()
            if not rel_raw:
                raise ValueError(
                    f"Empty '{path_col}' at manifest row {row_idx} in {manifest_path}"
                )
            rel_posix = rel_raw.replace("\\", "/")
            full_path = dataset_root / Path(*[p for p in rel_posix.split("/") if p and p != "."])
            if not full_path.is_file():
                raise FileNotFoundError(
                    f"Manifest row {row_idx} image missing: {full_path} (rel_path={rel_raw!r})"
                )
            resolved.append(full_path)

    return resolved


def format_feature_descriptions() -> str:
    """Format the 18 traditional feature definitions as a readable UTF-8 table."""
    lines = [
        f"Traditional Interpretable Leaf Features (dim={TRAD_FEATURE_DIM}, resize={TRAD_RESIZE[0]}x{TRAD_RESIZE[1]} BILINEAR)",
        "-" * 108,
        f"{'Idx':>3} | {'Name':<17} | {'中文名':<16} | {'分组':<12} | {'公式/定义与病理意义'}",
        "-" * 108,
    ]
    for meta in TRAD_FEATURE_META:
        lines.append(
            f"{meta['idx']:>3} | {meta['name']:<17} | {meta['zh_name']:<14} | "
            f"{meta['group']:<10} | {meta['formula_note']} — {meta['pathology_meaning']}"
        )
    lines.append("-" * 108)
    return "\n".join(lines)


def format_single_feature_table(feat: np.ndarray) -> str:
    """Format an extracted 18-dim vector with names and Chinese labels."""
    lines = [
        f"{'Idx':>3} | {'Feature Name':<17} | {'Value':>12} | {'中文名'}",
        "-" * 60,
    ]
    for meta, val in zip(TRAD_FEATURE_META, feat.tolist()):
        lines.append(
            f"{meta['idx']:>3} | {meta['name']:<17} | {val:>12.6f} | {meta['zh_name']}"
        )
    return "\n".join(lines)


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_trad",
        description=(
            "Traditional 18-dim interpretable image feature extractor "
            "(pure NumPy + Pillow, RFEAT001 binary I/O)."
        ),
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--describe",
        action="store_true",
        help="Print the 18-dimensional feature definitions and pathology meanings.",
    )
    mode.add_argument(
        "--image",
        type=Path,
        help="Single image path to extract 18-dim features from.",
    )
    mode.add_argument(
        "--manifest",
        type=Path,
        help="Batch manifest CSV (e.g., split_manifest.csv / samples_meta.csv) with rel_path column.",
    )

    parser.add_argument(
        "--dataset-root",
        type=Path,
        default=None,
        help="Root directory prepended to rel_path in --manifest mode.",
    )
    parser.add_argument(
        "--path-col",
        type=str,
        default="rel_path",
        help="Column name for relative image path in manifest CSV (default: rel_path).",
    )
    parser.add_argument(
        "--norm-stats",
        type=Path,
        default=None,
        help="Optional z-score normalization stats file (.json or .npz, fitted on train split only).",
    )
    parser.add_argument(
        "--out-bin",
        type=Path,
        default=None,
        help="Output RFEAT001 .bin path (optional in --image mode; provide --out-bin and/or --out-npy in --manifest mode).",
    )
    parser.add_argument(
        "--out-npy",
        type=Path,
        default=None,
        help="Optional raw float32 .npy output path (directly feeds YB's src_py/normalize.py --raw).",
    )
    parser.add_argument(
        "--verify-consistency",
        type=int,
        default=0,
        metavar="N",
        help="In --manifest mode, sample N images to verify single-vs-batch max|diff| < 1e-5.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="In --image mode, print extracted features as UTF-8 JSON.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.describe:
        print(format_feature_descriptions())
        return 0

    norm_stats = load_norm_stats(args.norm_stats) if args.norm_stats else None

    if args.image is not None:
        feat = extract_trad_single(args.image, norm_stats=norm_stats)
        if args.out_bin is not None:
            out_path = write_rfeat_bin(args.out_bin, feat)
            if not args.json:
                print(f"[OK] Wrote 1x{TRAD_FEATURE_DIM} RFEAT001 binary -> {out_path}")
        if args.json:
            payload = {
                "dim": TRAD_FEATURE_DIM,
                "normalized": norm_stats is not None,
                "features": {
                    name: float(val) for name, val in zip(TRAD_FEATURE_NAMES, feat)
                },
                "vector": [float(v) for v in feat],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(format_single_feature_table(feat))
        return 0

    # Batch manifest mode
    if args.dataset_root is None:
        parser.error("--manifest mode requires --dataset-root <dir>")
    if args.out_bin is None and args.out_npy is None:
        parser.error("--manifest mode requires --out-bin <path> and/or --out-npy <path>")

    image_paths = _resolve_manifest_paths(
        manifest_path=args.manifest,
        dataset_root=args.dataset_root,
        path_col=args.path_col,
    )
    n_expected = len(image_paths)
    features = extract_trad_batch(image_paths, norm_stats=norm_stats)
    if features.shape != (n_expected, TRAD_FEATURE_DIM):
        raise RuntimeError(
            f"Row count mismatch: extracted {features.shape}, expected ({n_expected}, {TRAD_FEATURE_DIM})"
        )

    out_path: Path | None = None
    if args.out_bin is not None:
        out_path = write_rfeat_bin(args.out_bin, features)
        print(
            f"[OK] Extracted {n_expected}x{TRAD_FEATURE_DIM} traditional features -> {out_path} "
            f"(bytes={out_path.stat().st_size})"
        )

    if args.out_npy is not None:
        args.out_npy.parent.mkdir(parents=True, exist_ok=True)
        np.save(args.out_npy, np.ascontiguousarray(features, dtype=np.float32))
        print(
            f"[OK] Saved raw float32 .npy matrix ({n_expected}x{TRAD_FEATURE_DIM}) -> {args.out_npy}"
        )

    if args.verify_consistency > 0 and n_expected > 0:
        reloaded = read_rfeat_bin(out_path) if out_path is not None else np.load(args.out_npy)
        n_check = min(args.verify_consistency, n_expected)
        indices = np.linspace(0, n_expected - 1, num=n_check, dtype=int).tolist()
        max_abs_diff = 0.0
        for idx in indices:
            single_vec = extract_trad_single(image_paths[idx], norm_stats=norm_stats)
            diff = float(np.max(np.abs(single_vec - reloaded[idx])))
            if diff > max_abs_diff:
                max_abs_diff = diff
        if max_abs_diff >= 1e-5:
            raise AssertionError(
                f"Single-vs-batch consistency check FAILED: max|diff|={max_abs_diff:.8e} >= 1e-5"
            )
        print(
            f"[PASS] Single-vs-batch consistency verified on {n_check} samples: "
            f"max|diff| = {max_abs_diff:.8e} (< 1e-5)"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
