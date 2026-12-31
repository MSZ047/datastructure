#include "data_io.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t read_u32_le(const unsigned char b[4])
{
    return (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

int load_features_bin(const char *path, FeatureMatrix *out)
{
    if (out == NULL) {
        return -1;
    }
    out->data = NULL;
    out->n_samples = 0;
    out->dim = 0;
    if (path == NULL) {
        return -1;
    }

    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        return -1;
    }
    unsigned char header[RFEAT_HEADER_BYTES];
    if (fread(header, 1, sizeof(header), fp) != sizeof(header)) {
        fclose(fp);
        return -1;
    }
    uint32_t version = read_u32_le(header + 8);
    uint32_t n = read_u32_le(header + 12);
    uint32_t d = read_u32_le(header + 16);
    uint32_t dtype = read_u32_le(header + 20);
    if (memcmp(header, RFEAT_MAGIC, 8u) != 0 || version != RFEAT_VERSION ||
        dtype != RFEAT_DTYPE_F32 || n == 0 || d == 0) {
        fclose(fp);
        return -1;
    }

    size_t count = (size_t)n;
    if ((size_t)d > SIZE_MAX / count) {
        fclose(fp);
        return -1;
    }
    count *= (size_t)d;
    if (count > SIZE_MAX / sizeof(float)) {
        fclose(fp);
        return -1;
    }
    float *data = malloc(count * sizeof(float));
    if (data == NULL) {
        fclose(fp);
        return -1;
    }
    size_t got = fread(data, sizeof(float), count, fp);
    fclose(fp);
    if (got != count) {
        free(data);
        return -1;
    }

    out->data = data;
    out->n_samples = n;
    out->dim = d;
    return 0;
}

void free_features_bin(FeatureMatrix *fm)
{
    if (fm != NULL) {
        free(fm->data);
        fm->data = NULL;
        fm->n_samples = 0;
        fm->dim = 0;
    }
}

static int parse_u32_strict(const char *s, uint32_t *out)
{
    if (*s == '\0') {
        return -1;
    }
    for (const char *p = s; *p != '\0'; ++p) {
        if (*p < '0' || *p > '9') {
            return -1;
        }
    }
    errno = 0;
    char *end = NULL;
    unsigned long value = strtoul(s, &end, 10);
    if (errno != 0 || end == s || *end != '\0' || value > UINT32_MAX) {
        return -1;
    }
    *out = (uint32_t)value;
    return 0;
}

static int parse_meta_line(char *line, SampleRecord *rec, size_t expected_row)
{
    char *fields[6];
    char *cur = line;
    for (size_t i = 0; i < 5u; ++i) {
        char *comma = strchr(cur, ',');
        if (comma == NULL) {
            return -1;
        }
        *comma = '\0';
        fields[i] = cur;
        cur = comma + 1;
    }
    if (strchr(cur, ',') != NULL) {
        return -1;
    }
    fields[5] = cur;

    uint32_t row_idx = 0;
    uint32_t label = 0;
    if (parse_u32_strict(fields[0], &row_idx) != 0 || row_idx != (uint32_t)expected_row ||
        expected_row > UINT32_MAX || strlen(fields[1]) == 0 || strlen(fields[1]) >= SAMPLE_ID_MAX ||
        parse_u32_strict(fields[3], &label) != 0 || label >= NUM_CLASSES ||
        strlen(fields[2]) >= sizeof(rec->split) ||
        strlen(fields[5]) >= sizeof(rec->rel_path)) {
        return -1;
    }

    memset(rec, 0, sizeof(*rec));
    rec->row_idx = row_idx;
    rec->label_id = (int)label;
    memcpy(rec->sample_id, fields[1], strlen(fields[1]) + 1u);
    memcpy(rec->split, fields[2], strlen(fields[2]) + 1u);
    memcpy(rec->rel_path, fields[5], strlen(fields[5]) + 1u);
    return 0;
}

int load_samples_meta(const char *path, SeqList *out)
{
    if (out == NULL) {
        return -1;
    }
    sl_init(out);
    if (path == NULL) {
        return -1;
    }

    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        return -1;
    }
    char line[2048];
    size_t data_line_no = 0;
    size_t physical_line = 0;
    while (fgets(line, (int)sizeof(line), fp) != NULL) {
        ++physical_line;
        size_t len = strlen(line);
        if (len > 0 && line[len - 1u] != '\n' && !feof(fp)) {
            sl_free(out);
            fclose(fp);
            return -1;
        }
        while (len > 0 && (line[len - 1u] == '\n' || line[len - 1u] == '\r')) {
            line[--len] = '\0';
        }
        if (physical_line == 1u && strcmp(line, ROSE_META_CSV_HEADER) == 0) {
            continue;
        }

        SampleRecord rec;
        if (parse_meta_line(line, &rec, data_line_no) != 0 || sl_push(out, &rec) != 0) {
            sl_free(out);
            fclose(fp);
            return -1;
        }
        data_line_no++;
    }

    int read_error = ferror(fp);
    fclose(fp);
    if (read_error || data_line_no == 0u) {
        sl_free(out);
        return -1;
    }
    return 0;
}

int dump_vec(const char *sample_id, const FeatureMatrix *fm, const HashTable *ht,
             const SeqList *sl, OpsCounter *ops)
{
    if (sample_id == NULL || fm == NULL || fm->data == NULL || fm->dim == 0) {
        return -1;
    }
    uint32_t row_idx = 0;
    int found;
    if (ht != NULL) {
        found = ht_find(ht, sample_id, &row_idx, ops);
    } else {
        int64_t found_row = sl_find_linear(sl, sample_id, ops);
        found = found_row >= 0 ? 0 : -1;
        if (found == 0) {
            row_idx = (uint32_t)found_row;
        }
    }
    if (found != 0 || row_idx >= fm->n_samples) {
        fprintf(stderr, "dump_vec: sample_id '%s' not found\n", sample_id);
        return -1;
    }

    uint32_t shown = fm->dim < 8u ? fm->dim : 8u;
    const float *vec = fm->data + (size_t)row_idx * fm->dim;
    printf("dump_vec sample_id=%s row_idx=%u dim=%u first_%u=[", sample_id, row_idx, fm->dim, shown);
    for (uint32_t j = 0; j < shown; ++j) {
        printf("%s%.6f", j == 0u ? "" : ", ", (double)vec[j]);
    }
    printf("]\n");
    return 0;
}
