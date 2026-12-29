#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif

#include "benchmark.h"
#include "hash_table.h"
#include "timer.h"

#include <errno.h>
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <direct.h>
#else
#include <sys/stat.h>
#include <sys/types.h>
#endif

typedef struct {
    NeighborItem *arr;
    NeighborItem *tmp;
    size_t capacity;
} FullSortMockCtx;

typedef struct {
    NeighborItem *data;
    size_t capacity;
} MaxHeapMockCtx;

static double mock_euclidean(const float *a, const float *b, uint32_t dim, OpsCounter *ops)
{
    double sum = 0.0;
    for (uint32_t j = 0; j < dim; ++j) {
        double diff = (double)a[j] - (double)b[j];
        sum += diff * diff;
    }
    if (ops != NULL) {
        ops->dist_calcs++;
    }
    return sqrt(sum);
}

/* TODO(lwf-knn): 对接 knn.h 后删除本地桩，直接复用 LWF 的 neighbor_is_better。 */
static int mock_neighbor_is_better(const NeighborItem *a, const NeighborItem *b, OpsCounter *ops)
{
    if (ops != NULL) {
        ops->comparisons++;
    }
    double diff = a->dist - b->dist;
    if (diff < -DIST_EPS) {
        return 1;
    }
    if (diff > DIST_EPS) {
        return 0;
    }
    return strcmp(a->sample_id, b->sample_id) < 0;
}

static void mock_swap(NeighborItem *a, NeighborItem *b, OpsCounter *ops)
{
    NeighborItem tmp = *a;
    *a = *b;
    *b = tmp;
    if (ops != NULL) {
        ops->swaps_or_moves += 3u;
    }
}

static void mock_merge_sort_rec(NeighborItem *arr, NeighborItem *tmp,
                                size_t left, size_t right, OpsCounter *ops)
{
    if (right - left <= 1u) {
        return;
    }
    size_t mid = left + (right - left) / 2u;
    mock_merge_sort_rec(arr, tmp, left, mid, ops);
    mock_merge_sort_rec(arr, tmp, mid, right, ops);

    size_t i = left;
    size_t j = mid;
    size_t k = left;
    while (i < mid && j < right) {
        if (mock_neighbor_is_better(&arr[j], &arr[i], ops)) {
            tmp[k++] = arr[j++];
        } else {
            tmp[k++] = arr[i++];
        }
        if (ops != NULL) {
            ops->swaps_or_moves++;
        }
    }
    while (i < mid) {
        tmp[k++] = arr[i++];
        if (ops != NULL) {
            ops->swaps_or_moves++;
        }
    }
    while (j < right) {
        tmp[k++] = arr[j++];
        if (ops != NULL) {
            ops->swaps_or_moves++;
        }
    }
    for (size_t m = left; m < right; ++m) {
        arr[m] = tmp[m];
        if (ops != NULL) {
            ops->swaps_or_moves++;
        }
    }
}

static void mock_sift_up(NeighborItem *data, size_t idx, OpsCounter *ops)
{
    while (idx > 0u) {
        size_t parent = (idx - 1u) / 2u;
        /* 大根堆（堆顶最差）：仅当新节点比父节点更差时才上浮。 */
        if (!mock_neighbor_is_better(&data[parent], &data[idx], ops)) {
            break;
        }
        mock_swap(&data[idx], &data[parent], ops);
        idx = parent;
    }
}

static void mock_sift_down(NeighborItem *data, size_t idx, size_t size, OpsCounter *ops)
{
    for (;;) {
        size_t worst = idx;
        size_t left = idx * 2u + 1u;
        size_t right = left + 1u;
        if (left < size && mock_neighbor_is_better(&data[worst], &data[left], ops)) {
            worst = left;
        }
        if (right < size && mock_neighbor_is_better(&data[worst], &data[right], ops)) {
            worst = right;
        }
        if (worst == idx) {
            break;
        }
        mock_swap(&data[idx], &data[worst], ops);
        idx = worst;
    }
}

/* 两种后端共用完全相同的投票与破平实现，消除浮点求和顺序差异。 */
static int vote_from_sorted(const NeighborItem *items, size_t k_eff, OpsCounter *ops)
{
    size_t votes[NUM_CLASSES] = {0};
    double dist_sum[NUM_CLASSES] = {0.0};
    for (size_t i = 0; i < k_eff; ++i) {
        int label = items[i].label_id;
        if (label >= 0 && label < NUM_CLASSES) {
            votes[label]++;
            dist_sum[label] += items[i].dist;
        }
    }

    int best = 0;
    for (int c = 1; c < NUM_CLASSES; ++c) {
        if (ops != NULL) {
            ops->comparisons++;
        }
        if (votes[c] > votes[best]) {
            best = c;
        } else if (votes[c] == votes[best]) {
            double diff = dist_sum[c] - dist_sum[best];
            if (diff < -DIST_EPS) {
                best = c;
            }
        }
    }
    return best;
}

