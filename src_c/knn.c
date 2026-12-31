#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "knn.h"
#include "max_heap.h"

/*
 * knn.c —— K 近邻分类核心（两个等价检索后端：全排序 / 大根堆）
 *
 * 统一计数口径（组内已定）：
 * - dist_calcs：每评估一个训练样本到查询点的距离加 1；两后端都调用
 *   train_neighbor()，所以一次成功预测固定为 n_train 次距离计算。
 * - comparisons：只在 neighbor_is_better() 内加 1；本文件不直接加；归并排序、
 *   堆与堆导出都走同一个比较器；近邻顺序为精确全序 (dist, sample_id)，
 *   DIST_EPS 只用于下面投票时同类距离和并列。
 * - swaps_or_moves：本文件每复制一个 NeighborItem 加 1（填 items、归并临时
 *   数组/回写、输出 top-K），再加上 max_heap.c 内部的拷贝/交换/导出计数；
 *   一次堆交换只记 1 次。
 * - extra_bytes：只计本调用内部 malloc 的数组。heap 后端 = k_used *
 *   sizeof(NeighborItem)；sort 后端 = 2 * n_train * sizeof(NeighborItem)
 *   （items[] + 归并临时数组）。归并递归栈、调用方 out_neighbors、训练矩阵、
 *   查询向量都不计。
 */

/* 一次 NeighborItem 拷贝/赋值，swaps_or_moves 加 1。 */
static void count_move(OpsCounter *ops) {
    if (ops) ops->swaps_or_moves++;
}

/*
 * 欧氏距离：两个后端共用的唯一距离实现。
 * 作用：保证 heap 与 sort 对同一训练样本算出逐位相同的距离。
 * 实现方法：按固定列顺序把 float 坐标提升为 double，逐维求差、平方并累加，
 * 最后只调用一次 sqrt()；不在中间维度开方，也不换累加顺序。
 */
static double euclidean_distance(const float *a, const float *b, size_t dim) {
    double sum = 0.0;
    size_t i;

    /* 逐维：diff = a[i] - b[i]，累加 diff^2。 */
    for (i = 0; i < dim; ++i) {
        double diff = (double)a[i] - (double)b[i];
        sum += diff * diff;
    }
    /* 累加完成后再开方，得到真实距离。 */
    return sqrt(sum);
}

/*
 * 训练视图校验：把能低成本检查的前置条件都检查一遍。
 * 实现方法：
 *   - features/labels/sample_ids 不能为空；n_train、dim 必须 > 0；
 *   - n_train*dim 不能溢出，n_train 不能超过 row_idx 的 uint32 范围；
 *   - 每个 sample_id 非空且长度 < SAMPLE_ID_MAX；每个 label 必须在 0..4；
 *   - 返回 KNN_OK 或 KNN_ERR_ARG。特征有限性与 sample_id 唯一性由调用方保证。
 */
static int validate_train_set(const KnnTrainSet *train) {
    size_t i;

    /* 检查必需指针。 */
    if (!train || !train->features || !train->labels || !train->sample_ids) {
        return KNN_ERR_ARG;
    }
    /* 检查训练行数/维度必须为正，且乘法不会溢出。 */
    if (train->n_train == 0 || train->dim == 0) return KNN_ERR_ARG;
    if (train->n_train > SIZE_MAX / train->dim) return KNN_ERR_ARG;
    if (train->n_train > (size_t)UINT32_MAX) return KNN_ERR_ARG;
    /* 逐行检查编号与标签，避免后续越界或截断。 */
    for (i = 0; i < train->n_train; ++i) {
        if (!train->sample_ids[i]) return KNN_ERR_ARG;
        if (strlen(train->sample_ids[i]) >= SAMPLE_ID_MAX) return KNN_ERR_ARG;
        if (train->labels[i] < 0 || train->labels[i] >= NUM_CLASSES) {
            return KNN_ERR_ARG;
        }
    }
    return KNN_OK;
}

