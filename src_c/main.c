#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

#include "cli_handlers.h"
#include "common.h"
#include "test_cm.h"
#include "cm_from_csv.h"

#define ROSE_ENGINE_VERSION "2.0.0"
#define ROSE_EXIT_USAGE     2

static void print_global_help(FILE *out) {
    fprintf(out,
            "rose_engine %s - Rose Leaf Disease Detection C11 CLI\n"
            "\n"
            "Usage:\n"
            "  rose_engine <subcommand> [options]\n"
            "  rose_engine --help | -h\n"
            "  rose_engine --version | -V\n"
            "\n"
            "Subcommands:\n"
            "  test-ds        Run data-structure self-tests (HashTable S1, MaxHeap S2)\n"
            "  test-ae        Run A-E tie-breaking / boundary defense check\n"
            "  verify-equiv   Verify MaxHeap KNN vs MergeSort KNN equivalence\n"
            "  select-k       Evaluate candidate K values on validation split\n"
            "  predict-one    Predict a single RFEAT001 query vector (JSON stdout)\n"
            "  predict-batch  Evaluate a split (val|test) and emit CSV reports\n"
            "  bench          Benchmark heap vs sort KNN and hash vs scan lookup\n"
            "  dump-vec       Look up a sample_id and inspect leading feature dims\n"
            "  graph-analyze  Analyze directed confusion graph from a cm_*.csv\n"
            "  cm-from-csv    Build confusion matrix / misclassified CSV from predictions CSV\n"
            "\n"
            "Run 'rose_engine <subcommand> --help' for subcommand-specific options.\n",
            ROSE_ENGINE_VERSION);
}

static void print_help_test_ds(FILE *out) {
    fprintf(out,
            "Usage: rose_engine test-ds [options]\n"
            "\n"
            "Options:\n"
            "  --verbose            Enable verbose self-test output\n"
            "  --s1-log-out <path>  Optional path to export HashTable S1 trace JSON\n"
            "  --s2-log-out <path>  Optional path to export MaxHeap S2 trace JSON\n"
            "  -h, --help           Show this help message\n");
}

static void print_help_test_ae(FILE *out) {
    fprintf(out,
            "Usage: rose_engine test-ae [options]\n"
            "\n"
            "Options:\n"
            "  --e-dist <double>  Distance for sample E (default: 2.0, finite >= 0)\n"
            "  --trace            Print step-by-step heap and voting trace\n"
            "  -h, --help         Show this help message\n");
}

static void print_help_verify_equiv(FILE *out) {
    fprintf(out,
            "Usage: rose_engine verify-equiv --feat <path> --meta <path> [options]\n"
            "\n"
            "Options:\n"
            "  --feat <path>  Path to RFEAT001 feature binary (required)\n"
            "  --meta <path>  Path to samples_meta.csv (required)\n"
            "  --k <int>      Number of neighbors K (default: 3, > 0)\n"
            "  -h, --help     Show this help message\n");
}

static void print_help_select_k(FILE *out) {
    fprintf(out,
            "Usage: rose_engine select-k --feat <path> --meta <path> [options]\n"
            "\n"
            "Options:\n"
            "  --feat <path>      Path to RFEAT001 feature binary (required)\n"
            "  --meta <path>      Path to samples_meta.csv (required)\n"
            "  --ks <csv_ints>    Comma-separated positive K list (default: 1,3,5,7,9)\n"
            "  --out <path>       Optional CSV path for K selection results\n"
            "  -h, --help         Show this help message\n");
}

static void print_help_predict_one(FILE *out) {
    fprintf(out,
            "Usage: rose_engine predict-one --feat <path> --meta <path> --query <path> [options]\n"
            "\n"
            "Options:\n"
            "  --feat <path>         Path to reference RFEAT001 feature binary (required)\n"
            "  --meta <path>         Path to reference samples_meta.csv (required)\n"
            "  --query <path>        Path to single-vector RFEAT001 query binary (required)\n"
            "  --k <int>             Number of neighbors K (default: 3, > 0)\n"
            "  --backend heap|sort   KNN backend (default: heap)\n"
            "  --lookup hash|scan    Sample lookup strategy (default: hash)\n"
            "  --pretty              Pretty-print JSON output\n"
            "  -h, --help            Show this help message\n");
}

