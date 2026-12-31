/*
 * ds_selftest.c —— `rose_engine test-ds` 统一数据结构自测入口
 *
 * 依次运行：
 *   1) HJC 的 label_map + confusion_matrix 自测（rose_selftest_run，48 项）
 *   2) XDH 的链地址法 HashTable 自测（全库 2,458 键 / 重复键 / 注入冲突哈希 / 增删查）
 *   3) SeqList 顺序表自测
 *   4) LWF 的 MaxHeap + KNN 边界自测（K=1、K>n、等距编号规则、trace）
 *   5) ★ConfusionGraph 四项必测
 *   6) 可选导出 S1（哈希冲突链表）与 S2（大根堆替换下沉）真实运行 trace JSON
 *
 * 所有结果均来自真实运行；stdout 中不出现任何 stub 假数据。
 */
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <direct.h>
#define ROSE_DS_MKDIR_ONE(p) _mkdir(p)
#else
#include <sys/stat.h>
#include <sys/types.h>
#define ROSE_DS_MKDIR_ONE(p) mkdir((p), 0755)
#endif

#include "cli_handlers.h"
#include "common.h"
#include "confusion_graph.h"
#include "hash_table.h"
#include "knn.h"
#include "max_heap.h"
#include "seq_list.h"
#include "test_cm.h"

static int ds_pass = 0;
static int ds_fail = 0;

static void ds_check(int ok, const char *what)
{
    if (ok) {
        ds_pass++;
        printf("[PASS] %s\n", what);
    } else {
        ds_fail++;
        printf("[FAIL] %s\n", what);
    }
}

static int ds_mkdir_one(const char *path)
{
    int rc = ROSE_DS_MKDIR_ONE(path);
    if (rc == 0 || errno == EEXIST) {
        return 0;
    }
    return -1;
}

static int ds_ensure_parent_dirs(const char *file_path)
{
    char dir[1024];
    size_t len = strlen(file_path);
    if (len >= sizeof(dir)) {
        return -1;
    }
    memcpy(dir, file_path, len + 1);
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
                if (ds_mkdir_one(dir) != 0) {
                    return -1;
                }
            }
            dir[i] = saved;
        }
    }
    return 0;
}

static void ds_json_string(FILE *out, const char *s)
{
    fputc('"', out);
    if (s != NULL) {
        for (const unsigned char *p = (const unsigned char *)s; *p != 0u; ++p) {
            unsigned char c = *p;
            if (c == '"' || c == '\\') {
                fputc('\\', out);
                fputc((int)c, out);
            } else if (c == '\n') {
                fputs("\\n", out);
            } else if (c < 0x20u) {
                fprintf(out, "\\u%04x", (unsigned)c);
            } else {
                fputc((int)c, out);
            }
        }
    }
    fputc('"', out);
}

/* 注入式常值哈希函数：把任意键都映射到桶 3（bucket_count > 3 时），稳定制造冲突链。 */
static size_t ds_const_bucket3_hash(const char *key, size_t bucket_count)
{
    (void)key;
    if (bucket_count == 0) {
        return 0;
    }
    return bucket_count > 3 ? 3 : 0;
}

static void ds_fill_item(NeighborItem *it, const char *sample_id, int label_id, double dist)
{
    memset(it, 0, sizeof(*it));
    size_t n = strlen(sample_id);
    if (n >= SAMPLE_ID_MAX) {
        n = SAMPLE_ID_MAX - 1;
    }
    memcpy(it->sample_id, sample_id, n);
    it->sample_id[n] = '\0';
    it->label_id = label_id;
    it->dist = dist;
}

/* ========================================================================== */
/* 2. HashTable 自测                                                          */
/* ========================================================================== */

