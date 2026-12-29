# -*- coding: utf-8 -*-
"""C11 核心库（native/rose_core.c）的 ctypes 绑定。

主流程中哈希表、大根堆/归并排序、投票与 KNN 批量预测全部调用本模块；
src/hash_table.py、src/max_heap.py、src/knn.py 的纯 Python 实现只作为对拍校验的参考实现。
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import numpy as np

from label_map import ID2EN, ID2ZH
from scaler import Standardizer

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / "native" / "build"
ID_MAX = 32
CLASSES = 5
K_MAX = 64
METHOD_SORT = 0
METHOD_HEAP = 1
METHOD_TO_INT = {"full_sort": METHOD_SORT, "sort": METHOD_SORT, "heap": METHOD_HEAP}
METHOD_TO_NAME = {METHOD_SORT: "full_sort", METHOD_HEAP: "heap"}


def lib_filename() -> str:
    if sys.platform.startswith("win"):
        return "rose_core.dll"
    if sys.platform == "darwin":
        return "librose_core.dylib"
    return "librose_core.so"


# ----------------------------------------------------------------------------
# ctypes 结构体（与 rose_core.h 一一对应）
# ----------------------------------------------------------------------------
class RoseHTStats(ctypes.Structure):
    _fields_ = [("capacity", ctypes.c_int), ("size", ctypes.c_int), ("collisions", ctypes.c_int),
                ("nonempty", ctypes.c_int), ("max_chain", ctypes.c_int),
                ("probes_total", ctypes.c_longlong), ("hash_calls", ctypes.c_longlong)]


class RoseNeighbor(ctypes.Structure):
    _fields_ = [("dist", ctypes.c_double), ("index", ctypes.c_int), ("id", ctypes.c_char * ID_MAX)]


class RoseSelectStats(ctypes.Structure):
    _fields_ = [("comparisons", ctypes.c_int), ("swaps", ctypes.c_int), ("replacements", ctypes.c_int)]


class RoseVoteResult(ctypes.Structure):
    _fields_ = [("pred", ctypes.c_int), ("votes", ctypes.c_int * CLASSES),
                ("dist_sums", ctypes.c_double * CLASSES), ("tied_on_votes", ctypes.c_int)]


class RoseQueryDetail(ctypes.Structure):
    _fields_ = [("neighbors", RoseNeighbor * K_MAX), ("votes", ctypes.c_int * CLASSES),
                ("dist_sums", ctypes.c_double * CLASSES), ("pred", ctypes.c_int),
                ("tied_on_votes", ctypes.c_int), ("comparisons", ctypes.c_int),
                ("swaps", ctypes.c_int), ("replacements", ctypes.c_int)]


_LIB = None


def load_library(force_reload: bool = False):
    """加载共享库并声明函数签名；共享库不存在时提示先运行 python native/build.py。"""
    global _LIB
    if _LIB is not None and not force_reload:
        return _LIB
    path = BUILD_DIR / lib_filename()
    if not path.exists():
        raise FileNotFoundError(
            f"未找到 C11 核心库 {path}。请先在项目根目录运行：python native/build.py")
    if sys.platform.startswith("win") and hasattr(ctypes, "WinDLL"):
        lib = ctypes.CDLL(str(path))
    else:
        lib = ctypes.CDLL(str(path))
    P_D = ctypes.POINTER(ctypes.c_double)
    P_I = ctypes.POINTER(ctypes.c_int)
    P_C = ctypes.POINTER(ctypes.c_char)
    P_HT = ctypes.c_void_p
    P_NB = ctypes.POINTER(RoseNeighbor)
    P_ST = ctypes.POINTER(RoseSelectStats)
    P_VR = ctypes.POINTER(RoseVoteResult)
    P_DET = ctypes.POINTER(RoseQueryDetail)
    P_HTS = ctypes.POINTER(RoseHTStats)

    lib.rose_next_prime.argtypes = [ctypes.c_int]; lib.rose_next_prime.restype = ctypes.c_int
    lib.rose_ht_create.argtypes = [ctypes.c_int, ctypes.c_int]; lib.rose_ht_create.restype = P_HT
    lib.rose_ht_free.argtypes = [P_HT]; lib.rose_ht_free.restype = None
    lib.rose_ht_insert.argtypes = [P_HT, ctypes.c_char_p, ctypes.c_int]; lib.rose_ht_insert.restype = ctypes.c_int
    lib.rose_ht_search_ex.argtypes = [P_HT, ctypes.c_char_p, P_I, P_I]; lib.rose_ht_search_ex.restype = ctypes.c_int
    lib.rose_ht_search.argtypes = [P_HT, ctypes.c_char_p, P_I]; lib.rose_ht_search.restype = ctypes.c_int
    lib.rose_ht_remove.argtypes = [P_HT, ctypes.c_char_p]; lib.rose_ht_remove.restype = ctypes.c_int
    lib.rose_ht_size.argtypes = [P_HT]; lib.rose_ht_size.restype = ctypes.c_int
    lib.rose_ht_stats.argtypes = [P_HT, P_HTS]; lib.rose_ht_stats.restype = None

    lib.rose_select.argtypes = [P_D, P_C, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                P_NB, P_ST]
    lib.rose_select.restype = ctypes.c_int
    lib.rose_vote.argtypes = [P_I, P_D, ctypes.c_int, P_VR]; lib.rose_vote.restype = ctypes.c_int
    lib.rose_knn_predict.argtypes = [P_D, P_I, P_C, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     P_D, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     P_I, P_DET, P_ST]
    lib.rose_knn_predict.restype = ctypes.c_int
    _LIB = lib
    return lib


def _as_double_ptr(a: np.ndarray):
    return a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))


def _as_int_ptr(a: np.ndarray):
    return a.ctypes.data_as(ctypes.POINTER(ctypes.c_int))


def _as_char_ptr(a: np.ndarray):
    return a.ctypes.data_as(ctypes.POINTER(ctypes.c_char))


def ids_to_array(ids) -> np.ndarray:
    """把编号列表转为连续的 |S32 数组（每个元素 32 字节，与 C 端 id_stride=32 对应）。"""
    out = []
    for s in ids:
        b = str(s).encode("utf-8")
        if len(b) >= ID_MAX:
            raise ValueError(f"编号过长（最多 {ID_MAX - 1} 字节）：{s!r}")
        out.append(b)
    arr = np.ascontiguousarray(out, dtype=f"S{ID_MAX}")
    assert arr.dtype.itemsize == ID_MAX
    return arr


# ----------------------------------------------------------------------------
# 哈希表
# ----------------------------------------------------------------------------
class RoseHashTable:
    """C11 链地址法哈希表：键为样本编号，值为 int（特征库行号）。"""

    def __init__(self, capacity: int, base: int = 131):
        self._lib = load_library()
        self._ptr = self._lib.rose_ht_create(int(capacity), int(base))
        if not self._ptr:
            raise MemoryError("rose_ht_create 失败")
        self.capacity = int(capacity)
        self.base = int(base)

    @classmethod
    def from_values(cls, ids, values, capacity: int | None = None, base: int = 131) -> "RoseHashTable":
        lib = load_library()
        n = len(list(ids))
        cap = capacity or lib.rose_next_prime(2 * n + 1)
        t = cls(cap, base)
        for k, v in zip(ids, values):
            t.insert(k, v)
        return t

    def insert(self, key: str, value: int) -> int:
        """返回 1 新增，0 覆盖已有键，-1 错误。"""
        rc = self._lib.rose_ht_insert(self._ptr, str(key).encode("utf-8"), int(value))
        if rc < 0:
            raise MemoryError("rose_ht_insert 失败")
        return int(rc)

    def search(self, key: str, default=None):
        val = ctypes.c_int(0)
        rc = self._lib.rose_ht_search(self._ptr, str(key).encode("utf-8"), ctypes.byref(val))
        return int(val.value) if rc == 1 else default

    def search_ex(self, key: str) -> dict:
        """返回 {found, value, probes, bucket}；probes 为链上比较次数。"""
        val = ctypes.c_int(0)
        probes = ctypes.c_int(0)
        rc = self._lib.rose_ht_search_ex(self._ptr, str(key).encode("utf-8"),
                                         ctypes.byref(val), ctypes.byref(probes))
        # 单独计算桶号用于展示（不改变哈希表状态，不调用 C 端计数器）
        h = 0
        for ch in str(key).encode("utf-8"):
            h = (h * self.base + ch) % self.capacity
        return {"key": str(key), "bucket": h, "probes": int(probes.value),
                "found": bool(rc == 1), "value": int(val.value) if rc == 1 else None}

    def remove(self, key: str) -> bool:
        return bool(self._lib.rose_ht_remove(self._ptr, str(key).encode("utf-8")))

    def __len__(self) -> int:
        return int(self._lib.rose_ht_size(self._ptr))

    def __contains__(self, key: str) -> bool:
        return self.search(key) is not None

    def stats(self) -> dict:
        st = RoseHTStats()
        self._lib.rose_ht_stats(self._ptr, ctypes.byref(st))
        out = {"capacity": int(st.capacity), "size": int(st.size), "collisions_on_insert": int(st.collisions),
               "nonempty_buckets": int(st.nonempty), "max_chain": int(st.max_chain),
               "probes_total": int(st.probes_total), "hash_calls": int(st.hash_calls),
               "load_factor": round(st.size / st.capacity, 4) if st.capacity else 0.0}
        alpha = st.size / st.capacity if st.capacity else 0.0
        out["theoretical_asl"] = round(1 + alpha / 2, 4)
        return out

    def bucket_keys(self, bucket: int) -> list[str]:
        """调试/报告用：借助一次顺序导出列出某桶中的键（不参与分类）。"""
        # C 端未直接导出桶内容；用候选键逐一 search_ex 过滤得到同桶键，仅测试时使用
        raise NotImplementedError("bucket_keys 需在测试中通过候选键 search_ex 获取")

    def close(self):
        if getattr(self, "_ptr", None):
            self._lib.rose_ht_free(self._ptr)
            self._ptr = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# 近邻筛选 / 投票（独立函数，便于单元测试与实验计时）
# ----------------------------------------------------------------------------
def rose_select(dists, ids, k: int, method: str = "heap"):
    """对单个查询的距离数组做近邻筛选，返回 ([(dist, index, id), ...], stats)。"""
    lib = load_library()
    d = np.ascontiguousarray(dists, dtype=np.float64)
    ids_arr = ids_to_array(ids)
    n = d.shape[0]
    m = METHOD_TO_INT[method]
    out = (RoseNeighbor * k)()
    st = RoseSelectStats()
    rc = lib.rose_select(_as_double_ptr(d), _as_char_ptr(ids_arr), ID_MAX, n, int(k), m, out, ctypes.byref(st))
    if rc != 0:
        raise ValueError(f"rose_select 参数错误（n={n}, k={k}, method={method}）")
    res = [(float(out[i].dist), int(out[i].index), out[i].id.decode("utf-8")) for i in range(k)]
    return res, {"comparisons": int(st.comparisons), "swaps": int(st.swaps),
                 "replacements": int(st.replacements)}


def rose_vote(labels, dists) -> dict:
    lib = load_library()
    lab = np.ascontiguousarray(labels, dtype=np.int32)
    dst = np.ascontiguousarray(dists, dtype=np.float64)
    k = int(lab.shape[0])
    out = RoseVoteResult()
    rc = lib.rose_vote(_as_int_ptr(lab), _as_double_ptr(dst), k, ctypes.byref(out))
    if rc != 0:
        raise ValueError("rose_vote 参数错误")
    return {"pred": int(out.pred), "votes": [int(x) for x in out.votes],
            "dist_sums": [float(x) for x in out.dist_sums],
            "tied_on_votes": bool(out.tied_on_votes)}


# ----------------------------------------------------------------------------
# 高层 KNN 分类器（C11 核心）
# ----------------------------------------------------------------------------
class RoseKNN:
    """C11 实现的 KNN：标准化在 Python 完成，距离/筛选/投票/批量预测在 C11 中完成。"""

    def __init__(self, k: int = 5, method: str = "heap"):
        self.k = int(k)
        self.method = method
        self.X: np.ndarray | None = None
        self.X_raw: np.ndarray | None = None
        self.y: np.ndarray | None = None
        self.ids: list[str] = []
        self.ids_arr: np.ndarray | None = None
        self.scaler: Standardizer | None = None
        self.n = 0
        self.d = 0
        self._lib = load_library()

    def fit(self, X_raw, y, ids) -> "RoseKNN":
        X_raw = np.asarray(X_raw, dtype=np.float64)
        if X_raw.ndim != 2:
            raise ValueError("X_raw 必须为二维特征矩阵")
        y = np.asarray(y, dtype=np.int32)
        ids = [str(s) for s in ids]
        if X_raw.shape[0] != len(y) or len(ids) != len(y):
            raise ValueError("特征、标签与编号数量不一致")
        if len(set(ids)) != len(ids):
            raise ValueError("训练样本编号存在重复")
        if not (1 <= self.k <= len(ids)):
            raise ValueError(f"K={self.k} 超过训练样本数 {len(ids)}")
        if self.k > K_MAX:
            raise ValueError(f"K 不能超过 {K_MAX}")
        self.scaler = Standardizer().fit(X_raw)
        self.X_raw = np.ascontiguousarray(X_raw, dtype=np.float64)
        self.X = np.ascontiguousarray(self.scaler.transform(X_raw), dtype=np.float64)
        self.y = np.ascontiguousarray(y, dtype=np.int32)
        self.ids = ids
        self.ids_arr = ids_to_array(ids)
        self.n, self.d = self.X.shape
        return self

    def _prepare_query(self, Q_raw) -> np.ndarray:
        Q = self.scaler.transform(np.asarray(Q_raw, dtype=np.float64))
        if Q.ndim == 1:
            Q = Q.reshape(1, -1)
        if Q.shape[1] != self.d:
            raise ValueError(f"查询特征维度 {Q.shape[1]} 与训练特征维度 {self.d} 不一致")
        return np.ascontiguousarray(Q, dtype=np.float64)

    def predict_batch(self, Q_raw, k: int | None = None, method: str | None = None,
                      return_stats: bool = False):
        """批量预测（C11 rose_knn_predict），返回预测编号数组；可选返回累计操作统计。"""
        k = self.k if k is None else int(k)
        method = self.method if method is None else method
        if not (1 <= k <= self.n) or k > K_MAX:
            raise ValueError(f"K={k} 不合法（训练样本数 {self.n}）")
        Q = self._prepare_query(Q_raw)
        m = Q.shape[0]
        pred = np.zeros(m, dtype=np.int32)
        st = RoseSelectStats()
        m_int = METHOD_TO_INT[method]
        rc = self._lib.rose_knn_predict(_as_double_ptr(self.X), _as_int_ptr(self.y),
                                        _as_char_ptr(self.ids_arr), ID_MAX, self.n, self.d,
                                        _as_double_ptr(Q), m, k, m_int, _as_int_ptr(pred), None,
                                        ctypes.byref(st))
        if rc != 0:
            raise RuntimeError("rose_knn_predict 调用失败")
        if return_stats:
            return pred, {"comparisons": int(st.comparisons), "swaps": int(st.swaps),
                          "replacements": int(st.replacements), "n_queries": m, "k": k,
                          "method": method}
        return pred

    @staticmethod
    def _detail_to_dict(det: RoseQueryDetail, k: int, y_train: np.ndarray, method: str) -> dict:
        nbs = []
        for i in range(k):
            nb = det.neighbors[i]
            lab = int(y_train[int(nb.index)])
            nbs.append({"rank": i + 1, "sample_id": nb.id.decode("utf-8"), "index": int(nb.index),
                        "dist": float(nb.dist), "label": lab, "en": ID2EN[lab], "zh": ID2ZH[lab]})
        pred = int(det.pred)
        return {
            "k": int(k), "method": method, "pred": pred, "pred_en": ID2EN[pred], "pred_zh": ID2ZH[pred],
            "votes": [int(x) for x in det.votes],
            "dist_sums": [float(x) for x in det.dist_sums],
            "tied_on_votes": bool(det.tied_on_votes), "neighbors": nbs,
            "heap_comparisons": int(det.comparisons), "heap_swaps": int(det.swaps),
            "heap_replacements": int(det.replacements),
        }

    def predict_one(self, q_raw, k: int | None = None, method: str | None = None,
                    return_detail: bool = False):
        """单样本预测；return_detail=True 时返回近邻、票数、距离和与操作计数。"""
        k = self.k if k is None else int(k)
        method = self.method if method is None else method
        if not (1 <= k <= self.n) or k > K_MAX:
            raise ValueError(f"K={k} 不合法（训练样本数 {self.n}）")
        Q = self._prepare_query(np.asarray(q_raw, dtype=np.float64).reshape(1, -1))
        pred = np.zeros(1, dtype=np.int32)
        det = RoseQueryDetail()
        m_int = METHOD_TO_INT[method]
        rc = self._lib.rose_knn_predict(_as_double_ptr(self.X), _as_int_ptr(self.y),
                                        _as_char_ptr(self.ids_arr), ID_MAX, self.n, self.d,
                                        _as_double_ptr(Q), 1, k, m_int, _as_int_ptr(pred),
                                        ctypes.byref(det), None)
        if rc != 0:
            raise RuntimeError("rose_knn_predict 调用失败")
        if not return_detail:
            return int(pred[0])
        return self._detail_to_dict(det, k, self.y, method)

    def predict_raw_details(self, Q_raw, k: int | None = None, method: str | None = None):
        """对 m 个查询返回详细结果列表（一次 C 调用，details 数组长度为 m）。"""
        k = self.k if k is None else int(k)
        method = self.method if method is None else method
        Q = self._prepare_query(Q_raw)
        m = Q.shape[0]
        pred = np.zeros(m, dtype=np.int32)
        dets = (RoseQueryDetail * m)()
        st = RoseSelectStats()
        rc = self._lib.rose_knn_predict(_as_double_ptr(self.X), _as_int_ptr(self.y),
                                        _as_char_ptr(self.ids_arr), ID_MAX, self.n, self.d,
                                        _as_double_ptr(Q), m, k, METHOD_TO_INT[method],
                                        _as_int_ptr(pred), dets, ctypes.byref(st))
        if rc != 0:
            raise RuntimeError("rose_knn_predict 调用失败")
        out = [self._detail_to_dict(dets[i], k, self.y, method) for i in range(m)]
        return out, {"comparisons": int(st.comparisons), "swaps": int(st.swaps),
                     "replacements": int(st.replacements)}


if __name__ == "__main__":
    lib = load_library()
    print("loaded:", BUILD_DIR / lib_filename())
    print("next_prime(4916) =", lib.rose_next_prime(4916))
