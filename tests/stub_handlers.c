/*
 * ============================================================================
 * DEV/TEST STUB ONLY — NOT PRODUCTION / NEVER REPLACES LWF/XDH/HJC MODULES.
 * ============================================================================
 *
 * Owner: CHY (for standalone CLI, RFEAT001 framing, demo_cli.py, and
 * integration/anti-leakage smoke testing prior to teammate module merge).
 *
 * This file intentionally contains ZERO implementations of:
 *   - MaxHeap / Top-K KNN / MergeSort (owned by LWF)
 *   - HashTable / SeqList / Benchmark / ConfusionGraph / DataIO (owned by XDH)
 *   - LabelMap / ConfusionMatrix (owned by HJC)
 *
 * Every output explicitly reports "stub_mode": true so test stubs can never
 * be mistaken for production experimental results.
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cli_handlers.h"
#include "common.h"

#ifndef RFEAT_HEADER_SIZE
#define RFEAT_HEADER_SIZE RFEAT_HEADER_BYTES
#endif
#ifndef RFEAT_MAGIC_LEN
#define RFEAT_MAGIC_LEN 8U
#endif

#define STUB_MAX_DIM 1048576U

typedef struct {
    uint32_t version;
    uint32_t n_samples;
    uint32_t dim;
    uint32_t dtype;
} RfeatHeader;

typedef struct {
    int         id;
    const char *en;
    const char *zh;
} StubClassInfo;

static const StubClassInfo STUB_CLASSES[NUM_CLASSES] = {
    {0, "Black Spot",   "\xe9\xbb\x91\xe6\x96\x91\xe7\x97\x85"},
    {1, "Downy Mildew", "\xe9\x9c\x9c\xe9\x9c\x89\xe7\x97\x85"},
    {2, "Dry Leaf",     "\xe5\xb9\xb2\xe5\x8f\xb6"},
    {3, "Healthy Leaf", "\xe5\x81\xa5\xe5\xba\xb7\xe5\x8f\xb6"},
    {4, "Insect Hole",  "\xe8\x99\xab\xe5\xad\x94"}
};

static uint32_t read_u32_le(const uint8_t b[4]) {
    return ((uint32_t)b[0]) |
           ((uint32_t)b[1] << 8) |
           ((uint32_t)b[2] << 16) |
           ((uint32_t)b[3] << 24);
}

static const char *backend_to_str(RoseBackend b) {
    return (b == ROSE_BACKEND_SORT) ? "sort" : "heap";
}

static const char *lookup_to_str(RoseLookup l) {
    return (l == ROSE_LOOKUP_SCAN) ? "scan" : "hash";
}

static void print_json_escaped(FILE *out, const char *s) {
    const unsigned char *p = (const unsigned char *)s;
    fputc('"', out);
    if (p != NULL) {
        while (*p != '\0') {
            unsigned char c = *p++;
            switch (c) {
                case '"':  fputs("\\\"", out); break;
                case '\\': fputs("\\\\", out); break;
                case '\b': fputs("\\b", out);  break;
                case '\f': fputs("\\f", out);  break;
                case '\n': fputs("\\n", out);  break;
                case '\r': fputs("\\r", out);  break;
                case '\t': fputs("\\t", out);  break;
                default:
                    if (c < 0x20U) {
                        fprintf(out, "\\u%04x", (unsigned int)c);
                    } else {
                        fputc((int)c, out);
                    }
                    break;
            }
        }
    }
    fputc('"', out);
}

static void print_json_opt_str(FILE *out, const char *s) {
    if (s == NULL) {
        fputs("null", out);
    } else {
        print_json_escaped(out, s);
    }
}

static int check_file_readable(const char *path, const char *arg_name) {
    FILE *fp = NULL;
    if (path == NULL || path[0] == '\0') {
        fprintf(stderr, "rose_engine (stub): missing path for %s\n", arg_name);
        return 0;
    }
    fp = fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "rose_engine (stub): cannot open %s '%s'\n", arg_name, path);
        return 0;
    }
    fclose(fp);
    return 1;
}

static int read_rfeat_header_fp(FILE *fp, const char *path, RfeatHeader *hdr) {
    uint8_t raw[RFEAT_HEADER_SIZE];
    if (fread(raw, 1, RFEAT_HEADER_SIZE, fp) != RFEAT_HEADER_SIZE) {
        fprintf(stderr, "rose_engine (stub): truncated RFEAT001 header in '%s'\n", path);
        return 0;
    }
    if (memcmp(raw, RFEAT_MAGIC, RFEAT_MAGIC_LEN) != 0) {
        fprintf(stderr, "rose_engine (stub): invalid RFEAT001 magic in '%s'\n", path);
        return 0;
    }

    hdr->version   = read_u32_le(raw + 8);
    hdr->n_samples = read_u32_le(raw + 12);
    hdr->dim       = read_u32_le(raw + 16);
    hdr->dtype     = read_u32_le(raw + 20);

    if (hdr->version != RFEAT_VERSION) {
        fprintf(stderr, "rose_engine (stub): unsupported RFEAT version %u in '%s'\n",
                hdr->version, path);
        return 0;
    }
    if (hdr->n_samples == 0U) {
        fprintf(stderr, "rose_engine (stub): RFEAT n_samples must be >= 1 in '%s'\n", path);
        return 0;
    }
    if (hdr->dim == 0U || hdr->dim > STUB_MAX_DIM) {
        fprintf(stderr, "rose_engine (stub): invalid RFEAT dim %u in '%s'\n", hdr->dim, path);
        return 0;
    }
    if (hdr->dtype != RFEAT_DTYPE_F32) {
        fprintf(stderr, "rose_engine (stub): unsupported RFEAT dtype %u in '%s'\n",
                hdr->dtype, path);
        return 0;
    }
    return 1;
}

static int validate_rfeat_file(const char *path, RfeatHeader *hdr_out) {
    FILE *fp = NULL;
    RfeatHeader hdr;
    int ok = 0;

    if (path == NULL) {
        fprintf(stderr, "rose_engine (stub): NULL RFEAT path\n");
        return 0;
    }
    fp = fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "rose_engine (stub): cannot open feature file '%s'\n", path);
        return 0;
    }
    ok = read_rfeat_header_fp(fp, path, &hdr);
    fclose(fp);
    if (ok && hdr_out != NULL) {
        *hdr_out = hdr;
    }
    return ok;
}

static int read_rfeat_row0(const char *path, RfeatHeader *hdr_out, float **vec_out) {
    FILE *fp = NULL;
    RfeatHeader hdr;
    uint8_t *buf = NULL;
    float *vec = NULL;
    size_t n_bytes = 0;
    uint32_t j = 0;

    *vec_out = NULL;
    fp = fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "rose_engine (stub): cannot open feature file '%s'\n", path);
        return 0;
    }
    if (!read_rfeat_header_fp(fp, path, &hdr)) {
        fclose(fp);
        return 0;
    }

    n_bytes = (size_t)hdr.dim * 4U;
    buf = (uint8_t *)malloc(n_bytes);
    vec = (float *)malloc((size_t)hdr.dim * sizeof(float));
    if (buf == NULL || vec == NULL) {
        fprintf(stderr, "rose_engine (stub): out of memory reading '%s'\n", path);
        free(buf);
        free(vec);
        fclose(fp);
        return 0;
    }

    if (fread(buf, 1, n_bytes, fp) != n_bytes) {
        fprintf(stderr, "rose_engine (stub): truncated float32 payload in '%s'\n", path);
        free(buf);
        free(vec);
        fclose(fp);
        return 0;
    }
    fclose(fp);

    for (j = 0; j < hdr.dim; ++j) {
        uint32_t bits = read_u32_le(buf + ((size_t)j * 4U));
        float val = 0.0f;
        memcpy(&val, &bits, sizeof(float));
        vec[j] = val;
    }
    free(buf);

    if (hdr_out != NULL) {
        *hdr_out = hdr;
    }
    *vec_out = vec;
    return 1;
}

/*
 * Content-only deterministic checksum over float32 feature values.
 * Strictly ignores paths/filenames/labels and is NOT a KNN classifier.
 */
