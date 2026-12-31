/*
 * engine_bridge.c —— 真实 CLI handler 桥接层（Line B 正式主线）
 *
 * 把 CHY 的 CLI 路由（main.c）接到团队各模块的真实实现上：
 *   - XDH：data_io（RFEAT001 读取）、hash_table、seq_list、benchmark、timer
 *   - LWF：knn、max_heap
 *   - HJC：label_map、confusion_matrix
 *   - ★ConfusionGraph：confusion_graph.c
 *
 * 负责的 5 个子命令：predict-one / predict-batch / bench / dump-vec / graph-analyze。
 * test-ds 在 ds_selftest.c，test-ae / verify-equiv / select-k 在 cli_bridge.c + test_suite.c。
 *
 * 防泄漏红线：knn_predict_one 的入参只有 KnnTrainSet 与查询特征指针，本文件在调用
 * knn_predict_one 之前也只传 ctx.fm.data 里的特征向量，绝不传文件路径、文件名或
 * 查询样本的真实标签。
 */
#include <errno.h>
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <direct.h>
#define ROSE_BRIDGE_MKDIR_ONE(p) _mkdir(p)
#else
#include <sys/stat.h>
#include <sys/types.h>
#define ROSE_BRIDGE_MKDIR_ONE(p) mkdir((p), 0755)
#endif

#include "benchmark.h"
#include "cli_handlers.h"
#include "common.h"
#include "confusion_graph.h"
#include "confusion_matrix.h"
#include "data_io.h"
#include "hash_table.h"
#include "knn.h"
#include "label_map.h"
#include "seq_list.h"
#include "timer.h"

#define BRIDGE_LINE_MAX   4096
#define BRIDGE_MAX_FIELDS 16

/* ========================================================================== */
/* 通用小工具                                                                  */
/* ========================================================================== */

static int bridge_mkdir_one(const char *path)
{
    int rc = ROSE_BRIDGE_MKDIR_ONE(path);
    if (rc == 0 || errno == EEXIST) {
        return 0;
    }
    return -1;
}

/* 确保 file_path 的父目录存在（逐级 mkdir，已存在忽略）。 */
static int bridge_ensure_parent_dirs(const char *file_path)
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
                if (bridge_mkdir_one(dir) != 0) {
                    return -1;
                }
            }
            dir[i] = saved;
        }
    }
    return 0;
}

static char *bridge_trim(char *s)
{
    while (*s == ' ' || *s == '\t' || *s == '\r' || *s == '\n') {
        s++;
    }
    size_t n = strlen(s);
    while (n > 0 && (s[n - 1] == ' ' || s[n - 1] == '\t' ||
                     s[n - 1] == '\r' || s[n - 1] == '\n')) {
        s[--n] = '\0';
    }
    return s;
}

/* 按逗号原地切分；返回字段数，字段数超过 max_fields 返回 -1。 */
static int bridge_split_fields(char *line, char **fields, int max_fields)
{
    int n = 0;
    char *p = line;
    for (;;) {
        if (n >= max_fields) {
            return -1;
        }
        fields[n++] = p;
        char *comma = strchr(p, ',');
        if (comma == NULL) {
            break;
        }
        *comma = '\0';
        p = comma + 1;
    }
    return n;
}

static int bridge_parse_u32(const char *s, uint32_t *out)
{
    if (s == NULL || *s == '\0') {
        return -1;
    }
    for (const char *p = s; *p != '\0'; ++p) {
        if (*p < '0' || *p > '9') {
            return -1;
        }
    }
    errno = 0;
    char *end = NULL;
    unsigned long long v = strtoull(s, &end, 10);
    if (errno != 0 || end == s || *end != '\0' || v > (unsigned long long)UINT32_MAX) {
        return -1;
    }
    *out = (uint32_t)v;
    return 0;
}

static int bridge_parse_label(const char *s, int *out)
{
    uint32_t v = 0;
    if (bridge_parse_u32(s, &v) != 0 || v >= (uint32_t)NUM_CLASSES) {
        return -1;
    }
    *out = (int)v;
    return 0;
}

static void bridge_json_string(FILE *out, const char *s)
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
            } else if (c == '\r') {
                fputs("\\r", out);
            } else if (c == '\t') {
                fputs("\\t", out);
            } else if (c < 0x20u) {
                fprintf(out, "\\u%04x", (unsigned)c);
            } else {
                fputc((int)c, out);
            }
        }
    }
    fputc('"', out);
}

/* ========================================================================== */
/* 宽容 samples_meta.csv 加载器（按表头列名查找，兼容无 row_idx 的测试夹具）      */
/* ========================================================================== */

typedef struct {
    uint32_t row_idx;                 /* = 数据行序号（即 .bin 全局行号） */
    char sample_id[SAMPLE_ID_MAX];
    char split[8];                    /* "train" | "val" | "test" */
    int label_id;                     /* 0..4 */
    char rel_path[REL_PATH_MAX];      /* 无该列时为空串 */
} BridgeMetaRow;

static int bridge_load_meta(const char *path, BridgeMetaRow **out_rows, size_t *out_n,
                            size_t expected_n)
{
    *out_rows = NULL;
    *out_n = 0;
    if (path == NULL || expected_n == 0) {
        return -1;
    }
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "rose_engine: cannot open meta file '%s'\n", path);
        return -1;
    }

    char line[BRIDGE_LINE_MAX];
    char *fields[BRIDGE_MAX_FIELDS];

    if (fgets(line, (int)sizeof(line), fp) == NULL) {
        fprintf(stderr, "rose_engine: empty meta file '%s'\n", path);
        fclose(fp);
        return -1;
    }
    if ((unsigned char)line[0] == 0xEFu && (unsigned char)line[1] == 0xBBu &&
        (unsigned char)line[2] == 0xBFu) {
        memmove(line, line + 3, strlen(line + 3) + 1u);
    }
    int nf = bridge_split_fields(bridge_trim(line), fields, BRIDGE_MAX_FIELDS);
    if (nf <= 0) {
        fclose(fp);
        return -1;
    }

    int idx_id = -1, idx_split = -1, idx_label = -1, idx_row = -1, idx_rel = -1;
    for (int i = 0; i < nf; ++i) {
        char *name = bridge_trim(fields[i]);
        if (idx_id < 0 && strcmp(name, "sample_id") == 0) {
            idx_id = i;
        } else if (idx_split < 0 && strcmp(name, "split") == 0) {
            idx_split = i;
        } else if (idx_label < 0 && strcmp(name, "label_id") == 0) {
            idx_label = i;
        } else if (idx_row < 0 && strcmp(name, "row_idx") == 0) {
            idx_row = i;
        } else if (idx_rel < 0 && strcmp(name, "rel_path") == 0) {
            idx_rel = i;
        }
    }
    if (idx_id < 0 || idx_split < 0 || idx_label < 0) {
        fprintf(stderr, "rose_engine: meta header must contain sample_id, split, label_id ('%s')\n", path);
        fclose(fp);
        return -1;
    }

    BridgeMetaRow *rows = NULL;
    size_t n = 0, cap = 0;
    int rc = 0;

    while (fgets(line, (int)sizeof(line), fp) != NULL) {
        size_t len = strlen(line);
        if (len == sizeof(line) - 1u && line[len - 1u] != '\n' && !feof(fp)) {
            rc = -1; /* 超长行，防截断错位 */
            break;
        }
        char *p = bridge_trim(line);
        if (*p == '\0') {
            continue;
        }
        int cnt = bridge_split_fields(p, fields, BRIDGE_MAX_FIELDS);
        if (cnt <= 0 || idx_id >= cnt || idx_split >= cnt || idx_label >= cnt) {
            rc = -1;
            break;
        }
        if ((idx_row >= 0 && idx_row >= cnt) || (idx_rel >= 0 && idx_rel >= cnt)) {
            rc = -1;
            break;
        }

        const char *sid = bridge_trim(fields[idx_id]);
        const char *spl = bridge_trim(fields[idx_split]);
        const char *lab = bridge_trim(fields[idx_label]);
        size_t sid_len = strlen(sid);
        if (sid_len == 0 || sid_len >= SAMPLE_ID_MAX) {
            rc = -1;
            break;
        }
        if (strcmp(spl, "train") != 0 && strcmp(spl, "val") != 0 && strcmp(spl, "test") != 0) {
            rc = -1;
            break;
        }
        int label = -1;
        if (bridge_parse_label(lab, &label) != 0) {
            rc = -1;
            break;
        }
        if (idx_row >= 0) {
            uint32_t ridx = 0;
            if (bridge_parse_u32(bridge_trim(fields[idx_row]), &ridx) != 0 ||
                (size_t)ridx != n) {
                rc = -1;
                break;
            }
        }
        const char *rel = "";
        if (idx_rel >= 0) {
            rel = bridge_trim(fields[idx_rel]);
            if (strlen(rel) >= REL_PATH_MAX) {
                rc = -1;
                break;
            }
        }
        if (n >= expected_n) {
            rc = -1; /* 数据行多于特征行数 */
            break;
        }
        if (n == cap) {
            size_t new_cap = (cap == 0) ? 64u : cap * 2u;
            if (new_cap > SIZE_MAX / sizeof(*rows)) {
                rc = -1;
                break;
            }
            BridgeMetaRow *grown = (BridgeMetaRow *)realloc(rows, new_cap * sizeof(*rows));
            if (grown == NULL) {
                rc = -1;
                break;
            }
            rows = grown;
            cap = new_cap;
        }
        BridgeMetaRow *r = &rows[n];
        memset(r, 0, sizeof(*r));
        r->row_idx = (uint32_t)n;
        memcpy(r->sample_id, sid, sid_len + 1u);
        memcpy(r->split, spl, strlen(spl) + 1u);
        r->label_id = label;
        memcpy(r->rel_path, rel, strlen(rel) + 1u);
        n++;
    }
    if (ferror(fp)) {
        rc = -1;
    }
    fclose(fp);

    if (rc != 0 || n != expected_n) {
        fprintf(stderr, "rose_engine: meta file '%s' has %zu rows, expected %zu (rc=%d)\n",
                path, n, expected_n, rc);
        free(rows);
        return -1;
    }
    *out_rows = rows;
    *out_n = n;
    return 0;
}

