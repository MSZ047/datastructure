# -*- coding: utf-8 -*-
"""自编哈希表：以图像编号（如 "S0001"）为键，链地址法处理冲突。

核心操作均为自行实现，不依赖 Python dict 完成查找：
    _hash(key)        多项式滚动哈希，映射到 [0, capacity)
    insert(key, val)  头插法插入桶链
    search(key)       沿桶链比较完整键，返回 value 或 None
    remove(key)       删除结点（可选）
另外提供 bucket_stats() 记录冲突链长度，供报告统计使用。
"""
from __future__ import annotations

from dataclasses import dataclass


class HashTable:
    """链地址法哈希表。

    参数
    ----
    capacity : int
        桶数组长度，建议取大于 2 * 预估元素数的素数，使装填因子 <= 0.5。
    base : int
        多项式哈希的基数（取 131，大于 ASCII 可打印字符范围，减少短键冲突）。
    """

    __slots__ = ("capacity", "base", "buckets", "size", "collisions",
                 "probe_count", "hash_calls")

    def __init__(self, capacity: int = 4099, base: int = 131):
        if capacity <= 0:
            raise ValueError("capacity 必须为正整数")
        self.capacity = int(capacity)
        self.base = int(base)
        self.buckets: list[list[list]] = [[] for _ in range(self.capacity)]
        self.size = 0
        self.collisions = 0      # 发生桶冲突的插入次数（新键落入非空桶）
        self.probe_count = 0     # 累计比较结点次数（用于统计平均查找长度 ASL）
        self.hash_calls = 0

    # ------------------------------------------------------------------ 哈希
    def _hash(self, key: str) -> int:
        """除留余数法 + 多项式滚动哈希：h = (h * base + ord(ch)) % capacity。"""
        if not isinstance(key, str) or key == "":
            raise TypeError("键必须为非空字符串")
        h = 0
        for ch in key:
            h = (h * self.base + ord(ch)) % self.capacity
        self.hash_calls += 1
        return h

    # ------------------------------------------------------------------ 插入
    def insert(self, key: str, value) -> None:
        """插入键值对；键已存在时覆盖旧值并抛出提示性异常由调用方决定处理。"""
        idx = self._hash(key)
        chain = self.buckets[idx]
        if chain:
            self.collisions += 1
            for node in chain:
                if node[0] == key:
                    node[1] = value      # 键重复：覆盖，不新增元素
                    return
        chain.insert(0, [key, value])     # 头插法
        self.size += 1

    # ------------------------------------------------------------------ 查找
    def search(self, key: str):
        """按编号查找；找到返回 value，不存在返回 None，并记录比较次数。"""
        idx = self._hash(key)
        for node in self.buckets[idx]:
            self.probe_count += 1
            if node[0] == key:
                return node[1]
        return None

    def contains(self, key: str) -> bool:
        return self.search(key) is not None

    # ------------------------------------------------------------------ 删除
    def remove(self, key: str) -> bool:
        idx = self._hash(key)
        chain = self.buckets[idx]
        for pos, node in enumerate(chain):
            if node[0] == key:
                chain.pop(pos)
                self.size -= 1
                return True
        return False

    def __len__(self) -> int:
        return self.size

    def __contains__(self, key: str) -> bool:
        return self.contains(key)

    def __getitem__(self, key: str):
        val = self.search(key)
        if val is None:
            raise KeyError(f"编号不存在：{key!r}")
        return val

    # ------------------------------------------------------------------ 统计
    def bucket_stats(self) -> dict:
        lengths = [len(b) for b in self.buckets]
        used = sum(1 for x in lengths if x > 0)
        return {
            "capacity": self.capacity,
            "size": self.size,
            "load_factor": round(self.size / self.capacity, 4),
            "nonempty_buckets": used,
            "max_chain": max(lengths) if lengths else 0,
            "collisions_on_insert": self.collisions,
            # 链地址法等概率假设下，成功查找期望比较次数约为 1 + alpha/2
            "theoretical_asl": round(1 + (self.size / self.capacity) / 2, 4),
            "recorded_probes": self.probe_count,
            "hash_calls": self.hash_calls,
        }
