#include <stdio.h>
#include <string.h>

#include "knn.h"
#include "max_heap.h"

static int failures = 0;

#define CHECK(cond, msg) do { \
    if (!(cond)) { \
        fprintf(stderr, "FAIL line %d: %s\n", __LINE__, (msg)); \
        failures++; \
    } \
} while (0)

#define BIG_N 17
#define BIG_D 4
#define BIG_Q 9

static const char *const AE_IDS[5] = {"A", "B", "C", "D", "E"};
static const int AE_LABELS[5] = {0, 1, 3, 1, 0};
static const KnnBackend BACKENDS[2] = {KNN_BACKEND_SORT, KNN_BACKEND_HEAP};

static KnnTrainSet ae_train(float features[5][2], const int *labels) {
    KnnTrainSet train;

    train.features = &features[0][0];
    train.labels = labels;
    train.sample_ids = AE_IDS;
    train.n_train = 5;
    train.dim = 2;
    return train;
}

static int same_double_bits(double a, double b) {
    return memcmp(&a, &b, sizeof a) == 0;
}

static int outcome_equal(const KnnResult *a, const KnnResult *b) {
    int c;

    if (a->predicted_label != b->predicted_label) return 0;
    if (a->k_used != b->k_used) return 0;
    for (c = 0; c < NUM_CLASSES; ++c) {
        if (a->votes[c] != b->votes[c]) return 0;
        if (!same_double_bits(a->dist_sums[c], b->dist_sums[c])) return 0;
    }
    return 1;
}

static int full_result_equal(const KnnResult *a, const KnnResult *b) {
    if (!outcome_equal(a, b)) return 0;
    if (a->ops.dist_calcs != b->ops.dist_calcs) return 0;
    if (a->ops.comparisons != b->ops.comparisons) return 0;
    if (a->ops.swaps_or_moves != b->ops.swaps_or_moves) return 0;
    if (a->ops.extra_bytes != b->ops.extra_bytes) return 0;
    return 1;
}

static int neighbors_equal(const NeighborItem *a, const NeighborItem *b,
                           size_t n) {
    size_t i;

    for (i = 0; i < n; ++i) {
        if (a[i].row_idx != b[i].row_idx) return 0;
        if (strcmp(a[i].sample_id, b[i].sample_id) != 0) return 0;
        if (a[i].label_id != b[i].label_id) return 0;
        if (!same_double_bits(a[i].dist, b[i].dist)) return 0;
    }
    return 1;
}

static int is_sorted_best_first(const NeighborItem *items, size_t n) {
    size_t i;

    for (i = 0; i + 1 < n; ++i) {
        if (!neighbor_is_better(&items[i], &items[i + 1], NULL)) return 0;
    }
    return 1;
}

static void expect_neighbors(const NeighborItem *got,
                             const char *const *ids, const int *rows,
                             const double *dists, const int *labels,
                             size_t n, const char *what) {
    size_t i;

    for (i = 0; i < n; ++i) {
        CHECK(strcmp(got[i].sample_id, ids[i]) == 0, what);
        CHECK(got[i].row_idx == (uint32_t)rows[i], what);
        CHECK(got[i].dist == dists[i], what);
        CHECK(got[i].label_id == labels[i], what);
    }
}

static int count_substr(const char *haystack, const char *needle) {
    int count = 0;
    const char *p = haystack;

    while ((p = strstr(p, needle)) != NULL) {
        count++;
        p++;
    }
    return count;
}

static size_t read_trace(FILE *fp, char *buf, size_t cap) {
    size_t n;

    (void)fflush(fp);
    rewind(fp);
    n = fread(buf, 1, cap - 1, fp);
    buf[n] = '\0';
    return n;
}

static void test_ae_k3(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    const char *const ids[3] = {"C", "D", "B"};
    const int rows[3] = {2, 3, 1};
    const double dists[3] = {1.0, 1.0, 2.0};
    const int labels[3] = {3, 1, 1};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet train = ae_train(features, AE_LABELS);
        NeighborItem out[5];
        KnnResult res;
        int rc;

        memset(&res, 0xA5, sizeof res);
        memset(out, 0x5A, sizeof out);
        rc = knn_predict_one(&train, query, 3, BACKENDS[b], out, 5, &res,
                             NULL);
        CHECK(rc == KNN_OK, "A-E K=3 succeeds for both backends");
        if (rc != KNN_OK) continue;
        CHECK(res.k_used == 3, "A-E K=3 k_used");
        CHECK(res.predicted_label == 1, "A-E K=3 predicts class 1");
        CHECK(res.votes[0] == 0 && res.votes[1] == 2 &&
              res.votes[2] == 0 && res.votes[3] == 1 &&
              res.votes[4] == 0, "A-E K=3 votes are class 1 = 2, class 3 = 1");
        CHECK(res.dist_sums[0] == 0.0 && res.dist_sums[1] == 3.0 &&
              res.dist_sums[2] == 0.0 && res.dist_sums[3] == 1.0 &&
              res.dist_sums[4] == 0.0,
              "A-E K=3 distance sums use true sqrt distances");
        expect_neighbors(out, ids, rows, dists, labels, 3,
                         "A-E K=3 neighbours are C, D, B in order");
        CHECK(is_sorted_best_first(out, 3), "A-E K=3 output is best first");
        CHECK(res.ops.dist_calcs == 5, "A-E K=3 golden dist_calcs=5");
        if (BACKENDS[b] == KNN_BACKEND_SORT) {
            CHECK(res.ops.comparisons == 7 && res.ops.swaps_or_moves == 32,
                  "A-E K=3 sort golden ops 7/32");
            CHECK(res.ops.extra_bytes == 400,
                  "A-E K=3 sort golden extra_bytes=400");
        } else {
            CHECK(res.ops.comparisons == 7 && res.ops.swaps_or_moves == 11,
                  "A-E K=3 heap golden ops 7/11");
            CHECK(res.ops.extra_bytes == 120,
                  "A-E K=3 heap golden extra_bytes=120");
        }
    }
}