static int stub_content_checksum_label(const float *vec, uint32_t dim) {
    uint64_t h = 14695981039346656037ULL;
    uint32_t j = 0;

    for (j = 0; j < dim; ++j) {
        float canonical = (vec[j] == 0.0f) ? 0.0f : vec[j];
        uint32_t bits = 0U;
        memcpy(&bits, &canonical, sizeof(bits));
        h ^= (uint64_t)bits;
        h *= 1099511628211ULL;
    }
    return (int)(h % (uint64_t)NUM_CLASSES);
}

int cli_handle_test_ds(const CliTestDsOpts *opts) {
    if (opts == NULL) {
        return 1;
    }
    printf("{\"subcommand\":\"test-ds\",\"stub_mode\":true,\"verbose\":%s,"
           "\"s1_log_out\":",
           opts->verbose ? "true" : "false");
    print_json_opt_str(stdout, opts->s1_log_out);
    printf(",\"s2_log_out\":");
    print_json_opt_str(stdout, opts->s2_log_out);
    printf(",\"note\":\"DEV/TEST STUB: production DS self-tests are owned by "
           "XDH (hash_table.c) and LWF (max_heap.c, test_suite.c).\"}\n");
    return 0;
}

#ifndef ROSE_LWF_REAL_CLI
int cli_handle_test_ae(const CliTestAeOpts *opts) {
    if (opts == NULL) {
        return 1;
    }
    printf("{\"subcommand\":\"test-ae\",\"stub_mode\":true,\"e_dist\":%.6f,\"trace\":%s,"
           "\"note\":\"DEV/TEST STUB: production A-E boundary check is owned by "
           "LWF (test_suite.c, knn.c, max_heap.c).\"",
           opts->e_dist, opts->trace ? "true" : "false");
    if (opts->trace) {
        printf(",\"trace_steps\":[\"stub_mode_no_real_heap_or_knn_executed\"]");
    }
    printf("}\n");
    return 0;
}

