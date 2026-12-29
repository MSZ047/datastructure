#ifndef ROSE_MAX_HEAP_H
#define ROSE_MAX_HEAP_H

#include <stddef.h>
#include <stdio.h>
#include "common.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * Fixed-capacity max-heap: data[0] is always the worst retained neighbour.
 * Capacity is fixed at heap_init(); size grows up to capacity.
 */
typedef struct {
    NeighborItem *data;
    size_t size;
    size_t capacity;
} MaxHeap;

/*
 * Exact strict total order used by the heap, the full-sort backend and
 * select-k: a is better than b iff (a->dist, a->sample_id) is lexicographically
 * smaller than (b->dist, b->sample_id). Distances are compared exactly as
 * double; sample_id (strcmp) is consulted only when the distances are exactly
 * equal. DIST_EPS is NOT used here; it is reserved for the voting distance-sum
 * tie in knn.c. sample_id must be a NUL-terminated string, and ranking assumes
 * unique sample_ids among the training rows.
 *
 * Every call increments ops->comparisons by exactly one when ops != NULL.
 */
int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops);

/*
 * Allocates room for exactly capacity NeighborItems. Returns 0 on success and
 * -1 for a NULL heap, zero capacity, size overflow or allocation failure.
 */
int heap_init(MaxHeap *h, size_t capacity);

/*
 * Ownership: h->data is owned by the heap and released by heap_free().
 * heap_clear() only resets size (capacity and storage are kept).
 */
void heap_free(MaxHeap *h);
void heap_clear(MaxHeap *h);

/*
 * Inserts/replaces item and maintains data[0] as the worst retained item.
 * Returns 1 when inserted or replaced, 0 when discarded, -1 on invalid args.
 *
 * OpsCounter updates made by the heap operations (all other fields untouched):
 * - comparisons: one per neighbor_is_better() call;
 * - swaps_or_moves: one per direct element copy and one per heap_swap() call
 *   (a swap counts once although it performs three struct assignments).
 * dist_calcs and extra_bytes are owned by the KNN caller and never changed here.
 */
int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops);

/*
 * Same behavior, return values and OpsCounter updates as heap_push_or_replace().
 * When trace is non-NULL and a full heap is replaced, it additionally emits the
 * optional S2 internal sift_down trace; trace == NULL is silent. Inserts,
 * discards and sift_up are silent. The trace never changes the heap, return
 * value or OpsCounter.
 *
 * Stable trace format (prefix "[HEAP]", distances "%.9g", heap entries are
 * "sample_id:dist"):
 *   [HEAP] event=replace_root sample_id=... dist=... label=... heap=[...]
 *   [HEAP] event=choose_worst_child idx=... left=idx(id:dist) right=idx(id:dist)|none worst=idx(id:dist)
 *   [HEAP] event=swap idx=... with=... sample_id=... dist=... heap=[...]
 *   [HEAP] event=stop idx=... reason=no_children heap=[...]
 *   [HEAP] event=stop idx=... reason=not_better_than_worst heap=[...]
 * The caller owns trace and must keep it open while the call runs.
 */
int heap_push_or_replace_traced(MaxHeap *h, const NeighborItem *item,
                                OpsCounter *ops, FILE *trace);

/*
 * Writes up to h->size items to out in best-to-worst order without modifying h.
 * Returns the count via *out_n. out must have room for at least h->size items
 * and must not overlap h->data. Copies into out and the swaps performed by the output heap-sort are
 * counted in ops->swaps_or_moves; neighbor_is_better() calls are counted in
 * ops->comparisons. No trace is emitted here.
 */
void heap_export_sorted(const MaxHeap *h, NeighborItem *out, size_t *out_n, OpsCounter *ops);

#ifdef __cplusplus
}
#endif

#endif /* ROSE_MAX_HEAP_H */