static void print_help_predict_batch(FILE *out) {
    fprintf(out,
            "Usage: rose_engine predict-batch --feat <path> --meta <path> [options]\n"
            "\n"
            "Options:\n"
            "  --feat <path>         Path to RFEAT001 feature binary (required)\n"
            "  --meta <path>         Path to samples_meta.csv (required)\n"
            "  --split val|test      Target split to evaluate (default: test)\n"
            "  --k <int>             Number of neighbors K (default: 3, > 0)\n"
            "  --backend heap|sort   KNN backend (default: heap)\n"
            "  --lookup hash|scan    Sample lookup strategy (default: hash)\n"
            "  --out-pred <path>     Optional output path for pred_*.csv\n"
            "  --out-cm <path>       Optional output path for cm_*.csv\n"
            "  --out-err <path>      Optional output path for err_*.csv\n"
            "  -h, --help            Show this help message\n");
}

static void print_help_bench(FILE *out) {
    fprintf(out,
            "Usage: rose_engine bench --feat <path> --meta <path> [options]\n"
            "\n"
            "Options:\n"
            "  --feat <path>    Path to RFEAT001 feature binary (required)\n"
            "  --meta <path>    Path to samples_meta.csv (required)\n"
            "  --k <int>        Number of neighbors K (default: 3, > 0)\n"
            "  --trials <int>   Number of benchmark trials (default: 3, > 0)\n"
            "  --out <path>     Output benchmark JSON path (default: outputs/bench.json)\n"
            "  -h, --help       Show this help message\n");
}

static void print_help_dump_vec(FILE *out) {
    fprintf(out,
            "Usage: rose_engine dump-vec --feat <path> --meta <path> --sample-id <id> [options]\n"
            "\n"
            "Options:\n"
            "  --feat <path>         Path to RFEAT001 feature binary (required)\n"
            "  --meta <path>         Path to samples_meta.csv (required)\n"
            "  --sample-id <id>      Target sample identifier, e.g. R00042 (required)\n"
            "  --lookup hash|scan    Sample lookup strategy (default: hash)\n"
            "  --head <int>          Number of leading dimensions to print (default: 8, > 0)\n"
            "  -h, --help            Show this help message\n");
}

static void print_help_graph_analyze(FILE *out) {
    fprintf(out,
            "Usage: rose_engine graph-analyze --cm-csv <path> [options]\n"
            "\n"
            "Options:\n"
            "  --cm-csv <path>  Path to confusion matrix CSV (required)\n"
            "  --top-m <int>    Number of top confusion edges to report (default: 5, > 0)\n"
            "  --out <path>     Optional JSON summary output path\n"
            "  -h, --help       Show this help message\n");
}

static int is_help_flag(const char *arg) {
    return strcmp(arg, "-h") == 0 || strcmp(arg, "--help") == 0;
}

/*
 * Matches an option requiring a non-empty value in either "--opt value" or
 * "--opt=value" form.
 * Returns:
 *   1  if matched and value extracted into *out_val
 *   0  if argv[*idx] does not match opt_name
 *  -1  if matched but value is missing or empty (diagnostic printed to stderr)
 */
static int match_opt_value(const char *subcmd,
                           int argc,
                           char **argv,
                           int *idx,
                           const char *opt_name,
                           const char **out_val) {
    const char *arg = argv[*idx];
    size_t name_len = strlen(opt_name);

    if (strcmp(arg, opt_name) == 0) {
        if (*idx + 1 >= argc) {
            fprintf(stderr, "rose_engine %s: missing value for %s\n", subcmd, opt_name);
            return -1;
        }
        *idx += 1;
        if (argv[*idx][0] == '\0') {
            fprintf(stderr, "rose_engine %s: empty value for %s\n", subcmd, opt_name);
            return -1;
        }
        *out_val = argv[*idx];
        return 1;
    }

    if (strncmp(arg, opt_name, name_len) == 0 && arg[name_len] == '=') {
        const char *val = arg + name_len + 1;
        if (val[0] == '\0') {
            fprintf(stderr, "rose_engine %s: empty value for %s\n", subcmd, opt_name);
            return -1;
        }
        *out_val = val;
        return 1;
    }

    return 0;
}

static int parse_positive_int(const char *subcmd,
                              const char *opt_name,
                              const char *raw,
                              int *out_val) {
    char *end = NULL;
    long parsed = 0;

    if (raw == NULL || raw[0] == '\0' || isspace((unsigned char)raw[0])) {
        fprintf(stderr, "rose_engine %s: invalid integer for %s: '%s'\n",
                subcmd, opt_name, raw ? raw : "");
        return 0;
    }

    errno = 0;
    parsed = strtol(raw, &end, 10);
    if (errno == ERANGE || end == raw || *end != '\0' || parsed <= 0 || parsed > INT_MAX) {
        fprintf(stderr, "rose_engine %s: %s must be a positive integer (got '%s')\n",
                subcmd, opt_name, raw);
        return 0;
    }

    *out_val = (int)parsed;
    return 1;
}

