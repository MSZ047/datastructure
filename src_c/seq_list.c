#include "seq_list.h"

#include <stdlib.h>
#include <string.h>

void sl_init(SeqList *list)
{
    if (list != NULL) {
        memset(list, 0, sizeof(*list));
    }
}

int sl_push(SeqList *list, const SampleRecord *record)
{
    if (list == NULL || record == NULL) {
        return -1;
    }
    if (list->size == list->capacity) {
        size_t new_cap = list->capacity == 0 ? 64u : list->capacity * 2u;
        if (new_cap < list->capacity || new_cap > SIZE_MAX / sizeof(SampleRecord)) {
            return -1;
        }
        SampleRecord *grown = realloc(list->data, new_cap * sizeof(SampleRecord));
        if (grown == NULL) {
            return -1;
        }
        list->data = grown;
        list->capacity = new_cap;
    }
    list->data[list->size] = *record;
    list->size++;
    if (record->label_id >= 0 && record->label_id < NUM_CLASSES) {
        list->class_counts[record->label_id]++;
    }
    return 0;
}

void sl_free(SeqList *list)
{
    if (list != NULL) {
        free(list->data);
        sl_init(list);
    }
}

int64_t sl_find_linear(const SeqList *list, const char *sample_id, OpsCounter *ops)
{
    if (list == NULL || sample_id == NULL) {
        return -1;
    }
    for (size_t i = 0; i < list->size; ++i) {
        if (ops != NULL) {
            ops->comparisons++;
        }
        if (strcmp(list->data[i].sample_id, sample_id) == 0) {
            return (int64_t)list->data[i].row_idx;
        }
    }
    return -1;
}