static void fill_candidate(NeighborItem *dst, const KnnBatchInput *input, size_t i,
                           const float *query, OpsCounter *ops)
{
    dst->row_idx = input->train_records[i].row_idx;
    dst->label_id = input->train_records[i].label_id;
    memcpy(dst->sample_id, input->train_records[i].sample_id, SAMPLE_ID_MAX);
    dst->sample_id[SAMPLE_ID_MAX - 1u] = '\0';
    dst->dist = mock_euclidean(input->train_features + i * input->dim,
                                 query, input->dim, ops);
}

/* TODO(lwf-knn): 对接点——knn.h 就绪后改为调用 LWF 的手写归并排序批量/单查接口。 */
static int mock_full_sort_batch(const KnnBatchInput *input, int *out_labels,
                                OpsCounter *ops, void *ctx)
{
    FullSortMockCtx *fs = (FullSortMockCtx *)ctx;
    if (fs == NULL || fs->capacity < input->n_train) {
        return -1;
    }
    size_t k_eff = input->k < input->n_train ? input->k : input->n_train;
    for (size_t q = 0; q < input->n_queries; ++q) {
        const float *query = input->query_features + q * input->dim;
        for (size_t i = 0; i < input->n_train; ++i) {
            fill_candidate(&fs->arr[i], input, i, query, ops);
        }
        mock_merge_sort_rec(fs->arr, fs->tmp, 0, input->n_train, ops);
        out_labels[q] = vote_from_sorted(fs->arr, k_eff, ops);
    }
    return 0;
}

/* TODO(lwf-knn): 对接点——knn.h 就绪后改为调用 LWF 的 MaxHeap / knn_predict_one。 */
static int mock_max_heap_batch(const KnnBatchInput *input, int *out_labels,
                               OpsCounter *ops, void *ctx)
{
    MaxHeapMockCtx *hp = (MaxHeapMockCtx *)ctx;
    size_t k_eff = input->k < input->n_train ? input->k : input->n_train;
    if (hp == NULL || hp->capacity < k_eff) {
        return -1;
    }

    for (size_t q = 0; q < input->n_queries; ++q) {
        const float *query = input->query_features + q * input->dim;
        size_t size = 0;
        for (size_t i = 0; i < input->n_train; ++i) {
            NeighborItem item;
            fill_candidate(&item, input, i, query, ops);

            if (size < k_eff) {
                hp->data[size] = item;
                if (ops != NULL) {
                    ops->swaps_or_moves++;
                }
                mock_sift_up(hp->data, size, ops);
                size++;
            } else if (mock_neighbor_is_better(&item, &hp->data[0], ops)) {
                hp->data[0] = item;
                if (ops != NULL) {
                    ops->swaps_or_moves++;
                }
                mock_sift_down(hp->data, 0, size, ops);
            }
        }

        /* 原地堆排序导出升序，使堆工作区严格保持 k_eff * sizeof(NeighborItem)。 */
        for (size_t end = size; end > 1u; --end) {
            mock_swap(&hp->data[0], &hp->data[end - 1u], ops);
            mock_sift_down(hp->data, 0, end - 1u, ops);
        }
        out_labels[q] = vote_from_sorted(hp->data, k_eff, ops);
    }
    return 0;
}

static double median_of_3(const double values[BENCH_TRIALS])
{
    size_t order[BENCH_TRIALS] = {0u, 1u, 2u};
    for (size_t i = 1u; i < BENCH_TRIALS; ++i) {
        size_t key = order[i];
        size_t j = i;
        while (j > 0u && values[order[j - 1u]] > values[key]) {
            order[j] = order[j - 1u];
            --j;
        }
        order[j] = key;
    }
    return values[order[BENCH_TRIALS / 2u]];
}

static int labels_equal(const int *a, const int *b, size_t n,
                        const char *stage, size_t *bad_index)
{
    for (size_t i = 0; i < n; ++i) {
        if (a[i] != b[i]) {
            fprintf(stderr, "[bench] 等价性核验失败 (%s): query_pos=%zu, label_a=%d, label_b=%d\n",
                    stage, i, a[i], b[i]);
            if (bad_index != NULL) {
                *bad_index = i;
            }
            return 0;
        }
    }
    return 1;
}