/* ========================================================================== */
/* BridgeCtx：特征库 + 元数据 + 全库索引 + 训练子集压缩视图                      */
/* ========================================================================== */

typedef struct {
    FeatureMatrix fm;
    BridgeMetaRow *meta;
    size_t n_meta;

    SeqList sl_all;      /* 全部样本记录（全局 row_idx = 行号） */
    HashTable ht_all;    /* 全部 sample_id -> 全局 row_idx */

    size_t n_train;
    float *train_feats;          /* 连续训练矩阵 n_train * dim */
    int *train_labels;
    const char **train_ids;
    SampleRecord *train_records; /* 供 benchmark 的 train_records 参数使用 */
    uint32_t *train_orig_row;    /* 训练压缩下标 t -> 全库行号 */
    KnnTrainSet kts;
} BridgeCtx;

static size_t bridge_bucket_count(size_t n)
{
    return (2u * n > 4999u) ? (2u * n + 1u) : 4999u;
}

static void bridge_ctx_free(BridgeCtx *ctx)
{
    if (ctx == NULL) {
        return;
    }
    free(ctx->train_feats);
    free(ctx->train_labels);
    free(ctx->train_ids);
    free(ctx->train_records);
    free(ctx->train_orig_row);
    ht_free(&ctx->ht_all);
    sl_free(&ctx->sl_all);
    free(ctx->meta);
    free_features_bin(&ctx->fm);
    memset(ctx, 0, sizeof(*ctx));
}

static int bridge_ctx_init(BridgeCtx *ctx, const char *feat_path, const char *meta_path)
{
    memset(ctx, 0, sizeof(*ctx));
    if (load_features_bin(feat_path, &ctx->fm) != 0) {
        fprintf(stderr, "rose_engine: cannot load feature file '%s'\n",
                feat_path != NULL ? feat_path : "(null)");
        return -1;
    }
    if (bridge_load_meta(meta_path, &ctx->meta, &ctx->n_meta, (size_t)ctx->fm.n_samples) != 0) {
        bridge_ctx_free(ctx);
        return -1;
    }

    size_t n = ctx->n_meta;
    size_t dim = (size_t)ctx->fm.dim;

    sl_init(&ctx->sl_all);
    for (size_t i = 0; i < n; ++i) {
        SampleRecord rec;
        memset(&rec, 0, sizeof(rec));
        rec.row_idx = (uint32_t)i;
        memcpy(rec.sample_id, ctx->meta[i].sample_id, sizeof(rec.sample_id));
        memcpy(rec.split, ctx->meta[i].split, sizeof(rec.split));
        rec.label_id = ctx->meta[i].label_id;
        memcpy(rec.rel_path, ctx->meta[i].rel_path, sizeof(rec.rel_path));
        if (sl_push(&ctx->sl_all, &rec) != 0) {
            fprintf(stderr, "rose_engine: out of memory building SeqList\n");
            bridge_ctx_free(ctx);
            return -1;
        }
    }

    size_t bc = bridge_bucket_count(n);
    if (ht_init(&ctx->ht_all, bc, NULL) != 0) {
        fprintf(stderr, "rose_engine: ht_init failed (bucket_count=%zu)\n", bc);
        bridge_ctx_free(ctx);
        return -1;
    }
    for (size_t i = 0; i < n; ++i) {
        if (ht_insert(&ctx->ht_all, ctx->meta[i].sample_id, (uint32_t)i, NULL) != 0) {
            fprintf(stderr, "rose_engine: ht_insert failed for sample_id '%s'\n",
                    ctx->meta[i].sample_id);
            bridge_ctx_free(ctx);
            return -1;
        }
    }

    size_t n_train = 0;
    for (size_t i = 0; i < n; ++i) {
        if (strcmp(ctx->meta[i].split, "train") == 0) {
            n_train++;
        }
    }
    if (n_train == 0 || dim == 0 || n_train > SIZE_MAX / dim) {
        fprintf(stderr, "rose_engine: invalid train split (n_train=%zu, dim=%zu)\n", n_train, dim);
        bridge_ctx_free(ctx);
        return -1;
    }

    ctx->train_feats = (float *)malloc(n_train * dim * sizeof(float));
    ctx->train_labels = (int *)malloc(n_train * sizeof(int));
    ctx->train_ids = (const char **)malloc(n_train * sizeof(const char *));
    ctx->train_records = (SampleRecord *)malloc(n_train * sizeof(SampleRecord));
    ctx->train_orig_row = (uint32_t *)malloc(n_train * sizeof(uint32_t));
    if (ctx->train_feats == NULL || ctx->train_labels == NULL || ctx->train_ids == NULL ||
        ctx->train_records == NULL || ctx->train_orig_row == NULL) {
        fprintf(stderr, "rose_engine: out of memory building train view\n");
        bridge_ctx_free(ctx);
        return -1;
    }

    size_t t = 0;
    for (size_t i = 0; i < n; ++i) {
        if (strcmp(ctx->meta[i].split, "train") != 0) {
            continue;
        }
        memcpy(ctx->train_feats + t * dim, ctx->fm.data + i * dim, dim * sizeof(float));
        ctx->train_labels[t] = ctx->meta[i].label_id;
        ctx->train_ids[t] = ctx->meta[i].sample_id;
        SampleRecord *rec = &ctx->train_records[t];
        memset(rec, 0, sizeof(*rec));
        rec->row_idx = (uint32_t)i;
        memcpy(rec->sample_id, ctx->meta[i].sample_id, sizeof(rec->sample_id));
        memcpy(rec->split, ctx->meta[i].split, sizeof(rec->split));
        rec->label_id = ctx->meta[i].label_id;
        memcpy(rec->rel_path, ctx->meta[i].rel_path, sizeof(rec->rel_path));
        ctx->train_orig_row[t] = (uint32_t)i;
        t++;
    }
    ctx->n_train = n_train;
    ctx->kts.features = ctx->train_feats;
    ctx->kts.labels = ctx->train_labels;
    ctx->kts.sample_ids = (const char *const *)ctx->train_ids;
    ctx->kts.n_train = n_train;
    ctx->kts.dim = dim;
    return 0;
}

/* 按 --lookup 指定的策略把 sample_id 映射回全库行号（真实执行哈希链或顺序扫描）。 */
static int bridge_lookup_row(const BridgeCtx *ctx, RoseLookup lookup, const char *sample_id,
                             uint32_t *out_row, OpsCounter *ops)
{
    if (lookup == ROSE_LOOKUP_HASH) {
        return ht_find(&ctx->ht_all, sample_id, out_row, ops) == 0 ? 0 : -1;
    }
    int64_t r = sl_find_linear(&ctx->sl_all, sample_id, ops);
    if (r < 0) {
        return -1;
    }
    *out_row = (uint32_t)r;
    return 0;
}

static const char *bridge_backend_str(RoseBackend b)
{
    return (b == ROSE_BACKEND_SORT) ? "sort" : "heap";
}

static const char *bridge_lookup_str(RoseLookup l)
{
    return (l == ROSE_LOOKUP_SCAN) ? "scan" : "hash";
}

/* ========================================================================== */
/* predict-one                                                                */
/* ========================================================================== */