int cli_handle_verify_equiv(const CliVerifyEquivOpts *opts) {
    RfeatHeader hdr;
    if (opts == NULL) {
        return 1;
    }
    if (!validate_rfeat_file(opts->feat_path, &hdr)) {
        return 1;
    }
    if (!check_file_readable(opts->meta_path, "--meta")) {
        return 1;
    }
    printf("{\"subcommand\":\"verify-equiv\",\"stub_mode\":true,\"k\":%d,"
           "\"n_samples\":%u,\"dim\":%u,"
           "\"note\":\"DEV/TEST STUB: production heap-vs-sort equivalence is owned by "
           "LWF (knn.c, max_heap.c).\"}\n",
           opts->k, hdr.n_samples, hdr.dim);
    return 0;
}

int cli_handle_select_k(const CliSelectKOpts *opts) {
    RfeatHeader hdr;
    size_t i = 0;

    if (opts == NULL) {
        return 1;
    }
    if (!validate_rfeat_file(opts->feat_path, &hdr)) {
        return 1;
    }
    if (!check_file_readable(opts->meta_path, "--meta")) {
        return 1;
    }
    printf("{\"subcommand\":\"select-k\",\"stub_mode\":true,\"n_samples\":%u,\"dim\":%u,\"ks\":[",
           hdr.n_samples, hdr.dim);
    for (i = 0; i < opts->n_ks; ++i) {
        printf("%s%d", (i > 0) ? "," : "", opts->ks[i]);
    }
    printf("],\"out_csv\":");
    print_json_opt_str(stdout, opts->out_csv);
    printf(",\"note\":\"DEV/TEST STUB: production K selection is owned by "
           "LWF (knn.c) and HJC (confusion_matrix.c).\"}\n");
    return 0;
}
#endif /* !ROSE_LWF_REAL_CLI */