/*
 * 为一个训练行构造近邻记录（NeighborItem），并计算它与查询向量的距离。
 * 实现方法：清零结构体 -> 写训练行号/标签/编号 -> 调 euclidean_distance；
 * 每评估一个训练样本，ops->dist_calcs 加 1；距离在这里计算一次，堆/排序都只比较，
 * 不重复计算。
 */
static NeighborItem train_neighbor(const KnnTrainSet *train, const float *query,
                                   size_t row, OpsCounter *ops) {
    NeighborItem item;

    /* 清零避免未初始化字段影响比较/复制。 */
    memset(&item, 0, sizeof item);
    /* row_idx 记录压缩后的训练行号（不是全量数据的全局行号）。 */
    item.row_idx = (uint32_t)row;
    item.label_id = train->labels[row];
    /* 复制 sample_id；长度已在 validate_train_set 中保证不会截断。 */
    (void)snprintf(item.sample_id, sizeof item.sample_id, "%s",
                   train->sample_ids[row]);
    /* 计算真实欧氏距离并累计 dist_calcs。 */
    item.dist = euclidean_distance(query, train->features + row * train->dim,
                                   train->dim);
    if (ops) ops->dist_calcs++;
    return item;
}

/*
 * 递归归并排序：把 items[left..right) 按“最优 -> 最差”排好。
 * 实现方法：二分后分别递归排序左右两半，再双指针合并；合并时只有右半元素严格
 * 优于左半元素才先取右（否则取左），因此等价记录保持输入顺序；每次比较都调用
 * neighbor_is_better()（由它负责 comparisons），每次写入临时数组和写回都计一次移动。
 */
static void merge_sort_rec(NeighborItem *items, NeighborItem *tmp,
                           size_t left, size_t right, OpsCounter *ops) {
    size_t mid;
    size_t i;
    size_t j;
    size_t t;

    /* 位置少于 2 个元素时天然已排好，递归结束。 */
    if (right - left < 2) return;
    /* 先分治：把区间切成 [left, mid) 与 [mid, right)。 */
    mid = left + (right - left) / 2;
    merge_sort_rec(items, tmp, left, mid, ops);
    merge_sort_rec(items, tmp, mid, right, ops);

    /* 合并：i 遍历左半，j 遍历右半，t 写临时数组。 */
    i = left;
    j = mid;
    t = left;
    /* 双指针比较：右半头元素严格更优才取右，否则取左。 */
    while (i < mid && j < right) {
        if (neighbor_is_better(&items[j], &items[i], ops)) {
            tmp[t++] = items[j++];
        } else {
            tmp[t++] = items[i++];
        }
        count_move(ops);
    }
    /* 右半用完时，把左半剩余元素直接拷贝过去。 */
    while (i < mid) {
        tmp[t++] = items[i++];
        count_move(ops);
    }
    /* 左半用完时，把右半剩余元素直接拷贝过去。 */
    while (j < right) {
        tmp[t++] = items[j++];
        count_move(ops);
    }
    /* 把合并结果从临时数组写回 items，准备交给上一层合并。 */
    for (t = left; t < right; ++t) {
        items[t] = tmp[t];
        count_move(ops);
    }
}

/*
 * 全排序后端（Full Sort）：把所有 n_train 个训练样本都算距离、全部排好序，
 * 再取前 k_used 个作为近邻。
 * 实现方法：分配 items 和 tmp 两个 n 长数组 -> 逐个计算距离并记录 -> 归并排序 ->
 * 复制前 k_used 个到 out_neighbors -> 释放临时数组。
 * 这是“大根堆”实验的基准路径；它总是排完所有 n 个，而堆只维护 K 个。
 */
