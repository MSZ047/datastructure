#ifndef ROSE_BENCHMARK_H
#define ROSE_BENCHMARK_H

#include <stddef.h>
#include <stdint.h>

#include "common.h"
#include "seq_list.h"

#ifdef __cplusplus
extern "C" {
#endif

#define BENCH_TRIALS 3

/* KNN 适配层输入：不携带查询样本 label_id 或路径，遵守防泄露签名约束。 */
typedef struct {
    const float *train_features;
    const SampleRecord *train_records;
    size_t n_train;
    uint32_t dim;
    const float *query_features;
    size_t n_queries;
    size_t k;
} KnnBatchInput;

/* 对全部查询执行一批预测，out_labels 长度至少为 input->n_queries；成功返回 0。 */
typedef int (*KnnBatchQueryFn)(const KnnBatchInput *input, int *out_labels,
                               OpsCounter *ops, void *ctx);

typedef struct {
    const char *name;
    KnnBatchQueryFn query_batch;
    void *ctx;
    size_t extra_bytes;             /* 单方法一次批处理的峰值工作缓冲区字节数 */
    double prep_ms;                 /* 适配器工作区预分配耗时（不计入查询耗时） */
    const char *extra_space_formula;
} KnnMethodAdapter;

typedef struct {
    double prep_ms;
    double ht_build_ms;             /* 仅哈希索引方法使用，其余为 0 */
    double query_trials_ms[BENCH_TRIALS];
    double query_median_ms;
    OpsCounter ops;                 /* 中位数对应轮次的完整批次计数 */
    size_t extra_bytes;
} BenchMethodStats;

typedef struct {
    size_t n_train;
    size_t n_queries;
    size_t dim;
    size_t k;
    size_t k_effective;
    int equivalence_verified;
    BenchMethodStats full_sort;
    BenchMethodStats max_heap;
} BenchKnnResult;

typedef struct {
    size_t n_samples;
    size_t n_queries;
    size_t bucket_count;
    double hash_load_factor;
    int equivalence_verified;
    BenchMethodStats linear_scan;
    BenchMethodStats hash_lookup;
} BenchIndexResult;

typedef struct {
    int used_mock_knn;
    BenchKnnResult knn;
    BenchIndexResult index;
} BenchReport;

/*
 * 通用入口：由调用方传入两个 KNN 方法适配器，先等价核验再 3 次计时，最后原子写出 JSON。
 * 任一阶段失败返回非 0，且不写出/覆盖目标 JSON。out_report 可为 NULL。
 */
int bench_run(const KnnBatchInput *knn_input,
              const KnnMethodAdapter *full_sort_adapter,
              const KnnMethodAdapter *max_heap_adapter,
              int used_mock_knn,
              const SeqList *samples,
              size_t hash_bucket_count,
              const char *json_path,
              BenchReport *out_report);

/* 本地桩入口：内置归并排序与容量 K 大根堆实现，仅用于 knn.h 就绪前的闭环与冒烟测试。 */
int bench_run_local_mock(const KnnBatchInput *knn_input,
                         const SeqList *samples,
                         size_t hash_bucket_count,
                         const char *json_path,
                         BenchReport *out_report);

#ifdef __cplusplus
}
#endif

#endif