static int parse_nonneg_double(const char *subcmd,
                               const char *opt_name,
                               const char *raw,
                               double *out_val) {
    char *end = NULL;
    double parsed = 0.0;

    if (raw == NULL || raw[0] == '\0' || isspace((unsigned char)raw[0])) {
        fprintf(stderr, "rose_engine %s: invalid number for %s: '%s'\n",
                subcmd, opt_name, raw ? raw : "");
        return 0;
    }

    errno = 0;
    parsed = strtod(raw, &end);
    if (errno == ERANGE || end == raw || *end != '\0' || !isfinite(parsed) || parsed < 0.0) {
        fprintf(stderr, "rose_engine %s: %s must be a finite non-negative number (got '%s')\n",
                subcmd, opt_name, raw);
        return 0;
    }

    *out_val = parsed;
    return 1;
}

static int parse_backend(const char *subcmd, const char *raw, RoseBackend *out_val) {
    if (strcmp(raw, "heap") == 0) {
        *out_val = ROSE_BACKEND_HEAP;
        return 1;
    }
    if (strcmp(raw, "sort") == 0) {
        *out_val = ROSE_BACKEND_SORT;
        return 1;
    }
    fprintf(stderr, "rose_engine %s: invalid --backend '%s' (expected 'heap' or 'sort')\n",
            subcmd, raw);
    return 0;
}

static int parse_lookup(const char *subcmd, const char *raw, RoseLookup *out_val) {
    if (strcmp(raw, "hash") == 0) {
        *out_val = ROSE_LOOKUP_HASH;
        return 1;
    }
    if (strcmp(raw, "scan") == 0) {
        *out_val = ROSE_LOOKUP_SCAN;
        return 1;
    }
    fprintf(stderr, "rose_engine %s: invalid --lookup '%s' (expected 'hash' or 'scan')\n",
            subcmd, raw);
    return 0;
}

static int parse_split(const char *subcmd, const char *raw, const char **out_val) {
    if (strcmp(raw, "val") == 0 || strcmp(raw, "test") == 0) {
        *out_val = raw;
        return 1;
    }
    fprintf(stderr, "rose_engine %s: invalid --split '%s' (expected 'val' or 'test')\n",
            subcmd, raw);
    return 0;
}

static int parse_ks_csv(const char *subcmd,
                        const char *raw,
                        int ks_out[ROSE_MAX_KS],
                        size_t *n_ks_out) {
    const char *p = raw;
    size_t count = 0;

    if (raw == NULL || raw[0] == '\0') {
        fprintf(stderr, "rose_engine %s: --ks must be a non-empty comma-separated list of positive integers\n",
                subcmd);
        return 0;
    }

    for (;;) {
        char tok[32];
        size_t len = 0;
        int val = 0;

        while (p[len] != '\0' && p[len] != ',') {
            len++;
        }
        if (len == 0) {
            fprintf(stderr, "rose_engine %s: empty element in --ks '%s'\n", subcmd, raw);
            return 0;
        }
        if (len >= sizeof(tok)) {
            fprintf(stderr, "rose_engine %s: token too long in --ks '%s'\n", subcmd, raw);
            return 0;
        }
        if (count >= ROSE_MAX_KS) {
            fprintf(stderr, "rose_engine %s: --ks accepts at most %d values\n",
                    subcmd, ROSE_MAX_KS);
            return 0;
        }

        memcpy(tok, p, len);
        tok[len] = '\0';
        if (!parse_positive_int(subcmd, "--ks", tok, &val)) {
            return 0;
        }
        ks_out[count++] = val;

        if (p[len] == '\0') {
            break;
        }
        p += len + 1;
        if (*p == '\0') {
            fprintf(stderr, "rose_engine %s: trailing comma in --ks '%s'\n", subcmd, raw);
            return 0;
        }
    }

    *n_ks_out = count;
    return 1;
}

