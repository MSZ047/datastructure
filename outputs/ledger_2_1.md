# 2.1 节样本清点核算表（HJC Plan）

数据来源：`F:\选题3-数据集\ros\Original_Rose_leaf_Disease_Dataset.zip` 解压到 `data/real/`，逐目录统计实收原图；划分结果取 `data/split.csv`（2,458 行）与 `data/inventory.json`。

| 编号 | 英文类别 | 中文名 | 实收原图数 | 排除数 | 训练 | 验证 | 测试 | 核算等式（实收 − 排除 = 训练 + 验证 + 测试） | 结果 |
|---:|---|---|---:|---:|---:|---:|---:|---|---|
| 0 | Black Spot | 黑斑病 | 335 | 0 | 335 | 232 | 34 | 69 | 335 − 0 = 335 = 232 + 34 + 69 | 通过 |
| 1 | Downy Mildew | 霜霉病 | 316 | 0 | 316 | 222 | 31 | 63 | 316 − 0 = 316 = 222 + 31 + 63 | 通过 |
| 2 | Dry Leaf | 干叶 | 712 | 0 | 712 | 499 | 71 | 142 | 712 − 0 = 712 = 499 + 71 + 142 | 通过 |
| 3 | Healthy Leaf | 健康叶 | 668 | 0 | 668 | 468 | 66 | 134 | 668 − 0 = 668 = 468 + 66 + 134 | 通过 |
| 4 | Insect Hole | 虫孔 | 427 | 0 | 427 | 299 | 43 | 85 | 427 − 0 = 427 = 299 + 43 + 85 | 通过 |
| 合计 | 5 类 | 全部类别 | 2458 | 0 | 2458 | 1720 | 245 | 493 | 2458 − 0 = 2458 = 1720 + 245 + 493 | 通过 |

逐行核对：**实收原图数 − 排除数 = 训练数 + 验证数 + 测试数** 对 5 个类别与合计全部成立（通过）。

## 写进说明栏的发现

1. **Black Sport 拼写错误**：原始 `Test` 目录下黑斑病写作 `Black Sport`（67 张），`Train` 下写作 `Black Spot`（268 张）。若按文件夹名字符串直接匹配会漏掉 Test 类或新建第 6 类；本组按英文类别名映射并兼容该别名（`src/prepare_data.py` 与 `src_c/label_map.c` 的 `label_from_en` 均返回 0），合并后黑斑病共 335 张。
2. **Precessed 少 13 张**：`Precessed_Rose_Leaf_Dataset.zip` 实收 2445 张，比 Original 的 2,458 少 13 张，缺在 Dry Leaf 10 张（Train 561 vs 571）与 Insect Hole 3 张（Train 339 vs 342）；另外 Precessed 把黑斑病 Test 从 67 改成 68、Train 从 268 改成 267（类别合计仍 335）。它是另一种预处理版本，**未参与**本组任何训练/验证/测试。
3. **Augmented 不能与 Original 相加**：`Augmented_Train_Rose_Leaf_Dataset.zip` 共 12991 张 = 增强 Train 12500 张（5 类各 2,500 张）+ Test 491 张（与 Original 的 Test 相同）。任务书的“增强后参考总数 12,991”即此数，与原图 2,458 是两个口径，不能相加，也未用于本组实验。
4. **采用团队统一划分（YB，`artifacts/split_manifest.csv`）**：原始 Train/Test 两目录合并为 2,458 张后，按 dHash 簇分组（阈值 0）再分层 7∶1∶2、种子 42 划分，得到训练 1,720 / 验证 245 / 测试 493。本组 `data/split.csv` 保留 `S0001…` 稳定编号与特征缓存，按 `rel_path` 逐张映射该清单的 `split`（清单 sha256 `18c6b55c…`，已随 main 合入）；因此测试集样本的 `path` 可能来自原始 `Train` 目录（如 S0184、S0481），这是统一重划分的结果，不是数据泄漏。
5. **排除数为 0 的说明**：初版 `prepare_data.py --near-dup 2` 曾把 dHash 汉明距离为 2 的 3 对原图误判为近重复（有效 2,455 张）；逐对看图并把阈值收紧为 1 后全部保留（全库两两 dHash 距离 ≤1 的对数为 0，最小值为 2 且恰为这 3 对，见 `results/dhash_pairs.txt`）。因此最终 `outputs/excluded_samples.csv` 只有表头、0 行；`outputs/split_manifest.csv` 与 `data/split.csv` 一致（2,458 行）。

## 复现

```
python src/run_hjc_plan.py
```

输出：`outputs/ledger_2_1.csv`、`outputs/ledger_2_1.md`、`outputs/split_manifest.csv`、`outputs/excluded_samples.csv`。