static int run_knn_benchmark(const KnnBatchInput *in,
                             const KnnMethodAdapter *sort_ad,
                             const KnnMethodAdapter *heap_ad,
                             BenchKnnResult *out)
{
    int *ref_sort = calloc(in->n_queries, sizeof(int));
    int *ref_heap = calloc(in->n_queries, sizeof(int));
    int *run_buf = calloc(in->n_queries, sizeof(int));
    if (ref_sort == NULL || ref_heap == NULL || run_buf == NULL) {
        free(ref_sort);
        free(ref_heap);
        free(run_buf);
        return -1;
    }

    memset(out, 0, sizeof(*out));
    out->n_train = in->n_train;
    out->n_queries = in->n_queries;
    out->dim = in->dim;
    out->k = in->k;
    out->k_effective = in->k < in->n_train ? in->k : in->n_train;

    OpsCounter check_ops = {0};
    if (sort_ad->query_batch(in, ref_sort, &check_ops, sort_ad->ctx) != 0 ||
        heap_ad->query_batch(in, ref_heap, &check_ops, heap_ad->ctx) != 0) {
        fprintf(stderr, "[bench] KNN 预核验运行失败，拒绝计时。\n");
        free(ref_sort);
        free(ref_heap);
        free(run_buf);
        return -1;
    }
    size_t bad = 0;
    if (!labels_equal(ref_sort, ref_heap, in->n_queries, "precheck", &bad)) {
        free(ref_sort);
        free(ref_heap);
        free(run_buf);
        return -2;
    }
    out->equivalence_verified = 1;
    printf("[bench] KNN 等价性预核验通过: %zu/%zu 查询预测类别 100%% 一致。\n",
           in->n_queries, in->n_queries);

    const KnnMethodAdapter *adapters[2] = {sort_ad, heap_ad};
    const int *refs[2] = {ref_sort, ref_heap};
    BenchMethodStats *stats[2] = {&out->full_sort, &out->max_heap};

    for (int m = 0; m < 2; ++m) {
        OpsCounter trial_ops[BENCH_TRIALS];
        stats[m]->prep_ms = adapters[m]->prep_ms;
        stats[m]->extra_bytes = adapters[m]->extra_bytes;
        for (size_t t = 0; t < BENCH_TRIALS; ++t) {
            OpsCounter ops = {0};
            double t0 = timer_now_ms();
            int rc = adapters[m]->query_batch(in, run_buf, &ops, adapters[m]->ctx);
            double t1 = timer_now_ms();
            if (rc != 0 || !labels_equal(refs[m], run_buf, in->n_queries,
                                        "timed_trial", &bad)) {
                fprintf(stderr, "[bench] %s 第 %zu 轮结果不一致或执行失败，拒绝输出 JSON。\n",
                        adapters[m]->name, t + 1u);
                free(ref_sort);
                free(ref_heap);
                free(run_buf);
                return -2;
            }
            stats[m]->query_trials_ms[t] = t1 - t0;
            trial_ops[t] = ops;
            if (t > 0u && (trial_ops[0].dist_calcs != ops.dist_calcs ||
                           trial_ops[0].comparisons != ops.comparisons ||
                           trial_ops[0].swaps_or_moves != ops.swaps_or_moves)) {
                fprintf(stderr, "[bench] %s 不同轮次 OpsCounter 不确定，拒绝输出。\n",
                        adapters[m]->name);
                free(ref_sort);
                free(ref_heap);
                free(run_buf);
                return -3;
            }
        }
        size_t order_idx[BENCH_TRIALS] = {0u, 1u, 2u};
        for (size_t a = 1u; a < BENCH_TRIALS; ++a) {
            size_t b = a;
            while (b > 0u && stats[m]->query_trials_ms[order_idx[b - 1u]] >
                                 stats[m]->query_trials_ms[order_idx[b]]) {
                size_t tmp = order_idx[b];
                order_idx[b] = order_idx[b - 1u];
                order_idx[b - 1u] = tmp;
                --b;
            }
        }
        size_t median_idx = order_idx[BENCH_TRIALS / 2u];
        stats[m]->query_median_ms = stats[m]->query_trials_ms[median_idx];
        stats[m]->ops = trial_ops[median_idx];
        stats[m]->ops.extra_bytes = stats[m]->extra_bytes;
    }

    free(ref_sort);
    free(ref_heap);
    free(run_buf);
    return 0;
}

static size_t query_position(size_t q, size_t n, size_t step)
{
    return (q * step) % n;
}

static size_t coprime_step(size_t n)
{
    size_t candidate = 37u;
    while (candidate >= n) {
        candidate = 1u;
        break;
    }
    for (;;) {
        size_t a = candidate;
        size_t b = n;
        while (b != 0u) {
            size_t r = a % b;
            a = b;
            b = r;
        }
        if (a == 1u) {
            return candidate;
        }
        candidate += 2u;
    }
}