static int predict_full_sort(const KnnTrainSet *train, const float *query,
                             size_t k_used, NeighborItem *out_neighbors,
                             KnnResult *res, FILE *trace) {
    size_t n = train->n_train;
    size_t i;
    NeighborItem *items;
    NeighborItem *tmp;

    /* 2*n*sizeof 必须不溢出；否则视为内存不足。 */
    if (n > SIZE_MAX / (2 * sizeof(NeighborItem))) return KNN_ERR_ALLOC;
    /* 分配全量近邻数组与归并临时数组。 */
    items = (NeighborItem *)malloc(n * sizeof(NeighborItem));
    tmp = (NeighborItem *)malloc(n * sizeof(NeighborItem));
    if (!items || !tmp) {
        free(items);
        free(tmp);
        return KNN_ERR_ALLOC;
    }
    /* 记录本次调用内部显式分配的两个数组字节数。 */
    res->ops.extra_bytes = 2 * n * sizeof(NeighborItem);

    /* 第一步：对每个训练样本算一次距离，填 items[i]，并计一次拷贝。 */
    for (i = 0; i < n; ++i) {
        items[i] = train_neighbor(train, query, i, &res->ops);
        count_move(&res->ops);
        if (trace) {
            (void)fprintf(trace,
                          "[KNN][sort] step=%zu sample_id=%s dist=%.9g "
                          "label=%d action=eval\n",
                          i + 1, items[i].sample_id, items[i].dist,
                          items[i].label_id);
        }
    }
    /* 第二步：对全部 n 条记录做手写归并排序（比较/移动计数在函数内）。 */
    merge_sort_rec(items, tmp, 0, n, &res->ops);

    /* 第三步：取排序后的前 k_used 个作为最终近邻（复制到调用方缓冲）。 */
    for (i = 0; i < k_used; ++i) {
        out_neighbors[i] = items[i];
        count_move(&res->ops);
    }
    /* 排序完成，临时数组可以释放；输出缓冲仍归调用方。 */
    free(items);
    free(tmp);
    return KNN_OK;
}

/*
 * 大根堆后端（MaxHeap）。
 * 实现方法：开一个容量恰为 k_used 的堆，按训练行顺序把每个样本交给
 * heap_push_or_replace()（或其 trace 版本）：堆未满直接插入，堆满后只保留严格
 * 优于堆顶者；最后 heap_export_sorted() 把堆内 K 个近邻导出为最优到最差。
 * 堆本身从不保存超过 k_used 条记录，额外空间因此是 O(K) 而不是 O(n)。
 */
static int predict_max_heap(const KnnTrainSet *train, const float *query,
                            size_t k_used, NeighborItem *out_neighbors,
                            KnnResult *res, FILE *trace) {
    MaxHeap heap;
    size_t i;
    size_t out_n = 0;

    /* 开容量为 k_used 的堆；同时记录堆数组占用的字节数。 */
    if (heap_init(&heap, k_used) != 0) return KNN_ERR_ALLOC;
    res->ops.extra_bytes = k_used * sizeof(NeighborItem);

    /* 按输入顺序依次处理所有训练样本。 */
    for (i = 0; i < train->n_train; ++i) {
        /* 计算当前样本与查询的距离，得到一条候选近邻。 */
        NeighborItem item = train_neighbor(train, query, i, &res->ops);
        size_t size_before = heap.size;
        int pushed;
        const char *action;

        /* trace 非空时走带内部下沉日志的入口；否则走无日志热路径。 */
        if (trace) {
            pushed = heap_push_or_replace_traced(&heap, &item, &res->ops,
                                                 trace);
        } else {
            pushed = heap_push_or_replace(&heap, &item, &res->ops);
        }
        if (pushed < 0) {
            heap_free(&heap);
            return KNN_ERR_ARG;
        }
        /* 记录动作类型：discard=丢弃；insert=未满插入；replace=满堆替换。 */
        if (pushed == 0) {
            action = "discard";
        } else if (size_before < k_used) {
            action = "insert";
        } else {
            action = "replace";
        }
        /* 每处理一个训练样本输出一行 step 日志（动作 + 当前堆数组）。 */
        if (trace) {
            size_t j;

            (void)fprintf(trace,
                          "[KNN][heap] step=%zu sample_id=%s dist=%.9g "
                          "label=%d action=%s heap=[",
                          i + 1, item.sample_id, item.dist, item.label_id,
                          action);
            for (j = 0; j < heap.size; ++j) {
                (void)fprintf(trace, "%s%s:%.9g", j == 0 ? "" : ",",
                              heap.data[j].sample_id, heap.data[j].dist);
            }
            (void)fprintf(trace, "]\n");
        }
    }

    /* 把堆内保留的 k_used 个近邻按最优到最差导出；然后释放堆。 */
    heap_export_sorted(&heap, out_neighbors, &out_n, &res->ops);
    heap_free(&heap);
    /* 理论上 out_n 必须等于 k_used；不相等说明内部状态异常。 */
    if (out_n != k_used) return KNN_ERR_ARG;
    return KNN_OK;
}

