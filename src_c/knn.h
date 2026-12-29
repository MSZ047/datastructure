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

/* Training rows are packed row-major: features[row * dim + column]. */
typedef struct {
    const float *features;
    const int *labels;
    const char *const *sample_ids;
    size_t n_train;
    size_t dim;
} KnnTrainSet;

/* out_neighbors is filled best-to-worst; its capacity must be >= min(k, n_train). */
typedef struct {
    int predicted_label;
    size_t k_used;
    size_t votes[NUM_CLASSES];
    double dist_sums[NUM_CLASSES];
    OpsCounter ops;
} KnnResult;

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
 * Predicts one class from query features only. The query path and true label
 * deliberately do not appear in this interface. trace may be NULL; otherwise
 * it receives the A2/S2 step trace without changing the result.
 */
int knn_predict_one(const KnnTrainSet *train, const float *query, size_t k,
                    KnnBackend backend,
                    NeighborItem *out_neighbors, size_t out_capacity,
                    KnnResult *out_result, FILE *trace);

/*
 * Evaluates K candidates on validation data only. Proposed tie rule: highest
 * validation accuracy; if still tied, the smaller effective K wins. The CLI
 * layer owns CSV serialisation.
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