static int run_index_benchmark(const SeqList *sl, size_t bucket_count, BenchIndexResult *out)
{
    size_t n = sl->size;
    memset(out, 0, sizeof(*out));
    out->n_samples = n;
    out->n_queries = n;
    out->bucket_count = bucket_count;

    HashTable ht;
    double tb0 = timer_now_ms();
    if (ht_init(&ht, bucket_count, NULL) != 0) {
        return -1;
    }
    int insert_ok = 1;
    for (size_t i = 0; i < n; ++i) {
        if (ht_insert(&ht, sl->data[i].sample_id, sl->data[i].row_idx, NULL) != 0) {
            insert_ok = 0;
            break;
        }
    }
    double tb1 = timer_now_ms();
    if (!insert_ok) {
        ht_free(&ht);
        return -1;
    }

    const char **keys = malloc(n * sizeof(*keys));
    int64_t *ref_rows = malloc(n * sizeof(*ref_rows));
    int64_t *run_rows = malloc(n * sizeof(*run_rows));
    if (keys == NULL || ref_rows == NULL || run_rows == NULL) {
        free(keys);
        free(ref_rows);
        free(run_rows);
        ht_free(&ht);
        return -1;
    }

    size_t step = coprime_step(n);
    for (size_t q = 0; q < n; ++q) {
        keys[q] = sl->data[query_position(q, n, step)].sample_id;
    }

    OpsCounter check_ops = {0};
    int precheck_ok = 1;
    for (size_t q = 0; q < n; ++q) {
        ref_rows[q] = sl_find_linear(sl, keys[q], &check_ops);
        uint32_t hrow = 0;
        int hrc = ht_find(&ht, keys[q], &hrow, &check_ops);
        int64_t hval = hrc == 0 ? (int64_t)hrow : -1;
        if (ref_rows[q] < 0 || ref_rows[q] != hval) {
            fprintf(stderr, "[bench] 索引预核验不一致: sample_id='%s', linear_row=%lld, hash_row=%lld\n",
                    keys[q], (long long)ref_rows[q], (long long)hval);
            precheck_ok = 0;
            break;
        }
    }
    if (!precheck_ok) {
        free(keys);
        free(ref_rows);
        free(run_rows);
        ht_free(&ht);
        return -2;
    }

    out->hash_load_factor = ht_load_factor(&ht);
    out->equivalence_verified = 1;
    printf("[bench] 索引等价性预核验通过: %zu/%zu 个 sample_id 查回 row_idx 100%% 一致。\n", n, n);

    /* 方法 1：顺序表线性扫描（SeqList 已由调用方建好，查询期额外空间为 0）。 */
    BenchMethodStats *lin = &out->linear_scan;
    lin->prep_ms = 0.0;
    lin->extra_bytes = 0;
    for (size_t t = 0; t < BENCH_TRIALS; ++t) {
        OpsCounter ops = {0};
        double t0 = timer_now_ms();
        for (size_t q = 0; q < n; ++q) {
            run_rows[q] = sl_find_linear(sl, keys[q], &ops);
        }
        double t1 = timer_now_ms();
        int mismatch = 0;
        for (size_t q = 0; q < n; ++q) {
            if (run_rows[q] != ref_rows[q]) {
                fprintf(stderr, "[bench] 线性扫描计时轮结果漂移: sample_id='%s'\n", keys[q]);
                mismatch = 1;
                break;
            }
        }
        if (mismatch || (t > 0u && lin->ops.comparisons != ops.comparisons)) {
            free(keys);
            free(ref_rows);
            free(run_rows);
            ht_free(&ht);
            return -3;
        }
        lin->query_trials_ms[t] = t1 - t0;
        lin->ops = ops;
    }
    lin->query_median_ms = median_of_3(lin->query_trials_ms);

    /* 方法 2：哈希表查找；建表耗时已单列，不进入查询计时。 */
    BenchMethodStats *hs = &out->hash_lookup;
    hs->prep_ms = tb1 - tb0;
    hs->ht_build_ms = tb1 - tb0;
    hs->extra_bytes = ht_extra_bytes(&ht);
    for (size_t t = 0; t < BENCH_TRIALS; ++t) {
        OpsCounter ops = {0};
        double t0 = timer_now_ms();
        for (size_t q = 0; q < n; ++q) {
            uint32_t hrow = 0;
            int hrc = ht_find(&ht, keys[q], &hrow, &ops);
            run_rows[q] = hrc == 0 ? (int64_t)hrow : -1;
        }
        double t1 = timer_now_ms();
        int mismatch = 0;
        for (size_t q = 0; q < n; ++q) {
            if (run_rows[q] != ref_rows[q]) {
                fprintf(stderr, "[bench] 哈希计时轮结果漂移: sample_id='%s'\n", keys[q]);
                mismatch = 1;
                break;
            }
        }
        if (mismatch || (t > 0u && hs->ops.comparisons != ops.comparisons)) {
            free(keys);
            free(ref_rows);
            free(run_rows);
            ht_free(&ht);
            return -3;
        }
        hs->query_trials_ms[t] = t1 - t0;
        hs->ops = ops;
    }
    hs->query_median_ms = median_of_3(hs->query_trials_ms);
    hs->ops.extra_bytes = hs->extra_bytes;

    free(keys);
    free(ref_rows);
    free(run_rows);
    ht_free(&ht);
    return 0;
}

