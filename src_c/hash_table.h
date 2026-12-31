#ifndef ROSE_HASH_TABLE_H
#define ROSE_HASH_TABLE_H

#include <stddef.h>
#include <stdint.h>

#include "common.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct HashNode {
    char key[SAMPLE_ID_MAX];
    uint32_t row_idx;
    struct HashNode *next;
} HashNode;

typedef struct {
    HashNode **buckets;
    size_t bucket_count;
    size_t size;
    size_t collision_inserts;
    size_t max_chain_len;
    size_t (*hash_fn)(const char *key, size_t bucket_count);
} HashTable;

int ht_init(HashTable *ht, size_t bucket_count, size_t (*hash_fn)(const char *, size_t));
void ht_free(HashTable *ht);
/* 返回 0 表示成功（新键采用头插；旧键仅更新 row_idx），-1 表示参数/内存错误。 */
int ht_insert(HashTable *ht, const char *key, uint32_t row_idx, OpsCounter *ops);
int ht_find(const HashTable *ht, const char *key, uint32_t *out_row_idx, OpsCounter *ops);
int ht_delete(HashTable *ht, const char *key, OpsCounter *ops);
double ht_load_factor(const HashTable *ht);
size_t ht_extra_bytes(const HashTable *ht);
size_t ht_default_hash(const char *key, size_t bucket_count);

#ifdef __cplusplus
}
#endif

#endif