static void ds_test_hash_table(void)
{
    printf("\n==== DS selftest：链地址法 HashTable ====\n");

    HashTable ht;
    int ok = 1;
    const int n_keys = 2458;

    if (ht_init(&ht, 4999, NULL) != 0) {
        ds_check(0, "哈希表 4999 桶初始化成功");
        return;
    }
    for (int i = 0; i < n_keys && ok; ++i) {
        char key[SAMPLE_ID_MAX];
        snprintf(key, sizeof(key), "R%05d", i);
        if (ht_insert(&ht, key, (uint32_t)((i * 7) % n_keys), NULL) != 0) {
            ok = 0;
        }
    }
    ds_check(ok, "全库 2,458 个键插入 4999 桶哈希表全部成功");
    ds_check(ht.size == (size_t)n_keys, "全库插入后 ht.size == 2458");

    int matched = 0;
    for (int i = 0; i < n_keys; ++i) {
        char key[SAMPLE_ID_MAX];
        snprintf(key, sizeof(key), "R%05d", i);
        uint32_t row = 0;
        if (ht_find(&ht, key, &row, NULL) == 0 && row == (uint32_t)((i * 7) % n_keys)) {
            matched++;
        }
    }
    ds_check(matched == n_keys, "2,458 个键逐一查回，row_idx 100% 匹配");

    double lf = ht_load_factor(&ht);
    ds_check(fabs(lf - (double)n_keys / (double)ht.bucket_count) < 1e-9 &&
                 ht.bucket_count == 4999,
             "ht_load_factor() == size / bucket_count (4999 桶)");
    printf("[HT-STATS] n=%d bucket_count=%zu load_factor=%.6f collision_inserts=%zu max_chain_len=%zu size=%zu\n",
           n_keys, ht.bucket_count, lf, ht.collision_inserts, ht.max_chain_len, ht.size);

    uint32_t row = 0;
    ds_check(ht_find(&ht, "R99999", &row, NULL) == -1, "普通表查询不存在的键 R99999 返回 -1");
    ds_check(ht_find(&ht, "", &row, NULL) == -1, "普通表查询空串键返回 -1（不崩溃）");
    ht_free(&ht);

    /* (b) 重复插入同一个键：只更新 row_idx，size 不变 */
    if (ht_init(&ht, 17, NULL) == 0) {
        int r1 = ht_insert(&ht, "R00001", 10, NULL);
        size_t size1 = ht.size;
        int r2 = ht_insert(&ht, "R00001", 99, NULL);
        size_t size2 = ht.size;
        uint32_t v = 0;
        int r3 = ht_find(&ht, "R00001", &v, NULL);
        ds_check(r1 == 0 && r2 == 0 && size1 == 1 && size2 == 1 &&
                     r3 == 0 && v == 99,
                 "重复插入同一键只更新 row_idx（10 -> 99），size 不增加");
        ht_free(&ht);
    } else {
        ds_check(0, "重复键测试表初始化成功");
    }

    /* (c) 注入常值哈希函数：把 3 个不同键都挂到桶 3 */
    if (ht_init(&ht, 7, ds_const_bucket3_hash) != 0) {
        ds_check(0, "冲突测试表（7 桶 + 常值哈希）初始化成功");
        return;
    }
    const char *ck[3] = {"R10001", "R10002", "R10003"};
    const uint32_t cv[3] = {101u, 102u, 103u};
    ok = 1;
    for (int i = 0; i < 3; ++i) {
        if (ht_insert(&ht, ck[i], cv[i], NULL) != 0) {
            ok = 0;
        }
    }
    ds_check(ok && ht.size == 3 && ht.max_chain_len == 3 && ht.collision_inserts >= 2,
             "注入常值哈希：3 个不同键挂同一桶 3（max_chain_len==3, collision_inserts>=2）");

    const HashNode *n3 = ht.buckets[3];
    ds_check(n3 != NULL && strcmp(n3->key, "R10003") == 0 &&
                 n3->next != NULL && strcmp(n3->next->key, "R10002") == 0 &&
                 n3->next->next != NULL && strcmp(n3->next->next->key, "R10001") == 0 &&
                 n3->next->next->next == NULL,
             "头插链顺序：bucket[3] 链为 R10003 -> R10002 -> R10001");

    int cmatch = 0;
    for (int i = 0; i < 3; ++i) {
        uint32_t v = 0;
        if (ht_find(&ht, ck[i], &v, NULL) == 0 && v == cv[i]) {
            cmatch++;
        }
    }
    ds_check(cmatch == 3, "冲突链上 3 个键分别查回各自 row_idx");
    ds_check(ht_find(&ht, "R99999", &row, NULL) == -1, "冲突表查询不存在的键返回 -1");
    ds_check(ht_find(&ht, "", &row, NULL) == -1, "冲突表查询空串键返回 -1");

    /* (d) 分别删除链头、链中、链尾与不存在的键 */
    ds_check(ht_delete(&ht, "R10003", NULL) == 0 && ht.size == 2 &&
                 ht_find(&ht, "R10003", &row, NULL) == -1,
             "删除链头 R10003：返回 0、查不到、size==2");
    ds_check(ht_find(&ht, "R10002", &row, NULL) == 0 && ht_find(&ht, "R10001", &row, NULL) == 0,
             "删除链头后其余两键仍可查回");

    ds_check(ht_insert(&ht, "R10003", 103u, NULL) == 0 && ht.size == 3,
             "重新插入 R10003 恢复 3 键冲突链");
    ds_check(ht_delete(&ht, "R10002", NULL) == 0 && ht.size == 2 &&
                 ht_find(&ht, "R10002", &row, NULL) == -1,
             "删除链中 R10002：返回 0、查不到、size==2");
    ds_check(ht_find(&ht, "R10003", &row, NULL) == 0 && ht_find(&ht, "R10001", &row, NULL) == 0,
             "删除链中后首尾两键仍可查回");

    ds_check(ht_delete(&ht, "R10001", NULL) == 0 && ht.size == 1 &&
                 ht_find(&ht, "R10001", &row, NULL) == -1,
             "删除链尾 R10001：返回 0、查不到、size==1");
    ds_check(ht_find(&ht, "R10003", &row, NULL) == 0, "删除链尾后仅剩 R10003 可查回");

    size_t sz_before = ht.size;
    ds_check(ht_delete(&ht, "R99999", NULL) != 0 && ht.size == sz_before,
             "删除不存在的键返回非 0 且 size 不变");
    ht_free(&ht);

    /* (e) 空表查询/删除 */
    HashTable empty;
    if (ht_init(&empty, 5, NULL) == 0) {
        uint32_t v = 0;
        ds_check(ht_find(&empty, "R00001", &v, NULL) == -1, "空表查找返回 -1 不崩溃");
        ds_check(ht_delete(&empty, "R00001", NULL) != 0 && empty.size == 0,
                 "空表删除返回非 0 且 size 保持 0");
        ht_free(&empty);
    } else {
        ds_check(0, "空表初始化成功");
    }
}

