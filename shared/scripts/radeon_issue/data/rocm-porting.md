# ROCm semantic-porting checklist

Use CUDA/NVIDIA code only as a behavioral reference. Do not copy it line by
line. For every native or kernel proposal check:

- Wavefront/warp width assumptions (`64` versus `32`) and ballot/shuffle masks.
- Synchronization scope, LDS/shared-memory sizing, bank conflicts, and barriers.
- Atomic operation and dtype support on the requested gfx architecture.
- HIP/CUDA library substitutions and their error/status semantics.
- Conditional branches such as `__HIP_PLATFORM_AMD__` and `USE_ROCM`.
- Python-to-native registration through pybind, `torch.ops`, dispatcher tables,
  headers, implementations, and build files.
- Generated/hipified files: modify the source of truth, not generated output.
- Numerical behavior against a CPU or trusted reference with dtype-appropriate
  tolerance; performance changes require repeated measurements.

Classify every proposal as `root_cause_fix` or `mitigation`. Prefer the smallest
root-cause change; never hide unsupported behavior by skipping tests, widening
tolerance, or weakening assertions.
