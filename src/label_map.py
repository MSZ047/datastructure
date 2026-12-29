# -*- coding: utf-8 -*-
"""类别编号的统一映射（任务书第 1 页）。

预测时只允许使用图像内容；类别英文名仅用于读取训练标签和核对结果。
"""
from __future__ import annotations

import re

# 编号 0-4 为课程统一约定，顺序固定，不依赖文件夹读取顺序
CLASSES = [
    {"id": 0, "en": "Black Spot", "zh": "黑斑病"},
    {"id": 1, "en": "Downy Mildew", "zh": "霜霉病"},
    {"id": 2, "en": "Dry Leaf", "zh": "干叶"},
    {"id": 3, "en": "Healthy Leaf", "zh": "健康叶"},
    {"id": 4, "en": "Insect Hole", "zh": "虫孔"},
]
ID2EN = {c["id"]: c["en"] for c in CLASSES}
ID2ZH = {c["id"]: c["zh"] for c in CLASSES}
EN2ID = {c["en"]: c["id"] for c in CLASSES}
ZH2ID = {c["zh"]: c["id"] for c in CLASSES}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


# 兼容下划线、连字符、大小写及少量常见别名；未知目录不默认归入任何类别
_ALIASES = {
    "blackspot": 0,
    "blacksport": 0,          # Kaggle 原数据 Test/Black Sport 目录拼写如此
    "blacksports": 0,
    "blackspots": 0,
    "blackspotdisease": 0,
    "downymildew": 1,
    "downymildewleaf": 1,
    "dryleaf": 2,
    "dry": 2,
    "healthyleaf": 3,
    "healthy": 3,
    "insecthole": 4,
    "insectholes": 4,
    "insectbite": 4,
    "insectdamage": 4,
}
_NORM_EN2ID = {_norm(c["en"]): c["id"] for c in CLASSES}


def folder_to_id(folder_name: str) -> int | None:
    """把类别目录名映射为 0-4；无法确定时返回 None（单独登记，不默认归入健康叶）。"""
    key = _norm(folder_name)
    if key in _NORM_EN2ID:
        return _NORM_EN2ID[key]
    return _ALIASES.get(key)


def id_to_en(cid: int) -> str:
    return ID2EN[int(cid)]


def id_to_zh(cid: int) -> str:
    return ID2ZH[int(cid)]


def id_to_pair(cid: int) -> tuple[int, str, str]:
    cid = int(cid)
    return cid, ID2EN[cid], ID2ZH[cid]
