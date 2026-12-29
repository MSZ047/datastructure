# -*- coding: utf-8 -*-
"""自编 K 近邻分类器（方案三核心算法）。

两种等价的近邻检索方式：
    full_sort : 计算全部距离后完整排序，取前 K 个（基准）
    heap      : 用容量为 K 的自编大根堆筛选，仅当新样本优于堆顶时替换并下沉

投票规则（任务书）：
    先比票数；票数相同比“同类邻居距离之和”，小者优先；仍相同取类别编号较小者。
    邻居排序按 (距离, 样本编号)，等距时优先保留编号较小者。
"""
from __future__ import annotations

import numpy as np

from hash_table import HashTable
from label_map import ID2ZH, CLASSES
from max_heap import MaxHeap
from scaler import Standardizer

N_CLASSES = len(CLASSES)
_EPS = 1e-12


# ----------------------------------------------------------------------------
# 距离与近邻筛选
# ----------------------------------------------------------------------------
def euclidean_to_all(X: np.ndarray, q: np.ndarray) -> np.ndarray:
    """向量化计算查询向量 q 到训练矩阵 X 每行的欧氏距离。"""
    diff = X - q
    return np.sqrt(np.einsum("ij,ij->i", diff, diff))


def select_full_sort(dists, sample_ids, k: int) -> list[tuple[float, str]]:
    """基准：完整排序，按 (距离, 编号) 升序取前 K。"""
    if k > len(dists):
        raise ValueError(f"K={k} 超过训练样本数 {len(dists)}")
    pairs = [(float(d), str(sid)) for d, sid in zip(dists, sample_ids)]
    pairs.sort(key=lambda x: (x[0], x[1]))
    return pairs[:k]


def select_heap(dists, sample_ids, k: int) -> tuple[list[tuple[float, str]], MaxHeap]:
    """大根堆筛选：返回排序后的 K 个最近邻及堆对象（含比较/交换次数）。"""
    if k > len(dists):
        raise ValueError(f"K={k} 超过训练样本数 {len(dists)}")
    heap = MaxHeap(k)
    for d, sid in zip(dists, sample_ids):
        heap.push(float(d), str(sid))
    return heap.sorted_items(), heap


def select_neighbors(dists, sample_ids, k: int, method: str = "heap"):
    if method == "full_sort":
        return select_full_sort(dists, sample_ids, k), None
    if method == "heap":
        return select_heap(dists, sample_ids, k)
    raise ValueError(f"未知的近邻检索方式：{method}")


# ----------------------------------------------------------------------------
# 投票
# ----------------------------------------------------------------------------
def vote(neighbors: list[tuple[float, int]], k_classes: int = N_CLASSES) -> dict:
    """neighbors: [(dist, label), ...]，返回票数、类内距离和与最终类别。"""
    votes = [0] * k_classes
    dist_sums = [0.0] * k_classes
    for d, y in neighbors:
        votes[y] += 1
        dist_sums[y] += d
    max_vote = max(votes)
    candidates = [c for c in range(k_classes) if votes[c] == max_vote]
    # 票数并列时仅在同票类别间比较类内距离和
    best = min(candidates, key=lambda c: (round(dist_sums[c], 12), c))
    return {
        "pred": best,
        "votes": votes,
        "dist_sums": dist_sums,
        "tied_on_votes": len(candidates) > 1,
        "candidates": candidates,
    }


