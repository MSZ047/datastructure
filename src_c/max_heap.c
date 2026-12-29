/*
 * max_heap.c —— 固定容量大根堆（MaxHeap）实现
 *
 * 本文件只负责一件事：在 K 个名额里维护当前最好的 K 个近邻，
 * 其中堆顶 data[0] 是这 K 个里最差的一个（距离最大；距离完全相等时
 * sample_id 字典序更大者更差）。堆满后，只有严格优于堆顶的新样本才能进来，
 * 进来后把堆顶替换掉并向下调整；最终导出的近邻按“最优 -> 最差”排列。
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "max_heap.h"

/* 计数约定：一次 heap_swap() 调用计 1 次移动，一次结构体拷贝也计 1 次移动。 */
static void count_move(OpsCounter *ops) {
    if (ops) ops->swaps_or_moves++;
}

/*
 * 交换两个近邻元素。
 * 实现方法：用临时 NeighborItem 做三次赋值，但按组内口径只记 1 次“交换/移动”。
 */
static void heap_swap(NeighborItem *a, NeighborItem *b, OpsCounter *ops) {
    NeighborItem tmp = *a;
    *a = *b;
    *b = tmp;
    count_move(ops);
}

/*
 * 把一个堆数组按 sample_id:distance 的格式写入 trace，用于 A2/S2 调试日志。
 * 实现方法：顺序遍历 data[0..count-1]，距离统一用 %.9g；本函数不修改数组。
 */
static void trace_heap_array(FILE *trace, const NeighborItem *data, size_t count) {
    size_t i;

    (void)fprintf(trace, "heap=[");
    for (i = 0; i < count; ++i) {
        (void)fprintf(trace, "%s%s:%.9g", i == 0 ? "" : ",",
                      data[i].sample_id, data[i].dist);
    }
    (void)fprintf(trace, "]");
}

/*
 * 近邻优劣判定（返回 1 表示 a 严格优于 b）。
 * 作用：给堆、归并排序、select-k 提供同一个严格全序。
 * 实现方法：先精确比较 double 距离（小者优）；只有距离按 double 完全相等时，
 * 才用 strcmp 比较 sample_id（字典序小者优）。
 * 注意：DIST_EPS 不参与这里的比较；它只用于 knn.c 的投票距离和并列。
 * 每调用一次 comparisons 加 1；本函数不计算距离。
 */
int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops) {
    if (ops) ops->comparisons++;
    if (a->dist < b->dist) return 1;
    if (a->dist > b->dist) return 0;
    return strcmp(a->sample_id, b->sample_id) < 0;
}

/*
 * 上浮：新元素尾插到 idx 后，向上恢复“堆顶最差”的性质。
 * 实现方法：迭代比较当前节点与父节点；如果父节点比当前节点更优（更小），
 * 说明更差的当前节点应该上移，交换后继续向根走；否则停止。
 * 每层比较都调用 neighbor_is_better()，因此比较次数自动计入 OpsCounter。
 */
static void sift_up(MaxHeap *h, size_t idx, OpsCounter *ops) {
    while (idx > 0) {
        size_t parent = (idx - 1) / 2;

        /* 父节点更优时，当前更差的节点需要上移。 */
        if (!neighbor_is_better(&h->data[parent], &h->data[idx], ops)) break;
        heap_swap(&h->data[parent], &h->data[idx], ops);
        idx = parent;
    }
}

/*
 * 下沉：堆顶被替换后，向下恢复“堆顶最差”的性质。
 * 实现方法（迭代，无递归）：
 *   1. 若当前节点没有孩子，结束；
 *   2. 在左右孩子中选“更差”的一个；左孩子更优说明右孩子更差；
 *   3. 若当前节点比这个更差孩子更优，说明堆序被破坏，交换并继续下沉；
 *   4. 否则当前节点已经不比孩子更优，结束。
 * trace 非空时额外输出 S2 所需的内部路径（选孩子、交换、停止原因），
 * 但 trace 分支不增加/减少 neighbor_is_better 调用与移动计数。
 */
static void sift_down(NeighborItem *data, size_t count, size_t idx,
                      OpsCounter *ops, FILE *trace) {
    for (;;) {
        size_t left = idx * 2 + 1;
        size_t right;
        size_t worst;

        /* 没有左孩子就说明是叶子，结束下沉。 */
        if (left >= count) {
            if (trace) {
                (void)fprintf(trace, "[HEAP] event=stop idx=%zu reason=no_children ",
                              idx);
                trace_heap_array(trace, data, count);
                (void)fprintf(trace, "\n");
            }
            break;
        }
        right = left + 1;
        worst = left;

        /* 左右孩子比较：左孩子更优（更小）时，更差的是右孩子。 */
        if (right < count && neighbor_is_better(&data[left], &data[right], ops)) {
            worst = right;
        }
        if (trace) {
            (void)fprintf(trace,
                          "[HEAP] event=choose_worst_child idx=%zu left=%zu(%s:%.9g)",
                          idx, left, data[left].sample_id, data[left].dist);
            if (right < count) {
                (void)fprintf(trace, " right=%zu(%s:%.9g)", right,
                              data[right].sample_id, data[right].dist);
            } else {
                (void)fprintf(trace, " right=none");
            }
            (void)fprintf(trace, " worst=%zu(%s:%.9g)\n", worst,
                          data[worst].sample_id, data[worst].dist);
        }

        /* 当前节点已经不比更差孩子更优（即它是更差或相等），堆序满足，停止。 */
        if (!neighbor_is_better(&data[idx], &data[worst], ops)) {
            if (trace) {
                (void)fprintf(trace,
                              "[HEAP] event=stop idx=%zu reason=not_better_than_worst ",
                              idx);
                trace_heap_array(trace, data, count);
                (void)fprintf(trace, "\n");
            }
            break;
        }

        /* 当前节点更优，需要与更差孩子交换；交换后继续从新位置往下检查。 */
        heap_swap(&data[idx], &data[worst], ops);
        if (trace) {
            (void)fprintf(trace,
                          "[HEAP] event=swap idx=%zu with=%zu sample_id=%s dist=%.9g ",
                          idx, worst, data[worst].sample_id, data[worst].dist);
            trace_heap_array(trace, data, count);
            (void)fprintf(trace, "\n");
        }
        idx = worst;
    }
}

