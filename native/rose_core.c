/*
 * rose_core.c —— 玫瑰花叶病虫害检测系统 C11 核心实现
 *
 * 编译（Windows 11，zig cc 或 MinGW-w64 gcc）：
 *   zig cc -O3 -std=c11 -shared -o native/build/rose_core.dll native/rose_core.c
 *   gcc   -O3 -std=c11 -shared -o native/build/rose_core.dll native/rose_core.c
 * 编译（Linux，gcc / clang）：
 *   cc -O3 -std=c11 -shared -fPIC -o native/build/librose_core.so native/rose_core.c -lm
 * 也可以直接运行： python native/build.py
 */
#include "rose_core.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define ROSE_SUM_EPS 1e-12

/* ========================================================================== */
/* 一、链地址法哈希表                                                          */
/* ========================================================================== */
typedef struct RoseHTNode {
    char *key;
    int value;
    struct RoseHTNode *next;
} RoseHTNode;

struct RoseHashTable {
    int capacity;
    int base;
    RoseHTNode **buckets;
    int size;
    int collisions;
    long long probes_total;
    long long hash_calls;
};

static char *rose_strdup(const char *s)
{
    size_t n = strlen(s) + 1;
    char *p = (char *)malloc(n);
    if (p != NULL) {
        memcpy(p, s, n);
    }
    return p;
}

ROSE_API int rose_next_prime(int n)
{
    int x, d;
    if (n <= 2) {
        return 2;
    }
    x = (n % 2 == 0) ? n + 1 : n;
    for (;;) {
        int composite = 0;
        for (d = 3; (long long)d * (long long)d <= (long long)x; d += 2) {
            if (x % d == 0) {
                composite = 1;
                break;
            }
        }
        if (!composite) {
            return x;
        }
        x += 2;
    }
}

/* 多项式滚动哈希 + 除留余数法：h = (h * base + ch) mod capacity */
static int ht_hash(RoseHashTable *ht, const char *key)
{
    unsigned long long h = 0;
    const unsigned char *p = (const unsigned char *)key;
    while (*p != '\0') {
        h = (h * (unsigned long long)ht->base + (unsigned long long)(*p)) %
            (unsigned long long)ht->capacity;
        ++p;
    }
    ht->hash_calls++;
    return (int)h;
}

ROSE_API RoseHashTable *rose_ht_create(int capacity, int base)
{
    RoseHashTable *ht;
    if (capacity <= 0 || base <= 0) {
        return NULL;
    }
    ht = (RoseHashTable *)calloc(1, sizeof(RoseHashTable));
    if (ht == NULL) {
        return NULL;
    }
    ht->buckets = (RoseHTNode **)calloc((size_t)capacity, sizeof(RoseHTNode *));
    if (ht->buckets == NULL) {
        free(ht);
        return NULL;
    }
    ht->capacity = capacity;
    ht->base = base;
    return ht;
}

ROSE_API void rose_ht_free(RoseHashTable *ht)
{
    int i;
    if (ht == NULL) {
        return;
    }
    for (i = 0; i < ht->capacity; ++i) {
        RoseHTNode *p = ht->buckets[i];
        while (p != NULL) {
            RoseHTNode *next = p->next;
            free(p->key);
            free(p);
            p = next;
        }
    }
    free(ht->buckets);
    free(ht);
}

ROSE_API int rose_ht_insert(RoseHashTable *ht, const char *key, int value)
{
    int idx;
    RoseHTNode *p, *node;
    if (ht == NULL || key == NULL || key[0] == '\0') {
        return -1;
    }
    idx = ht_hash(ht, key);
    for (p = ht->buckets[idx]; p != NULL; p = p->next) {
        if (strcmp(p->key, key) == 0) {
            p->value = value;      /* 键已存在：覆盖 */
            return 0;
        }
    }
    node = (RoseHTNode *)malloc(sizeof(RoseHTNode));
    if (node == NULL) {
        return -1;
    }
    node->key = rose_strdup(key);
    if (node->key == NULL) {
        free(node);
        return -1;
    }
    node->value = value;
    if (ht->buckets[idx] != NULL) {
        ht->collisions++;          /* 落入非空桶：发生冲突，头插法挂到链首 */
    }
    node->next = ht->buckets[idx];
    ht->buckets[idx] = node;
    ht->size++;
    return 1;
}