static int mkdir_one(const char *path)
{
#ifdef _WIN32
    int rc = _mkdir(path);
#else
    int rc = mkdir(path, 0755);
#endif
    if (rc == 0 || errno == EEXIST) {
        return 0;
    }
    return -1;
}

static int ensure_parent_dirs(const char *file_path)
{
    char dir[1024];
    size_t len = strlen(file_path);
    if (len >= sizeof(dir)) {
        return -1;
    }
    memcpy(dir, file_path, len + 1u);

    char *last_sep = NULL;
    for (char *p = dir; *p != '\0'; ++p) {
        if (*p == '/' || *p == '\\') {
            last_sep = p;
        }
    }
    if (last_sep == NULL) {
        return 0;
    }
    *last_sep = '\0';
    if (dir[0] == '\0') {
        return 0;
    }

    size_t dir_len = strlen(dir);
    for (size_t i = 1u; i <= dir_len; ++i) {
        if (dir[i] == '/' || dir[i] == '\\' || dir[i] == '\0') {
            char saved = dir[i];
            dir[i] = '\0';
#ifdef _WIN32
            if (!(i == 2u && dir[1] == ':'))
#endif
            {
                if (mkdir_one(dir) != 0) {
                    return -1;
                }
            }
            dir[i] = saved;
        }
    }
    return 0;
}

static void json_write_string(FILE *fp, const char *s)
{
    fputc('"', fp);
    if (s != NULL) {
        for (const unsigned char *p = (const unsigned char *)s; *p != 0u; ++p) {
            if (*p == '"' || *p == '\\') {
                fputc('\\', fp);
                fputc(*p, fp);
            } else if (*p == '\n') {
                fputs("\\n", fp);
            } else if (*p < 32u) {
                fprintf(fp, "\\u%04x", (unsigned)*p);
            } else {
                fputc(*p, fp);
            }
        }
    }
    fputc('"', fp);
}

static void write_method_json(FILE *fp, const BenchMethodStats *m,
                              const char *formula, int indent, int include_ht_build)
{
    const char *pad = indent == 6 ? "      " : "    ";
    fprintf(fp, "%s{\n", pad);
    fprintf(fp, "%s  \"prep_ms\": %.6f,\n", pad, m->prep_ms);
    if (include_ht_build) {
        fprintf(fp, "%s  \"ht_build_ms\": %.6f,\n", pad, m->ht_build_ms);
    }
    fprintf(fp, "%s  \"query_trials_ms\": [%.6f, %.6f, %.6f],\n", pad,
            m->query_trials_ms[0], m->query_trials_ms[1], m->query_trials_ms[2]);
    fprintf(fp, "%s  \"query_median_ms\": %.6f,\n", pad, m->query_median_ms);
    fprintf(fp, "%s  \"extra_bytes\": %zu,\n", pad, m->extra_bytes);
    fprintf(fp, "%s  \"extra_space_formula\": ", pad);
    json_write_string(fp, formula);
    fprintf(fp, ",\n%s  \"ops\": {\n", pad);
    fprintf(fp, "%s    \"dist_calcs\": %" PRIu64 ",\n", pad, m->ops.dist_calcs);
    fprintf(fp, "%s    \"comparisons\": %" PRIu64 ",\n", pad, m->ops.comparisons);
    fprintf(fp, "%s    \"swaps_or_moves\": %" PRIu64 ",\n", pad, m->ops.swaps_or_moves);
    fprintf(fp, "%s    \"extra_bytes\": %zu\n", pad, m->ops.extra_bytes);
    fprintf(fp, "%s  }\n", pad);
    fprintf(fp, "%s}", pad);
}

static double safe_speedup(double baseline_ms, double candidate_ms)
{
    return candidate_ms > 0.0 ? baseline_ms / candidate_ms : 0.0;
}

