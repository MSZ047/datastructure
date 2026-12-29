# -*- coding: utf-8 -*-
"""评价指标：准确率、5x5 混淆矩阵、逐类 P/R/F1、逐图预测 CSV。"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from label_map import CLASSES, ID2EN, ID2ZH


def confusion_matrix(y_true, y_pred, n_classes: int = 5) -> np.ndarray:
    """行为真实类、列为预测类。"""
    cm = np.zeros((n_classes, n_classes), dtype=int)
    for t, p in zip(y_true, y_pred):
        cm[int(t), int(p)] += 1
    return cm


def accuracy(y_true, y_pred) -> float:
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    return float((y_true == y_pred).mean()) if len(y_true) else 0.0


def per_class_metrics(cm: np.ndarray) -> list[dict]:
    out = []
    for c in range(cm.shape[0]):
        tp = int(cm[c, c])
        fn = int(cm[c, :].sum() - tp)
        fp = int(cm[:, c].sum() - tp)
        support = int(cm[c, :].sum())
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        out.append({
            "id": c, "en": ID2EN[c], "zh": ID2ZH[c], "support": support,
            "correct": tp, "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4),
        })
    return out


def save_predictions(path: Path, rows: list[dict]):
    """逐图预测 CSV（UTF-8-SIG，Excel 可直接打开中文）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["sample_id", "split", "true_label", "true_en", "true_zh",
              "pred_label", "pred_en", "pred_zh", "correct", "k", "method", "path"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def cm_markdown_table(cm: np.ndarray) -> str:
    lines = ["| 真实\\预测 | 0 | 1 | 2 | 3 | 4 | 行合计 |", "|---|---|---|---|---|---|---|"]
    for i, c in enumerate(CLASSES):
        lines.append(f"| {i} {c['zh']} | " + " | ".join(str(int(x)) for x in cm[i]) + f" | {int(cm[i].sum())} |")
    lines.append("| 列合计 | " + " | ".join(str(int(cm[:, j].sum())) for j in range(cm.shape[1])) + f" | {int(cm.sum())} |")
    return "\n".join(lines)