/*
 * 投票与平局裁决。
 * 规则（按优先级）：
 *   1. 票数最多者胜；
 *   2. 票数相同，比“该类入选近邻的真实欧氏距离之和（开方后的 dist）”，
 *      只有小超过 DIST_EPS 才算更小；
 *   3. 仍平局，取类别编号较小者。
 * 实现方法：先遍历 K 个近邻累计 votes[] 与 dist_sums[]；再按类别 0..4 升序扫描，
 * 用严格大于/严格小于比较，因此平局时天然保留更小的类别编号。
 */
static int vote_neighbors(const NeighborItem *neighbors, size_t count,
                          KnnResult *res) {
    size_t i;
    size_t c;
    size_t best = 0;

    /* 第一步：逐近邻累加票数与真实距离和（也再次检查标签合法性）。 */
    for (i = 0; i < count; ++i) {
        int label = neighbors[i].label_id;

        if (label < 0 || label >= NUM_CLASSES) return KNN_ERR_ARG;
        res->votes[label]++;
        res->dist_sums[label] += neighbors[i].dist;
    }
    /* 第二步：在类 0..4 中选胜者；先票数、再距离和（差>EPS）、最后靠升序保留小类号。 */
    for (c = 1; c < NUM_CLASSES; ++c) {
        if (res->votes[c] > res->votes[best]) {
            best = c;
        } else if (res->votes[c] == res->votes[best] &&
                   res->dist_sums[c] < res->dist_sums[best] - DIST_EPS) {
            best = c;
        }
    }
    res->predicted_label = (int)best;
    return KNN_OK;
}

/*
 * 把一次预测的汇总信息写入 trace：k 的请求/有效值、最终近邻、票数、距离和与预测类。
 * 只在 trace 非空时由调用方调用；不修改结果，也不参与计数。
 */
static void trace_summary(FILE *trace, KnnBackend backend, size_t k_requested,
                          const KnnResult *res,
                          const NeighborItem *neighbors) {
    size_t i;
    size_t c;

    (void)fprintf(trace,
                  "[KNN] summary backend=%s k_requested=%zu k_used=%zu nearest=[",
                  backend == KNN_BACKEND_SORT ? "sort" : "heap",
                  k_requested, res->k_used);
    /* 依次输出最终近邻（最优 -> 最差）。 */
    for (i = 0; i < res->k_used; ++i) {
        (void)fprintf(trace, "%s%s:%.9g", i == 0 ? "" : ",",
                      neighbors[i].sample_id, neighbors[i].dist);
    }
    (void)fprintf(trace, "] votes=[");
    /* 输出 5 类的票数与距离和。 */
    for (c = 0; c < NUM_CLASSES; ++c) {
        (void)fprintf(trace, "%s%zu:%zu", c == 0 ? "" : ",", c,
                      res->votes[c]);
    }
    (void)fprintf(trace, "] dist_sums=[");
    for (c = 0; c < NUM_CLASSES; ++c) {
        (void)fprintf(trace, "%s%zu:%.9g", c == 0 ? "" : ",", c,
                      res->dist_sums[c]);
    }
    (void)fprintf(trace, "] predicted=%d\n", res->predicted_label);
}

