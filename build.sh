#!/usr/bin/env bash
set -euo pipefail

MODE="release"
if [[ "${1:-}" == "--debug" ]]; then
    MODE="debug"
fi

if [[ "$MODE" == "debug" ]]; then
    BUILD_DIR="build-debug"
    cmake -S . -B "$BUILD_DIR" \
        -DCMAKE_BUILD_TYPE=Debug \
        -DENABLE_SANITIZERS=ON
else
    BUILD_DIR="build"
    cmake -S . -B "$BUILD_DIR" \
        -DCMAKE_BUILD_TYPE=Release \
        -DENABLE_SANITIZERS=OFF
fi

cmake --build "$BUILD_DIR" -j
echo "Build OK ($MODE): ./$BUILD_DIR/rose_engine"
