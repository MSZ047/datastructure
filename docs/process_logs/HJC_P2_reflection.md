# 成员 HJC 个人技术反思（P2）

> 责任人：HJC  
> 反思主题：一次真实的缺陷修复与验证记录——`cm_add_sample` 先累加后检查导致矩阵被“加脏”的顺序缺陷，以及从个人预研口径切换到团队统一契约时的取舍与反思。

---

## 1. 问题发现：失败返回 -1，但矩阵已经被改脏

在 `confusion_matrix.c` 中，逐个登记样本的接口 `cm_add_sample` 需要同时维护两样东西：5×5 计数矩阵和逐样本明细表（编号、真实类别、预测类别）。最初的实现把校验写成了“先调用 `cm_add` 累加矩阵，再检查 `sample_id` 是否为空、明细表是否已满”：

```c
int cm_add_sample(ConfusionMatrix *m, const char *sample_id, int true_id, int pred_id)
{
    int idx;
    if (m == NULL || cm_add(m, true_id, pred_id) != 0) {
        return -1;
    }
    if (sample_id == NULL || m->sample_count >= MAX_SAMPLES) {
        return -1;                           /* 矩阵已累加，但明细无法登记 */
    }
    idx = m->sample_count;
    copy_id(m->sample_ids[idx], sample_id);
    m->true_ids[idx] = (unsigned char)true_id;
    m->pred_ids[idx] = (unsigned char)pred_id;
    m->sample_count++;
    return 0;
}
```

这段代码在正常输入下不会暴露问题：5 张假样本的对拍、越界类别 `cm_add(-1, 0)` 的拒绝都能通过，因为 `cm_add` 自己也会检查类别范围。真正的问题出在另外两条失败路径上：

- 传入的 `sample_id == NULL`：`cm_add` 已经把 `cm[true][pred]` 加 1、把 `total` 加 1，随后函数返回 -1，但矩阵和总数没有恢复；
- 明细表已经存满 `MAX_SAMPLES` 条：第 `MAX_SAMPLES + 1` 条同样返回 -1，但矩阵已经被多记了一张，`total` 与 `sample_count` 不再相等。

换句话说，接口承诺“失败返回 -1”，却留下了部分写入的状态。调用方如果忽略返回值或打印错误后继续运行，后续的准确率、行列合计与逐样本明细会静默不一致，而且从最终矩阵上无法反推出是哪一次调用弄脏的。这类缺陷靠“正常路径对拍”很难发现，必须专门针对失败路径写断言。

## 2. 修改方案：先校验、后修改，保证原子失败

修复思路很直接：把全部前置检查移到任何写操作之前，只有所有条件都满足才调用 `cm_add` 并登记明细。

```c
int cm_add_sample(ConfusionMatrix *m, const char *sample_id, int true_id, int pred_id)
{
    int idx;
    /* 先完成全部检查，任何一项失败都直接返回，保证矩阵与计数保持不变 */
    if (m == NULL || sample_id == NULL || m->sample_count >= MAX_SAMPLES) {
        return -1;
    }
    if (true_id < 0 || true_id >= NUM_CLASSES ||
        pred_id < 0 || pred_id >= NUM_CLASSES) {
        return -1;
    }
    if (cm_add(m, true_id, pred_id) != 0) {
        return -1;                           /* 双重保护：cm_add 失败时尚未写入明细 */
    }
    idx = m->sample_count;
    copy_id(m->sample_ids[idx], sample_id);
    m->true_ids[idx] = (unsigned char)true_id;
    m->pred_ids[idx] = (unsigned char)pred_id;
    m->sample_count++;
    return 0;
}
```

同时顺手修正了两处契约不一致：`cm_save_misclassified_csv` 的实现返回写出的误分张数（`n >= 0`，打开文件失败返回 -1），头文件注释却写成“成功返回 0，失败 -1”，已改为与实现一致；`label_map.h` 原本自己定义 `NUM_CLASSES 5`，现改为包含 `common.h` 复用全工程统一常量，避免以后两处定义漂移。

## 3. 验证：为失败路径补测试，48 项全部通过

修改后在 `src_c/test_cm.c` 增加了两组针对失败路径的检查，使 `rose_engine test-ds` 的自测项从 40 项增加到 48 项：

| 新增检查 | 输入 | 断言 |
|---|---|---|
| 空编号原子失败 | `cm_add_sample(&m, NULL, 0, 2)` | 返回 -1，且 `total = 5`、`sample_count = 5`、5×5 矩阵与修改前逐格相等 |
| 越界类别原子失败 | `cm_add_sample(&m, "S0006", -1, 2)` 与 `(..., 0, 5)` | 均返回 -1，且状态不变 |
| 明细表满保护 | 连续登记 1024 条成功后登记第 1025 条 | 前 1024 条成功；第 1025 条返回 -1，`total` 与 `sample_count` 仍为 1024，且 `cm[0][0] = 1024`、`cm[0][2] = 0` |

验证命令与结果：

- `build\rose_engine.exe test-ds`：返回码 0，输出“自测汇总：48 / 48 通过”“ALL TESTS PASSED”；
- `python -X utf8 src/run_hjc_plan.py --engine build/rose_engine.exe`：台账核算、自测、C 混淆矩阵对拍全部通过，`OVERALL: PASS`；
- 该子命令已接入 CI，Linux 与 Windows 构建在 Release 与 ASan+UBSan 下都会执行 `test-ds`，失败时直接拦截合并。

## 4. 反思与收获

1. **“返回 -1”不等于“失败无副作用”**：带副作用的接口必须明确失败时状态是否保持不变。先校验全部前置条件、再统一提交修改，是最简单也最可靠的原子性写法；如果中途可能失败，就要考虑回滚或把不可失败的步骤放在最后。
2. **测试要覆盖失败路径的“状态不变”断言**：只断言返回值等于 -1 不够，还要断言 `total`、`sample_count` 和矩阵每个格子都没有变化。边界值要选在“刚好填满”和“再多一条”的临界点上。
3. **头文件注释也是接口契约**：`cm_save_misclassified_csv` 的注释与返回值不一致，单独看代码不会报错，但会让调用方按错误约定写逻辑；接口的返回值语义、所有权与失败条件都应写清楚并随代码一起审查。
4. **公共常量只保留一份定义**：把 `NUM_CLASSES`、`SAMPLE_ID_MAX` 收敛到 `common.h` 后，类别数、编号长度与全工程其他模块保持一致，合并时不会各自维护一套常量。
5. **个人预研口径必须与团队统一口径分开**：个人管线的 58 维传统特征与自提深度特征能很快跑出完整报告，但和团队冻结的 18 维传统特征、`artifacts/features_deep_512.bin` 并不是同一套输入。经核对，两套深度特征原始值并不相同；个人管线在旧划分下得到 91.89% / 84.18%，按最新 NCC 划分重算为 90.22% / 86.76%，这些都不能当作团队最终成绩。因此正式报告 6.2、6.3 全部改用数据绑定令牌，由统一引擎的正式输出自动回填，个人旧报告只留作参考。
6. **工具链与编码的现实教训**：Windows 下曾遇到批处理中文注释按 GBK 解析报错、PowerShell `Out-File` 二次转码导致日志乱码、本机缺少 gcc 只能改用 `python -m ziglang cc` 等问题；最终统一到根 CMake 构建 `rose_engine`、用 `python -X utf8` 和 `cmd` 重定向写日志，并在 `main.c` 启动时把 Windows 控制台切到 UTF-8，减少跨平台交付事故。
