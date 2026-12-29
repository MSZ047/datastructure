#ifndef ROSE_MAX_HEAP_H
#define ROSE_MAX_HEAP_H

#include <stddef.h>
#include "common.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Fixed-capacity max-heap: data[0] is always the worst retained neighbour. */
typedef struct {
    NeighborItem *data;
    size_t size;
    size_t capacity;
} MaxHeap;

/* Returns 1 when a is strictly better than b. */
int neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops);

/* capacity must be non-zero. Returns 0 on success, -1 on invalid args/allocation failure. */
int heap_init(MaxHeap *h, size_t capacity);
void heap_free(MaxHeap *h);
void heap_clear(MaxHeap *h);

/* Returns 1 when inserted/replaced, 0 when discarded, -1 on invalid arguments. */
int heap_push_or_replace(MaxHeap *h, const NeighborItem *item, OpsCounter *ops);

/*
 * Writes up to h->size items to out in best-to-worst order without modifying h.
 * Returns the count via *out_n. out must have room for at least h->capacity items.
 */
void heap_export_sorted(const MaxHeap *h, NeighborItem *out, size_t *out_n, OpsCounter *ops);

#ifdef __cplusplus
}
#endif

#endif /* ROSE_MAX_HEAP_H */