/* ========================================================================== */
/* 3. SeqList 自测                                                            */
/* ========================================================================== */

static void ds_test_seq_list(void)
{
    printf("\n==== DS selftest：SeqList 顺序表 ====\n");

    SeqList sl;
    sl_init(&sl);
    int ok = 1;
    for (int i = 0; i < NUM_CLASSES; ++i) {
        SampleRecord rec;
        memset(&rec, 0, sizeof(rec));
        rec.row_idx = (uint32_t)i;
        snprintf(rec.sample_id, sizeof(rec.sample_id), "S%05d", i);
        memcpy(rec.split, "train", 6);
        rec.label_id = i;
        if (sl_push(&sl, &rec) != 0) {
            ok = 0;
        }
    }
    ds_check(ok && sl.size == 5, "顺序表插入 5 条样本记录后 size == 5");

    int counts_ok = 1;
    for (int c = 0; c < NUM_CLASSES; ++c) {
        if (sl.class_counts[c] != 1) {
            counts_ok = 0;
        }
    }
    ds_check(counts_ok, "class_counts[0..4] 各为 1");

    OpsCounter ops;
    ops_counter_reset(&ops);
    int64_t r = sl_find_linear(&sl, "S00003", &ops);
    ds_check(r == 3 && ops.comparisons == 4, "查存在的 S00003：返回 row_idx=3，比较 4 次");

    ops_counter_reset(&ops);
    r = sl_find_linear(&sl, "S99999", &ops);
    ds_check(r == -1 && ops.comparisons == 5, "查不存在的 S99999：返回 -1，比较 5 次");

    sl_free(&sl);
}

/* ========================================================================== */
/* 4. MaxHeap / KNN 边界自测                                                   */
/* ========================================================================== */

