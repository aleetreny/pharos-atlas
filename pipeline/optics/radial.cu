// A single ray evaluator compiled as a CPU reference and as a CUDA kernel.
// Layout on host and device: knots[ray][node][xy], surface[row][pixel].
// State: 0 non-water, 1 visible water, 2 terrain shadow, 3 past horizon,
// 4 insufficient evidence (propagated to every more distant cell).
#ifdef __CUDACC__
#define RADIAL __global__
#else
#include <cmath>
#define RADIAL
#endif

extern "C" RADIAL void radial(
    const float* dem, const double* rows, const double* knots,
    int height, int width, int nrays, int nsteps, int stride, int nodes,
    double origin, double step, double focal, double eye,
    double twice_radius, unsigned char* output) {
#ifdef __CUDACC__
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= nrays) return;
#else
    for (int i = 0; i < nrays; ++i) {
#endif
        double skyline = -1e100;
        const double horizon = sqrt(twice_radius * focal) + sqrt(twice_radius * eye);
        unsigned char* line = output + i * nsteps;
        bool missing = false;
        for (int j = 0; j < nsteps; ++j) {
            if (missing) {
                line[j] = 4;
                continue;
            }
            const int p = j / stride;
            const double f = (j - p * stride + 0.5) / stride;
            const double* a = knots + 2 * (nodes * i + p);
            const double x = a[0] + f * (a[2] - a[0]);
            const double y = a[1] + f * (a[3] - a[1]);
            const int row = (int)floor(origin - y * 3600.0 + 0.5);
            if (row < 0 || row >= height) {
                missing = true;
                line[j] = 4;
                continue;
            }
            const int col = (int)floor(rows[2*row + 1] + x * rows[2*row] + 0.5);
            if (col < 0 || col >= width || !isfinite(dem[row * width + col])) {
                missing = true;
                line[j] = 4;
                continue;
            }
            const double z = dem[row * width + col];
            const double d = step * (j + 0.5);
            const double offset = focal + d * d / twice_radius;
            // A vessel may be visible AGAIN behind low land. Only preceding
            // terrain can occlude it. Curvature has its own analytic cutoff.
            line[j] = z != 0.0 ? 0 : d > horizon ? 3 :
                      (eye - offset) / d >= skyline ? 1 : 2;
            const double slope = (z - offset) / d;
            if (slope > skyline) skyline = slope;
        }
#ifndef __CUDACC__
    }
#endif
}