static void test_ae_k1(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    const char *const ids[1] = {"C"};
    const int rows[1] = {2};
    const double dists[1] = {1.0};
    const int labels[1] = {3};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet train = ae_train(features, AE_LABELS);
        NeighborItem out[1];
        KnnResult res;
        int rc;

        memset(&res, 0xA5, sizeof res);
        rc = knn_predict_one(&train, query, 1, BACKENDS[b], out, 1, &res,
                             NULL);
        CHECK(rc == KNN_OK, "A-E K=1 succeeds with an exact-size buffer");
        if (rc != KNN_OK) continue;
        CHECK(res.k_used == 1, "A-E K=1 k_used");
        CHECK(res.predicted_label == 3, "A-E K=1 predicts class 3");
        CHECK(res.votes[3] == 1 && res.votes[1] == 0 && res.votes[0] == 0 &&
              res.votes[2] == 0 && res.votes[4] == 0,
              "A-E K=1 single vote for class 3");
        CHECK(res.dist_sums[3] == 1.0, "A-E K=1 distance sum");
        expect_neighbors(out, ids, rows, dists, labels, 1,
                         "A-E K=1 only neighbour is C");
        CHECK(res.ops.dist_calcs == 5, "A-E K=1 golden dist_calcs=5");
        if (BACKENDS[b] == KNN_BACKEND_SORT) {
            CHECK(res.ops.comparisons == 7 && res.ops.swaps_or_moves == 30,
                  "A-E K=1 sort golden ops 7/30");
            CHECK(res.ops.extra_bytes == 400,
                  "A-E K=1 sort golden extra_bytes=400");
        } else {
            CHECK(res.ops.comparisons == 4 && res.ops.swaps_or_moves == 4,
                  "A-E K=1 heap golden ops 4/4");
            CHECK(res.ops.extra_bytes == 40,
                  "A-E K=1 heap golden extra_bytes=40");
        }
    }
}

static void test_ae_e_variant(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {1.5f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    const char *const ids[3] = {"C", "D", "E"};
    const int rows[3] = {2, 3, 4};
    const double dists[3] = {1.0, 1.0, 1.5};
    const int labels[3] = {3, 1, 0};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet train = ae_train(features, AE_LABELS);
        NeighborItem out[5];
        KnnResult res;
        int rc;

        memset(&res, 0xA5, sizeof res);
        rc = knn_predict_one(&train, query, 3, BACKENDS[b], out, 5, &res,
                             NULL);
        CHECK(rc == KNN_OK, "E=1.5 K=3 succeeds for both backends");
        if (rc == KNN_OK) {
            CHECK(res.k_used == 3, "E=1.5 K=3 k_used");
            CHECK(res.predicted_label == 1,
                  "E=1.5 K=3 class 1 wins the distance-sum tie with class 3");
            CHECK(res.votes[0] == 1 && res.votes[1] == 1 && res.votes[2] == 0 &&
                  res.votes[3] == 1 && res.votes[4] == 0,
                  "E=1.5 K=3 gives one vote each to classes 0, 1 and 3");
            CHECK(res.dist_sums[0] == 1.5 && res.dist_sums[1] == 1.0 &&
                  res.dist_sums[2] == 0.0 && res.dist_sums[3] == 1.0 &&
                  res.dist_sums[4] == 0.0,
                  "E=1.5 K=3 class 1 and class 3 distance sums are both 1.0");
            expect_neighbors(out, ids, rows, dists, labels, 3,
                             "E=1.5 K=3 neighbours are C, D, E in order");
            CHECK(res.ops.dist_calcs == 5, "E=1.5 K=3 golden dist_calcs=5");
            if (BACKENDS[b] == KNN_BACKEND_SORT) {
                CHECK(res.ops.comparisons == 6 && res.ops.swaps_or_moves == 32,
                      "E=1.5 K=3 sort golden ops 6/32");
                CHECK(res.ops.extra_bytes == 400,
                      "E=1.5 K=3 sort golden extra_bytes=400");
            } else {
                CHECK(res.ops.comparisons == 9 && res.ops.swaps_or_moves == 12,
                      "E=1.5 K=3 heap golden ops 9/12");
                CHECK(res.ops.extra_bytes == 120,
                      "E=1.5 K=3 heap golden extra_bytes=120");
            }
        }

        memset(&res, 0xA5, sizeof res);
        rc = knn_predict_one(&train, query, 1, BACKENDS[b], out, 5, &res,
                             NULL);
        CHECK(rc == KNN_OK, "E=1.5 K=1 succeeds for both backends");
        if (rc == KNN_OK) {
            CHECK(res.k_used == 1 && res.predicted_label == 3,
                  "E=1.5 K=1 still predicts class 3");
            CHECK(res.votes[3] == 1 && res.votes[1] == 0 && res.votes[0] == 0 &&
                  res.votes[2] == 0 && res.votes[4] == 0,
                  "E=1.5 K=1 gives a single vote to class 3");
            CHECK(res.dist_sums[3] == 1.0, "E=1.5 K=1 distance sum");
            CHECK(strcmp(out[0].sample_id, "C") == 0 && out[0].row_idx == 2 &&
                  out[0].dist == 1.0 && out[0].label_id == 3,
                  "E=1.5 K=1 only neighbour is C");
            CHECK(res.ops.dist_calcs == 5, "E=1.5 K=1 golden dist_calcs=5");
            if (BACKENDS[b] == KNN_BACKEND_SORT) {
                CHECK(res.ops.comparisons == 6 && res.ops.swaps_or_moves == 30,
                      "E=1.5 K=1 sort golden ops 6/30");
                CHECK(res.ops.extra_bytes == 400,
                      "E=1.5 K=1 sort golden extra_bytes=400");
            } else {
                CHECK(res.ops.comparisons == 4 && res.ops.swaps_or_moves == 4,
                      "E=1.5 K=1 heap golden ops 4/4");
                CHECK(res.ops.extra_bytes == 40,
                      "E=1.5 K=1 heap golden extra_bytes=40");
            }
        }
    }
}

static void test_k_truncation(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    const char *const ids[5] = {"C", "D", "B", "E", "A"};
    const int rows[5] = {2, 3, 1, 4, 0};
    const double dists[5] = {1.0, 1.0, 2.0, 2.0, 4.0};
    const int labels[5] = {3, 1, 1, 0, 0};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet train = ae_train(features, AE_LABELS);
        NeighborItem out[5];
        KnnResult res;
        int rc;

        memset(&res, 0xA5, sizeof res);
        rc = knn_predict_one(&train, query, 7, BACKENDS[b], out, 5, &res,
                             NULL);
        CHECK(rc == KNN_OK, "K=7 > n_train=5 truncates and succeeds");
        if (rc == KNN_OK) {
            CHECK(res.k_used == 5, "K>n_train records k_used=n_train");
            CHECK(res.predicted_label == 1,
                  "K>n_train prediction uses all five training samples");
            CHECK(res.votes[0] == 2 && res.votes[1] == 2 &&
                  res.votes[2] == 0 && res.votes[3] == 1 &&
                  res.votes[4] == 0, "K>n_train votes cover all five samples");
            CHECK(res.dist_sums[0] == 6.0 && res.dist_sums[1] == 3.0 &&
                  res.dist_sums[2] == 0.0 && res.dist_sums[3] == 1.0 &&
                  res.dist_sums[4] == 0.0, "K>n_train distance sums");
            expect_neighbors(out, ids, rows, dists, labels, 5,
                             "K>n_train returns C, D, B, E, A in order");
            CHECK(res.ops.dist_calcs == 5,
                  "K>n_train golden dist_calcs=5");
            if (BACKENDS[b] == KNN_BACKEND_SORT) {
                CHECK(res.ops.comparisons == 7 && res.ops.swaps_or_moves == 34,
                      "K=7>n_train sort golden ops 7/34");
                CHECK(res.ops.extra_bytes == 400,
                      "K>n_train sort golden extra_bytes=400");
            } else {
                CHECK(res.ops.comparisons == 11 && res.ops.swaps_or_moves == 18,
                      "K=7>n_train heap golden ops 11/18");
                CHECK(res.ops.extra_bytes == 200,
                      "K>n_train heap golden extra_bytes=200");
            }
        }
        rc = knn_predict_one(&train, query, 7, BACKENDS[b], out, 4, &res,
                             NULL);
        CHECK(rc == KNN_ERR_ARG,
              "buffer capacity below truncated k_used is rejected");
        rc = knn_predict_one(&train, query, 5, BACKENDS[b], out, 5, &res,
                             NULL);
        CHECK(rc == KNN_OK && res.k_used == 5, "K=n_train works in place");
    }
}