static void ds_test_heap_knn(void)
{
    printf("\n==== DS selftest：MaxHeap / KNN 边界 ====\n");

    /* K=1 大根堆 */
    MaxHeap h;
    if (heap_init(&h, 1) == 0) {
        NeighborItem a, b, c;
        ds_fill_item(&a, "A", 0, 3.0);
        ds_fill_item(&b, "B", 1, 1.0);
        ds_fill_item(&c, "C", 2, 5.0);
        int r1 = heap_push_or_replace(&h, &a, NULL);
        int r2 = heap_push_or_replace(&h, &b, NULL);
        int r3 = heap_push_or_replace(&h, &c, NULL);
        ds_check(r1 == 1 && r2 == 1 && r3 == 0 && h.size == 1 &&
                     strcmp(h.data[0].sample_id, "B") == 0,
                 "容量 K=1 大根堆：只保留最优候选 B，较差的 C 被丢弃");
        heap_free(&h);
    } else {
        ds_check(0, "容量 K=1 大根堆初始化成功");
    }

    /* A-E 玩具向量（与 test-ae 默认 E=2.0 相同） */
    float features[5][2] = {
        {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f}, {0.0f, -1.0f}, {2.0f, 0.0f}
    };
    const int labels[5] = {0, 1, 3, 1, 0};
    const char *ids[5] = {"A", "B", "C", "D", "E"};
    const float query[2] = {0.0f, 0.0f};
    KnnTrainSet train;
    memset(&train, 0, sizeof(train));
    train.features = &features[0][0];
    train.labels = labels;
    train.sample_ids = (const char *const *)ids;
    train.n_train = 5;
    train.dim = 2;

    NeighborItem n1[1];
    KnnResult r1;
    int rc = knn_predict_one(&train, query, 1, KNN_BACKEND_HEAP, n1, 1, &r1, NULL);
    ds_check(rc == KNN_OK && r1.k_used == 1 && r1.predicted_label == 3 &&
                 strcmp(n1[0].sample_id, "C") == 0 && r1.ops.dist_calcs == 5,
             "K=1 KNN：最近邻 C(1.0)，预测健康叶(3)，距离计算 5 次");

    NeighborItem n10[5];
    KnnResult r10;
    rc = knn_predict_one(&train, query, 10, KNN_BACKEND_HEAP, n10, 5, &r10, NULL);
    ds_check(rc == KNN_OK && r10.k_used == 5 && r10.predicted_label == 1,
             "K=10 > n_train=5：截断为 k_used==5 不越界，预测霜霉病(1)");

    /* 等距编号规则：dist 相同按 sample_id 字典序小者优 */
    NeighborItem x, y;
    ds_fill_item(&x, "E", 1, 2.0);
    ds_fill_item(&y, "B", 1, 2.0);
    OpsCounter cops;
    ops_counter_reset(&cops);
    int b_better = neighbor_is_better(&y, &x, &cops);
    int e_better = neighbor_is_better(&x, &y, &cops);
    ds_check(b_better == 1 && e_better == 0 && cops.comparisons == 2,
             "等距时 sample_id 小者优（B 优于 E），每次调用 comparisons+1");

    /* heap_push_or_replace_traced 真实输出 [HEAP] trace（S2 可用性） */
    MaxHeap th;
    if (heap_init(&th, 3) == 0) {
        FILE *tf = tmpfile();
        NeighborItem a, b, c, d;
        ds_fill_item(&a, "A", 0, 4.0);
        ds_fill_item(&b, "B", 1, 2.0);
        ds_fill_item(&c, "C", 3, 1.0);
        ds_fill_item(&d, "D", 1, 1.0);
        OpsCounter tops;
        ops_counter_reset(&tops);
        heap_push_or_replace_traced(&th, &a, &tops, tf);
        heap_push_or_replace_traced(&th, &b, &tops, tf);
        heap_push_or_replace_traced(&th, &c, &tops, tf);
        int rep = heap_push_or_replace_traced(&th, &d, &tops, tf);
        int has_heap_tag = 0;
        if (tf != NULL) {
            rewind(tf);
            char buf[1024];
            while (fgets(buf, sizeof(buf), tf) != NULL) {
                if (strstr(buf, "[HEAP]") != NULL) {
                    has_heap_tag = 1;
                }
            }
            fclose(tf);
        }
        ds_check(rep == 1 && has_heap_tag &&
                     strcmp(th.data[0].sample_id, "B") == 0 && th.size == 3,
                 "heap_push_or_replace_traced：D(1.0) 替换 A(4.0) 下沉，输出 [HEAP] trace");
        heap_free(&th);
    } else {
        ds_check(0, "K=3 大根堆初始化成功");
    }
}