int cli_handle_predict_one(const CliPredictOneOpts *opts)
{
    if (opts == NULL || opts->feat_path == NULL || opts->meta_path == NULL ||
        opts->query_path == NULL || opts->k <= 0) {
        return 1;
    }

    BridgeCtx ctx;
    if (bridge_ctx_init(&ctx, opts->feat_path, opts->meta_path) != 0) {
        return 1;
    }

    FeatureMatrix qfm;
    if (load_features_bin(opts->query_path, &qfm) != 0) {
        fprintf(stderr, "rose_engine predict-one: cannot read query feature file '%s'\n",
                opts->query_path);
        bridge_ctx_free(&ctx);
        return 1;
    }
    if (qfm.n_samples != 1u || qfm.dim != ctx.fm.dim) {
        fprintf(stderr,
                "rose_engine predict-one: query must be n_samples=1 and dim=%u (got n=%u dim=%u)\n",
                ctx.fm.dim, qfm.n_samples, qfm.dim);
        free_features_bin(&qfm);
        bridge_ctx_free(&ctx);
        return 1;
    }

    size_t k_req = (size_t)opts->k;
    size_t k_cap = (k_req < ctx.n_train) ? k_req : ctx.n_train;
    NeighborItem *nb = (NeighborItem *)malloc(k_cap * sizeof(*nb));
    if (nb == NULL) {
        fprintf(stderr, "rose_engine predict-one: out of memory\n");
        free_features_bin(&qfm);
        bridge_ctx_free(&ctx);
        return 1;
    }

    KnnResult kr;
    memset(&kr, 0, sizeof(kr));
    KnnBackend kb = (opts->backend == ROSE_BACKEND_SORT) ? KNN_BACKEND_SORT : KNN_BACKEND_HEAP;
    /* 只传特征向量 qfm.data；不传路径、文件名或查询标签。 */
    int rc = knn_predict_one(&ctx.kts, qfm.data, k_req, kb, nb, k_cap, &kr, NULL);
    if (rc != KNN_OK) {
        fprintf(stderr, "rose_engine predict-one: knn_predict_one failed (rc=%d)\n", rc);
        free(nb);
        free_features_bin(&qfm);
        bridge_ctx_free(&ctx);
        return 1;
    }

    uint32_t *grows = NULL;
    if (kr.k_used > 0) {
        grows = (uint32_t *)malloc(kr.k_used * sizeof(*grows));
        if (grows == NULL) {
            fprintf(stderr, "rose_engine predict-one: out of memory\n");
            free(nb);
            free_features_bin(&qfm);
            bridge_ctx_free(&ctx);
            return 1;
        }
    }

    /* 用 --lookup 指定的策略把每个近邻的 sample_id 查回全库 row_idx（真实走哈希/扫描路径）。 */
    OpsCounter lookup_ops;
    ops_counter_reset(&lookup_ops);
    for (size_t t = 0; t < kr.k_used; ++t) {
        uint32_t row = 0;
        int ok = bridge_lookup_row(&ctx, opts->lookup, nb[t].sample_id, &row, &lookup_ops);
        if (ok != 0 || row >= ctx.n_meta ||
            strcmp(ctx.meta[row].sample_id, nb[t].sample_id) != 0) {
            row = ctx.train_orig_row[nb[t].row_idx];
            fprintf(stderr,
                    "rose_engine predict-one: warning: lookup fallback for sample_id '%s'\n",
                    nb[t].sample_id);
        }
        grows[t] = row;
    }

    int pretty = opts->pretty_json;
    const char *nl = pretty ? "\n" : "";
    const char *i1 = pretty ? "  " : "";
    const char *i2 = pretty ? "    " : "";

    printf("{%s", nl);
    printf("%s\"pred_label_id\": %d,%s", i1, kr.predicted_label, nl);
    printf("%s\"pred_label_en\": ", i1);
    bridge_json_string(stdout, label_en(kr.predicted_label));
    printf(",%s", nl);
    printf("%s\"pred_label_zh\": ", i1);
    bridge_json_string(stdout, label_cn(kr.predicted_label));
    printf(",%s", nl);
    printf("%s\"k\": %d,%s", i1, opts->k, nl);
    printf("%s\"k_used\": %zu,%s", i1, kr.k_used, nl);
    printf("%s\"backend\": \"%s\",%s", i1, bridge_backend_str(opts->backend), nl);
    printf("%s\"lookup\": \"%s\",%s", i1, bridge_lookup_str(opts->lookup), nl);

    printf("%s\"votes\": [", i1);
    for (int c = 0; c < NUM_CLASSES; ++c) {
        printf("%s%llu", c > 0 ? "," : "", (unsigned long long)kr.votes[c]);
    }
    printf("],%s", nl);

    printf("%s\"dist_sums\": [", i1);
    for (int c = 0; c < NUM_CLASSES; ++c) {
        printf("%s%.17g", c > 0 ? "," : "", kr.dist_sums[c]);
    }
    printf("],%s", nl);

    printf("%s\"neighbors\": [", i1);
    for (size_t t = 0; t < kr.k_used; ++t) {
        if (t > 0) {
            printf(",");
        }
        if (pretty) {
            printf("%s", nl);
        }
        printf("%s{\"rank\": %zu, \"row_idx\": %u, \"sample_id\": ",
               pretty ? i2 : "", t + 1u, grows[t]);
        bridge_json_string(stdout, nb[t].sample_id);
        printf(", \"label_id\": %d, \"label_en\": ", nb[t].label_id);
        bridge_json_string(stdout, label_en(nb[t].label_id));
        printf(", \"label_zh\": ");
        bridge_json_string(stdout, label_cn(nb[t].label_id));
        printf(", \"dist\": %.17g}", nb[t].dist);
    }
    if (pretty && kr.k_used > 0) {
        printf("%s", nl);
    }
    printf("],%s", nl);

    printf("%s\"ops\": {\"dist_calcs\": %llu, \"comparisons\": %llu, "
           "\"swaps_or_moves\": %llu, \"extra_bytes\": %zu},%s",
           i1,
           (unsigned long long)kr.ops.dist_calcs,
           (unsigned long long)kr.ops.comparisons,
           (unsigned long long)kr.ops.swaps_or_moves,
           kr.ops.extra_bytes, nl);
    printf("%s\"stub_mode\": false%s", i1, nl);
    printf("}\n");

    free(grows);
    free(nb);
    free_features_bin(&qfm);
    bridge_ctx_free(&ctx);
    return 0;
}

/* ========================================================================== */
/* predict-batch                                                              */
/* ========================================================================== */

static void bridge_default_out_name(char *buf, size_t bufsz, const char *kind,
                                    uint32_t dim, const char *split)
{
    snprintf(buf, bufsz, "outputs/%s_%ud_%s.csv", kind, (unsigned)dim, split);
}

