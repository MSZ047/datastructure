#ifndef ROSE_KNN_H
#define ROSE_KNN_H

#include <stddef.h>
#include <stdio.h>

#include "common.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    KNN_BACKEND_SORT = 0,
    KNN_BACKEND_HEAP = 1
} KnnBackend;

/*
 * Borrowed, read-only view of one already-selected split.
 *
 * Ownership / lifetime:
 * - All pointers are borrowed. The caller keeps the backing arrays alive and
 *   unchanged for the duration of a call; the KNN functions never free or
 *   modify them, and retain no pointer after returning.
 * - The caller has already selected the rows of exactly one split (train or
 *   validation) and packed them contiguously. There is no split selector,
 *   file path, rel_path or query true label in this interface.
 *
 * Preconditions:
 * - features, labels and sample_ids are non-NULL; n_train >= 1; dim >= 1;
 * - n_train <= UINT32_MAX and n_train * dim fits in size_t;
 * - features is row-major: features[row * dim + column], with finite float
 *   coordinates (no NaN/Inf);
 * - labels[row] is in [0, NUM_CLASSES);
 * - sample_ids[row] is a non-NULL NUL-terminated string with
 *   strlen(sample_id) < SAMPLE_ID_MAX; ids are unique among training rows
 *   (so strcmp defines the tie-break implied by the exact total order);
 * - for a call, the output buffers must not overlap the input arrays or each
 *   other.
 * Null pointers, n_train==0, dim==0, an overflowing n_train*dim, labels outside
 * [0,NUM_CLASSES), a NULL sample_ids entry, an over-long sample_id and
 * n_train>UINT32_MAX are detected and reported as KNN_ERR_ARG. Finiteness and
 * uniqueness are caller preconditions only and are not revalidated.
 */
typedef struct {
    const float *features;
    const int *labels;
    const char *const *sample_ids;
    size_t n_train;
    size_t dim;
} KnnTrainSet;

/*
 * Output of one knn_predict_one() call. Every field is initialised on success.
 * - predicted_label: winning class in [0, NUM_CLASSES);
 * - k_used: min(k, n_train), the number of entries written to out_neighbors;
 * - votes[c]: number of selected neighbours with training label c;
 * - dist_sums[c]: sum of the neighbours' true (sqrt'ed) distances for class c;
 * - ops: counters for this call (see knn_predict_one).
 *
 * Neighbour ranking uses the exact total order in neighbor_is_better()
 * (double dist, then sample_id). DIST_EPS is used only for the voting
 * distance-sum tie: votes are compared first, then a smaller dist_sums is
 * accepted only when it is smaller by more than DIST_EPS, and a remaining tie
 * keeps the smaller class id.
 */
typedef struct {
    int predicted_label;
    size_t k_used;
    size_t votes[NUM_CLASSES];
    double dist_sums[NUM_CLASSES];
    OpsCounter ops;
} KnnResult;

/*
 * Output of one validation candidate. On success:
 * - k_requested is the original K from k_candidates;
 * - k_used = min(k_requested, n_train);
 * - correct is the number of validation rows whose prediction equals
 *   val_labels[i];
 * - total = n_val (same for every candidate in a call);
 * - accuracy = correct / total.
 */
typedef struct {
    size_t k_requested;
    size_t k_used;
    size_t correct;
    size_t total;
    double accuracy;
} KnnKScore;

enum {
    KNN_OK = 0,
    KNN_ERR_ARG = -1,
    KNN_ERR_ALLOC = -2
};