/* ========================================================================== */
/* 5. ★ConfusionGraph 四项必测                                                 */
/* ========================================================================== */

static void ds_test_confusion_graph(void)
{
    printf("\n==== DS selftest：★ConfusionGraph ====\n");
    int cm[NUM_CLASSES][NUM_CLASSES];
    ConfusionGraph g;

    /* 1. 边权守恒 */
    memset(cm, 0, sizeof(cm));
    cm[0][0] = 50; cm[0][2] = 7;  cm[0][4] = 1;
    cm[1][1] = 40; cm[1][4] = 3;
    cm[2][2] = 30; cm[2][0] = 2;  cm[2][3] = 5;
    cm[3][3] = 20;
    cm[4][4] = 10; cm[4][2] = 4;
    memset(&g, 0, sizeof(g));
    int b1 = cg_build_from_cm(&g, CG_AS_CM(cm));
    int c1 = cg_verify_conservation(&g, CG_AS_CM(cm));
    g.total_misclassified++;
    int c2 = cg_verify_conservation(&g, CG_AS_CM(cm));
    g.total_misclassified--;
    int c3 = cg_verify_conservation(&g, CG_AS_CM(cm));
    ds_check(b1 == 0 && c1 == 1 && c2 == 0 && c3 == 1 && g.num_edges == 6,
             "ConfusionGraph 边权守恒：正常通过、篡改 total 被检出、恢复后通过");
    cg_free(&g);

    /* 2. BFS 可达跳数区分 */
    memset(cm, 0, sizeof(cm));
    for (int i = 0; i < NUM_CLASSES; ++i) {
        cm[i][i] = 10;
    }
    cm[0][2] = 3;
    cm[2][4] = 1;
    memset(&g, 0, sizeof(g));
    int hop[NUM_CLASSES], parent[NUM_CLASSES];
    b1 = cg_build_from_cm(&g, CG_AS_CM(cm));
    cg_bfs_reachability(&g, 0, hop, parent);
    ds_check(b1 == 0 && hop[0] == 0 && hop[2] == 1 && hop[4] == 2 &&
                 hop[1] == -1 && hop[3] == -1,
             "ConfusionGraph BFS：直接 hop=1、间接 hop=2、不可达 hop=-1");
    ds_check(parent[4] == 2 && parent[2] == 0 && parent[0] == -1,
             "ConfusionGraph BFS：parent 链 4 <- 2 <- 0 可回溯");
    cg_free(&g);

    /* 3. 有环防死循环与互混识别 */
    memset(cm, 0, sizeof(cm));
    cm[0][0] = 5;
    cm[2][2] = 5;
    cm[0][2] = 2;
    cm[2][0] = 1;
    memset(&g, 0, sizeof(g));
    b1 = cg_build_from_cm(&g, CG_AS_CM(cm));
    cg_bfs_reachability(&g, 0, hop, parent);
    int bfs_ok = (hop[0] == 0 && hop[2] == 1);
    FILE *tf = tmpfile();
    int mutual_ok = 0, dfs_ok = 0;
    if (tf != NULL) {
        cg_print_mutual_pairs(&g, tf);
        cg_dfs_all_paths(&g, 0, 2, tf);
        fflush(tf);
        rewind(tf);
        char buf[2048];
        size_t got = fread(buf, 1, sizeof(buf) - 1, tf);
        buf[got] = '\0';
        mutual_ok = (strstr(buf, "0 <-> 2") != NULL);
        dfs_ok = (strstr(buf, "0 -> 2") != NULL && strstr(buf, "total simple paths: 1") != NULL);
        fclose(tf);
    }
    ds_check(b1 == 0 && bfs_ok && mutual_ok && dfs_ok,
             "ConfusionGraph 有环：BFS 不死循环、识别互混对 0<->2、DFS 枚举简单路径");
    cg_free(&g);

    /* 4. 全对角零误分空图 */
    memset(cm, 0, sizeof(cm));
    for (int i = 0; i < NUM_CLASSES; ++i) {
        cm[i][i] = 10 + i;
    }
    memset(&g, 0, sizeof(g));
    b1 = cg_build_from_cm(&g, CG_AS_CM(cm));
    int cons = cg_verify_conservation(&g, CG_AS_CM(cm));
    int empty_ok = (b1 == 0 && g.num_edges == 0 && g.total_misclassified == 0 && cons == 1);
    for (int src = 0; src < NUM_CLASSES && empty_ok; ++src) {
        cg_bfs_reachability(&g, src, hop, parent);
        if (hop[src] != 0) {
            empty_ok = 0;
        }
        for (int v = 0; v < NUM_CLASSES; ++v) {
            if (v != src && hop[v] != -1) {
                empty_ok = 0;
            }
        }
    }
    FILE *tf2 = tmpfile();
    if (tf2 != NULL) {
        cg_print_top_edges(&g, 3, tf2);
        cg_print_mutual_pairs(&g, tf2);
        cg_dfs_all_paths(&g, 0, 4, tf2);
        fclose(tf2);
    }
    ds_check(empty_ok, "ConfusionGraph 全对角空图：无边、总误分 0、守恒通过、遍历安全");
    cg_free(&g);
}