int cli_handle_predict_one(const CliPredictOneOpts *opts) {
    RfeatHeader feat_hdr;
    RfeatHeader query_hdr;
    float *query_vec = NULL;
    int pred_id = 0;
    int alt_id = 0;
    int majority = 0;
    int votes[NUM_CLASSES] = {0, 0, 0, 0, 0};
    double dist_sums[NUM_CLASSES] = {0.0, 0.0, 0.0, 0.0, 0.0};
    int r = 0;
    int c = 0;
    const char *nl = NULL;
    const char *ind = NULL;
    const char *ind2 = NULL;

    if (opts == NULL) {
        return 1;
    }
    if (!validate_rfeat_file(opts->feat_path, &feat_hdr)) {
        return 1;
    }
    if (!check_file_readable(opts->meta_path, "--meta")) {
        return 1;
    }
    if (!read_rfeat_row0(opts->query_path, &query_hdr, &query_vec)) {
        return 1;
    }
    if (query_hdr.n_samples != 1U) {
        fprintf(stderr,
                "rose_engine (stub): --query must contain exactly 1 vector, got %u\n",
                query_hdr.n_samples);
        free(query_vec);
        return 1;
    }
    if (query_hdr.dim != feat_hdr.dim) {
        fprintf(stderr,
                "rose_engine (stub): query dim (%u) does not match feat dim (%u)\n",
                query_hdr.dim, feat_hdr.dim);
        free(query_vec);
        return 1;
    }

    pred_id = stub_content_checksum_label(query_vec, query_hdr.dim);
    free(query_vec);

    alt_id = (pred_id + 1) % NUM_CLASSES;
    majority = (opts->k / 2) + 1;

    for (r = 0; r < opts->k; ++r) {
        int lbl = (r < majority) ? pred_id : alt_id;
        double d = 0.100000 * (double)(r + 1);
        votes[lbl] += 1;
        dist_sums[lbl] += d;
    }

    nl = opts->pretty_json ? "\n" : "";
    ind = opts->pretty_json ? "  " : "";
    ind2 = opts->pretty_json ? "    " : "";

    printf("{%s", nl);
    printf("%s\"pred_label_id\": %d,%s", ind, pred_id, nl);
    printf("%s\"pred_label_en\": ", ind);
    print_json_escaped(stdout, STUB_CLASSES[pred_id].en);
    printf(",%s", nl);
    printf("%s\"pred_label_zh\": ", ind);
    print_json_escaped(stdout, STUB_CLASSES[pred_id].zh);
    printf(",%s", nl);
    printf("%s\"k\": %d,%s", ind, opts->k, nl);
    printf("%s\"backend\": \"%s\",%s", ind, backend_to_str(opts->backend), nl);
    printf("%s\"lookup\": \"%s\",%s", ind, lookup_to_str(opts->lookup), nl);

    printf("%s\"votes\": [", ind);
    for (c = 0; c < NUM_CLASSES; ++c) {
        printf("%s%d", (c > 0) ? ", " : "", votes[c]);
    }
    printf("],%s", nl);

    printf("%s\"dist_sums\": [", ind);
    for (c = 0; c < NUM_CLASSES; ++c) {
        printf("%s%.6f", (c > 0) ? ", " : "", dist_sums[c]);
    }
    printf("],%s", nl);

    printf("%s\"neighbors\": [%s", ind, nl);
    for (r = 0; r < opts->k; ++r) {
        int lbl = (r < majority) ? pred_id : alt_id;
        double d = 0.100000 * (double)(r + 1);
        char sid[SAMPLE_ID_MAX];
        snprintf(sid, sizeof(sid), "STUB_N%02d", r + 1);
        printf("%s{\"rank\": %d, \"row_idx\": %d, \"sample_id\": \"%s\", "
               "\"label_id\": %d, \"label_en\": ",
               ind2, r + 1, r, sid, lbl);
        print_json_escaped(stdout, STUB_CLASSES[lbl].en);
        printf(", \"label_zh\": ");
        print_json_escaped(stdout, STUB_CLASSES[lbl].zh);
        printf(", \"dist\": %.6f}%s%s", d, (r + 1 < opts->k) ? "," : "", nl);
    }
    printf("%s],%s", ind, nl);

    printf("%s\"ops\": {\"dist_calcs\": 0, \"comparisons\": 0, "
           "\"swaps_or_moves\": 0, \"extra_bytes\": 0},%s",
           ind, nl);
    printf("%s\"stub_mode\": true%s", ind, nl);
    printf("}\n");
    return 0;
}

