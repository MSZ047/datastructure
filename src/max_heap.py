# -*- coding: utf-8 -*-
"""自编大根堆：容量为 K，用于维护距离查询点最近的 K 个训练样本。

堆序定义（“越大越差”）：
    关键字为二元组 (dist, sample_id)。dist 大者更差；dist 相等时编号大者更差。
    父结点永远不优于任一孩子，堆顶 heap[0] 是当前保留集合中最差的邻居。

因此：
    * 堆未满：直接入堆并上浮；
    * 堆已满：仅当新样本优于堆顶（dist 更小，或等距且编号更小）时替换堆顶并下沉；
    * 等距时编号较大的新样本无法替换堆顶，保证“等距优先保留编号较小者”。
"""
from __future__ import annotations


def is_worse(a, b) -> bool:
    """a 是否比 b 更差（应更靠近堆顶）。元素格式 (dist, sample_id)。"""
    return a[0] > b[0] or (a[0] == b[0] and a[1] > b[1])


class MaxHeap:
    """大根堆（数组下标从 0 开始，孩子为 2i+1、2i+2）。"""

    __slots__ = ("capacity", "heap", "comparisons", "swaps", "replacements")

    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("容量 K 必须为正整数")
        self.capacity = int(capacity)
        self.heap: list[tuple[float, str]] = []
        # 以下计数器只用于第 5 章“关键操作次数”的统计，不影响逻辑
        self.comparisons = 0
        self.swaps = 0
        self.replacements = 0

    def __len__(self) -> int:
        return len(self.heap)

    def is_full(self) -> bool:
        return len(self.heap) >= self.capacity

    def top(self):
        return self.heap[0] if self.heap else None

    # ------------------------------------------------------------------ 上浮
    def _sift_up(self, i: int) -> None:
        heap = self.heap
        item = heap[i]
        while i > 0:
            parent = (i - 1) // 2
            self.comparisons += 1
            if is_worse(item, heap[parent]):
                heap[i] = heap[parent]
                i = parent
                self.swaps += 1
            else:
                break
        heap[i] = item

    # ------------------------------------------------------------------ 下沉
    def _sift_down(self, i: int) -> None:
        heap = self.heap
        n = len(heap)
        item = heap[i]
        half = n // 2
        while i < half:
            left = 2 * i + 1
            right = left + 1
            child = left
            self.comparisons += 1
            if right < n and is_worse(heap[right], heap[left]):
                child = right
            self.comparisons += 1
            if is_worse(heap[child], item):
                heap[i] = heap[child]
                i = child
                self.swaps += 1
            else:
                break
        heap[i] = item

    # ------------------------------------------------------------------ 插入
    def push(self, dist: float, sample_id: str) -> bool:
        """按最近邻筛选规则处理一个候选 (dist, sample_id)。

        返回 True 表示该候选最终被保留在堆中（或替换了堆顶）。
        """
        item = (float(dist), sample_id)
        if len(self.heap) < self.capacity:
            self.heap.append(item)
            self._sift_up(len(self.heap) - 1)
            return True
        root = self.heap[0]
        self.comparisons += 1
        if is_worse(item, root):
            # 新样本不优于堆顶（含等距且编号更大的情况）：直接丢弃
            return False
        self.heap[0] = item
        self.replacements += 1
        self._sift_down(0)
        return True

    # ------------------------------------------------------------------ 输出
    def sorted_items(self) -> list[tuple[float, str]]:
        """返回按 (距离升序, 编号升序) 排列的邻居列表（堆本身不要求有序）。"""
        return sorted(self.heap, key=lambda x: (x[0], x[1]))

    def levels(self) -> list[list[tuple[float, str]]]:
        """按层输出堆，便于报告中的操作前后对照图使用。"""
        out, start = [], 0
        n = len(self.heap)
        while start < n:
            width = start + 1
            out.append(self.heap[start:start + width])
            start += width
        return out
