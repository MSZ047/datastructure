#ifndef ROSE_CLI_HANDLERS_H
#define ROSE_CLI_HANDLERS_H

#include <stddef.h>
#include "common.h"

/*
 * CLI dispatch contract owned by CHY (src_c/main.c).
 *
 * Production integration:
 *   Teammates (XDH / LWF / HJC) bind these 9 handler entrypoints in a thin
 *   bridge file (e.g., src_c/cli_bridge.c) calling their own modules:
 *     - XDH: data_io, hash_table, seq_list, benchmark, confusion_graph
 *     - LWF: max_heap, knn, test_suite
 *     - HJC: label_map, confusion_matrix
 *
 * Standalone CHY dev/test builds:
 *   Compiled against tests/stub_handlers.c (test-only stubs, NOT production
 *   implementations of teammate modules) so CLI routing, RFEAT001 framing,
 *   UTF-8 output, demo_cli.py, and anti-leakage tests can be verified early.
 */

#define ROSE_MAX_KS 32

typedef enum {
    ROSE_BACKEND_HEAP = 0,
    ROSE_BACKEND_SORT = 1
} RoseBackend;

typedef enum {
    ROSE_LOOKUP_HASH = 0,
    ROSE_LOOKUP_SCAN = 1
} RoseLookup;

typedef struct {
    int verbose;
    const char *s1_log_out; /* optional path to export HashTable S1 trace */
    const char *s2_log_out; /* optional path to export MaxHeap S2 trace */
} CliTestDsOpts;

typedef struct {
    double e_dist; /* default 2.0; defense live-check supports e.g. 1.5 */
    int    trace;  /* non-zero to print step-by-step heap/voting trace */
} CliTestAeOpts;

typedef struct {
    const char *feat_path;
    const char *meta_path;
    int         k;
} CliVerifyEquivOpts;

typedef struct {
    const char *feat_path;
    const char *meta_path;
    int         ks[ROSE_MAX_KS];
    size_t      n_ks;
    const char *out_csv; /* optional */
} CliSelectKOpts;

typedef struct {
    const char *feat_path;   /* training/reference library features .bin */
    const char *meta_path;   /* reference samples_meta.csv */
    const char *query_path;  /* query single-vector RFEAT001 .bin (no path/label!) */
    int         k;           /* default 3 */
    RoseBackend backend;     /* heap (default) | sort */
    RoseLookup  lookup;      /* hash (default) | scan */
    int         pretty_json; /* optional formatting flag */
} CliPredictOneOpts;

typedef struct {
    const char *feat_path;
    const char *meta_path;
    const char *split;      /* "val" | "test" (default "test") */
    int         k;          /* default 3 */
    RoseBackend backend;    /* heap (default) | sort */
    RoseLookup  lookup;     /* hash (default) | scan */
    const char *out_pred;   /* optional pred_*.csv */
    const char *out_cm;     /* optional cm_*.csv */
    const char *out_err;    /* optional err_*.csv */
} CliPredictBatchOpts;

typedef struct {
    const char *feat_path;
    const char *meta_path;
    int         k;          /* default 3 */
    int         trials;     /* default 3 */
    const char *out_json;   /* default outputs/bench.json */
} CliBenchOpts;

typedef struct {
    const char *feat_path;
    const char *meta_path;
    const char *sample_id;  /* e.g. R00042 */
    RoseLookup  lookup;     /* hash (default) | scan */
    int         head;       /* number of leading dims to print (default 8) */
} CliDumpVecOpts;

typedef struct {
    const char *cm_csv_path;
    int         top_m;      /* optional top misclassified edges, default 5 */
    const char *out_json;   /* optional JSON summary path */
} CliGraphAnalyzeOpts;

int cli_handle_test_ds(const CliTestDsOpts *opts);
int cli_handle_test_ae(const CliTestAeOpts *opts);
int cli_handle_verify_equiv(const CliVerifyEquivOpts *opts);
int cli_handle_select_k(const CliSelectKOpts *opts);
int cli_handle_predict_one(const CliPredictOneOpts *opts);
int cli_handle_predict_batch(const CliPredictBatchOpts *opts);
int cli_handle_bench(const CliBenchOpts *opts);
int cli_handle_dump_vec(const CliDumpVecOpts *opts);
int cli_handle_graph_analyze(const CliGraphAnalyzeOpts *opts);

#endif /* ROSE_CLI_HANDLERS_H */