static void test_single_sample_dim_one(void) {
    float features[1] = {3.0f};
    const float query[1] = {0.0f};
    const char *const ids[1] = {"only"};
    const int labels[1] = {4};
    const char *const expected_ids[1] = {"only"};
    const int expected_rows[1] = {0};
    const double expected_dists[1] = {3.0};
    const int expected_labels[1] = {4};
    KnnTrainSet train;
    int b;

    train.features = features;
    train.labels = labels;
    train.sample_ids = ids;
    train.n_train = 1;
    train.dim = 1;
    for (b = 0; b < 2; ++b) {
        NeighborItem out[1];
        KnnResult res;
        int rc;

        memset(&res, 0xA5, sizeof res);
        rc = knn_predict_one(&train, query, 3, BACKENDS[b], out, 1, &res,
                             NULL);
        CHECK(rc == KNN_OK,
              "single-sample one-dimensional training set succeeds");
        if (rc != KNN_OK) continue;
        CHECK(res.k_used == 1, "single sample truncates K=3 to k_used=1");
        CHECK(res.predicted_label == 4, "single sample predicts its only class");
        CHECK(res.votes[4] == 1 && res.dist_sums[4] == 3.0,
              "single sample vote and distance sum");
        expect_neighbors(out, expected_ids, expected_rows, expected_dists,
                         expected_labels, 1, "single sample neighbour");
        CHECK(res.ops.dist_calcs == 1, "single sample evaluates one distance");
        CHECK(res.ops.comparisons == 0,
              "single sample needs no neighbour comparisons");
        if (BACKENDS[b] == KNN_BACKEND_SORT) {
            CHECK(res.ops.extra_bytes == 2 * sizeof(NeighborItem),
                  "single-sample sort extra_bytes is 2*sizeof(NeighborItem)");
        } else {
            CHECK(res.ops.extra_bytes == sizeof(NeighborItem),
                  "single-sample heap extra_bytes is sizeof(NeighborItem)");
        }
        rc = knn_predict_one(&train, query, 3, BACKENDS[b], out, 0, &res,
                             NULL);
        CHECK(rc == KNN_ERR_ARG,
              "single sample still requires a nonzero output buffer");
    }
}