static int write_json_atomic(const char *path, const BenchReport *r,
                             const KnnMethodAdapter *sort_ad,
                             const KnnMethodAdapter *heap_ad)
{
    char tmp_path[1088];
    if (snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", path) < 0 ||
        strlen(path) + 5u >= sizeof(tmp_path)) {
        return -1;
    }
    if (ensure_parent_dirs(path) != 0) {
        fprintf(stderr, "[bench] 无法创建输出目录: %s\n", path);
        return -1;
    }

    FILE *fp = fopen(tmp_path, "wb");
    if (fp == NULL) {
        return -1;
    }
    fprintf(fp, "{\n");
    fprintf(fp, "  \"meta\": {\n");
    fprintf(fp, "    \"generator\": \"src_c/benchmark.c\",\n");
    fprintf(fp, "    \"knn_backend\": ");
    json_write_string(fp, r->used_mock_knn ? "local_mock_pending_lwf_knn_h" : "custom_adapter");
    fprintf(fp, ",\n");
    fprintf(fp, "    \"mock_knn\": %s,\n", r->used_mock_knn ? "true" : "false");
    fprintf(fp, "    \"clock\": \"timer_now_ms (monotonic)\",\n");
    fprintf(fp, "    \"trials\": %d,\n", BENCH_TRIALS);
    fprintf(fp, "    \"aggregation\": \"median_of_3\",\n");
    fprintf(fp, "    \"ops_scope\": \"one full batch pass (all queries); values from the median trial\",\n");
    fprintf(fp, "    \"space_scope\": \"algorithm/index auxiliary working memory; excludes shared feature matrix and caller batch result buffers\"\n");
    fprintf(fp, "  },\n");

    /* CHY frozen CONTRACTS_CHY.md §4 top-level schema for plots.py / assemble_report.py. */
    const BenchKnnResult *k = &r->knn;
    const BenchIndexResult *ix_chy = &r->index;
    fprintf(fp, "  \"k\": %zu,\n", k->k);
    fprintf(fp, "  \"trials\": %d,\n", BENCH_TRIALS);
    fprintf(fp, "  \"n_train\": %zu,\n", k->n_train);
    fprintf(fp, "  \"n_test\": %zu,\n", k->n_queries);
    fprintf(fp, "  \"dim\": %zu,\n", k->dim);
    fprintf(fp, "  \"knn\": {\n");
    fprintf(fp, "    \"sort\": {\"median_ms\": %.6f, \"trials_ms\": [%.6f, %.6f, %.6f], \"comparisons\": %" PRIu64 ", \"dist_calcs\": %" PRIu64 ", \"extra_bytes\": %zu},\n",
            k->full_sort.query_median_ms,
            k->full_sort.query_trials_ms[0], k->full_sort.query_trials_ms[1], k->full_sort.query_trials_ms[2],
            k->full_sort.ops.comparisons, k->full_sort.ops.dist_calcs, k->full_sort.extra_bytes);
    fprintf(fp, "    \"heap\": {\"median_ms\": %.6f, \"trials_ms\": [%.6f, %.6f, %.6f], \"comparisons\": %" PRIu64 ", \"dist_calcs\": %" PRIu64 ", \"extra_bytes\": %zu}\n",
            k->max_heap.query_median_ms,
            k->max_heap.query_trials_ms[0], k->max_heap.query_trials_ms[1], k->max_heap.query_trials_ms[2],
            k->max_heap.ops.comparisons, k->max_heap.ops.dist_calcs, k->max_heap.extra_bytes);
    fprintf(fp, "  },\n");
    fprintf(fp, "  \"lookup\": {\n");
    fprintf(fp, "    \"scan\": {\"median_ms\": %.6f, \"trials_ms\": [%.6f, %.6f, %.6f], \"comparisons\": %" PRIu64 ", \"extra_bytes\": %zu, \"build_ms\": %.6f},\n",
            ix_chy->linear_scan.query_median_ms,
            ix_chy->linear_scan.query_trials_ms[0], ix_chy->linear_scan.query_trials_ms[1], ix_chy->linear_scan.query_trials_ms[2],
            ix_chy->linear_scan.ops.comparisons, ix_chy->linear_scan.extra_bytes, ix_chy->linear_scan.prep_ms);
    fprintf(fp, "    \"hash\": {\"median_ms\": %.6f, \"trials_ms\": [%.6f, %.6f, %.6f], \"comparisons\": %" PRIu64 ", \"extra_bytes\": %zu, \"build_ms\": %.6f}\n",
            ix_chy->hash_lookup.query_median_ms,
            ix_chy->hash_lookup.query_trials_ms[0], ix_chy->hash_lookup.query_trials_ms[1], ix_chy->hash_lookup.query_trials_ms[2],
            ix_chy->hash_lookup.ops.comparisons, ix_chy->hash_lookup.extra_bytes, ix_chy->hash_lookup.ht_build_ms);
    fprintf(fp, "  },\n");

    /* Extended detailed sections (kept alongside the frozen keys). */
    fprintf(fp, "  \"knn_main\": {\n");
    fprintf(fp, "    \"n_train\": %zu,\n", k->n_train);
    fprintf(fp, "    \"n_queries\": %zu,\n", k->n_queries);
    fprintf(fp, "    \"dim\": %zu,\n", k->dim);
    fprintf(fp, "    \"k\": %zu,\n", k->k);
    fprintf(fp, "    \"k_effective\": %zu,\n", k->k_effective);
    fprintf(fp, "    \"equivalence_verified\": %s,\n", k->equivalence_verified ? "true" : "false");
    fprintf(fp, "    \"equivalence_checked_queries\": %zu,\n", k->n_queries);
    fprintf(fp, "    \"speedup_full_sort_over_heap\": %.6f,\n",
            safe_speedup(k->full_sort.query_median_ms, k->max_heap.query_median_ms));
    fprintf(fp, "    \"methods\": {\n");
    fprintf(fp, "      \"full_sort_merge\":\n");
    write_method_json(fp, &k->full_sort, sort_ad->extra_space_formula, 6, 0);
    fprintf(fp, ",\n      \"max_heap\":\n");
    write_method_json(fp, &k->max_heap, heap_ad->extra_space_formula, 6, 0);
    fprintf(fp, "\n    }\n  },\n");

    const BenchIndexResult *ix = &r->index;
    fprintf(fp, "  \"index_aux\": {\n");
    fprintf(fp, "    \"n_samples\": %zu,\n", ix->n_samples);
    fprintf(fp, "    \"n_queries\": %zu,\n", ix->n_queries);
    fprintf(fp, "    \"bucket_count\": %zu,\n", ix->bucket_count);
    fprintf(fp, "    \"hash_load_factor\": %.6f,\n", ix->hash_load_factor);
    fprintf(fp, "    \"equivalence_verified\": %s,\n", ix->equivalence_verified ? "true" : "false");
    fprintf(fp, "    \"equivalence_checked_keys\": %zu,\n", ix->n_queries);
    fprintf(fp, "    \"seq_list_note\": \"SeqList supplied pre-built by caller; linear query extra_bytes=0\",\n");
    fprintf(fp, "    \"speedup_linear_over_hash\": %.6f,\n",
            safe_speedup(ix->linear_scan.query_median_ms, ix->hash_lookup.query_median_ms));
    fprintf(fp, "    \"methods\": {\n");
    fprintf(fp, "      \"linear_scan\":\n");
    write_method_json(fp, &ix->linear_scan,
                      "0 (SeqList itself is the baseline container)", 6, 0);
    fprintf(fp, ",\n      \"hash_table\":\n");
    write_method_json(fp, &ix->hash_lookup,
                      "bucket_count * sizeof(HashNode*) + size * sizeof(HashNode)", 6, 1);
    fprintf(fp, "\n    }\n  }\n");
    fprintf(fp, "}\n");

    int close_rc = fclose(fp);
    if (close_rc != 0) {
        remove(tmp_path);
        return -1;
    }
#ifdef _WIN32
    remove(path);
#endif
    if (rename(tmp_path, path) != 0) {
        remove(tmp_path);
        return -1;
    }
    return 0;
}