static int run_test_ds(int argc, char **argv) {
    const char *subcmd = "test-ds";
    CliTestDsOpts opts;
    int i;

    opts.verbose = 0;
    opts.s1_log_out = NULL;
    opts.s2_log_out = NULL;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_test_ds(stdout);
            return 0;
        }
        if (strcmp(argv[i], "--verbose") == 0) {
            opts.verbose = 1;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--s1-log-out", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.s1_log_out = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--s2-log-out", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.s2_log_out = val;
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    /* HJC 基础模块自测与 CHY 路由共用统一入口 test-ds：
     * 先保留 cli_handle_test_ds（当前由 stub/cli_bridge 提供），再运行 HJC 的
     * label_map + confusion_matrix 自测，任一失败都返回非 0。 */
    {
        int handler_rc = cli_handle_test_ds(&opts);
        int hjc_rc = rose_selftest_run();
        return (handler_rc != 0) ? handler_rc : hjc_rc;
    }
}

static int run_test_ae(int argc, char **argv) {
    const char *subcmd = "test-ae";
    CliTestAeOpts opts;
    int i;

    opts.e_dist = 2.0;
    opts.trace = 0;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_test_ae(stdout);
            return 0;
        }
        if (strcmp(argv[i], "--trace") == 0) {
            opts.trace = 1;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--e-dist", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_nonneg_double(subcmd, "--e-dist", val, &opts.e_dist)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_test_ae(&opts);
}