int cli_handle_predict_batch(const CliPredictBatchOpts *opts)
{
    if (opts == NULL || opts->feat_path == NULL || opts->meta_path == NULL ||
        opts->split == NULL || opts->k <= 0) {
        return 1;
    }

    BridgeCtx ctx;
    if (bridge_ctx_init(&ctx, opts->feat_path, opts->meta_path) != 0) {
        return 1;
    }

    char def_pred[256], def_cm[256], def_err[256];
    const char *out_pred = opts->out_pred;
    const char *out_cm = opts->out_cm;
    const char *out_err = opts->out_err;
    int need_defaults = 0;
    if (out_pred == NULL) {
        bridge_default_out_name(def_pred, sizeof(def_pred), "pred", ctx.fm.dim, opts->split);
        out_pred = def_pred;
        need_defaults = 1;
    }
    if (out_cm == NULL) {
        bridge_default_out_name(def_cm, sizeof(def_cm), "cm", ctx.fm.dim, opts->split);
        out_cm = def_cm;
        need_defaults = 1;
    }
    if (out_err == NULL) {
        bridge_default_out_name(def_err, sizeof(def_err), "err", ctx.fm.dim, opts->split);
        out_err = def_err;
        need_defaults = 1;
    }
    if (need_defaults && bridge_mkdir_one("outputs") != 0) {
        fprintf(stderr, "rose_engine predict-batch: cannot create 'outputs' directory\n");
        bridge_ctx_free(&ctx);
        return 1;
    }

    size_t n_q = 0;
    for (size_t i = 0; i < ctx.n_meta; ++i) {
        if (strcmp(ctx.meta[i].split, opts->split) == 0) {
            n_q++;
        }
    }
    if (n_q == 0) {
        fprintf(stderr, "rose_engine predict-batch: no rows with split '%s'\n", opts->split);
        bridge_ctx_free(&ctx);
        return 1;
    }
    uint32_t *q_rows = (uint32_t *)malloc(n_q * sizeof(*q_rows));
    if (q_rows == NULL) {
        fprintf(stderr, "rose_engine predict-batch: out of memory\n");
        bridge_ctx_free(&ctx);
        return 1;
    }
    size_t qi = 0;
    for (size_t i = 0; i < ctx.n_meta; ++i) {
        if (strcmp(ctx.meta[i].split, opts->split) == 0) {
            q_rows[qi++] = (uint32_t)i;
        }
    }

    if (bridge_ensure_parent_dirs(out_pred) != 0 ||
        bridge_ensure_parent_dirs(out_cm) != 0 ||
        bridge_ensure_parent_dirs(out_err) != 0) {
        fprintf(stderr, "rose_engine predict-batch: cannot create output directories\n");
        free(q_rows);
        bridge_ctx_free(&ctx);
        return 1;
    }

    int ret = 1;
    FILE *fp_pred = NULL, *fp_cm = NULL, *fp_err = NULL;
    NeighborItem *nb = NULL;
    ConfusionMatrix cm;
    cm_init(&cm);

    size_t k_req = (size_t)opts->k;
    size_t k_cap = (k_req < ctx.n_train) ? k_req : ctx.n_train;
    KnnBackend kb = (opts->backend == ROSE_BACKEND_SORT) ? KNN_BACKEND_SORT : KNN_BACKEND_HEAP;

    nb = (NeighborItem *)malloc(k_cap * sizeof(*nb));
    if (nb == NULL) {
        fprintf(stderr, "rose_engine predict-batch: out of memory\n");
        goto cleanup;
    }

    fp_pred = fopen(out_pred, "wb");
    if (fp_pred == NULL) {
        fprintf(stderr, "rose_engine predict-batch: cannot write '%s'\n", out_pred);
        goto cleanup;
    }
    fp_err = fopen(out_err, "wb");
    if (fp_err == NULL) {
        fprintf(stderr, "rose_engine predict-batch: cannot write '%s'\n", out_err);
        goto cleanup;
    }
    fprintf(fp_pred, "sample_id,true_label_id,pred_label_id,top1_neighbor_id,top1_dist,rel_path\n");
    fprintf(fp_err, "sample_id,true_label_id,pred_label_id,rel_path\n");

    size_t correct = 0;
    OpsCounter batch_ops;
    ops_counter_reset(&batch_ops);

    for (size_t q = 0; q < n_q; ++q) {
        uint32_t gi = q_rows[q];
        KnnResult kr;
        memset(&kr, 0, sizeof(kr));
        int rc = knn_predict_one(&ctx.kts, ctx.fm.data + (size_t)gi * ctx.fm.dim,
                                 k_req, kb, nb, k_cap, &kr, NULL);
        if (rc != KNN_OK) {
            fprintf(stderr, "rose_engine predict-batch: knn_predict_one failed at row %u (rc=%d)\n",
                    gi, rc);
            goto cleanup;
        }
        if (cm_add(&cm, ctx.meta[gi].label_id, kr.predicted_label) != 0) {
            fprintf(stderr, "rose_engine predict-batch: cm_add rejected labels at row %u\n", gi);
            goto cleanup;
        }
        batch_ops.dist_calcs += kr.ops.dist_calcs;
        batch_ops.comparisons += kr.ops.comparisons;
        batch_ops.swaps_or_moves += kr.ops.swaps_or_moves;
        if (kr.predicted_label == ctx.meta[gi].label_id) {
            correct++;
        }
        fprintf(fp_pred, "%s,%d,%d,%s,%.17g,%s\n",
                ctx.meta[gi].sample_id, ctx.meta[gi].label_id, kr.predicted_label,
                nb[0].sample_id, nb[0].dist, ctx.meta[gi].rel_path);
        if (kr.predicted_label != ctx.meta[gi].label_id) {
            fprintf(fp_err, "%s,%d,%d,%s\n",
                    ctx.meta[gi].sample_id, ctx.meta[gi].label_id, kr.predicted_label,
                    ctx.meta[gi].rel_path);
        }
    }

    if (fclose(fp_pred) != 0) {
        fp_pred = NULL;
        fprintf(stderr, "rose_engine predict-batch: fclose failed for '%s'\n", out_pred);
        goto cleanup;
    }
    fp_pred = NULL;
    if (fclose(fp_err) != 0) {
        fp_err = NULL;
        fprintf(stderr, "rose_engine predict-batch: fclose failed for '%s'\n", out_err);
        goto cleanup;
    }
    fp_err = NULL;

    /* 契约版 6 列混淆矩阵 CSV（表头 true_label + 5 个英文类名，5 行数据，无 row_total/col_total）。 */
    fp_cm = fopen(out_cm, "wb");
    if (fp_cm == NULL) {
        fprintf(stderr, "rose_engine predict-batch: cannot write '%s'\n", out_cm);
        goto cleanup;
    }
    fputs("true_label", fp_cm);
    for (int c = 0; c < NUM_CLASSES; ++c) {
        fputc(',', fp_cm);
        fputs(label_en(c), fp_cm);
    }
    fputc('\n', fp_cm);
    for (int r = 0; r < NUM_CLASSES; ++r) {
        fputs(label_en(r), fp_cm);
        for (int c = 0; c < NUM_CLASSES; ++c) {
            fprintf(fp_cm, ",%d", cm.cm[r][c]);
        }
        fputc('\n', fp_cm);
    }
    if (fclose(fp_cm) != 0) {
        fp_cm = NULL;
        fprintf(stderr, "rose_engine predict-batch: fclose failed for '%s'\n", out_cm);
        goto cleanup;
    }
    fp_cm = NULL;

    printf("{\"subcommand\":\"predict-batch\",\"stub_mode\":false,\"split\":\"%s\","
           "\"k\":%d,\"backend\":\"%s\",\"lookup\":\"%s\",\"n_samples\":%zu,\"dim\":%u,"
           "\"correct\":%zu,\"accuracy\":%.10f,\"out_pred\":",
           opts->split, opts->k, bridge_backend_str(opts->backend),
           bridge_lookup_str(opts->lookup), n_q, ctx.fm.dim,
           correct, (double)correct / (double)n_q);
    bridge_json_string(stdout, out_pred);
    printf(",\"out_cm\":");
    bridge_json_string(stdout, out_cm);
    printf(",\"out_err\":");
    bridge_json_string(stdout, out_err);
    printf(",\"ops\":{\"dist_calcs\":%llu,\"comparisons\":%llu,\"swaps_or_moves\":%llu}}\n",
           (unsigned long long)batch_ops.dist_calcs,
           (unsigned long long)batch_ops.comparisons,
           (unsigned long long)batch_ops.swaps_or_moves);
    ret = 0;

cleanup:
    if (fp_pred != NULL) {
        fclose(fp_pred);
    }
    if (fp_cm != NULL) {
        fclose(fp_cm);
    }
    if (fp_err != NULL) {
        fclose(fp_err);
    }
    free(nb);
    free(q_rows);
    bridge_ctx_free(&ctx);
    return ret;
}

/* ========================================================================== */
/* bench                                                                      */
/* ========================================================================== */

typedef struct {
    const KnnTrainSet *kts;
    KnnBackend backend;
    NeighborItem *work;
    size_t capacity;
} LwfBenchCtx;

/*
 * LWF 真实 KNN 适配器：逐查询调用 knn_predict_one，把每轮 OpsCounter 累加成整批计数。
 * 只读取 query_features 与 KnnTrainSet，不含任何路径 / 标签 / split 入参。
 */
static int lwf_batch_query(const KnnBatchInput *in, int *out_labels,
                           OpsCounter *ops, void *vctx)
{
    LwfBenchCtx *c = (LwfBenchCtx *)vctx;
    if (c == NULL || in == NULL || out_labels == NULL || ops == NULL || c->kts == NULL) {
        return -1;
    }
    ops_counter_reset(ops);
    for (size_t q = 0; q < in->n_queries; ++q) {
        KnnResult kr;
        memset(&kr, 0, sizeof(kr));
        int rc = knn_predict_one(c->kts, in->query_features + q * (size_t)in->dim,
                                 in->k, c->backend, c->work, c->capacity, &kr, NULL);
        if (rc != KNN_OK) {
            return -1;
        }
        out_labels[q] = kr.predicted_label;
        ops->dist_calcs += kr.ops.dist_calcs;
        ops->comparisons += kr.ops.comparisons;
        ops->swaps_or_moves += kr.ops.swaps_or_moves;
    }
    return 0;
}

/* ---- 通用 N 轮（非 trials==3）路径的统计结构 ---- */
typedef struct {
    double median_ms;
    double *trials_ms;
    size_t n_trials;
    OpsCounter ops;
    size_t extra_bytes;
    double prep_ms;
    double ht_build_ms;
} GenBenchStats;

static int bridge_cmp_double_asc(const void *pa, const void *pb)
{
    double a = *(const double *)pa;
    double b = *(const double *)pb;
    if (a < b) {
        return -1;
    }
    if (a > b) {
        return 1;
    }
    return 0;
}

static double bridge_median(const double *vals, size_t n)
{
    if (n == 0) {
        return 0.0;
    }
    double *tmp = (double *)malloc(n * sizeof(double));
    if (tmp == NULL) {
        return 0.0;
    }
    memcpy(tmp, vals, n * sizeof(double));
    qsort(tmp, n, sizeof(double), bridge_cmp_double_asc);
    double med = (n % 2u == 1u) ? tmp[n / 2u]
                                : 0.5 * (tmp[n / 2u - 1u] + tmp[n / 2u]);
    free(tmp);
    return med;
}

