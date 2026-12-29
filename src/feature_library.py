# -*- coding: utf-8 -*-
"""特征库：以样本编号为键、用自编哈希表索引整份特征矩阵的行记录。

记录字段：
    row     : 特征矩阵行号（与 data/features_*.npz 的 X 行一一对应）
    label   : 真实类别 0-4
    split   : train / val / test
    path    : 原图相对路径
    id      : 样本编号（如 S0001）

分类时：
    1) 待预测图像的编号（或单图流程临时分配的编号）在库中查到特征行；
    2) KNN 的近邻筛选返回 K 个邻居编号，再用训练库哈希表取回标签；
    3) 检索不存在的编号返回 None，由调用方给出提示。
"""
from __future__ import annotations

from pathlib import Path

from hash_table import HashTable


def next_prime(n: int) -> int:
    def is_prime(x: int) -> bool:
        if x < 2:
            return False
        if x % 2 == 0:
            return x == 2
        p = 3
        while p * p <= x:
            if x % p == 0:
                return False
            p += 2
        return True

    while not is_prime(n):
        n += 1
    return n


def build_feature_library(ids, labels, splits, paths, capacity: int | None = None,
                          base: int = 131) -> HashTable:
    """建立编号 -> 特征行记录 的哈希表；容量默认取 >= 2n 的最小素数。"""
    n = len(ids)
    capacity = capacity or next_prime(2 * n + 1)
    table = HashTable(capacity=capacity, base=base)
    for row, sid in enumerate(ids):
        table.insert(str(sid), {
            "row": row, "label": int(labels[row]), "split": str(splits[row]),
            "path": str(paths[row]), "id": str(sid),
        })
    return table


def find_collision_pair(table: HashTable):
    """在已插入的真实编号中找一对落入同一桶的键，用于现场核验冲突链。"""
    for idx, chain in enumerate(table.buckets):
        if len(chain) >= 2:
            return {"bucket": idx, "keys": [chain[0][0], chain[1][0]], "chain_len": len(chain)}
    return None


def lookup_trace(table: HashTable, key: str) -> dict:
    """返回一次查找的桶号、探测次数与是否命中，便于报告展示。"""
    # 独立重算桶号并按链地址法逐结点探测（不依赖私有实现细节，便于报告展示）
    h = 0
    for ch in key:
        h = (h * table.base + ord(ch)) % table.capacity
    trace = {"key": key, "bucket": h, "probes": 0, "found": False, "value": None}
    for node in table.buckets[h]:
        trace["probes"] += 1
        if node[0] == key:
            trace["found"] = True
            trace["value"] = node[1]
            break
    return trace


def sequential_scan(rows: list[dict], key: str):
    """基准：顺序扫描列表查找编号。返回 (记录或 None, 比较次数)。"""
    probes = 0
    for rec in rows:
        probes += 1
        if rec["id"] == key:
            return rec, probes
    return None, probes