/* ========================================================================== */
/* 6. S1 / S2 真实 trace 导出                                                  */
/* ========================================================================== */

static int ds_write_s1_json(const char *path)
{
    HashTable ht;
    OpsCounter ops;
    ops_counter_reset(&ops);
    if (ht_init(&ht, 7, NULL) != 0) {
        fprintf(stderr, "test-ds: s1 ht_init failed\n");
        return -1;
    }

    /* 在 R00000.. 中找前两个默认 FNV-1a 哈希到桶 3 的不同键。 */
    char k1[SAMPLE_ID_MAX] = "";
    char k2[SAMPLE_ID_MAX] = "";
    int found = 0;
    for (int i = 0; i < 100000 && found < 2; ++i) {
        char key[SAMPLE_ID_MAX];
        snprintf(key, sizeof(key), "R%05d", i);
        if (ht_default_hash(key, 7) % 7 == 3) {
            if (found == 0) {
                memcpy(k1, key, strlen(key) + 1);
            } else {
                memcpy(k2, key, strlen(key) + 1);
            }
            found++;
        }
    }
    if (found < 2) {
        ht_free(&ht);
        fprintf(stderr, "test-ds: cannot find two keys hashing to bucket 3\n");
        return -1;
    }

    if (ht_insert(&ht, k1, 11u, &ops) != 0) {
        ht_free(&ht);
        return -1;
    }
    size_t coll_before = ht.collision_inserts;
    size_t maxlen_before = ht.max_chain_len;

    if (ds_ensure_parent_dirs(path) != 0) {
        ht_free(&ht);
        return -1;
    }
    FILE *fp = fopen(path, "wb");
    if (fp == NULL) {
        fprintf(stderr, "test-ds: cannot write '%s'\n", path);
        ht_free(&ht);
        return -1;
    }

    /* 插入 k2 之前：逐桶遍历链表导出真实快照 */
    fprintf(fp, "{\n");
    fprintf(fp, "  \"bucket_count\": %zu,\n", ht.bucket_count);
    fprintf(fp, "  \"collision_bucket\": 3,\n");
    fprintf(fp, "  \"inserted_key\": ");
    ds_json_string(fp, k2);
    fprintf(fp, ",\n  \"inserted_row_idx\": 22,\n");
    fprintf(fp, "  \"before\": {");
    int first_bucket = 1;
    for (size_t b = 0; b < ht.bucket_count; ++b) {
        if (ht.buckets[b] == NULL) {
            continue;
        }
        fprintf(fp, "%s\n    \"%zu\": [", first_bucket ? "" : ",", b);
        const HashNode *node = ht.buckets[b];
        int first_node = 1;
        while (node != NULL) {
            fprintf(fp, "%s{\"key\": ", first_node ? "" : ", ");
            ds_json_string(fp, node->key);
            fprintf(fp, ", \"row_idx\": %u}", (unsigned)node->row_idx);
            first_node = 0;
            node = node->next;
        }
        fprintf(fp, "]");
        first_bucket = 0;
    }
    fprintf(fp, "\n  },\n");

    /* 插入 k2（碰撞桶内头插） */
    if (ht_insert(&ht, k2, 22u, &ops) != 0) {
        fclose(fp);
        ht_free(&ht);
        return -1;
    }

    fprintf(fp, "  \"after\": {");
    first_bucket = 1;
    for (size_t b = 0; b < ht.bucket_count; ++b) {
        if (ht.buckets[b] == NULL) {
            continue;
        }
        fprintf(fp, "%s\n    \"%zu\": [", first_bucket ? "" : ",", b);
        const HashNode *node = ht.buckets[b];
        int first_node = 1;
        while (node != NULL) {
            fprintf(fp, "%s{\"key\": ", first_node ? "" : ", ");
            ds_json_string(fp, node->key);
            fprintf(fp, ", \"row_idx\": %u}", (unsigned)node->row_idx);
            first_node = 0;
            node = node->next;
        }
        fprintf(fp, "]");
        first_bucket = 0;
    }
    fprintf(fp, "\n  },\n");

    /* 真实缺失键查找的哈希链比较次数 */
    uint64_t cmp_before = ops.comparisons;
    uint32_t miss_row = 0;
    int miss_rc = ht_find(&ht, "R99999", &miss_row, &ops);
    uint64_t miss_cmp = ops.comparisons - cmp_before;

    fprintf(fp, "  \"lookup_missing_key\": \"R99999\",\n");
    fprintf(fp, "  \"lookup_missing_comparisons\": %llu,\n", (unsigned long long)miss_cmp);
    fprintf(fp, "  \"collision_inserts_before\": %zu,\n", coll_before);
    fprintf(fp, "  \"collision_inserts_after\": %zu,\n", ht.collision_inserts);
    fprintf(fp, "  \"max_chain_len_before\": %zu,\n", maxlen_before);
    fprintf(fp, "  \"max_chain_len_after\": %zu\n", ht.max_chain_len);
    fprintf(fp, "}\n");

    int close_rc = fclose(fp);
    ht_free(&ht);
    if (close_rc != 0) {
        return -1;
    }
    if (miss_rc != -1) {
        fprintf(stderr, "test-ds: missing-key lookup unexpectedly succeeded\n");
        return -1;
    }
    return 0;
}