/*
 * 单次 KNN 预测的统一入口（只接收查询特征，不接收路径/真标签）。
 * 实现步骤：
 *   1. 清空输出并检查 train/query/backend/k；校验训练视图；
 *   2. k_used = min(k, n_train)；检查 out_neighbors 容量；
 *   3. 选择后端：sort=手写归并全排序，heap=容量 k_used 的大根堆；
 *   4. 对得到的 k_used 个近邻做投票；
 *   5. 可选输出 summary trace；把结果结构体拷回 out_result。
 * 任一步出错都返回 KNN_ERR_ARG / KNN_ERR_ALLOC，out_result 预先清零。
 */
int knn_predict_one(const KnnTrainSet *train, const float *query, size_t k,
                    KnnBackend backend, NeighborItem *out_neighbors,
                    size_t out_capacity, KnnResult *out_result, FILE *trace) {
    KnnResult res;
    size_t k_used;
    int rc;

    /* 先清空输出：即使后面参数错误，调用方也不会读到旧值。 */
    if (!out_result) return KNN_ERR_ARG;
    memset(out_result, 0, sizeof *out_result);
    /* 基础指针与后端合法性检查。 */
    if (!train || !query) return KNN_ERR_ARG;
    if (backend != KNN_BACKEND_SORT && backend != KNN_BACKEND_HEAP) {
        return KNN_ERR_ARG;
    }
    rc = validate_train_set(train);
    if (rc != KNN_OK) return rc;
    /* K 必须 >=1；K>n_train 不是错误，而是截断为 n_train。 */
    if (k == 0) return KNN_ERR_ARG;

    k_used = (k < train->n_train) ? k : train->n_train;
    /* 输出缓冲必须能放 k_used 个近邻。 */
    if (!out_neighbors || out_capacity < k_used) return KNN_ERR_ARG;

    /* 准备局部结果（压栈），全部成功后一次性拷回。 */
    memset(&res, 0, sizeof res);
    res.k_used = k_used;

    /* 可选起始 trace 行。 */
    if (trace) {
        (void)fprintf(trace,
                      "[KNN] start backend=%s n_train=%zu dim=%zu "
                      "k_requested=%zu k_used=%zu\n",
                      backend == KNN_BACKEND_SORT ? "sort" : "heap",
                      train->n_train, train->dim, k, k_used);
    }
    /* 核心：交给所选后端的检索实现。 */
    if (backend == KNN_BACKEND_SORT) {
        rc = predict_full_sort(train, query, k_used, out_neighbors, &res, trace);
    } else {
        rc = predict_max_heap(train, query, k_used, out_neighbors, &res, trace);
    }
    if (rc != KNN_OK) return rc;

    /* 对两种后端得到的同一份近邻序列做同一套投票。 */
    rc = vote_neighbors(out_neighbors, k_used, &res);
    if (rc != KNN_OK) return rc;

    /* 可选汇总 trace，然后把成功结果写回调用方。 */
    if (trace) trace_summary(trace, backend, k, &res, out_neighbors);
    *out_result = res;
    return KNN_OK;
}

/*
 * 在验证集上选择 K（只读传入的验证特征/标签，不读测试集、不读文件）。
 * 实现步骤：
 *   1. 检查指针、容量、后端，校验训练视图与所有验证标签（0..4）；
 *   2. 检查候选 K>0，并计算所有候选中最大的有效 K；分配最大邻接缓冲；
 *   3. 外层遍历候选 K，内层遍历每个验证样本调用 knn_predict_one()，累计 correct；
 *      所有候选都写 KnnKScore（含 k_requested/k_used/correct/total/accuracy）；
 *   4. 采用资格：只有 k_requested <= n_train 的候选可被采纳；
 *      合格候选先比 correct（最大者胜），并列取较大有效 K，仍并列保留输入顺序；
 *      不合格候选只展示成绩，永不参与采用比较；
 *   5. 释放缓冲；若没有任何合格候选返回 KNN_ERR_ARG；否则把被采用候选的
 *      请求 K 写入 out_best_k。
 */