static int bridge_gen_run_knn(const KnnBatchInput *in, const KnnMethodAdapter *ad,
                              size_t trials, const int *ref_labels, GenBenchStats *out)
{
    double *tms = (double *)malloc(trials * sizeof(double));
    int *run = (int *)malloc(in->n_queries * sizeof(int));
    if (tms == NULL || run == NULL) {
        free(tms);
        free(run);
        return -1;
    }
    OpsCounter first;
    ops_counter_reset(&first);
    int have = 0;
    int rc = 0;
    for (size_t t = 0; t < trials && rc == 0; ++t) {
        OpsCounter ops;
        ops_counter_reset(&ops);
        double t0 = timer_now_ms();
        int qrc = ad->query_batch(in, run, &ops, ad->ctx);
        double t1 = timer_now_ms();
        if (qrc != 0) {
            fprintf(stderr, "[bench] %s 第 %zu 轮执行失败\n", ad->name, t + 1u);
            rc = -1;
            break;
        }
        for (size_t q = 0; q < in->n_queries; ++q) {
            if (run[q] != ref_labels[q]) {
                fprintf(stderr, "[bench] %s 第 %zu 轮预测与参考不一致 (query_pos=%zu)\n",
                        ad->name, t + 1u, q);
                rc = -1;
                break;
            }
        }
        if (rc != 0) {
            break;
        }
        if (!have) {
            first = ops;
            have = 1;
        } else if (first.dist_calcs != ops.dist_calcs ||
                   first.comparisons != ops.comparisons ||
                   first.swaps_or_moves != ops.swaps_or_moves) {
            fprintf(stderr, "[bench] %s 不同轮次 OpsCounter 不确定\n", ad->name);
            rc = -1;
            break;
        }
        tms[t] = t1 - t0;
    }
    if (rc == 0) {
        memset(out, 0, sizeof(*out));
        out->trials_ms = tms;
        out->n_trials = trials;
        out->median_ms = bridge_median(tms, trials);
        out->ops = first;
        out->extra_bytes = ad->extra_bytes;
        out->ops.extra_bytes = ad->extra_bytes;
        out->prep_ms = ad->prep_ms;
        out->ht_build_ms = 0.0;
    } else {
        free(tms);
    }
    free(run);
    return rc;
}

static int bridge_gen_run_index(const SeqList *sl, size_t bc, size_t trials,
                                GenBenchStats *scan_out, GenBenchStats *hash_out)
{
    size_t n = sl->size;
    int rc = 0;
    HashTable ht;
    int ht_ready = 0;
    double *scan_tms = NULL, *hash_tms = NULL;
    int64_t *ref = NULL, *run = NULL;
    OpsCounter scan_first, hash_first;
    ops_counter_reset(&scan_first);
    ops_counter_reset(&hash_first);
    int have_scan = 0, have_hash = 0;

    if (ht_init(&ht, bc, NULL) != 0) {
        return -1;
    }
    ht_ready = 1;
    double tb0 = timer_now_ms();
    for (size_t i = 0; i < n; ++i) {
        if (ht_insert(&ht, sl->data[i].sample_id, sl->data[i].row_idx, NULL) != 0) {
            fprintf(stderr, "[bench] 哈希建表 ht_insert 失败\n");
            rc = -1;
            break;
        }
    }
    double tb1 = timer_now_ms();
    double build_ms = tb1 - tb0;
    if (rc != 0) {
        ht_free(&ht);
        return -1;
    }

    ref = (int64_t *)malloc(n * sizeof(*ref));
    run = (int64_t *)malloc(n * sizeof(*run));
    scan_tms = (double *)malloc(trials * sizeof(double));
    hash_tms = (double *)malloc(trials * sizeof(double));
    if (ref == NULL || run == NULL || scan_tms == NULL || hash_tms == NULL) {
        rc = -1;
        goto index_cleanup;
    }

    /* 预核验：线性扫描与哈希对每个键查回同一个 row_idx。 */
    for (size_t i = 0; i < n; ++i) {
        const char *key = sl->data[i].sample_id;
        int64_t r = sl_find_linear(sl, key, NULL);
        uint32_t hr = 0;
        int hrc = ht_find(&ht, key, &hr, NULL);
        if (r < 0 || hrc != 0 || (int64_t)hr != r) {
            fprintf(stderr, "[bench] 索引预核验不一致: sample_id='%s'\n", key);
            rc = -1;
            goto index_cleanup;
        }
        ref[i] = r;
    }

    for (size_t t = 0; t < trials && rc == 0; ++t) {
        OpsCounter ops;
        ops_counter_reset(&ops);
        double t0 = timer_now_ms();
        for (size_t i = 0; i < n; ++i) {
            run[i] = sl_find_linear(sl, sl->data[i].sample_id, &ops);
        }
        double t1 = timer_now_ms();
        for (size_t i = 0; i < n; ++i) {
            if (run[i] != ref[i]) {
                fprintf(stderr, "[bench] 线性扫描第 %zu 轮结果漂移\n", t + 1u);
                rc = -1;
                break;
            }
        }
        if (rc != 0) {
            break;
        }
        if (!have_scan) {
            scan_first = ops;
            have_scan = 1;
        } else if (scan_first.comparisons != ops.comparisons) {
            fprintf(stderr, "[bench] 线性扫描不同轮次 OpsCounter 不确定\n");
            rc = -1;
            break;
        }
        scan_tms[t] = t1 - t0;
    }

    for (size_t t = 0; t < trials && rc == 0; ++t) {
        OpsCounter ops;
        ops_counter_reset(&ops);
        double t0 = timer_now_ms();
        for (size_t i = 0; i < n; ++i) {
            uint32_t hr = 0;
            int hrc = ht_find(&ht, sl->data[i].sample_id, &hr, &ops);
            run[i] = (hrc == 0) ? (int64_t)hr : -1;
        }
        double t1 = timer_now_ms();
        for (size_t i = 0; i < n; ++i) {
            if (run[i] != ref[i]) {
                fprintf(stderr, "[bench] 哈希查找第 %zu 轮结果漂移\n", t + 1u);
                rc = -1;
                break;
            }
        }
        if (rc != 0) {
            break;
        }
        if (!have_hash) {
            hash_first = ops;
            have_hash = 1;
        } else if (hash_first.comparisons != ops.comparisons) {
            fprintf(stderr, "[bench] 哈希查找不同轮次 OpsCounter 不确定\n");
            rc = -1;
            break;
        }
        hash_tms[t] = t1 - t0;
    }

    if (rc == 0) {
        size_t hb = ht_extra_bytes(&ht);
        memset(scan_out, 0, sizeof(*scan_out));
        scan_out->trials_ms = scan_tms;
        scan_out->n_trials = trials;
        scan_out->median_ms = bridge_median(scan_tms, trials);
        scan_out->ops = scan_first;
        scan_out->ops.extra_bytes = 0;
        scan_out->extra_bytes = 0;
        scan_out->prep_ms = 0.0;
        scan_out->ht_build_ms = 0.0;

        memset(hash_out, 0, sizeof(*hash_out));
        hash_out->trials_ms = hash_tms;
        hash_out->n_trials = trials;
        hash_out->median_ms = bridge_median(hash_tms, trials);
        hash_out->ops = hash_first;
        hash_out->ops.extra_bytes = hb;
        hash_out->extra_bytes = hb;
        hash_out->prep_ms = build_ms;
        hash_out->ht_build_ms = build_ms;
    } else {
        free(scan_tms);
        free(hash_tms);
    }

index_cleanup:
    free(ref);
    free(run);
    if (ht_ready) {
        ht_free(&ht);
    }
    return rc;
}

static void bridge_gen_write_method(FILE *fp, const GenBenchStats *m, const char *formula,
                                    int include_ht_build, const char *indent)
{
    fprintf(fp, "%s{\n", indent);
    fprintf(fp, "%s  \"prep_ms\": %.6f,\n", indent, m->prep_ms);
    if (include_ht_build) {
        fprintf(fp, "%s  \"ht_build_ms\": %.6f,\n", indent, m->ht_build_ms);
    }
    fprintf(fp, "%s  \"query_trials_ms\": [", indent);
    for (size_t t = 0; t < m->n_trials; ++t) {
        fprintf(fp, "%s%.6f", t > 0 ? ", " : "", m->trials_ms[t]);
    }
    fprintf(fp, "],\n");
    fprintf(fp, "%s  \"query_median_ms\": %.6f,\n", indent, m->median_ms);
    fprintf(fp, "%s  \"extra_bytes\": %zu,\n", indent, m->extra_bytes);
    fprintf(fp, "%s  \"extra_space_formula\": ", indent);
    bridge_json_string(fp, formula);
    fprintf(fp, ",\n%s  \"ops\": {\n", indent);
    fprintf(fp, "%s    \"dist_calcs\": %llu,\n", indent, (unsigned long long)m->ops.dist_calcs);
    fprintf(fp, "%s    \"comparisons\": %llu,\n", indent, (unsigned long long)m->ops.comparisons);
    fprintf(fp, "%s    \"swaps_or_moves\": %llu,\n", indent, (unsigned long long)m->ops.swaps_or_moves);
    fprintf(fp, "%s    \"extra_bytes\": %zu\n", indent, m->ops.extra_bytes);
    fprintf(fp, "%s  }\n", indent);
    fprintf(fp, "%s}", indent);
}

static void bridge_gen_write_trials_flat(FILE *fp, const double *tms, size_t n)
{
    fputc('[', fp);
    for (size_t t = 0; t < n; ++t) {
        fprintf(fp, "%s%.6f", t > 0 ? ", " : "", tms[t]);
    }
    fputc(']', fp);
}

