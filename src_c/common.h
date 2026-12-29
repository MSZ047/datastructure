#ifndef ROSE_COMMON_H
#define ROSE_COMMON_H

#include <stddef.h>
#include <stdint.h>

#define NUM_CLASSES        5
#define SAMPLE_ID_MAX      24
#define REL_PATH_MAX       256
#define DIST_EPS           1e-12

#define RFEAT_MAGIC        "RFEAT001"
#define RFEAT_HEADER_BYTES 24
#define RFEAT_VERSION      1u
#define RFEAT_DTYPE_F32    1u

typedef struct {
    uint64_t dist_calcs;      /* 欧氏距离计算次数 */
    uint64_t comparisons;     /* 关键比较次数（排序/堆/哈希链遍历） */
    uint64_t swaps_or_moves;  /* 元素交换或移动次数 */
    size_t   extra_bytes;     /* 算法自身额外分配字节数（不含原始向量库） */
} OpsCounter;

typedef struct {
    uint32_t row_idx;
    char     sample_id[SAMPLE_ID_MAX];
    int      label_id;        /* 0..4 */
    double   dist;            /* 真实欧氏距离 sqrt(sum (x-y)^2) */
} NeighborItem;

typedef struct {
    uint32_t row_idx;
    char     sample_id[SAMPLE_ID_MAX];
    char     split[8];        /* "train" | "val" | "test" | "query" */
    int      label_id;        /* 0..4，未知为 -1 */
    char     rel_path[REL_PATH_MAX]; /* 仅用于审计/展示，严禁传入 knn_predict_one */
} SampleRecord;

static inline void ops_counter_reset(OpsCounter *ops) {
    if (ops) {
        ops->dist_calcs = 0;
        ops->comparisons = 0;
        ops->swaps_or_moves = 0;
        ops->extra_bytes = 0;
    }
}

#endif /* ROSE_COMMON_H */
