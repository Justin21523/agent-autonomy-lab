// M18-INFRA-FINAL: tiny CUDA target for cuda-checkpoint.  256 MiB of known values + a device-side beat counter.
// Every beat: kernel-side check, full host read-back check, FNV-1a of the buffer.  SIGTERM -> final line, rc 0 iff never mismatched.
#include <cuda_runtime.h>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <unistd.h>
#include <vector>
#define CK(x) do { cudaError_t e = (x); if (e != cudaSuccess) { printf("CUDA_ERROR %s line %d: %s\n", #x, __LINE__, cudaGetErrorString(e)); exit(2); } } while (0)

__device__ unsigned int expect(unsigned int i) { return i * 2654435761u ^ 0x5a5a5a5au; }
static unsigned int expect_h(unsigned int i) { return i * 2654435761u ^ 0x5a5a5a5au; }
__global__ void fill(unsigned int *v, unsigned int n) { unsigned int i = blockIdx.x * blockDim.x + threadIdx.x; if (i < n) v[i] = expect(i); }
__global__ void verify(const unsigned int *v, unsigned int n, unsigned int *bad, unsigned int *beats) {
  unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i < n && v[i] != expect(i)) atomicAdd(bad, 1u);
  if (i == 0) *beats += 1;
}
static volatile sig_atomic_t stop_req = 0;
static void on_term(int) { stop_req = 1; }

int main() {
  const unsigned int n = 64u * 1024 * 1024, block = 256, grid = n / block;
  signal(SIGTERM, on_term);
  setvbuf(stdout, nullptr, _IOLBF, 0);
  unsigned int *v, *st;
  CK(cudaMalloc(&v, n * sizeof(*v)));
  CK(cudaMalloc(&st, 2 * sizeof(*st)));
  CK(cudaMemset(st, 0, 2 * sizeof(*st)));
  fill<<<grid, block>>>(v, n); CK(cudaDeviceSynchronize());
  std::vector<unsigned int> h(n);
  printf("READY pid=%d bytes=%zu ptr=%p\n", getpid(), n * sizeof(*v), (void *)v);
  unsigned long total_bad = 0;
  for (unsigned int beat = 1; !stop_req; beat++) {
    CK(cudaMemset(st, 0, sizeof(*st)));
    verify<<<grid, block>>>(v, n, st, st + 1); CK(cudaDeviceSynchronize());
    unsigned int out[2]; CK(cudaMemcpy(out, st, sizeof(out), cudaMemcpyDeviceToHost));
    CK(cudaMemcpy(h.data(), v, n * sizeof(*v), cudaMemcpyDeviceToHost));
    unsigned long host_bad = 0; uint64_t fnv = 1469598103934665603ULL;
    for (unsigned int i = 0; i < n; i++) { host_bad += h[i] != expect_h(i); fnv = (fnv ^ h[i]) * 1099511628211ULL; }
    total_bad += out[0] + host_bad + (out[1] != beat);
    timespec t; clock_gettime(CLOCK_REALTIME, &t);
    printf("BEAT %u t=%ld.%03ld gpu_bad=%u host_bad=%lu dev_counter=%u fnv=%016llx\n",
           beat, (long)t.tv_sec, t.tv_nsec / 1000000, out[0], host_bad, out[1], (unsigned long long)fnv);
    usleep(500000);
  }
  CK(cudaFree(v)); CK(cudaFree(st));
  printf("FINAL total_bad=%lu\n", total_bad);
  return total_bad != 0;
}