static void ds_json_node(FILE *fp, const NeighborItem *it)
{
    fprintf(fp, "{\"sample_id\": ");
    ds_json_string(fp, it->sample_id);
    fprintf(fp, ", \"label_id\": %d, \"dist\": %.6f}", it->label_id, it->dist);
}

static int ds_write_s2_json(const char *path)
{
    MaxHeap h;
    if (heap_init(&h, 3) != 0) {
        fprintf(stderr, "test-ds: s2 heap_init failed\n");
        return -1;
    }

    NeighborItem a, b, c, d;
    ds_fill_item(&a, "A", 0, 4.0);
    ds_fill_item(&b, "B", 1, 2.0);
    ds_fill_item(&c, "C", 3, 1.0);
    ds_fill_item(&d, "D", 1, 1.0);

    OpsCounter ops;
    ops_counter_reset(&ops);
    if (heap_push_or_replace(&h, &a, &ops) != 1 ||
        heap_push_or_replace(&h, &b, &ops) != 1 ||
        heap_push_or_replace(&h, &c, &ops) != 1) {
        fprintf(stderr, "test-ds: S2 heap fill failed\n");
        heap_free(&h);
        return -1;
    }

    /* 推入 D 之前的堆数组快照（按实际 data[0..size-1] 顺序） */
    NeighborItem before[3];
    for (size_t i = 0; i < h.size; ++i) {
        before[i] = h.data[i];
    }
    NeighborItem evicted = h.data[0];

    uint64_t cmp0 = ops.comparisons;
    uint64_t sw0 = ops.swaps_or_moves;
    int replaced = heap_push_or_replace(&h, &d, &ops);
    uint64_t cmp_delta = ops.comparisons - cmp0;
    uint64_t sw_delta = ops.swaps_or_moves - sw0;

    if (replaced != 1) {
        fprintf(stderr, "test-ds: S2 push D was not accepted (replaced=%d)\n", replaced);
        heap_free(&h);
        return -1;
    }

    if (ds_ensure_parent_dirs(path) != 0) {
        heap_free(&h);
        return -1;
    }
    FILE *fp = fopen(path, "wb");
    if (fp == NULL) {
        fprintf(stderr, "test-ds: cannot write '%s'\n", path);
        heap_free(&h);
        return -1;
    }

    fprintf(fp, "{\n");
    fprintf(fp, "  \"k\": 3,\n");
    fprintf(fp, "  \"incoming\": ");
    ds_json_node(fp, &d);
    fprintf(fp, ",\n  \"evicted\": ");
    ds_json_node(fp, &evicted);
    fprintf(fp, ",\n  \"before_heap\": [");
    for (size_t i = 0; i < 3; ++i) {
        if (i > 0) {
            fprintf(fp, ", ");
        }
        ds_json_node(fp, &before[i]);
    }
    fprintf(fp, "],\n  \"after_heap\": [");
    for (size_t i = 0; i < h.size && i < 3; ++i) {
        if (i > 0) {
            fprintf(fp, ", ");
        }
        ds_json_node(fp, &h.data[i]);
    }
    fprintf(fp, "],\n");
    fprintf(fp, "  \"comparisons\": %llu,\n", (unsigned long long)cmp_delta);
    fprintf(fp, "  \"swaps\": %llu,\n", (unsigned long long)sw_delta);
    fprintf(fp, "  \"stub_mode\": false\n");
    fprintf(fp, "}\n");

    int close_rc = fclose(fp);
    heap_free(&h);
    return close_rc == 0 ? 0 : -1;
}

