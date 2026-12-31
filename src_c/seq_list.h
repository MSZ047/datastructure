#ifndef ROSE_SEQ_LIST_H
#define ROSE_SEQ_LIST_H

#include <stddef.h>
#include <stdint.h>

#include "common.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    SampleRecord *data;
    size_t size;
    size_t capacity;
    size_t class_counts[NUM_CLASSES];
} SeqList;

void sl_init(SeqList *list);
int sl_push(SeqList *list, const SampleRecord *record);
void sl_free(SeqList *list);
/* 按 sample_id 顺序扫描；找到返回 row_idx，未找到返回 -1；每次键比较累加 ops->comparisons。 */
int64_t sl_find_linear(const SeqList *list, const char *sample_id, OpsCounter *ops);

#ifdef __cplusplus
}
#endif

#endif