static int bridge_gen_write_json(const char *path, const CliBenchOpts *opts,
                                 const BridgeCtx *ctx, size_t n_test_q, size_t k_eff,
                                 size_t bc, double load_factor,
                                 const GenBenchStats *sort_st, const GenBenchStats *heap_st,
                                 const GenBenchStats *scan_st, const GenBenchStats *hash_st)
{
    if (bridge_ensure_parent_dirs(path) != 0) {
        fprintf(stderr, "[bench] 无法创建输出目录: %s\n", path);
        return -1;
    }
    FILE *fp = fopen(path, "wb");
    if (fp == NULL) {
        fprintf(stderr, "[bench] 无法写出 JSON: %s\n", path);
        return -1;
    }

    const char *sort_formula = "2 * n_train * sizeof(NeighborItem)";
    const char *heap_formula = "k_used * sizeof(NeighborItem)";

    fprintf(fp, "{\n");
    fprintf(fp, "  \"meta\": {\n");
    fprintf(fp, "    \"generator\": \"src_c/engine_bridge.c\",\n");
    fprintf(fp, "    \"knn_backend\": \"lwf_knn_predict_one\",\n");
    fprintf(fp, "    \"mock_knn\": false,\n");
    fprintf(fp, "    \"clock\": \"timer_now_ms (monotonic)\",\n");
    fprintf(fp, "    \"trials\": %d,\n", opts->trials);
    fprintf(fp, "    \"aggregation\": \"median_of_N\",\n");
    fprintf(fp, "    \"ops_scope\": \"one full batch pass (all queries); identical across all trials\",\n");
    fprintf(fp, "    \"space_scope\": \"algorithm/index auxiliary working memory; excludes shared feature matrix and caller batch result buffers\"\n");
    fprintf(fp, "  },\n");

    fprintf(fp, "  \"k\": %d,\n", opts->k);
    fprintf(fp, "  \"trials\": %d,\n", opts->trials);
    fprintf(fp, "  \"n_train\": %zu,\n", ctx->n_train);
    fprintf(fp, "  \"n_test\": %zu,\n", n_test_q);
    fprintf(fp, "  \"dim\": %u,\n", ctx->fm.dim);
    fprintf(fp, "  \"knn\": {\n");
    fprintf(fp, "    \"sort\": {\"median_ms\": %.6f, \"trials_ms\": ", sort_st->median_ms);
    bridge_gen_write_trials_flat(fp, sort_st->trials_ms, sort_st->n_trials);
    fprintf(fp, ", \"comparisons\": %llu, \"dist_calcs\": %llu, \"extra_bytes\": %zu},\n",
            (unsigned long long)sort_st->ops.comparisons,
            (unsigned long long)sort_st->ops.dist_calcs, sort_st->extra_bytes);
    fprintf(fp, "    \"heap\": {\"median_ms\": %.6f, \"trials_ms\": ", heap_st->median_ms);
    bridge_gen_write_trials_flat(fp, heap_st->trials_ms, heap_st->n_trials);
    fprintf(fp, ", \"comparisons\": %llu, \"dist_calcs\": %llu, \"extra_bytes\": %zu}\n",
            (unsigned long long)heap_st->ops.comparisons,
            (unsigned long long)heap_st->ops.dist_calcs, heap_st->extra_bytes);
    fprintf(fp, "  },\n");

    fprintf(fp, "  \"lookup\": {\n");
    fprintf(fp, "    \"scan\": {\"median_ms\": %.6f, \"trials_ms\": ", scan_st->median_ms);
    bridge_gen_write_trials_flat(fp, scan_st->trials_ms, scan_st->n_trials);
    fprintf(fp, ", \"comparisons\": %llu, \"extra_bytes\": %zu, \"build_ms\": %.6f},\n",
            (unsigned long long)scan_st->ops.comparisons, scan_st->extra_bytes,
            scan_st->ht_build_ms);
    fprintf(fp, "    \"hash\": {\"median_ms\": %.6f, \"trials_ms\": ", hash_st->median_ms);
    bridge_gen_write_trials_flat(fp, hash_st->trials_ms, hash_st->n_trials);
    fprintf(fp, ", \"comparisons\": %llu, \"extra_bytes\": %zu, \"build_ms\": %.6f}\n",
            (unsigned long long)hash_st->ops.comparisons, hash_st->extra_bytes,
            hash_st->ht_build_ms);
    fprintf(fp, "  },\n");

    double speedup_sort_heap = (heap_st->median_ms > 0.0)
                                   ? (sort_st->median_ms / heap_st->median_ms) : 0.0;
    fprintf(fp, "  \"knn_main\": {\n");
    fprintf(fp, "    \"n_train\": %zu,\n", ctx->n_train);
    fprintf(fp, "    \"n_queries\": %zu,\n", n_test_q);
    fprintf(fp, "    \"dim\": %u,\n", ctx->fm.dim);
    fprintf(fp, "    \"k\": %d,\n", opts->k);
    fprintf(fp, "    \"k_effective\": %zu,\n", k_eff);
    fprintf(fp, "    \"equivalence_verified\": true,\n");
    fprintf(fp, "    \"equivalence_checked_queries\": %zu,\n", n_test_q);
    fprintf(fp, "    \"speedup_full_sort_over_heap\": %.6f,\n", speedup_sort_heap);
    fprintf(fp, "    \"methods\": {\n");
    fprintf(fp, "      \"full_sort_merge\":\n");
    bridge_gen_write_method(fp, sort_st, sort_formula, 0, "      ");
    fprintf(fp, ",\n      \"max_heap\":\n");
    bridge_gen_write_method(fp, heap_st, heap_formula, 0, "      ");
    fprintf(fp, "\n    }\n  },\n");

    double speedup_scan_hash = (hash_st->median_ms > 0.0)
                                   ? (scan_st->median_ms / hash_st->median_ms) : 0.0;
    fprintf(fp, "  \"index_aux\": {\n");
    fprintf(fp, "    \"n_samples\": %zu,\n", ctx->n_meta);
    fprintf(fp, "    \"n_queries\": %zu,\n", ctx->n_meta);
    fprintf(fp, "    \"bucket_count\": %zu,\n", bc);
    fprintf(fp, "    \"hash_load_factor\": %.6f,\n", load_factor);
    fprintf(fp, "    \"equivalence_verified\": true,\n");
    fprintf(fp, "    \"equivalence_checked_keys\": %zu,\n", ctx->n_meta);
    fprintf(fp, "    \"seq_list_note\": \"SeqList supplied pre-built by caller; linear query extra_bytes=0\",\n");
    fprintf(fp, "    \"speedup_linear_over_hash\": %.6f,\n", speedup_scan_hash);
    fprintf(fp, "    \"methods\": {\n");
    fprintf(fp, "      \"linear_scan\":\n");
    bridge_gen_write_method(fp, scan_st, "0 (SeqList itself is the baseline container)", 0, "      ");
    fprintf(fp, ",\n      \"hash_table\":\n");
    bridge_gen_write_method(fp, hash_st,
                            "bucket_count * sizeof(HashNode*) + size * sizeof(HashNode)", 1,
                            "      ");
    fprintf(fp, "\n    }\n  }\n");
    fprintf(fp, "}\n");

    int close_rc = fclose(fp);
    if (close_rc != 0) {
        fprintf(stderr, "[bench] JSON 关闭失败: %s\n", path);
        return -1;
    }
    return 0;
}