ROSE_API int rose_ht_search_ex(RoseHashTable *ht, const char *key, int *value, int *probes)
{
    int idx, cnt = 0;
    RoseHTNode *p;
    if (ht == NULL || key == NULL || key[0] == '\0') {
        return -1;
    }
    idx = ht_hash(ht, key);
    for (p = ht->buckets[idx]; p != NULL; p = p->next) {
        cnt++;
        if (strcmp(p->key, key) == 0) {
            if (value != NULL) {
                *value = p->value;
            }
            ht->probes_total += cnt;
            if (probes != NULL) {
                *probes = cnt;
            }
            return 1;
        }
    }
    ht->probes_total += cnt;
    if (probes != NULL) {
        *probes = cnt;
    }
    return 0;
}

ROSE_API int rose_ht_search(RoseHashTable *ht, const char *key, int *value)
{
    return rose_ht_search_ex(ht, key, value, NULL);
}

ROSE_API int rose_ht_remove(RoseHashTable *ht, const char *key)
{
    int idx;
    RoseHTNode *p, *prev = NULL;
    if (ht == NULL || key == NULL || key[0] == '\0') {
        return 0;
    }
    idx = ht_hash(ht, key);
    for (p = ht->buckets[idx]; p != NULL; prev = p, p = p->next) {
        if (strcmp(p->key, key) == 0) {
            if (prev == NULL) {
                ht->buckets[idx] = p->next;
            } else {
                prev->next = p->next;
            }
            free(p->key);
            free(p);
            ht->size--;
            return 1;
        }
    }
    return 0;
}

ROSE_API int rose_ht_size(const RoseHashTable *ht)
{
    return ht == NULL ? 0 : ht->size;
}

ROSE_API void rose_ht_stats(const RoseHashTable *ht, RoseHTStats *out)
{
    int i, nonempty = 0, max_chain = 0;
    if (out == NULL) {
        return;
    }
    memset(out, 0, sizeof(*out));
    if (ht == NULL) {
        return;
    }
    for (i = 0; i < ht->capacity; ++i) {
        RoseHTNode *p = ht->buckets[i];
        int len = 0;
        if (p != NULL) {
            nonempty++;
        }
        while (p != NULL) {
            len++;
            p = p->next;
        }
        if (len > max_chain) {
            max_chain = len;
        }
    }
    out->capacity = ht->capacity;
    out->size = ht->size;
    out->collisions = ht->collisions;
    out->nonempty = nonempty;
    out->max_chain = max_chain;
    out->probes_total = ht->probes_total;
    out->hash_calls = ht->hash_calls;
}

/* ========================================================================== */
/* 二、邻居关键字比较、完整归并排序与容量 K 的大根堆                           */
/* ========================================================================== */
/* 关键字为 (dist, id)；返回 <0 表示 a 更优，>0 表示 a 更差，0 表示完全相同 */
static int nb_cmp(const RoseNeighbor *a, const RoseNeighbor *b)
{
    if (a->dist < b->dist) {
        return -1;
    }
    if (a->dist > b->dist) {
        return 1;
    }
    return strcmp(a->id, b->id);
}

static void copy_neighbor(RoseNeighbor *dst, const double dist, int index,
                          const char *ids_flat, int id_stride, int i)
{
    size_t n = strlen(ids_flat + (size_t)i * (size_t)id_stride);
    dst->dist = dist;
    dst->index = index;
    if (n >= ROSE_ID_MAX) {
        n = ROSE_ID_MAX - 1;
    }
    memcpy(dst->id, ids_flat + (size_t)i * (size_t)id_stride, n);
    dst->id[n] = '\0';
}

/* 自写稳定归并排序，统计关键字比较次数 */
static void merge_sort(RoseNeighbor *a, RoseNeighbor *tmp, int lo, int hi, RoseSelectStats *st)
{
    int mid, i, j, t;
    if (hi - lo <= 1) {
        return;
    }
    mid = lo + (hi - lo) / 2;
    merge_sort(a, tmp, lo, mid, st);
    merge_sort(a, tmp, mid, hi, st);
    i = lo;
    j = mid;
    t = lo;
    while (i < mid && j < hi) {
        st->comparisons++;
        if (nb_cmp(&a[i], &a[j]) <= 0) {
            tmp[t++] = a[i++];
        } else {
            tmp[t++] = a[j++];
        }
    }
    while (i < mid) {
        tmp[t++] = a[i++];
    }
    while (j < hi) {
        tmp[t++] = a[j++];
    }
    memcpy(a + lo, tmp + lo, (size_t)(hi - lo) * sizeof(RoseNeighbor));
}

/*
 * 大根堆（按“越差越大”定义堆序）：h[0] 是当前保留集合中最差的邻居。
 * 返回 1 表示 item 被保留（新增或替换堆顶），0 表示被丢弃。
 */