/*
 * knn_predict_one: predicts one class using only query features and the
 * training split. No query label, split name, file path or rel_path is
 * accepted or read. Both backends use the same euclidean distance routine
 * (double accumulation, fixed column order, one sqrt) and the same exact
 * neighbour order and voting function, so their neighbours, distances, votes
 * and predictions are identical.
 *
 * Preconditions (in addition to KnnTrainSet):
 * - train, query, out_result and out_neighbors are non-NULL;
 * - query has dim finite float coordinates;
 * - k >= 1; backend is KNN_BACKEND_SORT or KNN_BACKEND_HEAP;
 * - out_capacity >= min(k, n_train).
 *
 * Success (returns KNN_OK):
 * - k_used = min(k, n_train) is written to out_result->k_used;
 * - out_neighbors[0 .. k_used-1] receives the selected neighbours best-to-
 *   worst. Each NeighborItem has row_idx = the compressed training row index
 *   (0 .. n_train-1, never a dataset/global row), the copied sample_id, the
 *   training label_id and the true Euclidean dist. Entries at or beyond
 *   k_used are not touched; the caller must provide room for k_used entries;
 * - out_result is fully initialised (all votes/dist_sums are zero before
 *   accumulation, predicted_label is set from the vote rule);
 * - k > n_train is truncated to k_used = n_train, never an error.
 *
 * OpsCounter (KnnResult.ops) on success:
 * - dist_calcs: exactly n_train (one per training row, even if K=1);
 * - comparisons: only neighbor_is_better() calls made by the sort/heap/export
 *   path (merge sort, heap push and heap_export_sorted all go through it);
 * - swaps_or_moves: one per NeighborItem copy in knn.c (items[] fill, merge
 *   copies, top-K output copy) plus the copies/swaps counted by max_heap.c
 *   (including heap_export_sorted); a heap swap counts once;
 * - extra_bytes: bytes allocated internally by this call only. Heap backend:
 *   k_used * sizeof(NeighborItem) (the MaxHeap buffer); sort backend:
 *   2 * n_train * sizeof(NeighborItem) (items[] plus merge tmp). The caller's
 *   out_neighbors, the training matrix, the query vector and the merge
 *   recursion stack are not included.
 *
 * trace: may be NULL (silent). Otherwise it is a caller-owned stream that must
 * remain open for the call; knn never closes or flushes it. The trace is a
 * human-readable key=value log: a start line, one line per training sample
 * (step, sample_id, dist, label, action, heap state where applicable),
 * optional internal sift-down events from heap_push_or_replace_traced() with
 * prefix "[HEAP]" in the heap backend, and a summary line (nearest, votes,
 * dist_sums, predicted). All distances use %.9g. trace never changes the
 * result, neighbour list or OpsCounter.
 *
 * Errors: KNN_ERR_ARG if a NULL required argument or any detected precondition
 * above is violated (also for k == 0 and out_capacity < k_used);
 * KNN_ERR_ALLOC if an internal allocation fails. On every error with a
 * non-NULL out_result, all fields of *out_result are zeroed; out_neighbors
 * and trace are unspecified and must not be consumed.
 */
int knn_predict_one(const KnnTrainSet *train, const float *query, size_t k,
                    KnnBackend backend,
                    NeighborItem *out_neighbors, size_t out_capacity,
                    KnnResult *out_result, FILE *trace);

/*
 * knn_select_k: evaluates K candidates on the supplied validation split only
 * (never the test split, never a file/path) by calling knn_predict_one() for
 * every validation row. Trace is not accepted and nothing is printed.
 *
 * Preconditions (in addition to KnnTrainSet):
 * - out_best_k, out_scores, k_candidates, val_features and val_labels are
 *   non-NULL; n_val >= 1; n_candidates >= 1; backend is valid;
 * - val_features is row-major (n_val rows of train->dim finite floats);
 * - every val_labels[i] is in [0, NUM_CLASSES);
 * - every k_candidates[c] >= 1;
 * - out_capacity >= n_candidates;
 * - n_val * train->dim fits in size_t.
 *
 * Eligibility and adoption:
 * - A candidate is eligible for adoption only when k_requested <= n_train.
 *   Candidates with k_requested > n_train are still evaluated and their
 *   KnnKScore is filled (k_used = n_train), but they can never be adopted.
 * - Among eligible candidates, the highest validation accuracy wins. Since all
 *   candidates are evaluated on the same n_val rows, this is exactly the
 *   highest `correct` count; accuracy is correct / total.
 * - Tie-break (main-branch record): larger effective K (k_used), then earlier
 *   input order. This matches configs/default.json selection_rule =
 *   max_val_accuracy_then_larger_k and the README's "并列取较大 K".
 * - out_best_k receives the k_requested value of the adopted candidate
 *   (which, because adopted candidates satisfy K <= n_train, equals its k_used).
 * - If no candidate has k_requested <= n_train, every score is still filled
 *   as described below and KNN_ERR_ARG is returned; *out_best_k is not written.
 *
 * Success (returns KNN_OK):
 * - out_scores[0 .. n_candidates-1] is filled for every candidate, including
 *   ineligible ones (k_requested, k_used, correct, total=n_val, accuracy);
 * - *out_best_k is written as described above; entries beyond n_candidates in
 *   out_scores are not touched.
 *
 * Errors: KNN_ERR_ARG for NULL/empty inputs, a zero candidate, an invalid
 * validation label, invalid train data, an invalid backend, insufficient
 * out_capacity, or no eligible candidate; KNN_ERR_ALLOC if an internal
 * allocation fails. For the special "no eligible candidate" error, all
 * out_scores entries are filled first and *out_best_k is left unwritten; for
 * every other error out_scores and out_best_k are unspecified and must not be
 * consumed. Ownership: out_scores, out_best_k, candidate list and validation
 * arrays are caller-owned; no pointer is retained.
 */
int knn_select_k(const KnnTrainSet *train,
                 const float *val_features, const int *val_labels, size_t n_val,
                 const size_t *k_candidates, size_t n_candidates,
                 KnnBackend backend,
                 KnnKScore *out_scores, size_t out_capacity,
                 size_t *out_best_k);

#ifdef __cplusplus
}
#endif

#endif /* ROSE_KNN_H */