static void print_markdown_table(const BenchReport *r,
                                 const KnnMethodAdapter *sort_ad,
                                 const KnnMethodAdapter *heap_ad)
{
    printf("\n| 实验 | 方法 | 预处理/建索引(ms) | 3次原始耗时(ms) | 中位数(ms) | 距离计算 | 比较次数 | 移动/交换 | 额外空间(bytes) |\n");
    printf("| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |\n");
    const BenchMethodStats *km[2] = {&r->knn.full_sort, &r->knn.max_heap};
    const KnnMethodAdapter *ka[2] = {sort_ad, heap_ad};
    for (int i = 0; i < 2; ++i) {
        printf("| KNN主实验 | %s | %.3f | %.3f / %.3f / %.3f | %.3f | %" PRIu64
               " | %" PRIu64 " | %" PRIu64 " | %zu |\n",
               ka[i]->name, km[i]->prep_ms,
               km[i]->query_trials_ms[0], km[i]->query_trials_ms[1], km[i]->query_trials_ms[2],
               km[i]->query_median_ms, km[i]->ops.dist_calcs, km[i]->ops.comparisons,
               km[i]->ops.swaps_or_moves, km[i]->extra_bytes);
    }
    const BenchMethodStats *im[2] = {&r->index.linear_scan, &r->index.hash_lookup};
    const char *inames[2] = {"顺序扫描 sl_find_linear", "哈希查找 ht_find"};
    for (int i = 0; i < 2; ++i) {
        printf("| 索引辅实验 | %s | %.3f | %.3f / %.3f / %.3f | %.3f | %" PRIu64
               " | %" PRIu64 " | %" PRIu64 " | %zu |\n",
               inames[i], im[i]->ht_build_ms,
               im[i]->query_trials_ms[0], im[i]->query_trials_ms[1], im[i]->query_trials_ms[2],
               im[i]->query_median_ms, im[i]->ops.dist_calcs, im[i]->ops.comparisons,
               im[i]->ops.swaps_or_moves, im[i]->extra_bytes);
    }
}