static int heap_push(RoseNeighbor *h, int *size, int cap, const RoseNeighbor *item,
                     RoseSelectStats *st)
{
    int i;
    if (*size < cap) {
        /* 堆未满：放到末尾并上浮 */
        i = *size;
        (*size)++;
        while (i > 0) {
            int parent = (i - 1) / 2;
            st->comparisons++;
            if (nb_cmp(&h[parent], item) < 0) {   /* 父结点比新元素更差：父结点下移 */
                h[i] = h[parent];
                i = parent;
                st->swaps++;
            } else {
                break;
            }
        }
        h[i] = *item;
        return 1;
    }
    /* 堆已满：仅当新元素严格优于堆顶（距离更小，或等距但编号更小）才替换 */
    st->comparisons++;
    if (nb_cmp(item, &h[0]) > 0) {
        return 0;
    }
    st->replacements++;
    i = 0;
    while (i < *size / 2) {
        int left = 2 * i + 1;
        int right = left + 1;
        int child = left;
        st->comparisons++;
        if (right < *size && nb_cmp(&h[left], &h[right]) < 0) {
            child = right;                        /* 选更差的孩子下沉 */
        }
        st->comparisons++;
        if (nb_cmp(item, &h[child]) < 0) {        /* 孩子比 item 更差：孩子上移 */
            h[i] = h[child];
            i = child;
            st->swaps++;
        } else {
            break;
        }
    }
    h[i] = *item;
    return 1;
}

/* 对堆内 k 个元素按 (距离, 编号) 升序做简单插入排序（不计入堆操作统计） */
static void sort_small(RoseNeighbor *a, int k)
{
    int i, j;
    for (i = 1; i < k; ++i) {
        RoseNeighbor key = a[i];
        j = i - 1;
        while (j >= 0 && nb_cmp(&a[j], &key) > 0) {
            a[j + 1] = a[j];
            j--;
        }
        a[j + 1] = key;
    }
}

ROSE_API int rose_select(const double *dists, const char *ids_flat, int id_stride, int n, int k,
                         int method, RoseNeighbor *out, RoseSelectStats *stats)
{
    RoseNeighbor *arr, *tmp;
    RoseSelectStats local;
    int i;
    if (dists == NULL || ids_flat == NULL || out == NULL) {
        return -1;
    }
    if (n <= 0 || k <= 0 || k > n || id_stride <= 0 || id_stride > ROSE_ID_MAX) {
        return -1;
    }
    if (method != ROSE_METHOD_SORT && method != ROSE_METHOD_HEAP) {
        return -1;
    }
    memset(&local, 0, sizeof(local));
    if (method == ROSE_METHOD_SORT) {
        arr = (RoseNeighbor *)malloc((size_t)n * sizeof(RoseNeighbor));
        tmp = (RoseNeighbor *)malloc((size_t)n * sizeof(RoseNeighbor));
        if (arr == NULL || tmp == NULL) {
            free(arr);
            free(tmp);
            return -1;
        }
        for (i = 0; i < n; ++i) {
            copy_neighbor(&arr[i], dists[i], i, ids_flat, id_stride, i);
        }
        merge_sort(arr, tmp, 0, n, &local);
        for (i = 0; i < k; ++i) {
            out[i] = arr[i];
        }
        free(arr);
        free(tmp);
    } else {
        /* 候选序列与容量为 k 的堆分开存放；堆中只保留当前最优的 k 个 */
        RoseNeighbor *cand = (RoseNeighbor *)malloc((size_t)n * sizeof(RoseNeighbor));
        RoseNeighbor *heap = (RoseNeighbor *)malloc((size_t)k * sizeof(RoseNeighbor));
        int size = 0;
        if (cand == NULL || heap == NULL) {
            free(cand);
            free(heap);
            return -1;
        }
        for (i = 0; i < n; ++i) {
            copy_neighbor(&cand[i], dists[i], i, ids_flat, id_stride, i);
        }
        for (i = 0; i < n; ++i) {
            heap_push(heap, &size, k, &cand[i], &local);
        }
        for (i = 0; i < k; ++i) {
            out[i] = heap[i];
        }
        sort_small(out, k);                            /* 升序整理，与完整排序输出口径一致 */
        free(cand);
        free(heap);
    }
    if (stats != NULL) {
        *stats = local;
    }
    return 0;
}

