#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "knn.h"
#include "max_heap.h"

/*
 * OpsCounter conventions (group decision, frozen):
 * - dist_calcs: one increment per training sample whose distance to the query
 *   is evaluated. Both backends call train_neighbor(), so the count is n_train
 *   on every successful prediction.
 * - comparisons: incremented only inside neighbor_is_better(). This file never
 *   increments it directly; merge sort and the max-heap both go through that
 *   function. Neighbour ranking uses its exact (dist, sample_id) total order;
 *   DIST_EPS is used only for the voting distance-sum tie below.
 * - swaps_or_moves: one increment per NeighborItem array copy done in this file
 *   (items[] fill, merge copies, top-K output copy) plus the moves already
 *   counted by max_heap.c (heap copies/swaps and heap_export_sorted). A heap
 *   swap counts once.
 * - extra_bytes: bytes allocated internally by the call only. Heap backend:
 *   k_used * sizeof(NeighborItem); sort backend: 2 * n_train *
 *   sizeof(NeighborItem) for items[] plus the merge buffer. The merge
 *   recursion stack, caller-owned out_neighbors, training matrix and query
 *   vector are not counted.
 */

static void count_move(OpsCounter *ops) {
    if (ops) ops->swaps_or_moves++;
}

/*
 * Single Euclidean-distance routine shared by both backends. Coordinates are
 * widened to double, squared and accumulated in a fixed column order, then
 * sqrt() is applied once. Keeping one function and one traversal order is what
 * makes the two backends produce bit-identical distances.
 */
static double euclidean_distance(const float *a, const float *b, size_t dim) {
    double sum = 0.0;
    size_t i;

    for (i = 0; i < dim; ++i) {
        double diff = (double)a[i] - (double)b[i];
        sum += diff * diff;
    }
    return sqrt(sum);
}

/* Shared train/query validation; labels must be in [0, NUM_CLASSES). */
static int validate_train_set(const KnnTrainSet *train) {
    size_t i;

    if (!train || !train->features || !train->labels || !train->sample_ids) {
        return KNN_ERR_ARG;
    }
    if (train->n_train == 0 || train->dim == 0) return KNN_ERR_ARG;
    if (train->n_train > SIZE_MAX / train->dim) return KNN_ERR_ARG;
    if (train->n_train > (size_t)UINT32_MAX) return KNN_ERR_ARG;
    for (i = 0; i < train->n_train; ++i) {
        if (!train->sample_ids[i]) return KNN_ERR_ARG;
        if (strlen(train->sample_ids[i]) >= SAMPLE_ID_MAX) return KNN_ERR_ARG;
        if (train->labels[i] < 0 || train->labels[i] >= NUM_CLASSES) {
            return KNN_ERR_ARG;
        }
    }
    return KNN_OK;
}

/* Builds the neighbour record for one training row and counts the distance. */
static NeighborItem train_neighbor(const KnnTrainSet *train, const float *query,
                                   size_t row, OpsCounter *ops) {
    NeighborItem item;

    memset(&item, 0, sizeof item);
    item.row_idx = (uint32_t)row;
    item.label_id = train->labels[row];
    (void)snprintf(item.sample_id, sizeof item.sample_id, "%s",
                   train->sample_ids[row]);
    item.dist = euclidean_distance(query, train->features + row * train->dim,
                                   train->dim);
    if (ops) ops->dist_calcs++;
    return item;
}

/*
 * Recursive merge sort. Every ordering decision is a neighbor_is_better()
 * call (which owns the comparison counter). The merge takes the right item
 * only when it is strictly better, so equal records keep their input order.
 * Every element assignment into the temporary buffer and back is one move.
 */
