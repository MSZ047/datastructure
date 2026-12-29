# D2 数据口径快照与决定记录（LWF 侧，2026-12-29）

> 本文件只以 YB 在 GitHub main 上发布的数据产物为依据，不读取原始图像库。核实时 main HEAD 为 `ef19ec1`（PR #5，提交 `74ba638`，2026-12-29）。

## 1. 采用的数据版本

- 近重复分组方法：**64×64 灰度 NCC ≥ 0.96**（`near_dup_method=ncc_64x64_gray`, `near_dup_ncc_threshold=0.96`）；YB 的 PR #5 明确写明用 NCC 取代此前 dHash thresh=0，不是 dHash 阈值 4。
- 数据：Original 原图 2458 张，全部保留（`total_excluded=0`），seed=42。
- 近重复簇：2430 簇；多元素簇 17 个覆盖 45 张；最大簇 8 张；**跨类簇 1 个**（`G00575`，成员 R00577 黑斑病 / R02033 健康叶，pair NCC=0.96159），跨 split 的近重复对为 0。
- 按组内确认：该跨类簇保留，不剔除；误差可接受。

## 2. 唯一实际数字（后续 LWF 5.3、测试计数、答辩统一采用）

| 集合 | 合计 | 黑斑病(0) | 霜霉病(1) | 干叶(2) | 健康叶(3) | 虫孔(4) |
|---|---:|---:|---:|---:|---:|---:|
| train | **1720** | 234 | 221 | 498 | 468 | 299 |
| val | **247** | 34 | 32 | 71 | 67 | 43 |
| test | **491** | 67 | 63 | 143 | 133 | 85 |

- 逐类闭合：335=234+34+67；316=221+32+63；712=498+71+143；668=468+67+133；427=299+43+85；总计 2458=1720+247+491。
- `artifacts/deep_512_norm.json` 的 `n_train=1720`，`features_deep_512.bin` 已按新训练集重算（SHA256 `505521f1...`），2,458×512、5,034,008 字节。
- 对比：旧版（dHash=0，PR #2）为 1720/245/493；**已废弃，不再引用**。

## 3. 组内定案（2026-12-29）

1. 接受 YB 当前 main 的 **NCC≥0.96** 近重复方法（不再要求 dHash 阈值 4）。
2. 沿用新 split，实际数字以 YB 的 `outputs/split_summary.json` 为唯一来源。
3. 跨类簇保留；不因 dHash/NCC 跨类而删除样本。
4. 其余执行以 GitHub main 的记录为准：`k_candidates=[1,3,5]`、`selection_rule=max_val_accuracy_then_larger_k`（并列取较大 K）、`classifier_method=heap`；LWF 的 `knn_select_k` 已据此改为“正确数高→较大有效 K→输入顺序”。

## 4. 待相关成员同步的旧口径（LWF 不擅自改他人文件）

- main `README.md` 的结果表仍写 245/493（旧 split）与旧方法描述；应更新为 247/491 并补 NCC 方法说明。
- main `results/*`（`metrics.json`、`predictions_*` 等）与 `outputs/*`（旧 `split_manifest.csv`/`pred_*` 等）若仍基于旧 split，需要相应负责人重生成并冻结；报告与图表必须只引用新版本。
- main `configs/default.json` 没有 dHash 字段；若报告仍写 “dHash 阈值 4” 需改为 NCC≥0.96。

## 5. 复核来源

- GitHub main `outputs/split_summary.json`、`configs/default.json`、`src_py/prepare_split.py`（PR #5）。
- 本文件只记录数据事实与组内决定，不替代 HJC 的 2.1 核算表；HJC/YB 的正式报告数字应以本表为基准复核。