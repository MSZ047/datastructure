#!/usr/bin/env bash
#
# scripts/demo_all.sh —— 答辩现场一键演示脚本（四幕）
#
# 用法：
#   bash scripts/demo_all.sh [--image <图片路径>] [--k <K>] [--pause] [--filter <true_id> <pred_id>]
#
# 说明：
#   --image   指定演示原图；不传时自动从 artifacts/split_manifest.csv 取第一条 test 样本的原图
#             （位于 /home/mparker/Documents/PracticeWeek/选题3-数据集/ros/Original_Rose_leaf_Disease_Dataset/<rel_path>）；
#             若该原图不存在（例如无 13GB 原图的 Windows/Git Bash 环境），自动回退到 artifacts/demo_samples 第一张 jpg，并跳过需要原图/torch 的深度演示段。
#   --k       默认从 configs/default.json 的 frozen_k 读取（读不到回退 7）。
#   --pause   每幕结束暂停等待回车（现场控制节奏）；不加时连续跑完（测试/CI 用）。
#   --filter  第 4 幕 cm-from-csv 现场筛选的 (true_id, pred_id)，默认 0 2。
#
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_ROOT="$(pwd)"

ORIG_ROOT="/home/mparker/Documents/PracticeWeek/选题3-数据集/ros/Original_Rose_leaf_Disease_Dataset"
PY="/home/mparker/Documents/PracticeWeek/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  if command -v python3 >/dev/null 2>&1; then PY="$(command -v python3)"; else PY="$(command -v python)"; fi
fi

ENGINE="./build/rose_engine"
if [[ ! -x "$ENGINE" ]]; then
  if [[ -x "./build/rose_engine.exe" ]]; then
    ENGINE="./build/rose_engine.exe"
  else
    echo "[ERROR] 找不到 build/rose_engine，请先执行 ./build.sh 或 build.bat 编译。" >&2
    exit 1
  fi
fi

IMG=""
K=""
PAUSE=0
FILTER_T=0
FILTER_P=2

while [[ $# -gt 0 ]]; do
  case "$1" in
    --image) IMG="${2:-}"; shift 2 ;;
    --k) K="${2:-}"; shift 2 ;;
    --pause) PAUSE=1; shift ;;
    --filter) FILTER_T="${2:-0}"; FILTER_P="${3:-2}"; shift 3 ;;
    -h|--help)
      sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "[ERROR] 未知参数: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$K" ]]; then
  K="$("$PY" - <<'PY' 2>/dev/null || echo 7
import json
try:
    print(json.load(open("configs/default.json", encoding="utf-8")).get("frozen_k", 7))
except Exception:
    print(7)
PY
)"
fi

pause_if_needed() {
  if [[ "$PAUSE" == "1" ]]; then
    read -r -p "【按回车继续下一幕...】" _ || true
    echo
  fi
}

# ---- 决定演示原图与深度可用性 ----
DEEP_OK=0
if [[ -z "$IMG" ]]; then
  REL="$("$PY" - <<'PY'
import csv
with open("artifacts/split_manifest.csv", encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        if r.get("split") == "test":
            print(r["rel_path"])
            break
PY
)"
  CAND="$ORIG_ROOT/$REL"
  if [[ -f "$CAND" ]]; then
    IMG="$CAND"
  else
    IMG="$(ls artifacts/demo_samples/*.jpg 2>/dev/null | head -1 || true)"
    echo "[提示] 正式原图不存在（无 13GB 原图环境），回退到包内演示图: $IMG"
  fi
fi
if [[ ! -f "$IMG" ]]; then
  echo "[ERROR] 演示图片不存在: $IMG" >&2
  exit 1
