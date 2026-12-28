#define _POSIX_C_SOURCE 200809L
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
static double now_sec(void) {
    static LARGE_INTEGER freq;
    LARGE_INTEGER cnt;
    if (freq.QuadPart == 0) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&cnt);
    return (double)cnt.QuadPart / (double)freq.QuadPart;
}
#else
#include <time.h>
static double now_sec(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}
#endif

static int min_int(int a, int b) { return a < b ? a : b; }
static void mm_ijk(const float *A, const float *B, float *C, int n) {
    for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++) {
            float sum = 0.0f;
            for (int k = 0; k < n; k++)
                sum += A[i * n + k] * B[k * n + j];
            C[i * n + j] = sum;
        }
}
static void mm_ikj(const float *A, const float *B, float *C, int n) {
    for (int i = 0; i < n; i++)
        for (int k = 0; k < n; k++) {
            float a = A[i * n + k];
            for (int j = 0; j < n; j++)
                C[i * n + j] += a * B[k * n + j];
        }
}

static void mm_tiled(const float *A, const float *B,
                     float *C, int n, int tile) {
    for (int ii = 0; ii < n; ii += tile)
        for (int jj = 0; jj < n; jj += tile)
            for (int kk = 0; kk < n; kk += tile)
                for (int i = ii; i < min_int(ii + tile, n); i++)
                    for (int k = kk; k < min_int(kk + tile, n); k++) {
                        float a = A[i * n + k];
                        for (int j = jj; j < min_int(jj + tile, n); j++)
                            C[i * n + j] += a * B[k * n + j];
                    }
}

static void print_row(const char *name, double t, double t0, double t1,
                      double err, double tol) {
    char r0[16] = "   N/A", r1[16] = "   N/A";
    int ok = isfinite(err) && err <= tol;
    if (t > 0.0 && t0 > 0.0) snprintf(r0, sizeof(r0), "%5.2fx", t0 / t);
    if (t > 0.0 && t1 > 0.0) snprintf(r1, sizeof(r1), "%5.2fx", t1 / t);
    printf("  %-7s 中位=%8.2f ms | 较ijk=%s | 较ikj=%s"
           " | max_err=%.2e [%s]\n",
           name, t, r0, r1, err, ok ? "OK" : "FAIL");
}

static int cmp_d(const void *p, const void *q) {
    double a = *(const double *)p;
    double b = *(const double *)q;
    return (a > b) - (a < b);
}

static int check_small(void) {
    const float A[4]={1,2,3,4}, B[4]={5,6,7,8}, E[4]={19,22,43,50};
    float C[4];
    for (int m = 0; m < 3; m++) {
        memset(C, 0, sizeof(C));
        if (m == 0) mm_ijk(A, B, C, 2);
        else if (m == 1) mm_ikj(A, B, C, 2);
        else mm_tiled(A, B, C, 2, 2);
        for (int i = 0; i < 4; i++)
            if (!isfinite(C[i]) || fabsf(C[i] - E[i]) > 1e-5f) return 0;
    }
    return 1;
}

static double bench_mode(int m, int tile, const float *A, const float *B,
                         float *C, const float *ref, int n, double *err) {
    size_t bytes = (size_t)n * n * sizeof(float);
    double t[5], me = 0.0;
    for (int r = -1; r < 5; r++) {
        memset(C, 0, bytes);             /* 清零不计入耗时 */
        double t0 = now_sec();
        if (m == 0) mm_ijk(A, B, C, n);
        else if (m == 1) mm_ikj(A, B, C, n);
        else mm_tiled(A, B, C, n, tile);
        if (r >= 0) t[r] = (now_sec() - t0) * 1000.0;
        for (int i = 0; i < n * n; i++) {
            double e = fabs((double)C[i] - ref[i]);
            if (!isfinite(e)) me = INFINITY;
            else if (e > me) me = e;
        }
    }  /* 轮次循环结束 */
    qsort(t, 5, sizeof(double), cmp_d);
    *err = me;
    return t[2];
}

int main(int argc, char **argv) {
    if (!check_small()) { printf("2x2 自检失败\n"); return 1; }
    int n = (argc > 1) ? atoi(argv[1]) : 256;
    if (n < 1 || n > 2048) { printf("尺寸范围：1..2048\n"); return 1; }
    size_t bytes = (size_t)n * n * sizeof(float);
    float *A = (float *)malloc(bytes), *B = (float *)malloc(bytes);
    float *C = (float *)malloc(bytes), *ref = (float *)malloc(bytes);
    if (!A || !B || !C || !ref) return 2;
    for (int i = 0; i < n * n; i++) {
        A[i] = ((i * 17 % 101) - 50) / 50.0f;
        B[i] = ((i * 13 % 103) - 51) / 51.0f;
    }
    memset(ref, 0, bytes); mm_ijk(A, B, ref, n);
    const char *names[] = {"ijk", "ikj", "tile32", "tile64", "tile128"};
    int tiles[] = {0, 0, 32, 64, 128};
    double tol = 1e-4 * n, ms[5], errs[5];
    int failed = 0;
    for (int m = 0; m < 5; m++) {
        ms[m] = bench_mode(m, tiles[m], A, B, C, ref, n, &errs[m]);
        if (!isfinite(errs[m]) || errs[m] > tol) failed = 1;
    }
    printf("FP32 矩阵乘法 N=%d（容差=%.1e，计时不含清零与校验）：\n",
           n, tol);
    for (int m = 0; m < 5; m++)
        print_row(names[m], ms[m], ms[0], ms[1], errs[m], tol);
    free(A); free(B); free(C); free(ref);
    return failed ? 1 : 0;
}
