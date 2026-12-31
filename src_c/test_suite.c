/*
 * test_suite.c —— LWF 的 CLI 验收逻辑（test-ae / verify-equiv / select-k）
 *
 * 说明：本文件保留一个轻量、自包含的 RFEAT001 特征读取和 samples_meta.csv
 * 读取，兼容最小合成夹具（可无 row_idx、列序不同）；它只读特征/元数据，
 * 不读原图、不使用文件名或路径做标签预测。XDH 的 data_io 已合入，后续如需
 * 统一加载语义，可在不破坏这些夹具的前提下收敛到 data_io。
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "common.h"
#include "knn.h"
#include "test_suite.h"

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif

#define TS_LINE_MAX 4096
#define TS_MAX_FIELDS 8

static const char *const TS_CLASS_EN[NUM_CLASSES] = {
    "Black Spot", "Downy Mildew", "Dry Leaf", "Healthy Leaf", "Insect Hole"
};

/* 小端 uint32 读取（RFEAT001 头固定小端）。 */
static uint32_t ts_u32_le(const unsigned char *b) {
    return ((uint32_t)b[0]) | ((uint32_t)b[1] << 8) |
           ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

static void ts_json_string(FILE *out, const char *s) {
    const unsigned char *p = (const unsigned char *)s;
    fputc('"', out);
    while (p != NULL && *p != 0) {
        unsigned char c = *p++;
        if (c == '"' || c == '\\') { fputc('\\', out); fputc((int)c, out); }
        else if (c == '\n') fputs("\\n", out);
        else if (c == '\r') fputs("\\r", out);
        else if (c == '\t') fputs("\\t", out);
        else if (c < 0x20U) fprintf(out, "\\u%04x", (unsigned int)c);
        else fputc((int)c, out);
    }
    fputc('"', out);
}

/*
 * 输出可选路径字段。Windows 的 main(argc, argv) 中 argv 是 ANSI 代码页字节，
 * 直接写进 JSON 会破坏 UTF-8；这里只在 JSON 展示时转成 UTF-8，
 * 实际打开文件仍使用原始 opts->out_csv，保证中文路径也能正常写出。
 */
static void ts_json_opt_path(FILE *out, const char *s) {
    if (s == NULL) { fputs("null", out); return; }
#ifdef _WIN32
    {
        int wlen = MultiByteToWideChar(CP_ACP, 0, s, -1, NULL, 0);
        if (wlen > 0) {
            wchar_t *w = (wchar_t *)malloc((size_t)wlen * sizeof(wchar_t));
            if (w != NULL) {
                if (MultiByteToWideChar(CP_ACP, 0, s, -1, w, wlen) > 0) {
                    int ulen = WideCharToMultiByte(CP_UTF8, 0, w, -1, NULL, 0, NULL, NULL);
                    if (ulen > 0) {
                        char *u = (char *)malloc((size_t)ulen);
                        if (u != NULL) {
                            if (WideCharToMultiByte(CP_UTF8, 0, w, -1, u, ulen, NULL, NULL) > 0) {
                                ts_json_string(out, u);
                                free(u);
                                free(w);
                                return;
                            }
                            free(u);
                        }
                    }
                }
                free(w);
            }
        }
    }
#endif
    ts_json_string(out, s);
}

/* 输出一段近邻数组（JSON）。 */
static void ts_print_neighbors(FILE *out, const NeighborItem *items, size_t n) {
    size_t i;
    fputc('[', out);
    for (i = 0; i < n; ++i) {
        if (i > 0) fputc(',', out);
        fputs("{\"sample_id\":", out);
        ts_json_string(out, items[i].sample_id);
        fprintf(out, ",\"label_id\":%d,\"dist\":%.17g}",
                items[i].label_id, items[i].dist);
    }
    fputc(']', out);
}

/* 把一个 KnnResult + 近邻数组输出为 JSON 对象。 */
static void ts_print_result(FILE *out, const KnnResult *r,
                            const NeighborItem *items) {
    size_t c;
    fputs("{\"predicted_label\":", out);
    fprintf(out, "%d", r->predicted_label);
    fputs(",\"predicted_name\":", out);
    if (r->predicted_label >= 0 && r->predicted_label < NUM_CLASSES) {
        ts_json_string(out, TS_CLASS_EN[r->predicted_label]);
    } else {
        fputs("null", out);
    }
    fprintf(out, ",\"k_used\":%zu,\"neighbors\":", r->k_used);
    ts_print_neighbors(out, items, r->k_used);
    fputs(",\"votes\":[", out);
    for (c = 0; c < NUM_CLASSES; ++c) fprintf(out, "%s%zu", c ? "," : "", r->votes[c]);
    fputs("],\"dist_sums\":[", out);
    for (c = 0; c < NUM_CLASSES; ++c) fprintf(out, "%s%.17g", c ? "," : "", r->dist_sums[c]);
    fputs("],\"ops\":{", out);
    fprintf(out, "\"dist_calcs\":%llu,\"comparisons\":%llu,\"swaps_or_moves\":%llu,\"extra_bytes\":%zu}}",
            (unsigned long long)r->ops.dist_calcs,
            (unsigned long long)r->ops.comparisons,
            (unsigned long long)r->ops.swaps_or_moves,
            r->ops.extra_bytes);
}

/* ---------- 最小 RFEAT001 / samples_meta.csv 读取 ---------- */
typedef struct {
    float *data;
    uint32_t n_samples;
    uint32_t dim;
} TsFeatures;

typedef struct {
    char sample_id[SAMPLE_ID_MAX];
    int label_id;
    int split;                 /* 0=train, 1=val, 2=test */
} TsMetaRow;

typedef struct {
    TsFeatures feat;
    TsMetaRow *rows;
    size_t n_rows;
} TsDataset;

static int ts_load_features(const char *path, TsFeatures *out) {
    FILE *fp;
    unsigned char hdr[RFEAT_HEADER_BYTES];
    uint32_t version, n, dim, dtype;
    size_t count, bytes;
    float *data;

    memset(out, 0, sizeof *out);
    if (path == NULL) return -1;
    fp = fopen(path, "rb");
    if (fp == NULL) { fprintf(stderr, "test_suite: cannot open feature file %s\n", path); return -1; }
    if (fread(hdr, 1, sizeof hdr, fp) != sizeof hdr) {
        fprintf(stderr, "test_suite: truncated RFEAT001 header in %s\n", path);
        fclose(fp); return -1;
    }
    if (memcmp(hdr, RFEAT_MAGIC, 8) != 0) {
        fprintf(stderr, "test_suite: bad RFEAT001 magic in %s\n", path);
        fclose(fp); return -1;
    }
    version = ts_u32_le(hdr + 8);
    n = ts_u32_le(hdr + 12);
    dim = ts_u32_le(hdr + 16);
    dtype = ts_u32_le(hdr + 20);
    if (version != RFEAT_VERSION || dtype != RFEAT_DTYPE_F32 || n == 0U || dim == 0U) {
        fprintf(stderr, "test_suite: unsupported RFEAT001 header in %s\n", path);
        fclose(fp); return -1;
    }
    if ((size_t)n > SIZE_MAX / (size_t)dim) { fclose(fp); return -1; }
    count = (size_t)n * (size_t)dim;
    if (count > SIZE_MAX / sizeof(float)) { fclose(fp); return -1; }
    bytes = count * sizeof(float);
    data = (float *)malloc(bytes);
    if (data == NULL) { fclose(fp); return -1; }
    if (fread(data, 1, bytes, fp) != bytes) {
        fprintf(stderr, "test_suite: truncated RFEAT001 payload in %s\n", path);
        free(data); fclose(fp); return -1;
    }
    fclose(fp);
    out->data = data; out->n_samples = n; out->dim = dim;
    return 0;
}

static int ts_split_index(const char *s) {
    if (strcmp(s, "train") == 0) return 0;
    if (strcmp(s, "val") == 0) return 1;
    if (strcmp(s, "test") == 0) return 2;
    return -1;
}

static char *ts_trim(char *s) {
    size_t n;
    while (*s == ' ' || *s == '\t') s++;
    n = strlen(s);
    while (n > 0 && (s[n-1] == '\n' || s[n-1] == '\r' || s[n-1] == ' ' || s[n-1] == '\t')) {
        s[--n] = 0;
    }
    return s;
}

static int ts_split_csv(char *line, char **fields, int max_fields) {
    int n = 0;
    char *p = line;
    while (n < max_fields) {
        fields[n++] = p;
        char *comma = strchr(p, ',');
        if (comma == NULL) break;
        *comma = 0;
        p = comma + 1;
    }
    return n;
}

static int ts_load_meta(const char *path, TsMetaRow **out_rows, size_t *out_n,
                        size_t expected_rows) {
    FILE *fp;
    char line[TS_LINE_MAX];
    char *fields[TS_MAX_FIELDS];
    int nf, idx_id = -1, idx_split = -1, idx_label = -1, idx_row = -1;
    int i;
    TsMetaRow *rows = NULL;
    size_t n = 0, cap = 0;

    *out_rows = NULL; *out_n = 0;
    fp = fopen(path, "r");
    if (fp == NULL) { fprintf(stderr, "test_suite: cannot open meta file %s\n", path); return -1; }
    if (fgets(line, sizeof line, fp) == NULL) { fclose(fp); return -1; }
    if ((unsigned char)line[0] == 0xEFU && (unsigned char)line[1] == 0xBBU &&
        (unsigned char)line[2] == 0xBFU) {
        memmove(line, line + 3, strlen(line + 3) + 1);
    }
    nf = ts_split_csv(ts_trim(line), fields, TS_MAX_FIELDS);
    for (i = 0; i < nf; ++i) {
        char *name = ts_trim(fields[i]);
        if (strcmp(name, "sample_id") == 0) idx_id = i;
        else if (strcmp(name, "split") == 0) idx_split = i;
        else if (strcmp(name, "label_id") == 0) idx_label = i;
        else if (strcmp(name, "row_idx") == 0) idx_row = i;
    }
    if (idx_id < 0 || idx_split < 0 || idx_label < 0) {
        fprintf(stderr, "test_suite: meta CSV lacks sample_id/split/label_id: %s\n", path);
        fclose(fp); return -1;
    }
    while (fgets(line, sizeof line, fp) != NULL) {
        char *sid, *sp, *lab, *end;
        long label, row_no;
        int split;
        if (ts_trim(line)[0] == 0) continue;
        nf = ts_split_csv(line, fields, TS_MAX_FIELDS);
        if (idx_id >= nf || idx_split >= nf || idx_label >= nf) {
            fprintf(stderr, "test_suite: short meta CSV row %zu\n", n);
            fclose(fp); free(rows); return -1;
        }
        sid = ts_trim(fields[idx_id]);
        sp = ts_trim(fields[idx_split]);
        lab = ts_trim(fields[idx_label]);
        if (strlen(sid) >= SAMPLE_ID_MAX) { fclose(fp); free(rows); return -1; }
        split = ts_split_index(sp);
        if (split < 0) { fprintf(stderr, "test_suite: bad split '%s'\n", sp); fclose(fp); free(rows); return -1; }
        label = strtol(lab, &end, 10);
        if (end == lab || *end != 0 || label < 0 || label >= NUM_CLASSES) {
            fprintf(stderr, "test_suite: bad label_id '%s'\n", lab);
            fclose(fp); free(rows); return -1;
        }
        if (idx_row >= 0 && idx_row < nf) {
            char *rv = ts_trim(fields[idx_row]);
            row_no = strtol(rv, &end, 10);
            if (end == rv || *end != 0 || (size_t)row_no != n) {
                fprintf(stderr, "test_suite: meta row_idx is not sequential at row %zu\n", n);
                fclose(fp); free(rows); return -1;
            }
        }
        if (n == cap) {
            size_t new_cap = (cap == 0) ? 256 : cap * 2;
            TsMetaRow *tmp = (TsMetaRow *)realloc(rows, new_cap * sizeof *rows);
            if (tmp == NULL) { fclose(fp); free(rows); return -1; }
            rows = tmp; cap = new_cap;
        }
        memset(&rows[n], 0, sizeof rows[n]);
        (void)snprintf(rows[n].sample_id, sizeof rows[n].sample_id, "%s", sid);
        rows[n].label_id = (int)label;
        rows[n].split = split;
        n++;
    }
    fclose(fp);
    if (n != expected_rows) {
        fprintf(stderr, "test_suite: features have %zu rows but meta has %zu\n", expected_rows, n);
        free(rows); return -1;
    }
    *out_rows = rows; *out_n = n;
    return 0;
}

static int ts_load_dataset(const char *feat_path, const char *meta_path, TsDataset *out) {
    memset(out, 0, sizeof *out);
    if (ts_load_features(feat_path, &out->feat) != 0) return -1;
    if (ts_load_meta(meta_path, &out->rows, &out->n_rows, out->feat.n_samples) != 0) {
        free(out->feat.data); memset(out, 0, sizeof *out); return -1;
    }
    return 0;
}

static void ts_free_dataset(TsDataset *d) {
    if (d == NULL) return;
    free(d->feat.data); free(d->rows);
    memset(d, 0, sizeof *d);
}

/* 把某个 split 的行压紧成 KnnTrainSet 需要的连续数组。 */
typedef struct {
    float *features;
    int *labels;
    const char **ids;
    size_t n;
} TsView;

static int ts_build_view(const TsDataset *d, int split, TsView *out) {
    size_t i, n = 0, k = 0;
    memset(out, 0, sizeof *out);
    for (i = 0; i < d->n_rows; ++i) if (d->rows[i].split == split) n++;
    if (n == 0) return 0;
    out->features = (float *)malloc(n * (size_t)d->feat.dim * sizeof(float));
    out->labels = (int *)malloc(n * sizeof(int));
    out->ids = (const char **)malloc(n * sizeof(const char *));
    if (out->features == NULL || out->labels == NULL || out->ids == NULL) {
        free(out->features); free(out->labels); free(out->ids); memset(out, 0, sizeof *out); return -1;
    }
    for (i = 0; i < d->n_rows; ++i) {
        if (d->rows[i].split != split) continue;
        memcpy(out->features + k * (size_t)d->feat.dim,
               d->feat.data + i * (size_t)d->feat.dim,
               (size_t)d->feat.dim * sizeof(float));
        out->labels[k] = d->rows[i].label_id;
        out->ids[k] = d->rows[i].sample_id;
        k++;
    }
    out->n = n;
    return 0;
}

static void ts_free_view(TsView *v) {
    if (v == NULL) return;
    free(v->features); free(v->labels); free(v->ids);
    memset(v, 0, sizeof *v);
}

static void ts_make_train_set(const TsView *v, size_t dim, KnnTrainSet *train) {
    memset(train, 0, sizeof *train);
    train->features = v->features;
    train->labels = v->labels;
    train->sample_ids = (const char *const *)v->ids;
    train->n_train = v->n;
    train->dim = dim;
}

/* 比较两条近邻数组的字段和顺序。 */
static int ts_neighbors_equal(const NeighborItem *a, const NeighborItem *b, size_t n) {
    size_t i;
    for (i = 0; i < n; ++i) {
        if (a[i].row_idx != b[i].row_idx) return 0;
        if (strcmp(a[i].sample_id, b[i].sample_id) != 0) return 0;
        if (a[i].label_id != b[i].label_id) return 0;
        if (memcmp(&a[i].dist, &b[i].dist, sizeof(double)) != 0) return 0;
    }
    return 1;
}

/* ---------- test-ae ---------- */
int test_suite_run_test_ae(const CliTestAeOpts *opts) {
    float features[5][2] = { {4.0f, 0.0f}, {0.0f, 2.0f}, {1.0f, 0.0f},
                             {0.0f, -1.0f}, {0.0f, 0.0f} };
    const int labels[5] = {0, 1, 3, 1, 0};
    const char *ids[5] = {"A", "B", "C", "D", "E"};
    const float query[2] = {0.0f, 0.0f};
    KnnTrainSet train;
    NeighborItem n3[3], n1[1];
    KnnResult r3, r1;
    int rc3, rc1;
    FILE *trace_fp = NULL;

    if (opts == NULL) return 1;
    features[4][0] = (float)opts->e_dist;
    memset(&train, 0, sizeof train);
    train.features = &features[0][0];
    train.labels = labels;
    train.sample_ids = (const char *const *)ids;
    train.n_train = 5;
    train.dim = 2;
    /* --trace 时先把真实逐步日志写入临时流：既回显到 stderr，也放进 JSON 的 trace_steps。 */
    if (opts->trace) {
        trace_fp = tmpfile();
        if (trace_fp == NULL) { fprintf(stderr, "test_suite: cannot create trace temp file\n"); return 1; }
    }
    rc3 = knn_predict_one(&train, query, 3, KNN_BACKEND_HEAP, n3, 3, &r3,
                          trace_fp);
    rc1 = knn_predict_one(&train, query, 1, KNN_BACKEND_HEAP, n1, 1, &r1, NULL);
    if (rc3 != KNN_OK || rc1 != KNN_OK) {
        fprintf(stderr, "test_suite: test-ae real heap/knn call failed (rc3=%d rc1=%d)\n", rc3, rc1);
        if (trace_fp != NULL) fclose(trace_fp);
        return 1;
    }
    printf("{\"subcommand\":\"test-ae\",\"stub_mode\":false,\"e_dist\":%.6f,\"trace\":%s,\"k3\":",
           opts->e_dist, opts->trace ? "true" : "false");
    ts_print_result(stdout, &r3, n3);
    fputs(",\"k1\":", stdout);
    ts_print_result(stdout, &r1, n1);
    if (trace_fp != NULL) {
        char buf[4096];
        int first = 1;
        fputs(",\"trace_steps\":[", stdout);
        rewind(trace_fp);
        while (fgets(buf, sizeof buf, trace_fp) != NULL) {
            size_t len = strlen(buf);
            while (len > 0 && (buf[len - 1] == '\n' || buf[len - 1] == '\r')) buf[--len] = 0;
            if (len == 0) continue;
            if (!first) fputc(',', stdout);
            ts_json_string(stdout, buf);
            first = 0;
            fputs(buf, stderr);
            fputc('\n', stderr);
        }
        fputc(']', stdout);
        fclose(trace_fp);
    }
    fputs("}\n", stdout);
    return 0;
}

/* ---------- verify-equiv ---------- */
int test_suite_run_verify_equiv(const CliVerifyEquivOpts *opts) {
    TsDataset d;
    TsView train;
    KnnTrainSet tr;
    NeighborItem *ns = NULL, *nh = NULL;
    KnnResult rs, rh;
    size_t i, n_test = 0, k, k_used, errors = 0, pred_mis = 0, nb_mis = 0;
    size_t votes_mis = 0, sums_mis = 0, kused_mis = 0;
    int rc = 1;

    if (opts == NULL || opts->feat_path == NULL || opts->meta_path == NULL || opts->k <= 0) return 1;
    if (ts_load_dataset(opts->feat_path, opts->meta_path, &d) != 0) return 1;
    if (ts_build_view(&d, 0, &train) != 0 || train.n == 0) {
        fprintf(stderr, "test_suite: verify-equiv has no train rows\n");
        ts_free_dataset(&d); return 1;
    }
    ts_make_train_set(&train, d.feat.dim, &tr);
    k = (size_t)opts->k;
    k_used = (k < train.n) ? k : train.n;
    ns = (NeighborItem *)malloc(k_used * sizeof *ns);
    nh = (NeighborItem *)malloc(k_used * sizeof *nh);
    if (ns == NULL || nh == NULL) { free(ns); free(nh); ts_free_view(&train); ts_free_dataset(&d); return 1; }
    for (i = 0; i < d.n_rows; ++i) {
        const float *query;
        int rcs, rch, c;
        int votes_bad = 0, sums_bad = 0;
        if (d.rows[i].split != 2) continue;
        n_test++;
        query = d.feat.data + i * (size_t)d.feat.dim;
        rcs = knn_predict_one(&tr, query, k, KNN_BACKEND_SORT, ns, k_used, &rs, NULL);
        rch = knn_predict_one(&tr, query, k, KNN_BACKEND_HEAP, nh, k_used, &rh, NULL);
        if (rcs != KNN_OK || rch != KNN_OK) { errors++; continue; }
        if (rs.predicted_label != rh.predicted_label) pred_mis++;
        if (rs.k_used != rh.k_used) kused_mis++;
        for (c = 0; c < NUM_CLASSES; ++c) {
            if (rs.votes[c] != rh.votes[c]) votes_bad = 1;
            if (memcmp(&rs.dist_sums[c], &rh.dist_sums[c], sizeof(double)) != 0) sums_bad = 1;
        }
        votes_mis += (size_t)votes_bad; sums_mis += (size_t)sums_bad;
        if (!ts_neighbors_equal(ns, nh, k_used)) nb_mis++;
    }
    printf("{\"subcommand\":\"verify-equiv\",\"stub_mode\":false,\"k\":%d,\"k_used\":%zu,",
           opts->k, k_used);
    printf("\"n_train\":%zu,\"n_test\":%zu,\"dim\":%u,\"queries_checked\":%zu,\"errors\":%zu,",
           train.n, n_test, (unsigned)d.feat.dim, n_test, errors);
    printf("\"k_used_mismatch\":%zu,\"prediction_mismatch\":%zu,\"neighbor_mismatch\":%zu,",
           kused_mis, pred_mis, nb_mis);
    printf("\"votes_mismatch\":%zu,\"dist_sums_mismatch\":%zu,\"equivalent\":%s}\n",
           votes_mis, sums_mis,
           (n_test > 0 && errors == 0 && pred_mis == 0 && nb_mis == 0 &&
            votes_mis == 0 && sums_mis == 0 && kused_mis == 0) ? "true" : "false");
    rc = (n_test > 0 && errors == 0 && pred_mis == 0 && nb_mis == 0 &&
          votes_mis == 0 && sums_mis == 0 && kused_mis == 0) ? 0 : 1;
    free(ns); free(nh); ts_free_view(&train); ts_free_dataset(&d);
    return rc;
}

/* ---------- select-k ---------- */
int test_suite_run_select_k(const CliSelectKOpts *opts) {
    TsDataset d;
    TsView train, val;
    KnnTrainSet tr;
    KnnKScore *scores = NULL;
    size_t *ks = NULL;
    size_t i, best = 0, selected_i = SIZE_MAX;
    FILE *csv = NULL;
    int rc = 1, sret;

    if (opts == NULL || opts->feat_path == NULL || opts->meta_path == NULL ||
        opts->n_ks == 0 || opts->n_ks > ROSE_MAX_KS) return 1;
    if (ts_load_dataset(opts->feat_path, opts->meta_path, &d) != 0) return 1;
    if (ts_build_view(&d, 0, &train) != 0 || ts_build_view(&d, 1, &val) != 0 ||
        train.n == 0 || val.n == 0) {
        fprintf(stderr, "test_suite: select-k needs non-empty train and val rows\n");
        ts_free_view(&train); ts_free_view(&val); ts_free_dataset(&d); return 1;
    }
    ks = (size_t *)malloc(opts->n_ks * sizeof *ks);
    scores = (KnnKScore *)calloc(opts->n_ks, sizeof *scores);
    if (ks == NULL || scores == NULL) { free(ks); free(scores); ts_free_view(&train); ts_free_view(&val); ts_free_dataset(&d); return 1; }
    for (i = 0; i < opts->n_ks; ++i) {
        if (opts->ks[i] <= 0) { free(ks); free(scores); ts_free_view(&train); ts_free_view(&val); ts_free_dataset(&d); return 1; }
        ks[i] = (size_t)opts->ks[i];
    }
    ts_make_train_set(&train, d.feat.dim, &tr);
    sret = knn_select_k(&tr, val.features, val.labels, val.n, ks, opts->n_ks,
                        KNN_BACKEND_HEAP, scores, opts->n_ks, &best);
    if (sret != KNN_OK) {
        fprintf(stderr, "test_suite: select-k failed (rc=%d)\n", sret);
        free(ks); free(scores); ts_free_view(&train); ts_free_view(&val); ts_free_dataset(&d); return 1;
    }
    /*
     * --ks 允许重复值；knn_select_k 在正确数和有效 K 都相同时保留先出现的候选，
     * 所以 CSV 的 selected 只标记第一个等于 best 的候选行。
     */
    for (i = 0; i < opts->n_ks; ++i) {
        if (ks[i] == best) { selected_i = i; break; }
    }
    /* 先打开输出文件再打印成功 JSON：路径不可写时不应留下“成功形状”的 stdout。 */
    if (opts->out_csv != NULL && opts->out_csv[0] != 0) {
        csv = fopen(opts->out_csv, "w");
        if (csv == NULL) {
            fprintf(stderr, "test_suite: cannot write %s\n", opts->out_csv);
            free(ks); free(scores); ts_free_view(&train); ts_free_view(&val); ts_free_dataset(&d); return 1;
        }
    }
    printf("{\"subcommand\":\"select-k\",\"stub_mode\":false,\"backend\":\"heap\",");
    printf("\"n_train\":%zu,\"n_val\":%zu,\"dim\":%u,\"scores\":[",
           train.n, val.n, (unsigned)d.feat.dim);
    for (i = 0; i < opts->n_ks; ++i) {
        printf("%s{\"k_requested\":%d,\"k_used\":%zu,\"correct\":%zu,\"total\":%zu,\"accuracy\":%.17g}",
               i ? "," : "", opts->ks[i], scores[i].k_used, scores[i].correct,
               scores[i].total, scores[i].accuracy);
    }
    printf("],\"best_k\":%zu,\"out_csv\":", best);
    ts_json_opt_path(stdout, opts->out_csv);
    printf("}\n");
    if (csv != NULL) {
        fputs("k_requested,k_used,correct,total,accuracy,selected\n", csv);
        for (i = 0; i < opts->n_ks; ++i) {
            fprintf(csv, "%d,%zu,%zu,%zu,%.17g,%d\n", opts->ks[i], scores[i].k_used,
                    scores[i].correct, scores[i].total, scores[i].accuracy,
                    (i == selected_i) ? 1 : 0);
        }
        fclose(csv);
    }
    rc = 0;
    free(ks); free(scores); ts_free_view(&train); ts_free_view(&val); ts_free_dataset(&d);
    return rc;
}