static int run_verify_equiv(int argc, char **argv) {
    const char *subcmd = "verify-equiv";
    CliVerifyEquivOpts opts;
    int i;

    opts.feat_path = NULL;
    opts.meta_path = NULL;
    opts.k = 3;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_verify_equiv(stdout);
            return 0;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--feat", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.feat_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--meta", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.meta_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--k", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--k", val, &opts.k)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.feat_path == NULL || opts.meta_path == NULL) {
        fprintf(stderr, "rose_engine %s: --feat and --meta are required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_verify_equiv(&opts);
}

static int run_select_k(int argc, char **argv) {
    const char *subcmd = "select-k";
    CliSelectKOpts opts;
    int i;

    memset(&opts, 0, sizeof(opts));
    opts.ks[0] = 1;
    opts.ks[1] = 3;
    opts.ks[2] = 5;
    opts.ks[3] = 7;
    opts.ks[4] = 9;
    opts.n_ks = 5;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_select_k(stdout);
            return 0;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--feat", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.feat_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--meta", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.meta_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--ks", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_ks_csv(subcmd, val, opts.ks, &opts.n_ks)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--out", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.out_csv = val;
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.feat_path == NULL || opts.meta_path == NULL) {
        fprintf(stderr, "rose_engine %s: --feat and --meta are required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_select_k(&opts);
}

static int run_predict_one(int argc, char **argv) {
    const char *subcmd = "predict-one";
    CliPredictOneOpts opts;
    int i;

    opts.feat_path = NULL;
    opts.meta_path = NULL;
    opts.query_path = NULL;
    opts.k = 3;
    opts.backend = ROSE_BACKEND_HEAP;
    opts.lookup = ROSE_LOOKUP_HASH;
    opts.pretty_json = 0;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_predict_one(stdout);
            return 0;
        }
        if (strcmp(argv[i], "--pretty") == 0) {
            opts.pretty_json = 1;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--feat", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.feat_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--meta", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.meta_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--query", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.query_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--k", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--k", val, &opts.k)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--backend", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_backend(subcmd, val, &opts.backend)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--lookup", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_lookup(subcmd, val, &opts.lookup)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.feat_path == NULL || opts.meta_path == NULL || opts.query_path == NULL) {
        fprintf(stderr, "rose_engine %s: --feat, --meta, and --query are required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_predict_one(&opts);
}

static int run_predict_batch(int argc, char **argv) {
    const char *subcmd = "predict-batch";
    CliPredictBatchOpts opts;
    int i;

    opts.feat_path = NULL;
    opts.meta_path = NULL;
    opts.split = "test";
    opts.k = 3;
    opts.backend = ROSE_BACKEND_HEAP;
    opts.lookup = ROSE_LOOKUP_HASH;
    opts.out_pred = NULL;
    opts.out_cm = NULL;
    opts.out_err = NULL;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_predict_batch(stdout);
            return 0;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--feat", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.feat_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--meta", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.meta_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--split", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_split(subcmd, val, &opts.split)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--k", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--k", val, &opts.k)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--backend", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_backend(subcmd, val, &opts.backend)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--lookup", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_lookup(subcmd, val, &opts.lookup)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--out-pred", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.out_pred = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--out-cm", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.out_cm = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--out-err", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.out_err = val;
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.feat_path == NULL || opts.meta_path == NULL) {
        fprintf(stderr, "rose_engine %s: --feat and --meta are required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_predict_batch(&opts);
}

static int run_bench(int argc, char **argv) {
    const char *subcmd = "bench";
    CliBenchOpts opts;
    int i;

    opts.feat_path = NULL;
    opts.meta_path = NULL;
    opts.k = 3;
    opts.trials = 3;
    opts.out_json = "outputs/bench.json";

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_bench(stdout);
            return 0;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--feat", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.feat_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--meta", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.meta_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--k", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--k", val, &opts.k)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--trials", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--trials", val, &opts.trials)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--out", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.out_json = val;
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.feat_path == NULL || opts.meta_path == NULL) {
        fprintf(stderr, "rose_engine %s: --feat and --meta are required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_bench(&opts);
}

static int run_dump_vec(int argc, char **argv) {
    const char *subcmd = "dump-vec";
    CliDumpVecOpts opts;
    int i;

    opts.feat_path = NULL;
    opts.meta_path = NULL;
    opts.sample_id = NULL;
    opts.lookup = ROSE_LOOKUP_HASH;
    opts.head = 8;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_dump_vec(stdout);
            return 0;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--feat", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.feat_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--meta", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.meta_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--sample-id", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.sample_id = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--lookup", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_lookup(subcmd, val, &opts.lookup)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--head", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--head", val, &opts.head)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.feat_path == NULL || opts.meta_path == NULL || opts.sample_id == NULL) {
        fprintf(stderr, "rose_engine %s: --feat, --meta, and --sample-id are required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_dump_vec(&opts);
}

static int run_graph_analyze(int argc, char **argv) {
    const char *subcmd = "graph-analyze";
    CliGraphAnalyzeOpts opts;
    int i;

    opts.cm_csv_path = NULL;
    opts.top_m = 5;
    opts.out_json = NULL;

    for (i = 2; i < argc; ++i) {
        const char *val = NULL;
        int m;

        if (is_help_flag(argv[i])) {
            print_help_graph_analyze(stdout);
            return 0;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--cm-csv", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.cm_csv_path = val;
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--top-m", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            if (!parse_positive_int(subcmd, "--top-m", val, &opts.top_m)) {
                return ROSE_EXIT_USAGE;
            }
            continue;
        }
        m = match_opt_value(subcmd, argc, argv, &i, "--out", &val);
        if (m < 0) {
            return ROSE_EXIT_USAGE;
        }
        if (m > 0) {
            opts.out_json = val;
            continue;
        }

        fprintf(stderr, "rose_engine %s: unknown option '%s'\n", subcmd, argv[i]);
        return ROSE_EXIT_USAGE;
    }

    if (opts.cm_csv_path == NULL) {
        fprintf(stderr, "rose_engine %s: --cm-csv is required\n", subcmd);
        return ROSE_EXIT_USAGE;
    }

    return cli_handle_graph_analyze(&opts);
}

int main(int argc, char **argv) {
    const char *cmd = NULL;

#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8);
    SetConsoleCP(CP_UTF8);
#endif

    if (argc < 2) {
        print_global_help(stderr);
        return ROSE_EXIT_USAGE;
    }

    cmd = argv[1];
    if (is_help_flag(cmd)) {
        print_global_help(stdout);
        return 0;
    }
    if (strcmp(cmd, "--version") == 0 || strcmp(cmd, "-V") == 0) {
        printf("rose_engine %s\n", ROSE_ENGINE_VERSION);
        return 0;
    }

    if (strcmp(cmd, "test-ds") == 0) {
        return run_test_ds(argc, argv);
    }
    if (strcmp(cmd, "test-ae") == 0) {
        return run_test_ae(argc, argv);
    }
    if (strcmp(cmd, "verify-equiv") == 0) {
        return run_verify_equiv(argc, argv);
    }
    if (strcmp(cmd, "select-k") == 0) {
        return run_select_k(argc, argv);
    }
    if (strcmp(cmd, "predict-one") == 0) {
        return run_predict_one(argc, argv);
    }
    if (strcmp(cmd, "predict-batch") == 0) {
        return run_predict_batch(argc, argv);
    }
    if (strcmp(cmd, "bench") == 0) {
        return run_bench(argc, argv);
    }
    if (strcmp(cmd, "dump-vec") == 0) {
        return run_dump_vec(argc, argv);
    }
    if (strcmp(cmd, "graph-analyze") == 0) {
        return run_graph_analyze(argc, argv);
    }
    if (strcmp(cmd, "cm-from-csv") == 0) {
        return rose_cm_from_csv_run(argc - 1, argv + 1);
    }

    fprintf(stderr, "rose_engine: unknown subcommand '%s' (run 'rose_engine --help')\n", cmd);
    return ROSE_EXIT_USAGE;
}
