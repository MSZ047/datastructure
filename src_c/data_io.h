#ifndef ROSE_DATA_IO_H
#define ROSE_DATA_IO_H

#include <stdint.h>

#include "common.h"
#include "hash_table.h"
#include "seq_list.h"

#ifndef ROSE_META_CSV_HEADER
#define ROSE_META_CSV_HEADER "row_idx,sample_id,split,label_id,label_en,rel_path"
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float *data;
    uint32_t n_samples;
    uint32_t dim;
} FeatureMatrix;

/* 成功返回 0 并填充 *out；失败返回 -1 且保证 *out 已清空。out 无需预先初始化。 */
int load_features_bin(const char *path, FeatureMatrix *out);
void free_features_bin(FeatureMatrix *fm);
/* 自行初始化 *out；成功返回 0，失败返回 -1 并释放已读入的部分记录。 */
int load_samples_meta(const char *path, SeqList *out);
/* ht 非 NULL 时走哈希定位，否则走 sl_find_linear；打印前 min(8, dim) 维。 */
int dump_vec(const char *sample_id, const FeatureMatrix *fm, const HashTable *ht,
             const SeqList *sl, OpsCounter *ops);

#ifdef __cplusplus
}
#endif

#endif
