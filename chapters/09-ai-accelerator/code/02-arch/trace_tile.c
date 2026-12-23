// One 16 x 16 tile. Build with the Gemmini bareMetalC Makefile for RTL/Spike,
// or with a host C compiler to inspect the two logical dataflows.
#include <stdint.h>
#include <stdio.h>
#ifdef BAREMETAL
#include "include/gemmini.h"
#if DIM != 16 || BANK_NUM * BANK_ROWS < 64 || ACC_ROWS < 16
#error This example requires DIM=16, 64 scratchpad rows and 16 accumulator rows
#endif
#else
#define DIM 16
typedef int8_t elem_t;
#define row_align(n)
#endif

typedef elem_t matrix[DIM][DIM];
static matrix A row_align(1), B row_align(1), D row_align(1);
static matrix ws row_align(1), os row_align(1);

#ifdef BAREMETAL
static void run_gemmini(void) {
    const uint32_t acc = 0x80000000u;
    gemmini_flush(0);
    gemmini_config_ld(sizeof A[0]);
    gemmini_config_st(sizeof ws[0]);
    gemmini_mvin(A, 0);
    gemmini_mvin(B, 16);
    gemmini_mvin(D, 32);

    gemmini_config_ex(WEIGHT_STATIONARY, 0, 0);
    gemmini_preload(16, acc);
    gemmini_compute_preloaded(0, 32);
    gemmini_mvout(ws, acc);
    gemmini_fence();

    gemmini_config_ex(OUTPUT_STATIONARY, 0, 0);
    gemmini_preload(32, 48);
    gemmini_compute_preloaded(0, 16);
    gemmini_mvout(os, 48);
    gemmini_fence();
}
#else
static void run_models(void) {
    // WS: each (k,j) holds a weight. Pass partial sums down the column.
    int partial[DIM][DIM];
    for (int i = 0; i < DIM; ++i)
        for (int j = 0; j < DIM; ++j)
            partial[i][j] = D[i][j];
    for (int k = 0; k < DIM; ++k)
        for (int j = 0; j < DIM; ++j) {
            int weight = B[k][j];
            for (int i = 0; i < DIM; ++i)
                partial[i][j] += A[i][k] * weight;
        }
    // OS: keep the partial sum in one (i,j) until the dot product ends.
    for (int i = 0; i < DIM; ++i)
        for (int j = 0; j < DIM; ++j) {
            ws[i][j] = partial[i][j];
            int sum = D[i][j];
            for (int k = 0; k < DIM; ++k) {
                sum += A[i][k] * B[k][j];
                if (i == 0 && j == 0)
                    printf("k=%2d  a=%2d  b=%2d  sum=%2d\n",
                           k, A[i][k], B[k][j], sum);
            }
            os[i][j] = sum;
        }
}
#endif

int main(void) {
    for (int i = 0; i < DIM; ++i)
        for (int j = 0; j < DIM; ++j) {
            A[i][j] = (i + j) % 4 - 2;
            B[i][j] = (2 * i + j) % 3 - 1;
            D[i][j] = (i + j) % 3 - 1;
        }
#ifdef BAREMETAL
    run_gemmini();
    const char *mode = "Gemmini";
#else
    run_models();
    const char *mode = "CPU";
#endif
    for (int i = 0; i < DIM; ++i)
        for (int j = 0; j < DIM; ++j) {
            int gold = D[i][j];
            for (int k = 0; k < DIM; ++k)
                gold += A[i][k] * B[k][j];
            if (ws[i][j] != gold || os[i][j] != gold) {
                printf("C[%d][%d]: WS=%d OS=%d expected=%d\n",
                       i, j, ws[i][j], os[i][j], gold);
                return 1;
            }
        }
    printf("%s PASS: C[0][0]=%d C[1][2]=%d\n", mode, ws[0][0], os[1][2]);
    return 0;
}
