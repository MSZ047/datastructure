#include "common.h"
#include "data_io.h"
#include "hash_table.h"
#include "seq_list.h"
#include "timer.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int g_passed = 0;

#define CHECK(cond)                                                                     \
    do {                                                                                \
        if (!(cond)) {                                                                  \
            fprintf(stderr, "[FAIL] %s:%d: %s\n", __FILE__, __LINE__, #cond);            \
            exit(EXIT_FAILURE);                                                         \
        }                                                                               \
    } while (0)

static void pass(const char *name)
{
    ++g_passed;
    printf("[PASS] %s\n", name);
}

static size_t const_hash_3(const char *key, size_t bucket_count)
{
    (void)key;
    return 3u % bucket_count;
}

static void put_u32_le(unsigned char *dst, uint32_t v)
{
    dst[0] = (unsigned char)(v & 0xffu);
    dst[1] = (unsigned char)((v >> 8) & 0xffu);
    dst[2] = (unsigned char)((v >> 16) & 0xffu);
    dst[3] = (unsigned char)((v >> 24) & 0xffu);
}

static void write_mock_bin(const char *path, const char *magic, uint32_t version,
                           uint32_t n, uint32_t d, uint32_t dtype, int truncate_last)
{
    FILE *fp = fopen(path, "wb");
    CHECK(fp != NULL);
    unsigned char header[RFEAT_HEADER_BYTES];
    memcpy(header, magic, 8u);
    put_u32_le(header + 8, version);
    put_u32_le(header + 12, n);
    put_u32_le(header + 16, d);
    put_u32_le(header + 20, dtype);
    CHECK(fwrite(header, 1, sizeof(header), fp) == sizeof(header));

    size_t count = (size_t)n * d;
    float *values = malloc(count * sizeof(float));
    CHECK(values != NULL);
    for (size_t i = 0; i < count; ++i) {
        values[i] = (float)(i + 1u) * 0.25f;
    }
    size_t to_write = truncate_last && count > 0 ? count - 1u : count;
    CHECK(fwrite(values, sizeof(float), to_write, fp) == to_write);
    free(values);
    CHECK(fclose(fp) == 0);
}

static void write_good_csv(const char *path)
{
    FILE *fp = fopen(path, "wb");
    CHECK(fp != NULL);
    fprintf(fp, ROSE_META_CSV_HEADER "\r\n");
    for (uint32_t i = 0; i < 10u; ++i) {
        const char *nl = (i == 4u) ? "\n" : "\r\n";
        fprintf(fp, "%u,R%05u,train,%u,Label%u,images/R%05u.jpg%s",
                i, i, i % NUM_CLASSES, i % NUM_CLASSES, i, nl);
    }
    CHECK(fclose(fp) == 0);
}

static void write_bad_row_csv(const char *path)
{
    FILE *fp = fopen(path, "wb");
    CHECK(fp != NULL);
    fprintf(fp, ROSE_META_CSV_HEADER "\r\n");
    fprintf(fp, "0,R00000,train,0,Black Spot,a.jpg\r\n");
    fprintf(fp, "7,R00001,train,1,Downy Mildew,b.jpg\r\n");
    CHECK(fclose(fp) == 0);
}

static void print_bucket(const HashTable *ht, size_t idx)
{
    printf("  bucket[%zu] -> ", idx);
    const HashNode *cur = ht->buckets[idx];
    if (cur == NULL) {
        printf("NULL\n");
        return;
    }
    while (cur != NULL) {
        printf("[%s:row=%u] -> ", cur->key, cur->row_idx);
        cur = cur->next;
    }
    printf("NULL\n");
}

static void test_hash_six_cases(void)
{
    printf("\n=== 1. 哈希表 6 项必测用例 ===\n");

    HashTable ht;
    CHECK(ht_init(&ht, 4999, NULL) == 0);
    CHECK(ht.hash_fn != NULL);
    OpsCounter ops = {0};
    for (uint32_t i = 0; i < 2458u; ++i) {
        char key[SAMPLE_ID_MAX];
        snprintf(key, sizeof(key), "R%05u", i);
        CHECK(ht_insert(&ht, key, i, &ops) == 0);
    }
    CHECK(ht.size == 2458u);
    for (uint32_t i = 0; i < 2458u; ++i) {
        char key[SAMPLE_ID_MAX];
        uint32_t row = UINT32_MAX;
        snprintf(key, sizeof(key), "R%05u", i);
        CHECK(ht_find(&ht, key, &row, &ops) == 0);
        CHECK(row == i);
    }
    printf("  case1: inserted=%zu, all 2458 row_idx matched, load_factor=%.6f, extra_bytes=%zu\n",
           ht.size, ht_load_factor(&ht), ht_extra_bytes(&ht));
    CHECK(ht_extra_bytes(&ht) == 4999u * sizeof(HashNode *) + 2458u * sizeof(HashNode));
    pass("HT-1 批量插入2458并100%查回 + 额外空间口径");

    size_t before_size = ht.size;
    size_t before_coll = ht.collision_inserts;
    uint32_t found = 0;
    CHECK(ht_insert(&ht, "R00042", 987654u, &ops) == 0);
    CHECK(ht.size == before_size);
    CHECK(ht.collision_inserts == before_coll);
    CHECK(ht_find(&ht, "R00042", &found, &ops) == 0 && found == 987654u);
    printf("  case2: duplicate key updated row_idx=%u, size=%zu (unchanged)\n", found, ht.size);
    pass("HT-2 重复插入更新 row_idx 且 size 不变");

    CHECK(ht_find(&ht, "R99999", &found, &ops) == -1);
    CHECK(ht_find(&ht, "", &found, &ops) == -1);
    printf("  case4: query missing 'R99999' -> -1, query '' -> -1\n");
    pass("HT-4 不存在键 R99999 与空串安全返回 -1");
    ht_free(&ht);
    CHECK(ht.buckets == NULL && ht.size == 0);

    HashTable cht;
    CHECK(ht_init(&cht, 7, const_hash_3) == 0);
    OpsCounter cops = {0};
    CHECK(ht_insert(&cht, "K1", 1, &cops) == 0);
    CHECK(ht_insert(&cht, "K2", 2, &cops) == 0);
    CHECK(ht_find(&cht, "K1", &found, &cops) == 0 && found == 1);
    CHECK(ht_find(&cht, "K2", &found, &cops) == 0 && found == 2);
    CHECK(ht_insert(&cht, "K3", 3, &cops) == 0);
    CHECK(ht_find(&cht, "K3", &found, &cops) == 0 && found == 3);
    CHECK(cht.collision_inserts == 2 && cht.max_chain_len == 3);
    printf("  case3: constant hash bucket=%u, collision_inserts=%zu, max_chain_len=%zu, K1/K2/K3 all hit\n",
           (unsigned)(cht.hash_fn("K1", cht.bucket_count)), cht.collision_inserts, cht.max_chain_len);
    pass("HT-3 注入冲突哈希：三键同链分别查回准确");

    ht_free(&cht);
    CHECK(ht_init(&cht, 7, const_hash_3) == 0);
    const char *keys[5] = {"K1", "K2", "K3", "K4", "K5"};
    for (uint32_t i = 0; i < 5u; ++i) {
        CHECK(ht_insert(&cht, keys[i], i + 1u, &cops) == 0);
    }
    /* 头插后链序为 K5 -> K4 -> K3 -> K2 -> K1 */
    CHECK(ht_delete(&cht, "K5", &cops) == 0); /* 链头 */
    CHECK(ht_delete(&cht, "K3", &cops) == 0); /* 链中 */
    CHECK(ht_delete(&cht, "K1", &cops) == 0); /* 链尾 */
    CHECK(cht.size == 2u && cht.max_chain_len == 2u);
    CHECK(ht_find(&cht, "K4", &found, &cops) == 0 && found == 4);
    CHECK(ht_find(&cht, "K2", &found, &cops) == 0 && found == 2);
    CHECK(ht_find(&cht, "K5", &found, &cops) == -1);
    CHECK(ht_find(&cht, "K3", &found, &cops) == -1);
    CHECK(ht_find(&cht, "K1", &found, &cops) == -1);
    CHECK(ht_delete(&cht, "K_NOT_EXIST", &cops) == -1);
    CHECK(ht_delete(&cht, "", &cops) == -1);
    CHECK(cht.size == 2u);
    printf("  case5: deleted head/middle/tail + missing keys, survivors K4,K2 verified, max_chain_len=%zu\n",
           cht.max_chain_len);
    pass("HT-5 删除链头/链中/链尾/不存在键后剩余节点可查回");
    ht_free(&cht);

    HashTable empty;
    CHECK(ht_init(&empty, 7, NULL) == 0);
    OpsCounter eops = {0};
    CHECK(ht_find(&empty, "R00000", &found, &eops) == -1);
    CHECK(ht_delete(&empty, "R00000", &eops) == -1);
    CHECK(ht_load_factor(&empty) == 0.0);
    CHECK(ht_extra_bytes(&empty) == 7u * sizeof(HashNode *));
    ht_free(&empty);
    CHECK(empty.buckets == NULL);
    ht_free(&empty);
    printf("  case6: empty table find/delete safe, repeated ht_free safe\n");
    pass("HT-6 空表查询/删除与 ht_free 安全零泄漏");
}

static void test_data_io_and_seq_list(void)
{
    printf("\n=== 2. data_io 与 seq_list 测试 ===\n");
    const char *good_bin = "mock_good.bin";
    write_mock_bin(good_bin, RFEAT_MAGIC, RFEAT_VERSION, 10, 12, RFEAT_DTYPE_F32, 0);

    FeatureMatrix fm;
    CHECK(load_features_bin(good_bin, &fm) == 0);
    CHECK(fm.n_samples == 10 && fm.dim == 12 && fm.data != NULL);
    CHECK(fm.data[0] == 0.25f && fm.data[12 * 3 + 5] == (float)(12 * 3 + 6) * 0.25f);

    const char *bad_magic = "mock_bad_magic.bin";
    const char *bad_ver = "mock_bad_version.bin";
    const char *bad_dtype = "mock_bad_dtype.bin";
    const char *bad_trunc = "mock_truncated.bin";
    write_mock_bin(bad_magic, "RFEAT002", 1, 4, 8, 1, 0);
    write_mock_bin(bad_ver, RFEAT_MAGIC, 2, 4, 8, 1, 0);
    write_mock_bin(bad_dtype, RFEAT_MAGIC, 1, 4, 8, 2, 0);
    write_mock_bin(bad_trunc, RFEAT_MAGIC, 1, 4, 8, 1, 1);
    FeatureMatrix reject;
    CHECK(load_features_bin(bad_magic, &reject) == -1 && reject.data == NULL);
    CHECK(load_features_bin(bad_ver, &reject) == -1 && reject.data == NULL);
    CHECK(load_features_bin(bad_dtype, &reject) == -1 && reject.data == NULL);
    CHECK(load_features_bin(bad_trunc, &reject) == -1 && reject.data == NULL);
    printf("  bad magic / version / dtype / truncated payload all rejected (-1)\n");
    pass("IO-1 RFEAT001 头严格校验（魔数/version/dtype/截断）");

    const char *good_csv = "mock_good_meta.csv";
    const char *bad_csv = "mock_bad_meta.csv";
    write_good_csv(good_csv);
    write_bad_row_csv(bad_csv);

    SeqList sl;
    CHECK(load_samples_meta(good_csv, &sl) == 0);
    CHECK(sl.size == 10u && sl.capacity >= 10u);
    size_t sum_counts = 0;
    for (size_t c = 0; c < NUM_CLASSES; ++c) {
        CHECK(sl.class_counts[c] == 2u);
        sum_counts += sl.class_counts[c];
    }
    CHECK(sum_counts == sl.size);
    OpsCounter slops = {0};
    CHECK(sl_find_linear(&sl, "R00007", &slops) == 7);
    CHECK(slops.comparisons == 8u);
    CHECK(sl_find_linear(&sl, "R99999", &slops) == -1);
    printf("  CSV CRLF/LF mixed: size=%zu, class_counts=[%zu,%zu,%zu,%zu,%zu], linear ops->comparisons=%llu\n",
           sl.size, sl.class_counts[0], sl.class_counts[1], sl.class_counts[2],
           sl.class_counts[3], sl.class_counts[4], (unsigned long long)slops.comparisons);
    pass("SL/IO-2 CSV 去 \\r\\n 解析、class_counts[5] 与线性查找比较计数");

    SeqList bad_sl;
    CHECK(load_samples_meta(bad_csv, &bad_sl) == -1);
    CHECK(bad_sl.data == NULL && bad_sl.size == 0 && bad_sl.capacity == 0);
    printf("  row_idx misalignment (expected 1, got 7) rejected and partial list freed\n");
    pass("IO-3 row_idx 与行号不对齐严格拦截且无残留内存");

    HashTable ht;
    CHECK(ht_init(&ht, 4999, NULL) == 0);
    for (size_t i = 0; i < sl.size; ++i) {
        CHECK(ht_insert(&ht, sl.data[i].sample_id, sl.data[i].row_idx, NULL) == 0);
    }
    OpsCounter dump_ops = {0};
    printf("  dump_vec via hash table:\n");
    CHECK(dump_vec("R00003", &fm, &ht, &sl, &dump_ops) == 0);
    CHECK(dump_ops.comparisons >= 1u);
    printf("  dump_vec via linear scan (ht=NULL):\n");
    CHECK(dump_vec("R00007", &fm, NULL, &sl, NULL) == 0);
    CHECK(dump_vec("R99999", &fm, &ht, &sl, NULL) == -1);
    pass("IO-4 dump_vec 哈希/行号线性定位及不存在键处理");

    ht_free(&ht);
    sl_free(&sl);
    free_features_bin(&fm);
    remove(good_bin);
    remove(bad_magic);
    remove(bad_ver);
    remove(bad_dtype);
    remove(bad_trunc);
    remove(good_csv);
    remove(bad_csv);
}

static void test_s1_snapshot_log(void)
{
    printf("\n=== 3. 图 S1 取材日志（bucket_count = 7, 默认 FNV-1a） ===\n");
    char k1[SAMPLE_ID_MAX] = {0};
    char k2[SAMPLE_ID_MAX] = {0};
    int found_k1 = 0;
    for (unsigned int i = 0; i < 100000u; ++i) {
        char candidate[SAMPLE_ID_MAX];
        snprintf(candidate, sizeof(candidate), "R%05u", i);
        if (ht_default_hash(candidate, 7u) == 3u) {
            if (!found_k1) {
                memcpy(k1, candidate, strlen(candidate) + 1u);
                found_k1 = 1;
            } else if (strcmp(k1, candidate) != 0) {
                memcpy(k2, candidate, strlen(candidate) + 1u);
                break;
            }
        }
    }
    CHECK(k1[0] != '\0' && k2[0] != '\0');

    HashTable ht;
    CHECK(ht_init(&ht, 7, NULL) == 0);
    OpsCounter ops = {0};
    printf("  hash_fn = FNV-1a (64-bit offset basis 14695981039346656037, prime 1099511628211)\n");
    printf("  k1 = \"%s\", hash(k1) %% 7 = %zu\n", k1, ht_default_hash(k1, 7));
    printf("  k2 = \"%s\", hash(k2) %% 7 = %zu\n", k2, ht_default_hash(k2, 7));
    printf("  插入策略说明: 新节点采用【头插法 head insertion】，插入到 bucket[3] 链表最前端\n");

    printf("\n--- BEFORE: empty table ---\n");
    printf("  size=%zu, collision_inserts=%zu, max_chain_len=%zu, load_factor=%.4f\n",
           ht.size, ht.collision_inserts, ht.max_chain_len, ht_load_factor(&ht));
    print_bucket(&ht, 3);

    CHECK(ht_insert(&ht, k1, 11, &ops) == 0);
    printf("\n--- AFTER insert(k1=\"%s\", row_idx=11) ---\n", k1);
    printf("  size=%zu, collision_inserts=%zu, max_chain_len=%zu, load_factor=%.4f, extra_bytes=%zu\n",
           ht.size, ht.collision_inserts, ht.max_chain_len, ht_load_factor(&ht), ht_extra_bytes(&ht));
    printf("  target chain:\n");
    print_bucket(&ht, 3);
    printf("  non-empty buckets snapshot:\n");
    for (size_t b = 0; b < ht.bucket_count; ++b) {
        if (ht.buckets[b] != NULL) {
            print_bucket(&ht, b);
        }
    }
    CHECK(ht.collision_inserts == 0 && ht.max_chain_len == 1);

    CHECK(ht_insert(&ht, k2, 22, &ops) == 0);
    printf("\n--- AFTER insert(k2=\"%s\", row_idx=22) [COLLISION at bucket[3]] ---\n", k2);
    printf("  size=%zu, collision_inserts: 0 -> %zu, max_chain_len: 1 -> %zu, load_factor=%.4f, extra_bytes=%zu\n",
           ht.size, ht.collision_inserts, ht.max_chain_len, ht_load_factor(&ht), ht_extra_bytes(&ht));
    printf("  target chain (head insertion, k2 prepended before k1):\n");
    print_bucket(&ht, 3);
    uint32_t row = 0;
    OpsCounter find_ops = {0};
    CHECK(ht_find(&ht, k1, &row, &find_ops) == 0 && row == 11);
    printf("  lookup \"%s\" (链尾) hit row_idx=%u, comparisons along chain=%llu\n",
           k1, row, (unsigned long long)find_ops.comparisons);
    find_ops.comparisons = 0;
    CHECK(ht_find(&ht, k2, &row, &find_ops) == 0 && row == 22);
    printf("  lookup \"%s\" (链头) hit row_idx=%u, comparisons along chain=%llu\n",
           k2, row, (unsigned long long)find_ops.comparisons);
    CHECK(ht.collision_inserts == 1 && ht.max_chain_len == 2);
    pass("S1 bucket=7 同桶冲突前后状态日志已生成");

    ht_free(&ht);
}

int main(void)
{
    double t0 = timer_now_ms();
    double t1 = timer_now_ms();
    CHECK(t0 >= 0.0 && t1 >= t0);
    printf("timer_now_ms() = %.3f -> %.3f (monotonic non-decreasing)\n", t0, t1);

    test_hash_six_cases();
    test_data_io_and_seq_list();
    test_s1_snapshot_log();

    printf("\nALL %d TEST GROUPS PASSED (ASan/UBSan enabled)\n", g_passed);
    return 0;
}
