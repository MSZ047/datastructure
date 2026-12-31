#include "hash_table.h"

#include <stdlib.h>
#include <string.h>

size_t ht_default_hash(const char *key, size_t bucket_count)
{
    uint64_t hash = UINT64_C(14695981039346656037);
    const unsigned char *p = (const unsigned char *)key;
    while (*p != 0u) {
        hash ^= (uint64_t)*p;
        hash *= UINT64_C(1099511628211);
        ++p;
    }
    return bucket_count == 0 ? 0u : (size_t)(hash % (uint64_t)bucket_count);
}

int ht_init(HashTable *ht, size_t bucket_count, size_t (*hash_fn)(const char *, size_t))
{
    if (ht == NULL || bucket_count == 0 || bucket_count > SIZE_MAX / sizeof(HashNode *)) {
        return -1;
    }
    HashNode **buckets = calloc(bucket_count, sizeof(HashNode *));
    if (buckets == NULL) {
        return -1;
    }
    ht->buckets = buckets;
    ht->bucket_count = bucket_count;
    ht->size = 0;
    ht->collision_inserts = 0;
    ht->max_chain_len = 0;
    ht->hash_fn = hash_fn != NULL ? hash_fn : ht_default_hash;
    return 0;
}

void ht_free(HashTable *ht)
{
    if (ht == NULL) {
        return;
    }
    if (ht->buckets != NULL) {
        for (size_t i = 0; i < ht->bucket_count; ++i) {
            HashNode *node = ht->buckets[i];
            while (node != NULL) {
                HashNode *next = node->next;
                free(node);
                node = next;
            }
        }
        free(ht->buckets);
    }
    ht->buckets = NULL;
    ht->bucket_count = 0;
    ht->size = 0;
    ht->collision_inserts = 0;
    ht->max_chain_len = 0;
    ht->hash_fn = NULL;
}

static size_t chain_length(const HashNode *node)
{
    size_t n = 0;
    while (node != NULL) {
        ++n;
        node = node->next;
    }
    return n;
}

static void recompute_max_chain(HashTable *ht)
{
    size_t max_len = 0;
    for (size_t i = 0; i < ht->bucket_count; ++i) {
        size_t len = chain_length(ht->buckets[i]);
        if (len > max_len) {
            max_len = len;
        }
    }
    ht->max_chain_len = max_len;
}

int ht_insert(HashTable *ht, const char *key, uint32_t row_idx, OpsCounter *ops)
{
    if (ht == NULL || key == NULL || ht->buckets == NULL || ht->bucket_count == 0) {
        return -1;
    }
    size_t key_len = strlen(key);
    if (key_len >= SAMPLE_ID_MAX) {
        return -1;
    }
    size_t idx = ht->hash_fn(key, ht->bucket_count) % ht->bucket_count;
    size_t current_len = 0;
    for (HashNode *cur = ht->buckets[idx]; cur != NULL; cur = cur->next) {
        ++current_len;
        if (ops != NULL) {
            ops->comparisons++;
        }
        if (strcmp(cur->key, key) == 0) {
            cur->row_idx = row_idx;
            return 0;
        }
    }

    HashNode *node = malloc(sizeof(*node));
    if (node == NULL) {
        return -1;
    }
    memcpy(node->key, key, key_len + 1u);
    node->row_idx = row_idx;
    node->next = ht->buckets[idx];
    ht->buckets[idx] = node;
    ht->size++;
    if (current_len > 0) {
        ht->collision_inserts++;
    }
    size_t new_len = current_len + 1u;
    if (new_len > ht->max_chain_len) {
        ht->max_chain_len = new_len;
    }
    return 0;
}

int ht_find(const HashTable *ht, const char *key, uint32_t *out_row_idx, OpsCounter *ops)
{
    if (ht == NULL || key == NULL || ht->buckets == NULL || ht->bucket_count == 0) {
        return -1;
    }
    size_t idx = ht->hash_fn(key, ht->bucket_count) % ht->bucket_count;
    for (HashNode *cur = ht->buckets[idx]; cur != NULL; cur = cur->next) {
        if (ops != NULL) {
            ops->comparisons++;
        }
        if (strcmp(cur->key, key) == 0) {
            if (out_row_idx != NULL) {
                *out_row_idx = cur->row_idx;
            }
            return 0;
        }
    }
    return -1;
}

int ht_delete(HashTable *ht, const char *key, OpsCounter *ops)
{
    if (ht == NULL || key == NULL || ht->buckets == NULL || ht->bucket_count == 0) {
        return -1;
    }
    size_t idx = ht->hash_fn(key, ht->bucket_count) % ht->bucket_count;
    HashNode **link = &ht->buckets[idx];
    while (*link != NULL) {
        HashNode *cur = *link;
        if (ops != NULL) {
            ops->comparisons++;
        }
        if (strcmp(cur->key, key) == 0) {
            *link = cur->next;
            free(cur);
            ht->size--;
            recompute_max_chain(ht);
            return 0;
        }
        link = &cur->next;
    }
    return -1;
}

double ht_load_factor(const HashTable *ht)
{
    if (ht == NULL || ht->bucket_count == 0) {
        return 0.0;
    }
    return (double)ht->size / (double)ht->bucket_count;
}

size_t ht_extra_bytes(const HashTable *ht)
{
    if (ht == NULL) {
        return 0;
    }
    return ht->bucket_count * sizeof(HashNode *) + ht->size * sizeof(HashNode);
}
