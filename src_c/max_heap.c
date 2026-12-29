#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "max_heap.h"

/* One heap_swap() call counts once; one element copy counts once. */
static void count_move(OpsCounter *ops) {
    if (ops) ops->swaps_or_moves++;
}

static void heap_swap(NeighborItem *a, NeighborItem *b, OpsCounter *ops) {
    NeighborItem tmp = *a;
    *a = *b;
    *b = tmp;
    count_move(ops);
}

/* Writes "heap=[id:dist,...]" with distances in %.9g. */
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
 * Exact strict total order: (dist, sample_id). DIST_EPS is deliberately not
 * used here; it belongs only to the voting distance-sum tie in knn.c.
 */
int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops) {
    if (ops) ops->comparisons++;
    if (a->dist < b->dist) return 1;
    if (a->dist > b->dist) return 0;
    return strcmp(a->sample_id, b->sample_id) < 0;
}

static void sift_up(MaxHeap *h, size_t idx, OpsCounter *ops) {
    while (idx > 0) {
        size_t parent = (idx - 1) / 2;

        /* A worse child must move above a better parent. */
        if (!neighbor_is_better(&h->data[parent], &h->data[idx], ops)) break;
        heap_swap(&h->data[parent], &h->data[idx], ops);
        idx = parent;
    }
}

/*
 * Iterative sift-down. When trace is non-NULL it records the worse-child
 * choice, each swap and the stop reason; trace == NULL keeps the hot path
 * silent. Trace branches do not add or remove neighbor_is_better() calls or
 * moves, so OpsCounter is identical either way.
 */
static void sift_down(NeighborItem *data, size_t count, size_t idx,
                      OpsCounter *ops, FILE *trace) {
    for (;;) {
        size_t left = idx * 2 + 1;
        size_t right;
        size_t worst;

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

void heap_free(MaxHeap *h) {
    if (!h) return;
    free(h->data);
    h->data = NULL;
    h->size = 0;
    h->capacity = 0;
}

void heap_clear(MaxHeap *h) {
    if (h) h->size = 0;
}

int heap_push_or_replace_traced(MaxHeap *h, const NeighborItem *item,
                                OpsCounter *ops, FILE *trace) {
    if (!h || !item || !h->data || h->capacity == 0 || h->size > h->capacity) return -1;

    if (h->size < h->capacity) {
        size_t idx = h->size;
        h->data[idx] = *item;
        count_move(ops);
        h->size++;
        sift_up(h, idx, ops);
        return 1;
    }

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

int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops) {
    return heap_push_or_replace_traced(h, item, ops, NULL);
}

void heap_export_sorted(const MaxHeap *h, NeighborItem *out, size_t *out_n, OpsCounter *ops) {
    size_t n;
    size_t end;
    size_t i;

    if (!out_n) return;
    *out_n = 0;
    if (!h || !h->data || !out || h->size == 0) return;

    n = h->size;
    for (i = 0; i < n; i++) {
        out[i] = h->data[i];
        count_move(ops);
    }

    /* Heap-sort the caller's output buffer in place: best first, worst last. */
    for (end = n; end > 1; end--) {
        heap_swap(&out[0], &out[end - 1], ops);
        sift_down(out, end - 1, 0, ops, NULL);
    }
    *out_n = n;
}