fi
case "$IMG" in
  "$ORIG_ROOT"/*)
    if "$PY" -c "import torch" >/dev/null 2>&1; then DEEP_OK=1; fi ;;
esac

echo "=================================================================="
echo "  玫瑰花叶病虫害检测系统 · 现场演示（四幕）"
echo "  ENGINE=$ENGINE  K=$K  PY=$PY"
echo "  IMG=$IMG  DEEP_OK=$DEEP_OK"
echo "=================================================================="

# ============================ 第 1 幕 ============================
echo
echo "================ 第 1 幕：单图在线预测与后端/查找切换 ================"
echo "[1-1] 传统 18 维在线预测（heap + hash）"
"$PY" src_py/demo_cli.py --engine "$ENGINE" --image "$IMG" \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv \
  --k "$K" --backend heap --lookup hash

echo
echo "[1-2] 同一张图切 --backend sort：近邻与预测应完全相同，只有比较次数 ops.comparisons 变大"
"$PY" src_py/demo_cli.py --engine "$ENGINE" --image "$IMG" \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv \
  --k "$K" --backend sort --lookup hash

echo
echo "[1-3] 同一张图切 --lookup scan：预测仍不变，lookup 方式改为顺序扫描"
"$PY" src_py/demo_cli.py --engine "$ENGINE" --image "$IMG" \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv \
  --k "$K" --backend heap --lookup scan

if [[ "$DEEP_OK" == "1" ]]; then
  echo
  echo "[1-4] 深度 512 维在线预测（query_deep.py --print-report，heap + hash）"
  "$PY" src_py/query_deep.py --image "$IMG" --k "$K" --backend heap --lookup hash --print-report
  echo
  echo "[1-5] 深度 512 维切 --backend sort：结果应完全一致"
  "$PY" src_py/query_deep.py --image "$IMG" --k "$K" --backend sort --lookup hash --print-report
else
  echo
  echo "[1-4] 跳过深度在线段（原图不在正式数据集根下或当前 Python 无 torch，不影响传统演示）"
fi
pause_if_needed

# ============================ 第 2 幕 ============================
echo
echo "================ 第 2 幕：现场改参数/边界与数据结构自测 ================"
echo "[2-1] test-ae 默认 E=2.0（K=3 → 霜霉病 1；K=1 → 健康叶 3）"
"$ENGINE" test-ae

echo
echo "[2-2] test-ae --e-dist 1.5 --trace（现场把 E 距离从 2.0 改为 1.5 并展开堆 trace）"
"$ENGINE" test-ae --e-dist 1.5 --trace

echo
echo "[2-3] dump-vec 按编号查离线特征向量：R00042（hash）"
"$ENGINE" dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv \
  --sample-id R00042 --lookup hash

echo
echo "[2-3b] dump-vec 查不存在的编号 R99999（应 found=false 并给出中文提示，退出码 0）"
"$ENGINE" dump-vec --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv \
  --sample-id R99999 --lookup hash

echo
echo "[2-4] test-ds 数据结构全量自测（哈希冲突链 / 堆边界 / K>n / HJC 48 项 / 混淆图）"
"$ENGINE" test-ds
pause_if_needed

# ============================ 第 3 幕 ============================
echo
echo "================ 第 3 幕：黑盒恶意改名防泄漏自证 ================"
echo "[3-1] 传统 18 维防泄漏（复制为 Healthy Leaf/0_fake_HealthyLeaf.jpg 后再预测，JSON 应完全一致 passed=true）"
"$PY" src_py/demo_cli.py --engine "$ENGINE" --image "$IMG" \
  --norm-stats artifacts/norm_stats_trad_18.json \
  --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv \
  --k "$K" --anti-leak-test --json

if [[ "$DEEP_OK" == "1" ]]; then
  echo
  echo "[3-2] 深度 512 维防泄漏（query_deep.py --anti-leak）"
  "$PY" src_py/query_deep.py --image "$IMG" --k "$K" --anti-leak
else
  echo
  echo "[3-2] 跳过深度防泄漏段（深度不可用）"
fi

echo
echo "[3-3] 机制：不仅黑盒改名输出一致，C 代码 knn_predict_one 的签名本身就没有文件路径和查询标签入参（物理隔离）"
pause_if_needed

# ============================ 第 4 幕 ============================
echo
echo "================ 第 4 幕：全测试集等价核验与混淆矩阵现场筛选 ================"
echo "[4-1] verify-equiv 深度 512 维全测试集（应 equivalent=true, queries_checked=491）"
"$ENGINE" verify-equiv --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --k "$K"

echo
echo "[4-2] cm-from-csv 现场筛选误分对 true=$FILTER_T -> pred=$FILTER_P（输出到 build/ 下临时文件，不覆盖 outputs/cm_deep.csv）"
mkdir -p build
"$ENGINE" cm-from-csv outputs/pred_deep.csv build/live_demo_cm.csv build/live_demo_mis.csv "$FILTER_T" "$FILTER_P"

echo
echo "ALL DEMO SECTIONS COMPLETED SUCCESSFULLY"