/* ========================================================================== */
/* 三、投票与 C11 批量 KNN                                                     */
/* ========================================================================== */
ROSE_API int rose_vote(const int *labels, const double *dists, int k, RoseVoteResult *out)
{
    int i, c, max_votes = 0, tied = 0, best = -1;
    if (labels == NULL || dists == NULL || out == NULL || k <= 0) {
        return -1;
    }
    memset(out, 0, sizeof(*out));
    for (i = 0; i < k; ++i) {
        c = labels[i];
        if (c < 0 || c >= ROSE_CLASSES) {
            return -1;
        }
        out->votes[c]++;
        out->dist_sums[c] += dists[i];
    }
    for (c = 0; c < ROSE_CLASSES; ++c) {
        if (out->votes[c] > max_votes) {
            max_votes = out->votes[c];
        }
    }
    for (c = 0; c < ROSE_CLASSES; ++c) {
        if (out->votes[c] != max_votes) {
            continue;
        }
        tied++;
        if (best < 0) {
            best = c;
        } else if (out->dist_sums[c] < out->dist_sums[best] - ROSE_SUM_EPS) {
            best = c;                                  /* 票数并列：类内距离和更小者优先 */
        }
        /* 距离和相等（容差内）时保持先遇到的较小类别编号 */
    }
    out->pred = best;
    out->tied_on_votes = (tied > 1) ? 1 : 0;
    return 0;
}

static void compute_distances(const double *X, int n, int d, const double *q, double *dists)
{
    int i, j;
    for (i = 0; i < n; ++i) {
        const double *xi = X + (size_t)i * (size_t)d;
        double s = 0.0;
        for (j = 0; j < d; ++j) {
            double diff = xi[j] - q[j];
            s += diff * diff;
        }
        dists[i] = sqrt(s);
    }
}

ROSE_API int rose_knn_predict(const double *X, const int *y, const char *ids_flat, int id_stride,
                              int n, int d, const double *Q, int m, int k, int method,
                              int *out_pred, RoseQueryDetail *out_details, RoseSelectStats *stats)
{
    RoseSelectStats total;
    RoseNeighbor *nb = NULL;
    double *dists = NULL;
    int *nlabels = NULL;
    double *ndists = NULL;
    int q;
    if (X == NULL || y == NULL || ids_flat == NULL || Q == NULL || out_pred == NULL) {
        return -1;
    }
    if (n <= 0 || d <= 0 || m < 0 || k <= 0 || k > n || k > ROSE_K_MAX ||
        id_stride <= 0 || id_stride > ROSE_ID_MAX) {
        return -1;
    }
    if (method != ROSE_METHOD_SORT && method != ROSE_METHOD_HEAP) {
        return -1;
    }
    memset(&total, 0, sizeof(total));
    nb = (RoseNeighbor *)malloc((size_t)k * sizeof(RoseNeighbor));
    dists = (double *)malloc((size_t)n * sizeof(double));
    nlabels = (int *)malloc((size_t)k * sizeof(int));
    ndists = (double *)malloc((size_t)k * sizeof(double));
    if (nb == NULL || dists == NULL || nlabels == NULL || ndists == NULL) {
        free(nb);
        free(dists);
        free(nlabels);
        free(ndists);
        return -1;
    }
    for (q = 0; q < m; ++q) {
        const double *query = Q + (size_t)q * (size_t)d;
        RoseSelectStats st;
        RoseVoteResult vr;
        int j;
        compute_distances(X, n, d, query, dists);
        memset(&st, 0, sizeof(st));
        if (rose_select(dists, ids_flat, id_stride, n, k, method, nb, &st) != 0) {
            free(nb);
            free(dists);
            free(nlabels);
            free(ndists);
            return -1;
        }
        for (j = 0; j < k; ++j) {
            nlabels[j] = y[nb[j].index];
            ndists[j] = nb[j].dist;
        }
        if (rose_vote(nlabels, ndists, k, &vr) != 0) {
            free(nb);
            free(dists);
            free(nlabels);
            free(ndists);
            return -1;
        }
        out_pred[q] = vr.pred;
        total.comparisons += st.comparisons;
        total.swaps += st.swaps;
        total.replacements += st.replacements;
        if (out_details != NULL) {
            RoseQueryDetail *det = &out_details[q];
            memset(det, 0, sizeof(*det));
            for (j = 0; j < k; ++j) {
                det->neighbors[j] = nb[j];
            }
            for (j = 0; j < ROSE_CLASSES; ++j) {
                det->votes[j] = vr.votes[j];
                det->dist_sums[j] = vr.dist_sums[j];
            }
            det->pred = vr.pred;
            det->tied_on_votes = vr.tied_on_votes;
            det->comparisons = st.comparisons;
            det->swaps = st.swaps;
            det->replacements = st.replacements;
        }
    }
    if (stats != NULL) {
        *stats = total;
    }
    free(nb);
    free(dists);
    free(nlabels);
    free(ndists);
    return 0;
}