int cli_handle_bench(const CliBenchOpts *opts)
{
    if (opts == NULL || opts->feat_path == NULL || opts->meta_path == NULL ||
        opts->k <= 0 || opts->trials <= 0 || opts->out_json == NULL) {
        return 1;
    }

    BridgeCtx ctx;
    if (bridge_ctx_init(&ctx, opts->feat_path, opts->meta_path) != 0) {
        return 1;
    }

    int ret = 1;
    float *test_queries = NULL;
    NeighborItem *sort_work = NULL;
    NeighborItem *heap_work = NULL;
    GenBenchStats sort_st, heap_st, scan_st, hash_st;
    memset(&sort_st, 0, sizeof(sort_st));
    memset(&heap_st, 0, sizeof(heap_st));
    memset(&scan_st, 0, sizeof(scan_st));
    memset(&hash_st, 0, sizeof(hash_st));

    size_t n_test_q = 0;
    for (size_t i = 0; i < ctx.n_meta; ++i) {
        if (strcmp(ctx.meta[i].split, "test") == 0) {
            n_test_q++;
        }
    }
    if (n_test_q == 0) {
        fprintf(stderr, "rose_engine bench: no test-split rows in meta\n");
        bridge_ctx_free(&ctx);
        return 1;
    }
    size_t dim = (size_t)ctx.fm.dim;
    test_queries = (float *)malloc(n_test_q * dim * sizeof(float));
    if (test_queries == NULL) {
        fprintf(stderr, "rose_engine bench: out of memory\n");
        bridge_ctx_free(&ctx);
        return 1;
    }
    size_t qi = 0;
    for (size_t i = 0; i < ctx.n_meta; ++i) {
        if (strcmp(ctx.meta[i].split, "test") == 0) {
            memcpy(test_queries + qi * dim, ctx.fm.data + i * dim, dim * sizeof(float));
            qi++;
        }
    }

    size_t k_req = (size_t)opts->k;
    size_t k_eff = (k_req < ctx.n_train) ? k_req : ctx.n_train;
    sort_work = (NeighborItem *)malloc(k_eff * sizeof(*sort_work));
    heap_work = (NeighborItem *)malloc(k_eff * sizeof(*heap_work));
    if (sort_work == NULL || heap_work == NULL) {
        fprintf(stderr, "rose_engine bench: out of memory\n");
        goto cleanup;
    }

    /* 适配器工作缓冲在进入 bench 计时前一次性分配好，不计入单轮查询耗时。 */
    LwfBenchCtx sort_ctx;
    sort_ctx.kts = &ctx.kts;
    sort_ctx.backend = KNN_BACKEND_SORT;
    sort_ctx.work = sort_work;
    sort_ctx.capacity = k_eff;

    LwfBenchCtx heap_ctx;
    heap_ctx.kts = &ctx.kts;
    heap_ctx.backend = KNN_BACKEND_HEAP;
    heap_ctx.work = heap_work;
    heap_ctx.capacity = k_eff;

    KnnMethodAdapter sort_ad;
    memset(&sort_ad, 0, sizeof(sort_ad));
    sort_ad.name = "full_sort_merge_lwf";
    sort_ad.query_batch = lwf_batch_query;
    sort_ad.ctx = &sort_ctx;
    sort_ad.extra_bytes = 2u * ctx.n_train * sizeof(NeighborItem);
    sort_ad.prep_ms = 0.0;
    sort_ad.extra_space_formula = "2 * n_train * sizeof(NeighborItem)";

    KnnMethodAdapter heap_ad;
    memset(&heap_ad, 0, sizeof(heap_ad));
    heap_ad.name = "max_heap_lwf";
    heap_ad.query_batch = lwf_batch_query;
    heap_ad.ctx = &heap_ctx;
    heap_ad.extra_bytes = k_eff * sizeof(NeighborItem);
    heap_ad.prep_ms = 0.0;
    heap_ad.extra_space_formula = "k_used * sizeof(NeighborItem)";

    KnnBatchInput input;
    memset(&input, 0, sizeof(input));
    input.train_features = ctx.train_feats;
    input.train_records = ctx.train_records;
    input.n_train = ctx.n_train;
    input.dim = ctx.fm.dim;
    input.query_features = test_queries;
    input.n_queries = n_test_q;
    input.k = k_req;

    size_t bc = bridge_bucket_count(ctx.n_meta);

    if (opts->trials == 3) {
        BenchReport rep;
        memset(&rep, 0, sizeof(rep));
        int rc = bench_run(&input, &sort_ad, &heap_ad, 0, &ctx.sl_all, bc,
                           opts->out_json, &rep);
        if (rc != 0) {
            fprintf(stderr, "rose_engine bench: bench_run failed (rc=%d)\n", rc);
            goto cleanup;
        }
        if (!rep.knn.equivalence_verified || !rep.index.equivalence_verified) {
            fprintf(stderr, "rose_engine bench: equivalence check not verified\n");
            goto cleanup;
        }
        printf("{\"subcommand\":\"bench\",\"stub_mode\":false,\"k\":%d,\"trials\":%d,"
               "\"n_train\":%zu,\"n_test\":%zu,\"dim\":%u,\"out_json\":",
               opts->k, opts->trials, ctx.n_train, n_test_q, ctx.fm.dim);
        bridge_json_string(stdout, opts->out_json);
        printf(",\"median_sort_ms\":%.6f,\"median_heap_ms\":%.6f,"
               "\"median_scan_ms\":%.6f,\"median_hash_ms\":%.6f,\"mock_knn\":false}\n",
               rep.knn.full_sort.query_median_ms, rep.knn.max_heap.query_median_ms,
               rep.index.linear_scan.query_median_ms, rep.index.hash_lookup.query_median_ms);
        ret = 0;
    } else {
        int *ref_sort = (int *)malloc(n_test_q * sizeof(int));
        int *ref_heap = (int *)malloc(n_test_q * sizeof(int));
        if (ref_sort == NULL || ref_heap == NULL) {
            free(ref_sort);
            free(ref_heap);
            fprintf(stderr, "rose_engine bench: out of memory\n");
            goto cleanup;
        }
        OpsCounter tmp_ops;
        ops_counter_reset(&tmp_ops);
        int arc = sort_ad.query_batch(&input, ref_sort, &tmp_ops, sort_ad.ctx);
        ops_counter_reset(&tmp_ops);
        int brc = heap_ad.query_batch(&input, ref_heap, &tmp_ops, heap_ad.ctx);
        int same = (arc == 0 && brc == 0);
        for (size_t q = 0; same && q < n_test_q; ++q) {
            if (ref_sort[q] != ref_heap[q]) {
                same = 0;
            }
        }
        if (!same) {
            fprintf(stderr, "rose_engine bench: sort/heap precheck not equivalent\n");
            free(ref_sort);
            free(ref_heap);
            goto cleanup;
        }
        if (bridge_gen_run_knn(&input, &sort_ad, (size_t)opts->trials, ref_heap, &sort_st) != 0 ||
            bridge_gen_run_knn(&input, &heap_ad, (size_t)opts->trials, ref_heap, &heap_st) != 0) {
            free(ref_sort);
            free(ref_heap);
            free(sort_st.trials_ms);
            free(heap_st.trials_ms);
            sort_st.trials_ms = NULL;
            heap_st.trials_ms = NULL;
            goto cleanup;
        }
        free(ref_sort);
        free(ref_heap);

        if (bridge_gen_run_index(&ctx.sl_all, bc, (size_t)opts->trials, &scan_st, &hash_st) != 0) {
            free(sort_st.trials_ms);
            free(heap_st.trials_ms);
            sort_st.trials_ms = NULL;
            heap_st.trials_ms = NULL;
            goto cleanup;
        }
        if (bridge_gen_write_json(opts->out_json, opts, &ctx, n_test_q, k_eff, bc,
                                  ht_load_factor(&ctx.ht_all),
                                  &sort_st, &heap_st, &scan_st, &hash_st) != 0) {
            free(sort_st.trials_ms);
            free(heap_st.trials_ms);
            free(scan_st.trials_ms);
            free(hash_st.trials_ms);
            sort_st.trials_ms = NULL;
            heap_st.trials_ms = NULL;
            scan_st.trials_ms = NULL;
            hash_st.trials_ms = NULL;
            goto cleanup;
        }
        printf("{\"subcommand\":\"bench\",\"stub_mode\":false,\"k\":%d,\"trials\":%d,"
               "\"n_train\":%zu,\"n_test\":%zu,\"dim\":%u,\"out_json\":",
               opts->k, opts->trials, ctx.n_train, n_test_q, ctx.fm.dim);
        bridge_json_string(stdout, opts->out_json);
        printf(",\"median_sort_ms\":%.6f,\"median_heap_ms\":%.6f,"
               "\"median_scan_ms\":%.6f,\"median_hash_ms\":%.6f,\"mock_knn\":false}\n",
               sort_st.median_ms, heap_st.median_ms, scan_st.median_ms, hash_st.median_ms);
        free(sort_st.trials_ms);
        free(heap_st.trials_ms);
        free(scan_st.trials_ms);
        free(hash_st.trials_ms);
        sort_st.trials_ms = NULL;
        heap_st.trials_ms = NULL;
        scan_st.trials_ms = NULL;
        hash_st.trials_ms = NULL;
        ret = 0;
    }

cleanup:
    free(test_queries);
    free(sort_work);
    free(heap_work);
    bridge_ctx_free(&ctx);
    return ret;
}

/* ========================================================================== */
/* dump-vec                                                                   */
/* ========================================================================== */