int cli_handle_predict_batch(const CliPredictBatchOpts *opts) {
    RfeatHeader hdr;
    if (opts == NULL) {
        return 1;
    }
    if (!validate_rfeat_file(opts->feat_path, &hdr)) {
        return 1;
    }
    if (!check_file_readable(opts->meta_path, "--meta")) {
        return 1;
    }
    printf("{\"subcommand\":\"predict-batch\",\"stub_mode\":true,\"split\":\"%s\","
           "\"k\":%d,\"backend\":\"%s\",\"lookup\":\"%s\",\"n_samples\":%u,\"dim\":%u,"
           "\"out_pred\":",
           opts->split, opts->k, backend_to_str(opts->backend),
           lookup_to_str(opts->lookup), hdr.n_samples, hdr.dim);
    print_json_opt_str(stdout, opts->out_pred);
    printf(",\"out_cm\":");
    print_json_opt_str(stdout, opts->out_cm);
    printf(",\"out_err\":");
    print_json_opt_str(stdout, opts->out_err);
    printf(",\"note\":\"DEV/TEST STUB: production batch inference is owned by "
           "LWF (knn.c), HJC (confusion_matrix.c), and XDH (data_io.c).\"}\n");
    return 0;
}

int cli_handle_bench(const CliBenchOpts *opts) {
    RfeatHeader hdr;
    if (opts == NULL) {
        return 1;
    }
    if (!validate_rfeat_file(opts->feat_path, &hdr)) {
        return 1;
    }
    if (!check_file_readable(opts->meta_path, "--meta")) {
        return 1;
    }
    printf("{\"subcommand\":\"bench\",\"stub_mode\":true,\"k\":%d,\"trials\":%d,"
           "\"n_samples\":%u,\"dim\":%u,\"out_json\":",
           opts->k, opts->trials, hdr.n_samples, hdr.dim);
    print_json_opt_str(stdout, opts->out_json);
    printf(",\"note\":\"DEV/TEST STUB: production benchmark is owned by "
           "XDH (benchmark.c).\"}\n");
    return 0;
}

int cli_handle_dump_vec(const CliDumpVecOpts *opts) {
    RfeatHeader hdr;
    float *row0 = NULL;
    uint32_t limit = 0U;
    uint32_t j = 0U;

    if (opts == NULL) {
        return 1;
    }
    if (!check_file_readable(opts->meta_path, "--meta")) {
        return 1;
    }
    if (!read_rfeat_row0(opts->feat_path, &hdr, &row0)) {
        return 1;
    }

    limit = ((uint32_t)opts->head < hdr.dim) ? (uint32_t)opts->head : hdr.dim;
    printf("{\"subcommand\":\"dump-vec\",\"stub_mode\":true,\"sample_id\":");
    print_json_escaped(stdout, opts->sample_id);
    printf(",\"lookup\":\"%s\",\"head\":%d,\"n_samples\":%u,\"dim\":%u,\"row0_preview\":[",
           lookup_to_str(opts->lookup), opts->head, hdr.n_samples, hdr.dim);
    for (j = 0; j < limit; ++j) {
        printf("%s%.6f", (j > 0U) ? "," : "", (double)row0[j]);
    }
    free(row0);
    printf("],\"note\":\"DEV/TEST STUB: production sample_id lookup is owned by "
           "XDH (hash_table.c, data_io.c).\"}\n");
    return 0;
}

int cli_handle_graph_analyze(const CliGraphAnalyzeOpts *opts) {
    if (opts == NULL) {
        return 1;
    }
    if (!check_file_readable(opts->cm_csv_path, "--cm-csv")) {
        return 1;
    }
    printf("{\"subcommand\":\"graph-analyze\",\"stub_mode\":true,\"cm_csv\":");
    print_json_escaped(stdout, opts->cm_csv_path);
    printf(",\"top_m\":%d,\"out_json\":", opts->top_m);
    print_json_opt_str(stdout, opts->out_json);
    printf(",\"note\":\"DEV/TEST STUB: production confusion graph analysis is owned by "
           "XDH (confusion_graph.c).\"}\n");
    return 0;
}