/*
 * 初始化堆：按 capacity 精确分配数组，并清空 size。
 * 实现方法：先拒绝 NULL 堆、0 容量以及容量乘 sizeof 会溢出的情况，再 malloc；
 * 返回 0 成功，-1 失败（失败时堆字段保持空/零）。
 */
int heap_init(MaxHeap *h, size_t capacity) {
    if (!h) return -1;
    h->data = NULL;
    h->size = 0;
    h->capacity = 0;
    if (capacity == 0 || capacity > SIZE_MAX / sizeof(NeighborItem)) return -1;
    h->data = (NeighborItem *)malloc(capacity * sizeof(NeighborItem));
    if (!h->data) return -1;
    h->capacity = capacity;
    return 0;
}

/*
 * 释放堆：释放数组并把 data/size/capacity 归零。
 * 允许传入 NULL（直接返回）。
 */
void heap_free(MaxHeap *h) {
    if (!h) return;
    free(h->data);
    h->data = NULL;
    h->size = 0;
    h->capacity = 0;
}

/* 清空堆中元素但保留已分配容量，下一次可直接复用（size 归零）。 */
void heap_clear(MaxHeap *h) {
    if (h) h->size = 0;
}

/*
 * 带可选 trace 的入堆/替换入口（正式逻辑与 heap_push_or_replace 相同）。
 * 实现方法：
 *   - 堆未满：把新元素放到尾部，size++，调用 sift_up；插入与上浮不输出 trace；
 *   - 堆已满：先调用 neighbor_is_better 与新堆顶比较，只有严格更优才替换；
 *     替换后若 trace 非空先记录 replace_root，再调用 sift_down 记录内部路径；
 *   - 不优于堆顶则丢弃并返回 0；
 *   - 返回 1 表示插入/替换，0 表示丢弃，-1 表示参数错误。
 * 计数：拷贝、交换、比较分别由 count_move / heap_swap / neighbor_is_better 负责。
 */
int heap_push_or_replace_traced(MaxHeap *h, const NeighborItem *item,
                                OpsCounter *ops, FILE *trace) {
    if (!h || !item || !h->data || h->capacity == 0 || h->size > h->capacity) return -1;

    /* 尚未满：尾插后上浮。 */
    if (h->size < h->capacity) {
        size_t idx = h->size;
        h->data[idx] = *item;
        count_move(ops);
        h->size++;
        sift_up(h, idx, ops);
        return 1;
    }

    /* 已满：只有严格优于堆顶（即比最差还更近）才替换，否则丢弃。 */
    if (!neighbor_is_better(item, &h->data[0], ops)) return 0;
    h->data[0] = *item;
    count_move(ops);
    if (trace) {
        (void)fprintf(trace,
                      "[HEAP] event=replace_root sample_id=%s dist=%.9g label=%d ",
                      item->sample_id, item->dist, item->label_id);
        trace_heap_array(trace, h->data, h->size);
        (void)fprintf(trace, "\n");
    }
    sift_down(h->data, h->size, 0, ops, trace);
    return 1;
}

/* 无 trace 的入堆入口：直接复用带 trace 的实现并传入 NULL。 */
int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops) {
    return heap_push_or_replace_traced(h, item, ops, NULL);
}

/*
 * 导出当前堆中全部近邻，按“最优 -> 最差”写入 out。
 * 实现方法：
 *   1. 先按同一数组下标把 h->data 拷贝到调用方 out（不修改原堆）；
 *   2. 在 out 上原地做堆排序：每次把堆顶（最差）换到当前末尾，再缩小有效范围
 *      并 sift_down，使最差元素依次沉到末尾；循环结束后 out 即为最优到最差；
 *   3. 通过 *out_n 返回写入数量（= h->size）。
 * 前置条件：out 至少能放 h->size 项，且不与 h->data 重叠；拷贝/交换/比较全部计数。
 */
void heap_export_sorted(const MaxHeap *h, NeighborItem *out, size_t *out_n, OpsCounter *ops) {
    size_t n;
    size_t end;
    size_t i;

    if (!out_n) return;
    *out_n = 0;
    if (!h || !h->data || !out || h->size == 0) return;

    n = h->size;
    /* 第一步：复制一份到调用方缓冲区，原堆保持不变。 */
    for (i = 0; i < n; i++) {
        out[i] = h->data[i];
        count_move(ops);
    }

    /* 第二步：堆排序——每轮把当前最差（根）换到末尾，再对剩余部分恢复堆序。 */
    for (end = n; end > 1; end--) {
        heap_swap(&out[0], &out[end - 1], ops);
        sift_down(out, end - 1, 0, ops, NULL);
    }
    *out_n = n;
}
