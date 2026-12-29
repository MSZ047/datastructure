# -*- coding: utf-8 -*-
"""跨平台构建 C11 核心共享库（Windows 11 / Linux / macOS）。

用法：
    python native/build.py                # 自动选择编译器
    ROSE_CC=gcc python native/build.py    # 手动指定编译器（可选）
    python native/build.py --cc "zig cc"

编译器按顺序探测：环境变量 ROSE_CC -> gcc -> clang -> cc -> python -m ziglang cc。
输出：native/build/rose_core.dll（Windows）、librose_core.so（Linux）、
      librose_core.dylib（macOS）。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "rose_core.c"
OUTDIR = HERE / "build"


def lib_filename() -> str:
    if sys.platform.startswith("win"):
        return "rose_core.dll"
    if sys.platform == "darwin":
        return "librose_core.dylib"
    return "librose_core.so"


def candidates(explicit: str | None = None):
    if explicit:
        yield explicit.split()
        return
    env_cc = os.environ.get("ROSE_CC")
    if env_cc:
        yield env_cc.split()
    for name in ("gcc", "clang", "cc"):
        path = shutil.which(name)
        if path:
            yield [path]
    # ziglang 可通过 pip 安装（pip install ziglang），作为无系统编译器时的后备
    try:
        import ziglang  # noqa: F401
        yield [sys.executable, "-m", "ziglang", "cc"]
    except Exception:
        pass


def works(prefix: list[str]) -> bool:
    try:
        r = subprocess.run(prefix + ["--version"], capture_output=True, text=True, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def build(explicit_cc: str | None = None, verbose: bool = True) -> Path:
    OUTDIR.mkdir(parents=True, exist_ok=True)
    out = OUTDIR / lib_filename()
    chosen = None
    for prefix in candidates(explicit_cc):
        if works(prefix):
            chosen = prefix
            break
    if chosen is None:
        raise RuntimeError(
            "未找到可用的 C11 编译器。请安装 gcc/clang（Linux: sudo apt install build-essential；"
            "Windows: 安装 MinGW-w64 或执行 pip install ziglang），也可用环境变量 ROSE_CC 指定。")
    cmd = chosen + ["-O3", "-std=c11", "-Wall", "-Wextra", "-shared"]
    if sys.platform == "darwin":
        cmd += ["-fPIC", "-dynamiclib"]
    elif not sys.platform.startswith("win"):
        cmd += ["-fPIC"]
    cmd += ["-o", str(out), str(SRC)]
    if not sys.platform.startswith("win"):
        cmd += ["-lm"]
    if verbose:
        print("[build]", " ".join(cmd))
    env = os.environ.copy()
    if "ziglang" in " ".join(chosen):
        # 把 zig 的缓存目录放在项目内，避免系统盘空间不足时编译失败
        cache = OUTDIR / ".zig-cache"
        (cache / "global").mkdir(parents=True, exist_ok=True)
        (cache / "local").mkdir(parents=True, exist_ok=True)
        (cache / "tmp").mkdir(parents=True, exist_ok=True)
        env["ZIG_GLOBAL_CACHE_DIR"] = str(cache / "global")
        env["ZIG_LOCAL_CACHE_DIR"] = str(cache / "local")
        env["TEMP"] = env["TMP"] = str(cache / "tmp")
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.stdout:
        print(r.stdout)
    if r.stderr:
        print(r.stderr, file=sys.stderr)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"C11 核心库编译失败（返回码 {r.returncode}）")
    if verbose:
        print(f"[build] 生成 {out}（{out.stat().st_size} 字节）")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cc", default=None, help="编译器命令前缀，如 gcc / clang / 'zig cc'")
    args = ap.parse_args()
    build(args.cc)