# ----------------------------------------------------------------------------
# 分类器（纯 Python 参考实现，仅用于与 C11 核心对拍）
# ----------------------------------------------------------------------------
class KNNClassifier:
    """自编 KNN。哈希表按样本编号索引特征库中的行号与标签路径。"""

    def __init__(self, k: int = 5, method: str = "heap"):
        self.k = int(k)
        self.method = method
        self.X_raw: np.ndarray | None = None      # 原始训练特征（按编号定位后重新标准化）
        self.X: np.ndarray | None = None          # 标准化后的训练特征
        self.ids: list[str] = []
        self.table: HashTable | None = None       # 编号 -> 样本记录（行号/标签/路径）
        self.scaler: Standardizer | None = None
        self._id2row: dict[str, int] = {}         # 仅用于建表阶段，不参与预测查找

    # ---------------------------------------------------------------- 训练
    def fit(self, X_raw: np.ndarray, y: np.ndarray, ids, paths=None) -> "KNNClassifier":
        X_raw = np.asarray(X_raw, dtype=np.float64)
        y = np.asarray(y, dtype=int)
        ids = [str(s) for s in ids]
        if len(ids) != X_raw.shape[0] or len(y) != X_raw.shape[0]:
            raise ValueError("特征、标签与编号数量不一致")
        if len(set(ids)) != len(ids):
            raise ValueError("训练样本编号存在重复")
        if self.k > len(ids):
            raise ValueError(f"K={self.k} 超过训练样本数 {len(ids)}")
        self.scaler = Standardizer().fit(X_raw)
        self.X_raw = X_raw.copy()
        self.X = self.scaler.transform(X_raw)
        self.ids = ids
        # 特征库索引：容量取 >= 2n 的素数（4099 适用于 n<=2000；更大规模自动取 2n 以上）
        cap = 4099 if len(ids) <= 2000 else _next_prime(2 * len(ids) + 1)
        self.table = HashTable(capacity=cap)
        self._id2row = {}
        for row, sid in enumerate(ids):
            rec = {
                "row": row,
                "label": int(y[row]),
                "path": "" if paths is None else str(paths[row]),
                "id": sid,
            }
            self.table.insert(sid, rec)
            self._id2row[sid] = row
        return self

    # ---------------------------------------------------------------- 预测
    def predict_one(self, q_raw: np.ndarray, k: int | None = None,
                    method: str | None = None, detail: bool = False) -> dict:
        """输入单张图像的特征向量（未标准化），返回预测编号与中间结果。"""
        if self.X is None or self.table is None or self.scaler is None:
            raise RuntimeError("请先调用 fit()")
        k = self.k if k is None else int(k)
        method = self.method if method is None else method
        if k > len(self.ids):
            raise ValueError(f"K={k} 超过训练样本数 {len(self.ids)}")
        q = self.scaler.transform(np.asarray(q_raw, dtype=np.float64).reshape(1, -1))[0]
        dists = euclidean_to_all(self.X, q)
        neighbors, heap = select_neighbors(dists, self.ids, k, method)
        # 通过哈希表按编号取回邻居标签（体现编号索引与堆的协作）
        labeled = []
        for d, sid in neighbors:
            rec = self.table.search(sid)
            if rec is None:  # 理论上不会发生；若发生说明索引与特征库不一致
                raise RuntimeError(f"哈希表查不到训练样本 {sid}")
            labeled.append((d, rec["label"], sid))
        vinfo = vote([(d, y) for d, y, _ in labeled])
        out = {
            "pred": vinfo["pred"],
            "pred_en": CLASSES[vinfo["pred"]]["en"],
            "pred_zh": ID2ZH[vinfo["pred"]],
            "neighbors": labeled,
            "votes": vinfo["votes"],
            "dist_sums": vinfo["dist_sums"],
            "tied_on_votes": vinfo["tied_on_votes"],
            "candidates": vinfo["candidates"],
            "k": k,
            "method": method,
        }
        if heap is not None:
            out["heap_comparisons"] = heap.comparisons
            out["heap_swaps"] = heap.swaps
            out["heap_replacements"] = heap.replacements
        if detail:
            out["heap"] = heap
            out["dists"] = dists
        return out

    def predict_by_id(self, sample_id: str, **kwargs) -> dict:
        """按编号用哈希表定位特征记录后再预测（用于单图演示与现场核验）。"""
        rec = self.table.search(sample_id)
        if rec is None:
            raise KeyError(f"哈希表中不存在编号：{sample_id!r}")
        return self.predict_one(self.X_raw[rec["row"]], **kwargs)

    # ---------------------------------------------------------------- 批量
    def predict_batch(self, X_raw: np.ndarray, k: int | None = None,
                      method: str | None = None, verbose: bool = False) -> list[dict]:
        results = []
        for i in range(X_raw.shape[0]):
            results.append(self.predict_one(X_raw[i], k=k, method=method))
            if verbose and (i + 1) % 100 == 0:
                print(f"  已预测 {i + 1}/{X_raw.shape[0]}", flush=True)
        return results


def _next_prime(n: int) -> int:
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