static void merge_sort_rec(NeighborItem *items, NeighborItem *tmp,
                           size_t left, size_t right, OpsCounter *ops) {
    size_t mid;
    size_t i;
    size_t j;
    size_t t;

    if (right - left < 2) return;
    mid = left + (right - left) / 2;
    merge_sort_rec(items, tmp, left, mid, ops);
    merge_sort_rec(items, tmp, mid, right, ops);

    i = left;
    j = mid;
    t = left;
    while (i < mid && j < right) {
        if (neighbor_is_better(&items[j], &items[i], ops)) {
            tmp[t++] = items[j++];
        } else {
            tmp[t++] = items[i++];
        }
        count_move(ops);
    }
    while (i < mid) {
        tmp[t++] = items[i++];
        count_move(ops);
    }
    while (j < right) {
        tmp[t++] = items[j++];
        count_move(ops);
    }
    for (t = left; t < right; ++t) {
        items[t] = tmp[t];
        count_move(ops);
    }
}

/* Full-sort backend: all n_train records, merge sort, then the first k_used. */
static int predict_full_sort(const KnnTrainSet *train, const float *query,
                             size_t k_used, NeighborItem *out_neighbors,
                             KnnResult *res, FILE *trace) {
    size_t n = train->n_train;
    size_t i;
    NeighborItem *items;
    NeighborItem *tmp;

    if (n > SIZE_MAX / (2 * sizeof(NeighborItem))) return KNN_ERR_ALLOC;
    items = (NeighborItem *)malloc(n * sizeof(NeighborItem));
    tmp = (NeighborItem *)malloc(n * sizeof(NeighborItem));
    if (!items || !tmp) {
        free(items);
        free(tmp);
        return KNN_ERR_ALLOC;
    }
    res->ops.extra_bytes = 2 * n * sizeof(NeighborItem);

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
    merge_sort_rec(items, tmp, 0, n, &res->ops);

    for (i = 0; i < k_used; ++i) {
        out_neighbors[i] = items[i];
        count_move(&res->ops);
    }
    free(items);
    free(tmp);
    return KNN_OK;
}

/*
 * Max-heap backend. The heap itself never holds more than k_used records;
 * every training sample is offered to heap_push_or_replace() in input order
 * and only the retained records are exported at the end.
 */