int bench_run(const KnnBatchInput *knn_input,
              const KnnMethodAdapter *full_sort_adapter,
              const KnnMethodAdapter *max_heap_adapter,
              int used_mock_knn,
              const SeqList *samples,
              size_t hash_bucket_count,
              const char *json_path,
              BenchReport *out_report)
{
    if (knn_input == NULL || knn_input->train_features == NULL ||
        knn_input->train_records == NULL || knn_input->query_features == NULL ||
        knn_input->n_train == 0u || knn_input->n_queries == 0u ||
        knn_input->dim == 0u || knn_input->k == 0u ||
        samples == NULL || samples->data == NULL || samples->size == 0u ||
        hash_bucket_count == 0u || json_path == NULL ||
        full_sort_adapter == NULL || max_heap_adapter == NULL ||
        full_sort_adapter->query_batch == NULL || max_heap_adapter->query_batch == NULL ||
        full_sort_adapter->name == NULL || max_heap_adapter->name == NULL) {
        return -1;
    }

    BenchReport report;
    memset(&report, 0, sizeof(report));
    report.used_mock_knn = used_mock_knn;

    int rc = run_knn_benchmark(knn_input, full_sort_adapter, max_heap_adapter, &report.knn);
    if (rc != 0) {
        fprintf(stderr, "[bench] 主实验终止 (rc=%d)，未写出 %s。\n", rc, json_path);
        return rc;
    }

    rc = run_index_benchmark(samples, hash_bucket_count, &report.index);
    if (rc != 0) {
        fprintf(stderr, "[bench] 辅实验等价性/计时失败 (rc=%d)，未写出 %s。\n", rc, json_path);
        return rc;
    }

    if (write_json_atomic(json_path, &report, full_sort_adapter, max_heap_adapter) != 0) {
        fprintf(stderr, "[bench] JSON 写出失败: %s\n", json_path);
        return -4;
    }

    print_markdown_table(&report, full_sort_adapter, max_heap_adapter);
    printf("\n[bench] JSON 已生成: %s (mock_knn=%s)\n",
           json_path, report.used_mock_knn ? "true" : "false");

    if (out_report != NULL) {
        *out_report = report;
    }
    return 0;
}

int bench_run_local_mock(const KnnBatchInput *knn_input,
                         const SeqList *samples,
                         size_t hash_bucket_count,
                         const char *json_path,
                         BenchReport *out_report)
{
    if (knn_input == NULL || knn_input->n_train == 0u || knn_input->k == 0u) {
        return -1;
    }
    size_t k_eff = knn_input->k < knn_input->n_train ? knn_input->k : knn_input->n_train;
    if (knn_input->n_train > SIZE_MAX / (2u * sizeof(NeighborItem))) {
        return -1;
    }

    FullSortMockCtx *fs = NULL;
    MaxHeapMockCtx *hp = NULL;
    double prep_sort = 0.0;
    double prep_heap = 0.0;

    double t0 = timer_now_ms();
    fs = malloc(sizeof(*fs));
    if (fs != NULL) {
        fs->arr = malloc(knn_input->n_train * sizeof(NeighborItem));
        fs->tmp = malloc(knn_input->n_train * sizeof(NeighborItem));
        fs->capacity = knn_input->n_train;
        if (fs->arr == NULL || fs->tmp == NULL) {
            free(fs->arr);
            free(fs->tmp);
            free(fs);
            fs = NULL;
        }
    }
    double t1 = timer_now_ms();
    prep_sort = t1 - t0;

    t0 = timer_now_ms();
    hp = malloc(sizeof(*hp));
    if (hp != NULL) {
        hp->data = malloc(k_eff * sizeof(NeighborItem));
        hp->capacity = k_eff;
        if (hp->data == NULL) {
            free(hp);
            hp = NULL;
        }
    }
    t1 = timer_now_ms();
    prep_heap = t1 - t0;

    if (fs == NULL || hp == NULL) {
        if (fs != NULL) {
            free(fs->arr);
            free(fs->tmp);
            free(fs);
        }
        if (hp != NULL) {
            free(hp->data);
            free(hp);
        }
        return -1;
    }

    KnnMethodAdapter sort_ad = {
        "手写归并排序 Full-Sort",
        mock_full_sort_batch,
        fs,
        2u * knn_input->n_train * sizeof(NeighborItem),
        prep_sort,
        "2 * n_train * sizeof(NeighborItem) (+ O(log n) recursion stack)"
    };
    KnnMethodAdapter heap_ad = {
        "容量 K 大根堆 Max-Heap",
        mock_max_heap_batch,
        hp,
        k_eff * sizeof(NeighborItem),
        prep_heap,
        "K_effective * sizeof(NeighborItem) (in-place heapsort export, O(1) stack)"
    };

    int rc = bench_run(knn_input, &sort_ad, &heap_ad, 1, samples,
                       hash_bucket_count, json_path, out_report);

    free(fs->arr);
    free(fs->tmp);
    free(fs);
    free(hp->data);
    free(hp);
    return rc;
}
