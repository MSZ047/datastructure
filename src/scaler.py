# -*- coding: utf-8 -*-
"""特征标准化：均值/标准差只从训练集估计，零方差维度置零。"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Standardizer:
    mean: np.ndarray | None = None
    std: np.ndarray | None = None
    zero_var_dims: list[int] = field(default_factory=list)

    def fit(self, X: np.ndarray, eps: float = 1e-8) -> "Standardizer":
        X = np.asarray(X, dtype=np.float64)
        self.mean = X.mean(axis=0)
        raw_std = X.std(axis=0)
        self.zero_var_dims = [int(i) for i in np.where(raw_std < eps)[0]]
        self.std = np.where(raw_std < eps, 0.0, raw_std)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        """z = (x - mean) / std；训练集中零方差的维度置 0。"""
        X = np.asarray(X, dtype=np.float64)
        if self.mean is None or self.std is None:
            raise RuntimeError("请先调用 fit()")
        single = X.ndim == 1
        if single:
            X = X.reshape(1, -1)
        z = np.zeros_like(X)
        valid = self.std > 0
        if valid.any():
            z[:, valid] = (X[:, valid] - self.mean[valid]) / self.std[valid]
        # 零方差维度固定输出 0
        return z[0] if single else z

    def to_dict(self) -> dict:
        return {"mean": self.mean.tolist(), "std": self.std.tolist(),
                "zero_var_dims": self.zero_var_dims}
