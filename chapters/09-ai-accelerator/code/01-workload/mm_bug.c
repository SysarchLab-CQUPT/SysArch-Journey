#include <stdio.h>
static void mm_ijk2(const float *A, const float *B, float *C) {
    for (int i = 0; i < 2; i++)
        for (int j = 0; j < 2; j++) {
            float sum = 0.0f;
            for (int k = 0; k < 2; k++)
                sum += A[i * 2 + k] * B[k * 2 + j];
            C[i * 2 + j] = sum;
        }
}
static void mm_ikj2(const float *A, const float *B, float *C) {
    for (int i = 0; i < 2; i++)
        for (int k = 0; k < 2; k++) {
            float a = A[i * 2 + k];
            for (int j = 0; j < 2; j++)
                C[i * 2 + j] += a * B[k * 2 + j];
        }
}
static void mm_ijk_acc2(const float *A, const float *B, float *C) {
    for (int i = 0; i < 2; i++)
        for (int j = 0; j < 2; j++)
            for (int k = 0; k < 2; k++)
                C[i * 2 + j] += A[i * 2 + k] * B[k * 2 + j];
}
int main(void) {
    const float A[4] = {1, 2, 3, 4}, B[4] = {5, 6, 7, 8};
    float C[4] = {0, 0, 0, 0};
    mm_ijk2(A, B, C);
    printf("mm_ijk2     -> C[0]=%.0f\n", C[0]);
    mm_ikj2(A, B, C);
    printf("mm_ikj2     -> C[0]=%.0f\n", C[0]);
    mm_ijk_acc2(A, B, C);
    printf("mm_ijk_acc2 -> C[0]=%.0f\n", C[0]);
    return 0;
}
