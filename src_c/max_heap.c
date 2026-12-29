#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "max_heap.h"

/* One swap call counts once; one element copy counts once. */
static void count_move(OpsCounter *ops) {
    if (ops) ops->swaps_or_moves++;
}

static void heap_swap(NeighborItem *a, NeighborItem *b, OpsCounter *ops) {
    NeighborItem tmp = *a;
    *a = *b;
    *b = tmp;
    count_move(ops);
}

int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops) {
    double diff;

    if (ops) ops->comparisons++;
    diff = a->dist - b->dist;
    if (diff < -DIST_EPS) return 1;
    if (diff >  DIST_EPS) return 0;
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

static void sift_down(NeighborItem *data, size_t count, size_t idx, OpsCounter *ops) {
    for (;;) {
        size_t left = idx * 2 + 1;
        size_t right;
        size_t worst;

        if (left >= count) break;
        right = left + 1;
        worst = left;
        if (right < count && neighbor_is_better(&data[left], &data[right], ops)) {
            worst = right;
        }
        if (!neighbor_is_better(&data[idx], &data[worst], ops)) break;
        heap_swap(&data[idx], &data[worst], ops);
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

int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops) {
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
    sift_down(h->data, h->size, 0, ops);
    return 1;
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
        sift_down(out, end - 1, 0, ops);
    }
    *out_n = n;
}