/* ========================================================================== */
/* 入口                                                                       */
/* ========================================================================== */

int cli_handle_test_ds(const CliTestDsOpts *opts)
{
    if (opts == NULL) {
        return 1;
    }
    ds_pass = 0;
    ds_fail = 0;

    /* HJC 的 rose_selftest_run 会写 outputs/cm_selftest_fake.csv，先把目录准备好 */
    if (ds_mkdir_one("outputs") != 0) {
        fprintf(stderr, "test-ds: cannot create 'outputs' directory\n");
        return 1;
    }

    printf("==== DS selftest：HJC label_map + confusion_matrix（48 项） ====\n");
    int hjc_rc = rose_selftest_run();
    if (hjc_rc != 0) {
        printf("[FAIL] HJC rose_selftest_run 返回非 0\n");
        ds_fail++;
    } else {
        printf("[PASS] HJC rose_selftest_run 全部通过\n");
        ds_pass++;
    }

    ds_test_hash_table();
    ds_test_seq_list();
    ds_test_heap_knn();
    ds_test_confusion_graph();

    int export_rc = 0;
    if (opts->s1_log_out != NULL) {
        int rc = ds_write_s1_json(opts->s1_log_out);
        ds_check(rc == 0, "导出 S1 哈希冲突 trace JSON");
        if (rc != 0) {
            export_rc = rc;
        }
    }
    if (opts->s2_log_out != NULL) {
        int rc = ds_write_s2_json(opts->s2_log_out);
        ds_check(rc == 0, "导出 S2 大根堆替换下沉 trace JSON");
        if (rc != 0) {
            export_rc = rc;
        }
    }

    printf("\n=== DS selftest summary: %d passed, %d failed (stub_mode=false) ===\n",
           ds_pass, ds_fail);
    if (ds_fail == 0 && hjc_rc == 0 && export_rc == 0) {
        printf("ALL DS SELFTESTS PASSED\n");
        return 0;
    }
    printf("SOME DS SELFTESTS FAILED\n");
    return 1;
}