int cli_handle_dump_vec(const CliDumpVecOpts *opts)
{
    if (opts == NULL || opts->feat_path == NULL || opts->meta_path == NULL ||
        opts->sample_id == NULL) {
        return 1;
    }

    BridgeCtx ctx;
    if (bridge_ctx_init(&ctx, opts->feat_path, opts->meta_path) != 0) {
        return 1;
    }

    const char *lookup_str = bridge_lookup_str(opts->lookup);
    uint32_t row = 0;
    OpsCounter ops;
    ops_counter_reset(&ops);
    int found = 0;
    if (opts->lookup == ROSE_LOOKUP_SCAN) {
        int64_t r = sl_find_linear(&ctx.sl_all, opts->sample_id, &ops);
        if (r >= 0) {
            row = (uint32_t)r;
            found = 1;
        }
    } else {
        if (ht_find(&ctx.ht_all, opts->sample_id, &row, &ops) == 0) {
            found = 1;
        }
    }

    if (!found) {
        /* 未找到是正常查询结果，不是程序崩溃：输出 JSON 并在 stderr 给出中文提示，返回 0。 */
        printf("{\"subcommand\":\"dump-vec\",\"stub_mode\":false,\"found\":false,"
               "\"sample_id\":");
        bridge_json_string(stdout, opts->sample_id);
        printf(",\"lookup\":\"%s\",\"comparisons\":%llu,"
               "\"ops\":{\"comparisons\":%llu}}\n",
               lookup_str, (unsigned long long)ops.comparisons,
               (unsigned long long)ops.comparisons);
        fprintf(stderr, "dump-vec: sample_id '%s' 在%s索引中不存在（查找比较 %llu 次）\n",
                opts->sample_id,
                opts->lookup == ROSE_LOOKUP_SCAN ? "顺序表线性" : "哈希",
                (unsigned long long)ops.comparisons);
        bridge_ctx_free(&ctx);
        return 0;
    }

    if (row >= ctx.n_meta || row >= ctx.fm.n_samples) {
        fprintf(stderr, "dump-vec: row_idx %u out of range\n", row);
        bridge_ctx_free(&ctx);
        return 1;
    }

    uint32_t limit = ((uint32_t)opts->head < ctx.fm.dim) ? (uint32_t)opts->head : ctx.fm.dim;
    const float *vec = ctx.fm.data + (size_t)row * (size_t)ctx.fm.dim;

    printf("{\"subcommand\":\"dump-vec\",\"stub_mode\":false,\"found\":true,\"sample_id\":");
    bridge_json_string(stdout, opts->sample_id);
    printf(",\"row_idx\":%u,\"label_id\":%d,\"label_en\":", row, ctx.meta[row].label_id);
    bridge_json_string(stdout, label_en(ctx.meta[row].label_id));
    printf(",\"split\":");
    bridge_json_string(stdout, ctx.meta[row].split);
    printf(",\"lookup\":\"%s\",\"head\":%d,\"dim\":%u,\"comparisons\":%llu,\"values\":[",
           lookup_str, opts->head, ctx.fm.dim, (unsigned long long)ops.comparisons);
    for (uint32_t j = 0; j < limit; ++j) {
        printf("%s%.9g", j > 0 ? ", " : "", (double)vec[j]);
    }
    printf("],\"ops\":{\"comparisons\":%llu}}\n", (unsigned long long)ops.comparisons);

    bridge_ctx_free(&ctx);
    return 0;
}

/* ========================================================================== */
/* graph-analyze                                                              */
/* ========================================================================== */

typedef struct {
    int from;
    int to;
    int weight;
} BridgeEdgeRec;

static void bridge_sort_edges_desc(BridgeEdgeRec *edges, int n)
{
    for (int i = 1; i < n; ++i) {
        BridgeEdgeRec key = edges[i];
        int j = i - 1;
        while (j >= 0) {
            const BridgeEdgeRec *c = &edges[j];
            int before = 0;
            if (key.weight != c->weight) {
                before = key.weight > c->weight;
            } else if (key.from != c->from) {
                before = key.from < c->from;
            } else {
                before = key.to < c->to;
            }
            if (!before) {
                break;
            }
            edges[j + 1] = edges[j];
            --j;
        }
        edges[j + 1] = key;
    }
}

/* 读取 cm CSV（兼容 6 列契约格式与 HJC 7 列 cm_save_csv 格式），填充 mat[5][5]。 */
static int bridge_read_cm_csv(const char *path, int mat[NUM_CLASSES][NUM_CLASSES])
{
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "rose_engine graph-analyze: cannot open cm csv '%s'\n", path);
        return -1;
    }
    memset(mat, 0, sizeof(int) * NUM_CLASSES * NUM_CLASSES);
    char line[BRIDGE_LINE_MAX];
    char *fields[BRIDGE_MAX_FIELDS];
    int header_seen = 0;
    int rows = 0;
    int rc = 0;

    while (fgets(line, (int)sizeof(line), fp) != NULL) {
        size_t len = strlen(line);
        if (len == sizeof(line) - 1u && line[len - 1u] != '\n' && !feof(fp)) {
            rc = -1;
            break;
        }
        char *p = bridge_trim(line);
        if (*p == '\0') {
            continue;
        }
        if (!header_seen) {
            header_seen = 1;
            continue;
        }
        int nf = bridge_split_fields(p, fields, BRIDGE_MAX_FIELDS);
        if (nf < NUM_CLASSES + 1) {
            rc = -1;
            break;
        }
        char *first = bridge_trim(fields[0]);
        if (strcmp(first, "col_total") == 0) {
            continue;
        }
        if (rows >= NUM_CLASSES) {
            rc = -1;
            break;
        }
        for (int c = 0; c < NUM_CLASSES; ++c) {
            uint32_t v = 0;
            if (bridge_parse_u32(bridge_trim(fields[1 + c]), &v) != 0) {
                rc = -1;
                break;
            }
            mat[rows][c] = (int)v;
        }
        if (rc != 0) {
            break;
        }
        rows++;
    }
    fclose(fp);
    if (rc != 0 || rows != NUM_CLASSES) {
        fprintf(stderr, "rose_engine graph-analyze: '%s' is not a 5x5 confusion matrix CSV (rows=%d)\n",
                path, rows);
        return -1;
    }
    return 0;
}

int cli_handle_graph_analyze(const CliGraphAnalyzeOpts *opts)
{
    if (opts == NULL || opts->cm_csv_path == NULL) {
        return 1;
    }

    int mat[NUM_CLASSES][NUM_CLASSES];
    if (bridge_read_cm_csv(opts->cm_csv_path, mat) != 0) {
        return 1;
    }

    ConfusionGraph g;
    memset(&g, 0, sizeof(g));
    if (cg_build_from_cm(&g, CG_AS_CM(mat)) != 0) {
        fprintf(stderr, "rose_engine graph-analyze: cg_build_from_cm failed\n");
        return 1;
    }
    int cons = cg_verify_conservation(&g, CG_AS_CM(mat));

    int hop[NUM_CLASSES], parent[NUM_CLASSES];
    cg_bfs_reachability(&g, 0, hop, parent);

    printf("graph-analyze: cm_csv=%s\n", opts->cm_csv_path);
    cg_print_adj(&g);
    printf("top-%d confusion edges:\n", opts->top_m);
    cg_print_top_edges(&g, opts->top_m, stdout);
    cg_print_mutual_pairs(&g, stdout);
    printf("BFS from class 0: hops=[%d, %d, %d, %d, %d]\n",
           hop[0], hop[1], hop[2], hop[3], hop[4]);
    printf("conservation check: %s\n", cons == 1 ? "PASS" : "FAIL");

    /* 收集并按权降序排好边，用于 JSON 输出。 */
    BridgeEdgeRec edges[20];
    int n_edges = 0;
    for (int u = 0; u < NUM_CLASSES; ++u) {
        for (const GraphEdge *e = g.adj[u]; e != NULL; e = e->next) {
            if (n_edges < 20) {
                edges[n_edges].from = u;
                edges[n_edges].to = e->to;
                edges[n_edges].weight = e->weight;
                n_edges++;
            }
        }
    }
    bridge_sort_edges_desc(edges, n_edges);
    int top_m = opts->top_m < 0 ? 0 : opts->top_m;
    if (top_m > n_edges) {
        top_m = n_edges;
    }

    int ret = (cons == 1) ? 0 : 1;

    if (opts->out_json != NULL) {
        if (bridge_ensure_parent_dirs(opts->out_json) != 0) {
            fprintf(stderr, "rose_engine graph-analyze: cannot create directory for '%s'\n",
                    opts->out_json);
            cg_free(&g);
            return 1;
        }
        FILE *fp = fopen(opts->out_json, "wb");
        if (fp == NULL) {
            fprintf(stderr, "rose_engine graph-analyze: cannot write '%s'\n", opts->out_json);
            cg_free(&g);
            return 1;
        }
        fprintf(fp, "{\n");
        fprintf(fp, "  \"subcommand\": \"graph-analyze\",\n");
        fprintf(fp, "  \"stub_mode\": false,\n");
        fprintf(fp, "  \"num_edges\": %d,\n", g.num_edges);
        fprintf(fp, "  \"total_misclassified\": %d,\n", g.total_misclassified);
        fprintf(fp, "  \"conservation_ok\": %s,\n", cons == 1 ? "true" : "false");
        fprintf(fp, "  \"top_m\": %d,\n", opts->top_m);
        fprintf(fp, "  \"edges\": [");
        for (int i = 0; i < top_m; ++i) {
            fprintf(fp, "%s{\"from\": %d, \"to\": %d, \"weight\": %d}",
                    i > 0 ? ", " : "", edges[i].from, edges[i].to, edges[i].weight);
        }
        fprintf(fp, "],\n");
        fprintf(fp, "  \"bfs_from_0_hops\": [%d, %d, %d, %d, %d]\n",
                hop[0], hop[1], hop[2], hop[3], hop[4]);
        fprintf(fp, "}\n");
        if (fclose(fp) != 0) {
            fprintf(stderr, "rose_engine graph-analyze: fclose failed for '%s'\n",
                    opts->out_json);
            ret = 1;
        }
    }

    cg_free(&g);
    return ret;
}