static void test_invalid_args(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    int labels[5] = {0, 1, 3, 1, 0};
    const char *ids[5] = {"A", "B", "C", "D", "E"};
    const char *long_ids[5] = {"A", "B", "C", "D", "E"};
    char max_len_id[SAMPLE_ID_MAX];
    char too_long_id[SAMPLE_ID_MAX + 1];
    NeighborItem out[8];
    KnnResult res;
    int b;

    memset(max_len_id, 'X', SAMPLE_ID_MAX - 1);
    max_len_id[SAMPLE_ID_MAX - 1] = '\0';
    memset(too_long_id, 'Y', SAMPLE_ID_MAX);
    too_long_id[SAMPLE_ID_MAX] = '\0';

    for (b = 0; b < 2; ++b) {
        KnnBackend be = BACKENDS[b];
        KnnTrainSet train = ae_train(features, labels);
        KnnTrainSet bad;

        labels[2] = 3;
        CHECK(knn_predict_one(NULL, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null train");
        CHECK(knn_predict_one(&train, NULL, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null query");
        CHECK(knn_predict_one(&train, query, 3, be, out, 8, NULL, NULL) ==
                  KNN_ERR_ARG, "reject null out_result");
        CHECK(knn_predict_one(&train, query, 3, be, NULL, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null out_neighbors");
        CHECK(knn_predict_one(&train, query, 3, be, out, 2, &res, NULL) ==
                  KNN_ERR_ARG, "reject out_capacity below k_used");
        CHECK(knn_predict_one(&train, query, 0, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject K=0");
        CHECK(knn_predict_one(&train, query, 3, (KnnBackend)2, out, 8,
                              &res, NULL) == KNN_ERR_ARG,
              "reject unknown backend value");
        CHECK(knn_predict_one(&train, query, 3, (KnnBackend)-1, out, 8,
                              &res, NULL) == KNN_ERR_ARG,
              "reject negative backend value");

        bad = train;
        bad.dim = 0;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject zero dimension");
        bad = train;
        bad.n_train = 0;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject empty training set");
        bad = train;
        bad.n_train = (size_t)UINT32_MAX + 1u;
        bad.dim = 1;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject n_train above UINT32_MAX");
        bad = train;
        bad.features = NULL;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null train features");
        bad = train;
        bad.labels = NULL;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null train labels");
        bad = train;
        bad.sample_ids = NULL;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null train sample_ids");
        ids[2] = NULL;
        bad = train;
        bad.sample_ids = ids;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null sample_ids entry");
        ids[2] = "C";
        long_ids[2] = max_len_id;
        bad = train;
        bad.sample_ids = long_ids;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_OK, "accept sample_id of length SAMPLE_ID_MAX-1");
        long_ids[2] = too_long_id;
        CHECK(knn_predict_one(&bad, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject sample_id of length SAMPLE_ID_MAX");
        long_ids[2] = "C";
        labels[2] = -1;
        CHECK(knn_predict_one(&train, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject label below zero");
        labels[2] = NUM_CLASSES;
        CHECK(knn_predict_one(&train, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject label above NUM_CLASSES-1");
        labels[2] = 3;

        memset(&res, 0xA5, sizeof res);
        CHECK(knn_predict_one(&train, query, 0, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject K=0 after dirtying result");
        CHECK(res.k_used == 0 && res.predicted_label == 0 &&
              res.votes[0] == 0 && res.dist_sums[0] == 0.0 &&
              res.ops.dist_calcs == 0 && res.ops.extra_bytes == 0,
              "argument errors leave a zero-initialised result");
        memset(&res, 0xA5, sizeof res);
        CHECK(knn_predict_one(NULL, query, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null train with a live result");
        CHECK(res.k_used == 0 && res.ops.dist_calcs == 0 &&
              res.ops.extra_bytes == 0, "null train zeroes out_result");
        memset(&res, 0xA5, sizeof res);
        CHECK(knn_predict_one(&train, NULL, 3, be, out, 8, &res, NULL) ==
                  KNN_ERR_ARG, "reject null query with a live result");
        CHECK(res.k_used == 0 && res.ops.extra_bytes == 0,
              "null query zeroes out_result");
    }
}

static void test_tie_smaller_id(void) {
    float features[3][2] = {{0.0f, 2.0f}, {2.0f, 0.0f}, {1.0f, 0.0f}};
    const char *const ids[3] = {"B", "A", "C"};
    const int labels[3] = {0, 1, 3};
    KnnTrainSet train;
    const float query[2] = {0.0f, 0.0f};
    const char *const expected_ids[2] = {"C", "A"};
    const int expected_rows[2] = {2, 1};
    const double expected_dists[2] = {1.0, 2.0};
    const int expected_labels[2] = {3, 1};
    int b;

    train.features = &features[0][0];
    train.labels = labels;
    train.sample_ids = ids;
    train.n_train = 3;
    train.dim = 2;
    for (b = 0; b < 2; ++b) {
        NeighborItem out[2];
        KnnResult res;
        int rc;

        rc = knn_predict_one(&train, query, 2, BACKENDS[b], out, 2, &res,
                             NULL);
        CHECK(rc == KNN_OK, "equal-distance tie case succeeds");
        if (rc != KNN_OK) continue;
        expect_neighbors(out, expected_ids, expected_rows, expected_dists,
                         expected_labels, 2,
                         "at equal distance or heap cutoff, smaller id A beats B");
        CHECK(res.predicted_label == 3,
              "equal votes: class 3 sum 1.0 beats class 1 sum 2.0");
        CHECK(res.dist_sums[1] == 2.0 && res.dist_sums[3] == 1.0,
              "equal-distance tie distance sums");
    }
}

static void test_vote_distance_sum(void) {
    float features[3][2] = {{3.0f, 0.0f}, {1.0f, 0.0f}, {0.0f, 2.0f}};
    const char *const ids[3] = {"A", "B", "C"};
    const int labels[3] = {0, 1, 2};
    KnnTrainSet train;
    const float query[2] = {0.0f, 0.0f};
    const char *const expected_ids[3] = {"B", "C", "A"};
    const int expected_rows[3] = {1, 2, 0};
    const double expected_dists[3] = {1.0, 2.0, 3.0};
    const int expected_labels[3] = {1, 2, 0};
    int b;

    train.features = &features[0][0];
    train.labels = labels;
    train.sample_ids = ids;
    train.n_train = 3;
    train.dim = 2;
    for (b = 0; b < 2; ++b) {
        NeighborItem out[3];
        KnnResult res;
        int rc;

        rc = knn_predict_one(&train, query, 3, BACKENDS[b], out, 3, &res,
                             NULL);
        CHECK(rc == KNN_OK, "equal-vote distance-sum case succeeds");
        if (rc != KNN_OK) continue;
        expect_neighbors(out, expected_ids, expected_rows, expected_dists,
                         expected_labels, 3, "distance-sum case neighbours");
        CHECK(res.votes[0] == 1 && res.votes[1] == 1 && res.votes[2] == 1,
              "equal-vote case gives one vote to each of classes 0, 1, 2");
        CHECK(res.predicted_label == 1,
              "equal votes: smallest distance sum (class 1, 1.0) wins");
        CHECK(res.dist_sums[0] == 3.0 && res.dist_sums[1] == 1.0 &&
              res.dist_sums[2] == 2.0, "equal-vote distance sums");
    }
}

static void test_vote_distance_sum_tie_class(void) {
    float features[3][2] = {{3.0f, 0.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}};
    const char *const ids[3] = {"A", "B", "C"};
    const int labels[3] = {0, 2, 4};
    KnnTrainSet train;
    const float query[2] = {0.0f, 0.0f};
    const char *const expected_ids[3] = {"B", "C", "A"};
    const int expected_rows[3] = {1, 2, 0};
    const double expected_dists[3] = {1.0, 1.0, 3.0};
    const int expected_labels[3] = {2, 4, 0};
    int b;

    train.features = &features[0][0];
    train.labels = labels;
    train.sample_ids = ids;
    train.n_train = 3;
    train.dim = 2;
    for (b = 0; b < 2; ++b) {
        NeighborItem out[3];
        KnnResult res;
        int rc;

        rc = knn_predict_one(&train, query, 3, BACKENDS[b], out, 3, &res,
                             NULL);
        CHECK(rc == KNN_OK, "distance-sum and class-id tie case succeeds");
        if (rc != KNN_OK) continue;
        expect_neighbors(out, expected_ids, expected_rows, expected_dists,
                         expected_labels, 3, "class-id tie case neighbours");
        CHECK(res.votes[0] == 1 && res.votes[2] == 1 && res.votes[4] == 1,
              "class-id tie case gives one vote to classes 0, 2 and 4");
        CHECK(res.predicted_label == 2,
              "class 2 and class 4 tie on sum 1.0; smaller class id 2 wins");
        CHECK(res.dist_sums[0] == 3.0 && res.dist_sums[2] == 1.0 &&
              res.dist_sums[4] == 1.0, "class-id tie distance sums");
    }
}

static void test_backend_parity_and_ops(void) {
    float features[BIG_N * BIG_D];
    int labels[BIG_N];
    char id_storage[BIG_N][SAMPLE_ID_MAX];
    const char *ids[BIG_N];
    float queries[BIG_Q * BIG_D];
    const size_t ks[] = {1, 2, 3, 5, 8, BIG_N, 25};
    const size_t n_ks = sizeof ks / sizeof ks[0];
    KnnTrainSet train;
    size_t r;
    size_t c;
    size_t q;
    size_t ki;

    for (r = 0; r < BIG_N; ++r) {
        for (c = 0; c < BIG_D; ++c) {
            int v = (int)(((r + 1) * (c + 3) * 7) % 19) - 9;
            features[r * BIG_D + c] = (float)v / 4.0f;
        }
        labels[r] = (int)((r * 3 + 1) % NUM_CLASSES);
        (void)snprintf(id_storage[r], sizeof id_storage[r], "S%02zu",
                       (r * 7) % BIG_N);
        ids[r] = id_storage[r];
    }
    for (q = 0; q < BIG_Q; ++q) {
        for (c = 0; c < BIG_D; ++c) {
            int v = (int)(((q + 2) * (c + 5) * 5) % 23) - 11;
            queries[q * BIG_D + c] = (float)v / 3.0f;
        }
    }
    train.features = features;
    train.labels = labels;
    train.sample_ids = ids;
    train.n_train = BIG_N;
    train.dim = BIG_D;

    for (q = 0; q < BIG_Q; ++q) {
        for (ki = 0; ki < n_ks; ++ki) {
            KnnResult rs;
            KnnResult rh;
            NeighborItem ns[BIG_N];
            NeighborItem nh[BIG_N];
            size_t k = ks[ki];
            size_t used = (k < BIG_N) ? k : BIG_N;
            int rc_sort;
            int rc_heap;

            memset(&rs, 0xA5, sizeof rs);
            memset(&rh, 0x5A, sizeof rh);
            memset(ns, 0, sizeof ns);
            memset(nh, 0, sizeof nh);
            rc_sort = knn_predict_one(&train, queries + q * BIG_D, k,
                                      KNN_BACKEND_SORT, ns, BIG_N, &rs, NULL);
            rc_heap = knn_predict_one(&train, queries + q * BIG_D, k,
                                      KNN_BACKEND_HEAP, nh, BIG_N, &rh, NULL);
            CHECK(rc_sort == KNN_OK && rc_heap == KNN_OK,
                  "parity dataset predictions succeed");
            if (rc_sort != KNN_OK || rc_heap != KNN_OK) continue;
            CHECK(rs.k_used == used && rh.k_used == used,
                  "parity k_used is min(k, n_train)");
            CHECK(outcome_equal(&rs, &rh),
                  "sort and heap agree on prediction, votes, sums and k_used");
            CHECK(neighbors_equal(ns, nh, used),
                  "sort and heap neighbour ids, rows, labels, order and distances match bitwise");
            CHECK(is_sorted_best_first(ns, used),
                  "sort neighbours are best-to-worst");
            CHECK(is_sorted_best_first(nh, used),
                  "heap neighbours are best-to-worst");
            CHECK(rs.ops.dist_calcs == BIG_N &&
                  rh.ops.dist_calcs == BIG_N,
                  "each backend evaluates exactly n_train distances");
            CHECK(rs.ops.comparisons > 0 && rh.ops.comparisons > 0,
                  "both backends count comparisons");
            CHECK(rs.ops.swaps_or_moves > 0 && rh.ops.swaps_or_moves > 0,
                  "both backends count moves");
            CHECK(rs.ops.extra_bytes == 2 * BIG_N * sizeof(NeighborItem),
                  "sort extra_bytes is 2*n*sizeof(NeighborItem)");
            CHECK(rh.ops.extra_bytes == used * sizeof(NeighborItem),
                  "heap extra_bytes is k_used*sizeof(NeighborItem)");
        }
    }
}

/* B-1 regression: all six input orders, both backends, K=2 and K=1. */
static void test_b1_ring_backends(void) {
    const char *const names[3] = {"Z", "M", "A"};
    const float coords[3] = {0.0f, 4e-13f, 1.3e-12f};
    const int labels[3] = {0, 1, 0};
    const int perms[6][3] = {
        {0, 1, 2}, {0, 2, 1}, {1, 0, 2},
        {1, 2, 0}, {2, 0, 1}, {2, 1, 0}
    };
    const float query[1] = {0.0f};
    size_t p;

    for (p = 0; p < 6; ++p) {
        float features[3];
        const char *ids[3];
        int row_labels[3];
        KnnTrainSet train;
        size_t r;
        int k;

        for (r = 0; r < 3; ++r) {
            int idx = perms[p][r];
            features[r] = coords[idx];
            ids[r] = names[idx];
            row_labels[r] = labels[idx];
        }
        train.features = features;
        train.labels = row_labels;
        train.sample_ids = ids;
        train.n_train = 3;
        train.dim = 1;

        for (k = 1; k <= 2; ++k) {
            KnnResult rs;
            KnnResult rh;
            NeighborItem ns[2];
            NeighborItem nh[2];
            int rc_sort;
            int rc_heap;

            memset(&rs, 0xA5, sizeof rs);
            memset(&rh, 0x5A, sizeof rh);
            rc_sort = knn_predict_one(&train, query, (size_t)k,
                                      KNN_BACKEND_SORT, ns, 2, &rs, NULL);
            rc_heap = knn_predict_one(&train, query, (size_t)k,
                                      KNN_BACKEND_HEAP, nh, 2, &rh, NULL);
            CHECK(rc_sort == KNN_OK && rc_heap == KNN_OK,
                  "B-1 ring: both backends succeed");
            if (rc_sort != KNN_OK || rc_heap != KNN_OK) continue;
            CHECK(outcome_equal(&rs, &rh),
                  "B-1 ring: sort and heap outcomes agree");
            CHECK(neighbors_equal(ns, nh, (size_t)k),
                  "B-1 ring: sort and heap neighbour lists agree");
            CHECK(rs.k_used == (size_t)k && rs.ops.dist_calcs == 3,
                  "B-1 ring: k_used and dist_calcs");
            CHECK(strcmp(ns[0].sample_id, "Z") == 0,
                  "B-1 ring: Z is nearest for every input order");
            if (k == 2) {
                CHECK(strcmp(ns[1].sample_id, "M") == 0,
                      "B-1 ring: M is second for every input order");
            }
            CHECK(rs.predicted_label == 0,
                  "B-1 ring: prediction is class 0");
        }
    }
}

static void test_trace_parity(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet train = ae_train(features, AE_LABELS);
        NeighborItem nt[5];
        NeighborItem np[5];
        KnnResult rt;
        KnnResult rp;
        FILE *tf = tmpfile();
        int rc_trace;
        int rc_plain;
        char buf[8192];

        CHECK(tf != NULL, "tmpfile available for trace capture");
        if (!tf) continue;
        memset(&rt, 0xA5, sizeof rt);
        memset(&rp, 0x5A, sizeof rp);
        rc_trace = knn_predict_one(&train, query, 3, BACKENDS[b], nt, 5,
                                   &rt, tf);
        rc_plain = knn_predict_one(&train, query, 3, BACKENDS[b], np, 5,
                                   &rp, NULL);
        CHECK(rc_trace == KNN_OK && rc_plain == KNN_OK,
              "trace-on and trace-off runs succeed");
        if (rc_trace == KNN_OK && rc_plain == KNN_OK) {
            char *text;
            size_t nread;

            CHECK(full_result_equal(&rt, &rp),
                  "trace on/off keeps all result fields and ops identical");
            CHECK(neighbors_equal(nt, np, 3),
                  "trace on/off keeps neighbours identical");
            nread = read_trace(tf, buf, sizeof buf);
            text = buf;
            CHECK(nread > 0 && nread < sizeof buf - 1,
                  "trace output was captured");
            CHECK(strstr(text, "nearest=[C:1,D:1,B:2]") !=
                      NULL, "trace contains the A-E top-K summary");
            CHECK(strstr(text, "votes=[0:0,1:2,2:0,3:1,4:0]") != NULL,
                  "trace contains the vote summary");
            CHECK(strstr(text, "predicted=1") != NULL,
                  "trace contains the prediction");
            if (BACKENDS[b] == KNN_BACKEND_HEAP) {
                CHECK(count_substr(text, "[KNN][heap] step=") == 5,
                      "heap trace writes one line per training sample");
                CHECK(count_substr(text, "action=insert") == 3 &&
                      count_substr(text, "action=replace") == 1 &&
                      count_substr(text, "action=discard") == 1,
                      "heap trace distinguishes insert, replace and discard");
                CHECK(strstr(text,
                             "step=4 sample_id=D dist=1 label=1 action=replace heap=[B:2,D:1,C:1]")
                      != NULL, "heap trace records the A2 line after D replaces the root");
                CHECK(strstr(text,
                             "step=5 sample_id=E dist=2 label=0 action=discard heap=[B:2,D:1,C:1]")
                      != NULL, "heap trace records E discarded at equal distance");
                CHECK(count_substr(text, "[HEAP] event=") == 4,
                      "heap trace includes the four D sift-down events");
                CHECK(strstr(text,
                             "[HEAP] event=replace_root sample_id=D dist=1 label=1 heap=[D:1,B:2,C:1]")
                      != NULL, "heap trace records D replacing the root");
                CHECK(strstr(text,
                             "[HEAP] event=choose_worst_child idx=0 left=1(B:2) right=2(C:1) worst=1(B:2)")
                      != NULL, "heap trace records worse-child choice B");
                CHECK(strstr(text,
                             "[HEAP] event=swap idx=0 with=1 sample_id=D dist=1 heap=[B:2,D:1,C:1]")
                      != NULL, "heap trace records D swapping down with B");
                CHECK(strstr(text,
                             "[HEAP] event=stop idx=1 reason=no_children heap=[B:2,D:1,C:1]")
                      != NULL, "heap trace records the leaf stop");
            } else {
                CHECK(count_substr(text, "[KNN][sort] step=") == 5,
                      "sort trace records every evaluated sample");
                CHECK(strstr(text, "[KNN] summary backend=sort") != NULL,
                      "sort trace ends with a top-K summary");
                CHECK(count_substr(text, "[HEAP] event=") == 0,
                      "sort trace has no heap internal events");
            }
            CHECK(strstr(text, "[KNN] start backend=") != NULL,
                  "trace contains its header");
        }
        fclose(tf);
    }
}

static void test_trace_variant_and_k1(void) {
    float features_e15[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {1.5f, 0.0f}
    };
    float features_e20[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float query[2] = {0.0f, 0.0f};
    KnnTrainSet train15 = ae_train(features_e15, AE_LABELS);
    KnnTrainSet train20 = ae_train(features_e20, AE_LABELS);
    NeighborItem nt[5];
    NeighborItem np[5];
    KnnResult rt;
    KnnResult rp;
    FILE *tf;
    char buf[8192];
    int rc_trace;
    int rc_plain;

    /* E=1.5, K=3, heap: E replaces the root and stops without swapping. */
    tf = tmpfile();
    CHECK(tf != NULL, "E=1.5 trace: tmpfile available");
    if (tf) {
        memset(&rt, 0xA5, sizeof rt);
        memset(&rp, 0x5A, sizeof rp);
        rc_trace = knn_predict_one(&train15, query, 3, KNN_BACKEND_HEAP, nt, 5,
                                   &rt, tf);
        rc_plain = knn_predict_one(&train15, query, 3, KNN_BACKEND_HEAP, np, 5,
                                   &rp, NULL);
        CHECK(rc_trace == KNN_OK && rc_plain == KNN_OK,
              "E=1.5 trace: trace-on and trace-off runs succeed");
        if (rc_trace == KNN_OK && rc_plain == KNN_OK) {
            (void)read_trace(tf, buf, sizeof buf);
            CHECK(full_result_equal(&rt, &rp),
                  "E=1.5 trace: on/off keeps all result fields and ops identical");
            CHECK(neighbors_equal(nt, np, 3),
                  "E=1.5 trace: on/off keeps neighbours identical");
            CHECK(rt.ops.comparisons == 9 && rt.ops.swaps_or_moves == 12,
                  "E=1.5 trace: golden heap ops 9/12 preserved");
            CHECK(rt.ops.extra_bytes == 120,
                  "E=1.5 trace: heap extra_bytes=120 preserved");
            CHECK(count_substr(buf, "[KNN][heap] step=") == 5,
                  "E=1.5 trace: five A2 sample lines");
            CHECK(count_substr(buf, "action=insert") == 3 &&
                  count_substr(buf, "action=replace") == 2 &&
                  count_substr(buf, "action=discard") == 0,
                  "E=1.5 trace: three inserts and two replaces");
            CHECK(strstr(buf, "step=5 sample_id=E dist=1.5 label=0 action=replace heap=[E:1.5,D:1,C:1]")
                      != NULL, "E=1.5 trace: step 5 uses %.9g and records the replace");
            CHECK(count_substr(buf, "[HEAP] event=replace_root") == 2,
                  "E=1.5 trace: D and E both replace the root");
            CHECK(count_substr(buf, "[HEAP] event=choose_worst_child") == 2,
                  "E=1.5 trace: both replacements choose a worse child");
            CHECK(count_substr(buf, "[HEAP] event=swap") == 1,
                  "E=1.5 trace: only D swaps");
            CHECK(count_substr(buf, "[HEAP] event=stop") == 2,
                  "E=1.5 trace: both sift-downs stop");
            CHECK(strstr(buf, "[HEAP] event=replace_root sample_id=E dist=1.5 label=0 heap=[E:1.5,D:1,C:1]")
                      != NULL, "E=1.5 trace: E replacement state");
            CHECK(strstr(buf, "[HEAP] event=choose_worst_child idx=0 left=1(D:1) right=2(C:1) worst=1(D:1)")
                      != NULL, "E=1.5 trace: worse child D");
            CHECK(strstr(buf, "[HEAP] event=stop idx=0 reason=not_better_than_worst heap=[E:1.5,D:1,C:1]")
                      != NULL, "E=1.5 trace: no-swap stop reason");
            CHECK(strstr(buf, "nearest=[C:1,D:1,E:1.5]") != NULL,
                  "E=1.5 trace: summary nearest uses %.9g");
            CHECK(strstr(buf, "dist=1.500000") == NULL,
                  "E=1.5 trace: no fixed-six-decimal distance");
            CHECK(strstr(buf, "predicted=1") != NULL,
                  "E=1.5 trace: prediction");
        }
        fclose(tf);
    }

    /* K=1, E=2.0, heap: B and C replace the root and stop with no children. */
    tf = tmpfile();
    CHECK(tf != NULL, "K=1 trace: tmpfile available");
    if (tf) {
        memset(&rt, 0xA5, sizeof rt);
        memset(&rp, 0x5A, sizeof rp);
        rc_trace = knn_predict_one(&train20, query, 1, KNN_BACKEND_HEAP, nt, 5,
                                   &rt, tf);
        rc_plain = knn_predict_one(&train20, query, 1, KNN_BACKEND_HEAP, np, 5,
                                   &rp, NULL);
        CHECK(rc_trace == KNN_OK && rc_plain == KNN_OK,
              "K=1 trace: trace-on and trace-off runs succeed");
        if (rc_trace == KNN_OK && rc_plain == KNN_OK) {
            (void)read_trace(tf, buf, sizeof buf);
            CHECK(full_result_equal(&rt, &rp),
                  "K=1 trace: on/off keeps all result fields and ops identical");
            CHECK(neighbors_equal(nt, np, 1),
                  "K=1 trace: on/off keeps neighbours identical");
            CHECK(rt.ops.comparisons == 4 && rt.ops.swaps_or_moves == 4,
                  "K=1 trace: golden heap ops 4/4 preserved");
            CHECK(count_substr(buf, "[KNN][heap] step=") == 5,
                  "K=1 trace: five A2 sample lines");
            CHECK(count_substr(buf, "action=insert") == 1 &&
                  count_substr(buf, "action=replace") == 2 &&
                  count_substr(buf, "action=discard") == 2,
                  "K=1 trace: insert/replace/discard counts");
            CHECK(count_substr(buf, "[HEAP] event=replace_root") == 2,
                  "K=1 trace: B and C replace the root");
            CHECK(count_substr(buf, "[HEAP] event=choose_worst_child") == 0,
                  "K=1 trace: sift-down never has children");
            CHECK(count_substr(buf, "[HEAP] event=swap") == 0,
                  "K=1 trace: no swaps");
            CHECK(count_substr(buf, "[HEAP] event=stop idx=0 reason=no_children") == 2,
                  "K=1 trace: both sift-downs stop at no children");
            CHECK(strstr(buf, "[HEAP] event=replace_root sample_id=B dist=2 label=1 heap=[B:2]")
                      != NULL, "K=1 trace: B replacement state");
            CHECK(strstr(buf, "nearest=[C:1]") != NULL,
                  "K=1 trace: summary nearest");
            CHECK(strstr(buf, "predicted=3") != NULL,
                  "K=1 trace: prediction");
        }
        fclose(tf);
    }
}

static void test_select_k_accuracy(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float val_features[4] = {0.0f, 0.0f, 1.0f, 0.0f};
    const int val_labels[2] = {1, 3};
    const size_t candidates[2] = {1, 3};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet train = ae_train(features, AE_LABELS);
        KnnKScore scores[2];
        size_t best = 0;
        int rc;

        memset(scores, 0xA5, sizeof scores);
        rc = knn_select_k(&train, val_features, val_labels, 2, candidates, 2,
                          BACKENDS[b], scores, 2, &best);
        CHECK(rc == KNN_OK, "select-k succeeds on the two-point validation set");
        if (rc != KNN_OK) continue;
        CHECK(scores[0].k_requested == 1 && scores[0].k_used == 1,
              "select-k first score K=1 requested/effective");
        CHECK(scores[0].correct == 1 && scores[0].total == 2 &&
              scores[0].accuracy == 0.5,
              "select-k K=1 validation accuracy is 1/2");
        CHECK(scores[1].k_requested == 3 && scores[1].k_used == 3,
              "select-k second score K=3 requested/effective");
        CHECK(scores[1].correct == 2 && scores[1].total == 2 &&
              scores[1].accuracy == 1.0,
              "select-k K=3 validation accuracy is 2/2");
        CHECK(best == 3, "select-k picks the highest validation accuracy");
    }
}

static void test_select_k_ties_and_truncation(void) {
    float tie_features[3][2] = {{0.0f, 0.0f}, {10.0f, 0.0f}, {20.0f, 0.0f}};
    const char *const tie_ids[3] = {"X0", "X1", "X2"};
    const int tie_labels[3] = {0, 1, 2};
    const float tie_val_features[2] = {0.0f, 1.0f};
    const int tie_val_labels[1] = {0};
    const size_t tie_candidates[2] = {3, 1};
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float origin[2] = {0.0f, 0.0f};
    const int label_one[1] = {1};
    const size_t truncated_candidates[3] = {9, 3, 1};
    const size_t equal_effective_candidates[2] = {5, 7};
    const size_t ineligible_better_candidates[2] = {9, 1};
    const size_t no_eligible_candidates[2] = {6, 9};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnTrainSet tie_train;
        KnnTrainSet train = ae_train(features, AE_LABELS);
        KnnKScore scores[2];
        KnnKScore truncated_scores[3];
        KnnKScore equal_scores[2];
        KnnKScore ineligible_scores[2];
        KnnKScore no_eligible_scores[2];
        size_t best = 0;
        int rc;

        tie_train.features = &tie_features[0][0];
        tie_train.labels = tie_labels;
        tie_train.sample_ids = tie_ids;
        tie_train.n_train = 3;
        tie_train.dim = 2;
        rc = knn_select_k(&tie_train, tie_val_features, tie_val_labels, 1,
                          tie_candidates, 2, BACKENDS[b], scores, 2, &best);
        CHECK(rc == KNN_OK, "select-k accuracy tie case succeeds");
        if (rc == KNN_OK) {
            CHECK(scores[0].k_requested == 3 && scores[0].k_used == 3 &&
                  scores[0].correct == 1 && scores[0].total == 1 &&
                  scores[0].accuracy == 1.0,
                  "select-k tie: K=3 scores 1/1");
            CHECK(scores[1].k_requested == 1 && scores[1].k_used == 1 &&
                  scores[1].correct == 1 && scores[1].total == 1 &&
                  scores[1].accuracy == 1.0,
                  "select-k tie: K=1 scores 1/1");
            CHECK(best == 3,
                  "select-k accuracy tie picks the larger effective K=3 (main record)");
        }

        rc = knn_select_k(&train, origin, label_one, 1, truncated_candidates,
                          3, BACKENDS[b], truncated_scores, 3, &best);
        CHECK(rc == KNN_OK, "select-k truncation tie case succeeds");
        if (rc == KNN_OK) {
            CHECK(truncated_scores[0].k_requested == 9 &&
                  truncated_scores[0].k_used == 5 &&
                  truncated_scores[0].correct == 1 &&
                  truncated_scores[0].total == 1 &&
                  truncated_scores[0].accuracy == 1.0,
                  "select-k candidate 9 truncates to 5 and scores 1/1");
            CHECK(truncated_scores[1].k_requested == 3 &&
                  truncated_scores[1].k_used == 3 &&
                  truncated_scores[1].correct == 1 &&
                  truncated_scores[1].accuracy == 1.0,
                  "select-k candidate 3 scores 1/1");
            CHECK(truncated_scores[2].k_requested == 1 &&
                  truncated_scores[2].k_used == 1 &&
                  truncated_scores[2].correct == 0 &&
                  truncated_scores[2].total == 1 &&
                  truncated_scores[2].accuracy == 0.0,
                  "select-k candidate 1 scores 0/1");
            CHECK(best == 3,
                  "select-k eligible K=3 wins; ineligible K=9 (1/1) is not adopted");
        }

        rc = knn_select_k(&train, origin, label_one, 1,
                          equal_effective_candidates, 2, BACKENDS[b],
                          equal_scores, 2, &best);
        CHECK(rc == KNN_OK, "select-k equal-effective-K case succeeds");
        if (rc == KNN_OK) {
            CHECK(equal_scores[0].k_requested == 5 &&
                  equal_scores[0].k_used == 5 &&
                  equal_scores[1].k_requested == 7 &&
                  equal_scores[1].k_used == 5,
                  "select-k 5 and 7 both truncate to effective K=5");
            CHECK(equal_scores[0].accuracy == equal_scores[1].accuracy,
                  "select-k equal-effective-K scores tie");
            CHECK(best == 5,
                  "select-k adopts eligible K=5; K=7 is ineligible despite k_used=5");
        }

        rc = knn_select_k(&train, origin, label_one, 1,
                          ineligible_better_candidates, 2, BACKENDS[b],
                          ineligible_scores, 2, &best);
        CHECK(rc == KNN_OK, "select-k ineligible-best candidate case succeeds");
        if (rc == KNN_OK) {
            CHECK(ineligible_scores[0].k_requested == 9 &&
                  ineligible_scores[0].k_used == 5 &&
                  ineligible_scores[0].correct == 1 &&
                  ineligible_scores[0].total == 1 &&
                  ineligible_scores[0].accuracy == 1.0,
                  "select-k ineligible K=9 still gets a 1/1 score");
            CHECK(ineligible_scores[1].k_requested == 1 &&
                  ineligible_scores[1].k_used == 1 &&
                  ineligible_scores[1].correct == 0 &&
                  ineligible_scores[1].total == 1 &&
                  ineligible_scores[1].accuracy == 0.0,
                  "select-k eligible K=1 scores 0/1");
            CHECK(best == 1,
                  "select-k adopts only eligible K=1 although K=9 has higher accuracy");
        }

        best = 12345;
        rc = knn_select_k(&train, origin, label_one, 1, no_eligible_candidates,
                          2, BACKENDS[b], no_eligible_scores, 2, &best);
        CHECK(rc == KNN_ERR_ARG,
              "select-k returns KNN_ERR_ARG when no candidate has K<=n_train");
        CHECK(no_eligible_scores[0].k_requested == 6 &&
              no_eligible_scores[0].k_used == 5 &&
              no_eligible_scores[0].correct == 1 &&
              no_eligible_scores[0].total == 1 &&
              no_eligible_scores[0].accuracy == 1.0,
              "select-k still fills the K=6 score when no candidate is eligible");
        CHECK(no_eligible_scores[1].k_requested == 9 &&
              no_eligible_scores[1].k_used == 5 &&
              no_eligible_scores[1].correct == 1 &&
              no_eligible_scores[1].total == 1 &&
              no_eligible_scores[1].accuracy == 1.0,
              "select-k still fills the K=9 score when no candidate is eligible");
        CHECK(best == 12345,
              "select-k leaves out_best_k unwritten when no candidate is eligible");
    }
}

static void test_select_k_invalid(void) {
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const float val_features[4] = {0.0f, 0.0f, 1.0f, 0.0f};
    const int val_labels[2] = {1, 3};
    const size_t candidates[2] = {1, 3};
    const size_t zero_last[2] = {1, 0};
    const size_t zero_first[2] = {0, 1};
    const size_t no_eligible_candidates[2] = {6, 9};
    const int bad_val_low[2] = {1, -1};
    const int bad_val_high[2] = {1, NUM_CLASSES};
    int labels[5] = {0, 1, 3, 1, 0};
    int b;

    for (b = 0; b < 2; ++b) {
        KnnBackend be = BACKENDS[b];
        KnnTrainSet train = ae_train(features, labels);
        KnnTrainSet bad;
        KnnKScore scores[2];
        size_t best = 0;

        labels[2] = 3;
        CHECK(knn_select_k(NULL, val_features, val_labels, 2, candidates,
                          2, be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null train");
        CHECK(knn_select_k(&train, NULL, val_labels, 2, candidates, 2, be,
                          scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null validation features");
        CHECK(knn_select_k(&train, val_features, NULL, 2, candidates, 2, be,
                          scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null validation labels");
        CHECK(knn_select_k(&train, val_features, bad_val_low, 2, candidates,
                          2, be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects a validation label below zero");
        CHECK(knn_select_k(&train, val_features, bad_val_high, 2, candidates,
                          2, be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects a validation label above NUM_CLASSES-1");
        CHECK(knn_select_k(&train, val_features, val_labels, 0, candidates,
                          2, be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects an empty validation set");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, NULL, 2, be,
                          scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null candidate array");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, candidates,
                          0, be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects zero candidates");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, candidates,
                          2, be, scores, 1, &best) == KNN_ERR_ARG,
              "select-k rejects out_capacity below candidate count");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, candidates,
                          2, be, NULL, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null out_scores");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, candidates,
                          2, be, scores, 2, NULL) == KNN_ERR_ARG,
              "select-k rejects null out_best_k");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, candidates,
                          2, (KnnBackend)2, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects an unknown backend");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, zero_last, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects candidate K=0");
        CHECK(knn_select_k(&train, val_features, val_labels, 2, zero_first, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects candidate K=0 even later");
        CHECK(knn_select_k(&train, val_features, val_labels, 2,
                          no_eligible_candidates, 2, be, scores, 2, &best) ==
                  KNN_ERR_ARG,
              "select-k rejects a candidate list with no eligible K");

        bad = train;
        bad.dim = 0;
        CHECK(knn_select_k(&bad, val_features, val_labels, 2, candidates, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects zero dimension");
        bad = train;
        bad.n_train = 0;
        CHECK(knn_select_k(&bad, val_features, val_labels, 2, candidates, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects an empty training set");
        bad = train;
        bad.features = NULL;
        CHECK(knn_select_k(&bad, val_features, val_labels, 2, candidates, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null training features");
        bad = train;
        bad.labels = NULL;
        CHECK(knn_select_k(&bad, val_features, val_labels, 2, candidates, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null training labels");
        bad = train;
        bad.sample_ids = NULL;
        CHECK(knn_select_k(&bad, val_features, val_labels, 2, candidates, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects null training sample_ids");
        labels[2] = -1;
        CHECK(knn_select_k(&train, val_features, val_labels, 2, candidates, 2,
                          be, scores, 2, &best) == KNN_ERR_ARG,
              "select-k rejects an invalid training label");
        labels[2] = 3;
    }
}

int main(void) {
    test_ae_k3();
    test_ae_k1();
    test_ae_e_variant();
    test_k_truncation();
    test_single_sample_dim_one();
    test_invalid_args();
    test_tie_smaller_id();
    test_vote_distance_sum();
    test_vote_distance_sum_tie_class();
    test_backend_parity_and_ops();
    test_b1_ring_backends();
    test_trace_parity();
    test_trace_variant_and_k1();
    test_select_k_accuracy();
    test_select_k_ties_and_truncation();
    test_select_k_invalid();

    if (failures != 0) {
        fprintf(stderr, "knn LWF tests: %d failure(s)\n", failures);
        return 1;
    }
    puts("knn LWF tests: all checks passed");
    return 0;
}