int knn_select_k(const KnnTrainSet *train,
                 const float *val_features, const int *val_labels, size_t n_val,
                 const size_t *k_candidates, size_t n_candidates,
                 KnnBackend backend,
                 KnnKScore *out_scores, size_t out_capacity,
                 size_t *out_best_k) {
    size_t i;
    size_t c;
    size_t max_used = 0;
    size_t best_correct = 0;
    size_t best_k_used = 0;
    size_t best_requested = 0;
    int found_best = 0;
    NeighborItem *neighbors;
    KnnResult result;
    int rc;

    /* 检查必填参数与输出容量。 */
    if (!out_best_k || !out_scores || !k_candidates || !val_features ||
        !val_labels) {
        return KNN_ERR_ARG;
    }
    if (n_val == 0 || n_candidates == 0 || out_capacity < n_candidates) {
        return KNN_ERR_ARG;
    }
    if (backend != KNN_BACKEND_SORT && backend != KNN_BACKEND_HEAP) {
        return KNN_ERR_ARG;
    }
    /* 校验训练集，以及验证标签范围（越界标签会使 accuracy 无意义）。 */
    rc = validate_train_set(train);
    if (rc != KNN_OK) return rc;
    if (n_val > SIZE_MAX / train->dim) return KNN_ERR_ARG;
    for (i = 0; i < n_val; ++i) {
        if (val_labels[i] < 0 || val_labels[i] >= NUM_CLASSES) {
            return KNN_ERR_ARG;
        }
    }

    /* 候选 K 必须 >0；同时求所有候选截断后有效 K 的最大值，作为复用缓冲大小。 */
    for (c = 0; c < n_candidates; ++c) {
        size_t used;

        if (k_candidates[c] == 0) return KNN_ERR_ARG;
        used = (k_candidates[c] < train->n_train) ? k_candidates[c]
                                                 : train->n_train;
        if (used > max_used) max_used = used;
    }
    if (max_used > SIZE_MAX / sizeof(NeighborItem)) return KNN_ERR_ALLOC;
    neighbors = (NeighborItem *)malloc(max_used * sizeof(NeighborItem));
    if (!neighbors) return KNN_ERR_ALLOC;

    /* 外层：逐个候选 K 评估；内层：对每个验证样本做一次真实预测。 */
    for (c = 0; c < n_candidates; ++c) {
        size_t requested = k_candidates[c];
        size_t k_used = (requested < train->n_train) ? requested
                                                    : train->n_train;
        size_t correct = 0;
        int eligible = (requested <= train->n_train);

        /* 对当前候选 K，遍历整个验证集并统计预测正确数。 */
        for (i = 0; i < n_val; ++i) {
            rc = knn_predict_one(train, val_features + i * train->dim,
                                 requested, backend, neighbors, max_used,
                                 &result, NULL);
            if (rc != KNN_OK) {
                free(neighbors);
                return rc;
            }
            if (result.predicted_label == val_labels[i]) correct++;
        }
        /* 不论是否有采用资格，都把该候选的成绩写出来供报告/查看。 */
        out_scores[c].k_requested = requested;
        out_scores[c].k_used = k_used;
        out_scores[c].correct = correct;
        out_scores[c].total = n_val;
        out_scores[c].accuracy = (double)correct / (double)n_val;

        /*
         * 采用比较（只对合格候选）：
         * - 所有候选都在同一个 n_val 验证集上评估，所以“准确率相同”等价于
         *   “correct 相同”；
         * - 按 main 分支记录（selection_rule=max_val_accuracy_then_larger_k），
         *   并列时较大的有效 K 胜出；
         * - 若有效 K 也相同，严格比较不会替换第一个，从而保留输入顺序。
         */
        if (eligible &&
            (!found_best || correct > best_correct ||
             (correct == best_correct && k_used > best_k_used))) {
            found_best = 1;
            best_correct = correct;
            best_k_used = k_used;
            best_requested = requested;
        }
    }
    /* 所有候选评估完毕，释放缓冲；没有任何合格候选则返回参数错误。 */
    free(neighbors);
    if (!found_best) return KNN_ERR_ARG;
    /* 返回被采用候选的请求 K（合格候选的请求 K 等于其有效 K）。 */
    *out_best_k = best_requested;
    return KNN_OK;
}
