#!/usr/bin/env bash
# HJC Plan：Linux / macOS 下编译 src_c 模块（Windows 用 build.bat）
set -euo pipefail
cd "$(dirname "$0")"
CC="${CC:-gcc}"
if ! command -v "$CC" >/dev/null 2>&1; then
    echo "[build] 未找到 $CC，改用 python -m ziglang cc"
    CC="python -m ziglang cc"
fi
echo "[build] 编译器：$CC"
$CC -std=c11 -O2 -Wall -Wextra -o test_cm test_cm.c confusion_matrix.c label_map.c
$CC -std=c11 -O2 -Wall -Wextra -o cm_from_csv cm_from_csv.c confusion_matrix.c label_map.c
echo "[build] 完成：test_cm、cm_from_csv"
