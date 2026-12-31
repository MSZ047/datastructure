#include "benchmark.h"
#include "hash_table.h"
#include "seq_list.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(cond)                                                                     \
    do {                                                                                \
        if (!(cond)) {                                                                  \
            fprintf(stderr, "[FAIL] %s:%d: %s\n", __FILE__, __LINE__, #cond);            \
            exit(EXIT_FAILURE);                                                         \
        }                                                                               \
    } while (0)

static uint32_t rng_state = 42u;

static uint32_t next_rand(void)
{
    rng_state = rng_state * 1664525u + 1013904223u;
    return rng_state;
}

/* 两个结果必然分歧的假方法，专门验证等价性门禁拒绝计时且不写 JSON。 */
static int zero_batch(const KnnBatchInput *input, int *out_labels,
                      OpsCounter *ops, void *ctx)
{
    (void)ctx;
    for (size_t i = 0; i < input->n_queries; ++i) {
        out_labels[i] = 0;
    }
    if (ops != NULL) {
        ops->comparisons += input->n_queries;
    }
    return 0;
}

static int shifted_batch(const KnnBatchInput *input, int *out_labels,
                         OpsCounter *ops, void *ctx)
{
    (void)ctx;
    for (size_t i = 0; i < input->n_queries; ++i) {
        out_labels[i] = (int)((i + 1u) % NUM_CLASSES);
    }
    if (ops != NULL) {
        ops->comparisons += input->n_queries;
    }
    return 0;
}

static int file_exists(const char *path)
{
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        return 0;
    }
    fclose(fp);
    return 1;
}

static int check_json_number(const char *buf, const char *key)
{
    const char *pos = strstr(buf, key);
    if (pos == NULL) {
        return 0;
    }
    pos += strlen(key);
    while (*pos == ' ' || *pos == ':') {
        ++pos;
    }
    return strtod(pos, NULL) > 0.0;
}

int main(int argc, char **argv)
{
    const size_t n_train = 1720u;
    const size_t n_samples = 2458u;
    const size_t n_queries = 32u;
    const uint32_t dim = 512u;
    const size_t k = 5u;

    float *train_features = malloc(n_train * dim * sizeof(float));
    float *query_features = malloc(n_queries * dim * sizeof(float));
    SampleRecord *train_records = calloc(n_train, sizeof(SampleRecord));
    CHECK(train_features != NULL && query_features != NULL && train_records != NULL);

    /* 固定 seed=42 构造 5 类簇数据，检验等距破平下两后端严格一致。 */
    for (size_t i = 0; i < n_train; ++i) {
        int label = (int)(i % NUM_CLASSES);
        train_records[i].row_idx = (uint32_t)i;
        snprintf(train_records[i].sample_id, SAMPLE_ID_MAX, "R%05u", (unsigned)i);
        snprintf(train_records[i].split, sizeof(train_records[i].split), "train");
        train_records[i].label_id = label;
        for (uint32_t d = 0; d < dim; ++d) {
            double noise = (double)(next_rand() % 10000u) / 10000.0 * 0.2 - 0.1;
            train_features[i * dim + d] = (float)(label * 2.0 + noise);
        }
    }
    for (size_t q = 0; q < n_queries; ++q) {
        int label = (int)(q % NUM_CLASSES);
        for (uint32_t d = 0; d < dim; ++d) {
            double noise = (double)(next_rand() % 10000u) / 10000.0 * 0.2 - 0.1;
            query_features[q * dim + d] = (float)(label * 2.0 + noise);
        }
    }

    SeqList samples;
    sl_init(&samples);
    for (size_t i = 0; i < n_samples; ++i) {
        SampleRecord rec;
        memset(&rec, 0, sizeof(rec));
        rec.row_idx = (uint32_t)i;
        snprintf(rec.sample_id, SAMPLE_ID_MAX, "R%05u", (unsigned)i);
        rec.label_id = (int)(i % NUM_CLASSES);
        CHECK(sl_push(&samples, &rec) == 0);
    }

    KnnBatchInput input = {
        train_features, train_records, n_train, dim, query_features, n_queries, k
    };

    /* 负向用例放在正式输出之前：分歧方法必须返回非零且不产生目标文件。 */
    const char *bad_json = "outputs/bench_should_not_exist.json";
    remove(bad_json);
    KnnMethodAdapter ad_zero = {"mock_zero", zero_batch, NULL, 0, 0.0, "0"};
    KnnMethodAdapter ad_shift = {"mock_shift", shifted_batch, NULL, 0, 0.0, "0"};
    int neg_rc = bench_run(&input, &ad_zero, &ad_shift, 0, &samples, 4999u, bad_json, NULL);
    CHECK(neg_rc != 0);
    CHECK(!file_exists(bad_json));
    printf("[PASS] equivalence gate rejected mismatched methods (rc=%d), no JSON written\n", neg_rc);

    const char *good_json = argc > 1 ? argv[1] : "outputs/bench.json";
    BenchReport report;
    CHECK(bench_run_local_mock(&input, &samples, 4999u, good_json, &report) == 0);
    CHECK(report.used_mock_knn == 1);
    CHECK(report.knn.equivalence_verified == 1);
    CHECK(report.index.equivalence_verified == 1);
    CHECK(report.index.n_queries == 2458u);
    CHECK(report.knn.full_sort.extra_bytes == 2u * n_train * sizeof(NeighborItem));
    CHECK(report.knn.max_heap.extra_bytes == k * sizeof(NeighborItem));
    CHECK(report.index.hash_lookup.extra_bytes ==
          4999u * sizeof(HashNode *) + n_samples * sizeof(HashNode));
    CHECK(report.knn.full_sort.ops.dist_calcs == n_queries * n_train);
    CHECK(report.knn.max_heap.ops.dist_calcs == n_queries * n_train);

    /* 校验三次原始耗时中的中位数确实被选作正式值，且建索引耗时单列。 */
    for (int m = 0; m < 4; ++m) {
        const BenchMethodStats *st = m == 0 ? &report.knn.full_sort
                                  : m == 1 ? &report.knn.max_heap
                                  : m == 2 ? &report.index.linear_scan
                                           : &report.index.hash_lookup;
        double a = st->query_trials_ms[0];
        double b = st->query_trials_ms[1];
        double c = st->query_trials_ms[2];
        double med = (a > b ? (b > c ? b : (a > c ? c : a))
                            : (a > c ? a : (b > c ? c : b)));
        CHECK(fabs(st->query_median_ms - med) < 1e-9);
        CHECK(st->query_median_ms > 0.0);
    }
    CHECK(report.index.hash_lookup.ht_build_ms == report.index.hash_lookup.prep_ms);
    CHECK(report.index.linear_scan.ht_build_ms == 0.0);

    FILE *fp = fopen(good_json, "rb");
    CHECK(fp != NULL);
    char content[16384];
    size_t got = fread(content, 1, sizeof(content) - 1u, fp);
    fclose(fp);
    content[got] = '\0';
    CHECK(strstr(content, "\"equivalence_verified\": true") != NULL);
    CHECK(strstr(content, "\"mock_knn\": true") != NULL);
    CHECK(strstr(content, "\"ht_build_ms\"") != NULL);
    CHECK(check_json_number(content, "\"query_median_ms\""));

    sl_free(&samples);
    free(train_features);
    free(query_features);
    free(train_records);
    printf("[PASS] test_benchmark smoke + JSON + median + space checks\n");
    return 0;
}
