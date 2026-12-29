/*
 * rose_core.h —— 玫瑰花叶病虫害检测系统 C11 核心库
 *
 * 纯 C11 标准库实现（不依赖 POSIX / Win32 专有 API），通过 ctypes 被 Python 调用。
 * 包含两种自编数据结构与分类算法：
 *   1) 链地址法哈希表 RoseHashTable —— 按样本编号索引特征库记录；
 *   2) 容量为 K 的大根堆（rose_select 中 method=1）—— 维护最近 K 个邻居；
 *      完整归并排序（method=0）作为等价基准；
 *   3) KNN 距离计算、投票（票数 -> 类内距离和 -> 类别编号）与批量预测。
 */
#ifndef ROSE_CORE_H
#define ROSE_CORE_H

#include <stddef.h>

#if defined(_WIN32)
  #define ROSE_API __declspec(dllexport)
#else
  #define ROSE_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define ROSE_ID_MAX 32      /* 样本编号最大字节数（含结尾 '\0'） */
#define ROSE_CLASSES 5      /* 0 黑斑病 1 霜霉病 2 干叶 3 健康叶 4 虫孔 */
#define ROSE_K_MAX 64       /* 单次查询允许的最大 K */
#define ROSE_METHOD_SORT 0  /* 基准：完整归并排序 */
#define ROSE_METHOD_HEAP 1  /* 大根堆筛选 */

/* ------------------------------------------------------------------ 哈希表 */
typedef struct RoseHashTable RoseHashTable;

typedef struct {
    int capacity;           /* 桶数组长度 */
    int size;               /* 当前元素数 */
    int collisions;         /* 插入时落入非空桶的次数 */
    int nonempty;           /* 非空桶个数 */
    int max_chain;          /* 最长链长度 */
    long long probes_total; /* 累计结点比较次数（查找操作） */
    long long hash_calls;   /* 哈希函数调用次数 */
} RoseHTStats;

ROSE_API int rose_next_prime(int n);
ROSE_API RoseHashTable *rose_ht_create(int capacity, int base);
ROSE_API void rose_ht_free(RoseHashTable *ht);
/* 插入：返回 1 表示新增，0 表示键已存在并覆盖，-1 表示参数错误 */
ROSE_API int rose_ht_insert(RoseHashTable *ht, const char *key, int value);
/* 查找：返回 1 找到，0 未找到，-1 参数错误；probes 可为 NULL，输出链上比较次数 */
ROSE_API int rose_ht_search_ex(RoseHashTable *ht, const char *key, int *value, int *probes);
ROSE_API int rose_ht_search(RoseHashTable *ht, const char *key, int *value);
/* 删除：返回 1 删除成功，0 键不存在 */
ROSE_API int rose_ht_remove(RoseHashTable *ht, const char *key);
ROSE_API int rose_ht_size(const RoseHashTable *ht);
ROSE_API void rose_ht_stats(const RoseHashTable *ht, RoseHTStats *out);

/* -------------------------------------------------------------- 近邻与投票 */
typedef struct {
    double dist;                    /* 欧氏距离 */
    int index;                      /* 在训练特征矩阵中的行号 */
    char id[ROSE_ID_MAX];           /* 样本编号（以 '\0' 结尾） */
} RoseNeighbor;

typedef struct {
    int comparisons;                /* 关键字比较次数 */
    int swaps;                      /* 堆下沉/上浮中的移动次数 */
    int replacements;               /* 堆顶被替换次数（仅堆方法） */
} RoseSelectStats;

typedef struct {
    int pred;                       /* 预测类别 */
    int votes[ROSE_CLASSES];        /* 各类票数 */
    double dist_sums[ROSE_CLASSES]; /* 各类邻居距离之和 */
    int tied_on_votes;              /* 最高票是否并列（1 是 / 0 否） */
} RoseVoteResult;

/*
 * 从 n 个距离中选出 K 个最近邻，输出按 (距离升序, 编号字典序升序) 排列。
 * ids_flat: n 个以 '\0' 结尾的编号，连续存放，每个占 id_stride 字节（<= ROSE_ID_MAX）。
 * method: ROSE_METHOD_SORT 或 ROSE_METHOD_HEAP。
 * out: 调用方提供至少 k 个 RoseNeighbor 的缓冲区；stats 可为 NULL。
 * 返回 0 成功，-1 参数错误。
 */
ROSE_API int rose_select(const double *dists, const char *ids_flat, int id_stride, int n, int k,
                         int method, RoseNeighbor *out, RoseSelectStats *stats);

/*
 * 投票：labels[0..k-1]、dists[0..k-1] 为 K 个邻居的类别与距离。
 * 规则：票数多者胜；并列比类内距离和（容差 1e-12），小者胜；仍并列取类别编号较小者。
 */
ROSE_API int rose_vote(const int *labels, const double *dists, int k, RoseVoteResult *out);

/* 单次查询的完整中间结果（现场演示用；neighbors 前 k 个有效） */
typedef struct {
    RoseNeighbor neighbors[ROSE_K_MAX];
    int votes[ROSE_CLASSES];
    double dist_sums[ROSE_CLASSES];
    int pred;
    int tied_on_votes;
    int comparisons;
    int swaps;
    int replacements;
} RoseQueryDetail;

/*
 * 批量 KNN 预测（C11 核心分类器）。
 *   X      : n×d 行主序训练特征（已标准化，double）
 *   y      : n 个训练标签（0..4）
 *   ids    : n 个编号，连续存放，每个 id_stride 字节
 *   Q      : m×d 行主序查询特征（已标准化）
 *   k      : 邻居数（1 <= k <= min(n, ROSE_K_MAX)）
 *   method : ROSE_METHOD_SORT 或 ROSE_METHOD_HEAP
 *   out_pred    : 长度 m 的预测类别（必需）
 *   out_details : NULL，或长度 m 的详细结果数组
 *   stats       : 可为 NULL，累计 m 次查询的比较/移动/替换次数
 * 返回 0 成功，-1 参数错误或内存不足。
 */
ROSE_API int rose_knn_predict(const double *X, const int *y, const char *ids_flat, int id_stride,
                              int n, int d, const double *Q, int m, int k, int method,
                              int *out_pred, RoseQueryDetail *out_details, RoseSelectStats *stats);

#ifdef __cplusplus
}
#endif

#endif /* ROSE_CORE_H */