static int predict_max_heap(const KnnTrainSet *train, const float *query,
                            size_t k_used, NeighborItem *out_neighbors,
                            KnnResult *res, FILE *trace) {
    MaxHeap heap;
    size_t i;
    size_t out_n = 0;

    if (heap_init(&heap, k_used) != 0) return KNN_ERR_ALLOC;
    res->ops.extra_bytes = k_used * sizeof(NeighborItem);

    for (i = 0; i < train->n_train; ++i) {
        NeighborItem item = train_neighbor(train, query, i, &res->ops);
        size_t size_before = heap.size;
        int pushed;
        const char *action;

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
        if (pushed == 0) {
            action = "discard";
        } else if (size_before < k_used) {
            action = "insert";
        } else {
            action = "replace";
        }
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

    heap_export_sorted(&heap, out_neighbors, &out_n, &res->ops);
    heap_free(&heap);
    if (out_n != k_used) return KNN_ERR_ARG;
    return KNN_OK;
}

/*
 * Vote rule: highest count first; when counts tie, the smaller sum of the
 * neighbours' true (sqrt'ed) distances wins only if it is lower by more than
 * DIST_EPS; a remaining tie keeps the smaller class id (ascending scan).
 */
static int vote_neighbors(const NeighborItem *neighbors, size_t count,
                          KnnResult *res) {
    size_t i;
    size_t c;
    size_t best = 0;

    for (i = 0; i < count; ++i) {
        int label = neighbors[i].label_id;

        if (label < 0 || label >= NUM_CLASSES) return KNN_ERR_ARG;
        res->votes[label]++;
        res->dist_sums[label] += neighbors[i].dist;
    }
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

static void trace_summary(FILE *trace, KnnBackend backend, size_t k_requested,
                          const KnnResult *res,
                          const NeighborItem *neighbors) {
    size_t i;
    size_t c;

    (void)fprintf(trace,
                  "[KNN] summary backend=%s k_requested=%zu k_used=%zu nearest=[",
                  backend == KNN_BACKEND_SORT ? "sort" : "heap",
                  k_requested, res->k_used);
    for (i = 0; i < res->k_used; ++i) {
        (void)fprintf(trace, "%s%s:%.9g", i == 0 ? "" : ",",
                      neighbors[i].sample_id, neighbors[i].dist);
    }
    (void)fprintf(trace, "] votes=[");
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

int knn_predict_one(const KnnTrainSet *train, const float *query, size_t k,
                    KnnBackend backend, NeighborItem *out_neighbors,
                    size_t out_capacity, KnnResult *out_result, FILE *trace) {
    KnnResult res;
    size_t k_used;
    int rc;

    if (!out_result) return KNN_ERR_ARG;
    memset(out_result, 0, sizeof *out_result);
    if (!train || !query) return KNN_ERR_ARG;
    if (backend != KNN_BACKEND_SORT && backend != KNN_BACKEND_HEAP) {
        return KNN_ERR_ARG;
    }
    rc = validate_train_set(train);
    if (rc != KNN_OK) return rc;
    if (k == 0) return KNN_ERR_ARG;

    k_used = (k < train->n_train) ? k : train->n_train;
    if (!out_neighbors || out_capacity < k_used) return KNN_ERR_ARG;

    memset(&res, 0, sizeof res);
    res.k_used = k_used;

    if (trace) {
        (void)fprintf(trace,
                      "[KNN] start backend=%s n_train=%zu dim=%zu "
                      "k_requested=%zu k_used=%zu\n",
                      backend == KNN_BACKEND_SORT ? "sort" : "heap",
                      train->n_train, train->dim, k, k_used);
    }
    if (backend == KNN_BACKEND_SORT) {
        rc = predict_full_sort(train, query, k_used, out_neighbors, &res, trace);
    } else {
        rc = predict_max_heap(train, query, k_used, out_neighbors, &res, trace);
    }
    if (rc != KNN_OK) return rc;

    rc = vote_neighbors(out_neighbors, k_used, &res);
    if (rc != KNN_OK) return rc;

    if (trace) trace_summary(trace, backend, k, &res, out_neighbors);
    *out_result = res;
    return KNN_OK;
}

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
    rc = validate_train_set(train);
    if (rc != KNN_OK) return rc;
    if (n_val > SIZE_MAX / train->dim) return KNN_ERR_ARG;
    for (i = 0; i < n_val; ++i) {
        if (val_labels[i] < 0 || val_labels[i] >= NUM_CLASSES) {
            return KNN_ERR_ARG;
        }
    }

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

    for (c = 0; c < n_candidates; ++c) {
        size_t requested = k_candidates[c];
        size_t k_used = (requested < train->n_train) ? requested
                                                    : train->n_train;
        size_t correct = 0;
        int eligible = (requested <= train->n_train);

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
        out_scores[c].k_requested = requested;
        out_scores[c].k_used = k_used;
        out_scores[c].correct = correct;
        out_scores[c].total = n_val;
        out_scores[c].accuracy = (double)correct / (double)n_val;

        /*
         * Only candidates with k_requested <= n_train are eligible. Every
         * candidate (including ineligible ones) still gets a KnnKScore above,
         * but ineligible ones never enter this comparison. All candidates use
         * total=n_val, so equal accuracy is exactly equal `correct`. Per the
         * main-branch record (selection_rule=max_val_accuracy_then_larger_k),
         * on a tie the larger effective K wins; equal effective K keeps the
         * earlier input order because the strict comparison leaves the first
         * in place.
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
    free(neighbors);
    if (!found_best) return KNN_ERR_ARG;
    *out_best_k = best_requested;
    return KNN_OK;
}
