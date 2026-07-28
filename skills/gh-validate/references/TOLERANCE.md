# Choosing a Tolerance That Means Something

A tolerance too loose passes a real precision bug. Too tight, and normal
non-determinism looks like a regression. Both failures are silent.

---

## Defaults by dtype

The engine's starting points. These are order-of-magnitude reasonable and
operator-agnostic — which is exactly their limitation.

| dtype | rtol | atol | Machine epsilon |
|---|---|---|---|
| fp32 | 1e-5 | 1e-6 | 1.19e-7 |
| fp16 | 1e-3 | 1e-3 | 9.77e-4 |
| bf16 | 1e-2 | 1e-2 | 7.81e-3 |
| fp8 (e4m3) | 5e-2 | 5e-2 | 6.25e-2 |

When the report says `tolerance.source: heuristic`, these are what was used. It
means "a plausible default", not "chosen for this operator".

---

## Why the default is often wrong

Error accumulates with the reduction length. A dot product over K elements has
error growing roughly with sqrt(K) for random signs, and linearly in the worst
case.

- A GEMM with K=64 in fp16 is fine at rtol 1e-3.
- The same GEMM at K=8192 is not. Expect roughly an order of magnitude more.

So for a large reduction, scale the tolerance with sqrt(K) rather than reaching
for a bigger constant:

```
rtol_effective ~ rtol_base * sqrt(K) / 8
```

State the K you used. A tolerance without the shape it applies to is not
reproducible.

---

## Operators that need special handling

**Softmax and attention.** The max-subtraction makes these fairly stable, but
the exponential amplifies input error. Compare post-softmax, not the logits.

**Layer norm and RMS norm.** Variance computation is catastrophic-cancellation
prone. AMD and NVIDIA may use different reduction orders, so bit-exactness is
not expected even when both are correct.

**Anything with atomics.** Atomic accumulation order is non-deterministic.
Two runs on the same GPU will differ. Do not treat run-to-run difference as a
regression here — compare distributions across repeats instead.

**Quantized paths (fp8, int8).** Scale factor selection dominates the error. A
difference in scaling strategy shows up as a large relative error even when both
implementations are correct. Compare dequantized outputs.

---

## Comparing correctly

Absolute difference alone is misleading when magnitudes vary. Prefer:

```python
rel_err = (actual - expected).abs() / (expected.abs() + atol)
max_rel = rel_err.max().item()
```

Report `max_rel`, the p99, and how many elements exceeded the tolerance. "It
passed" hides the shape of the error; "max relative error 3.2e-3 at rtol 1e-2,
with 4 of 1,048,576 elements above tolerance" does not.

Always report NaN and Inf counts separately. A NaN never satisfies any
tolerance, and averaging over them hides the failure.

---

## Reference selection

In order of preference:

1. **CPU fp64 reference.** The ground truth. Slow, so use small shapes.
2. **CPU same-dtype.** Catches gross errors, shares fp16/bf16 rounding artefacts.
3. **NVIDIA GPU same-dtype.** Useful for feature-gap parity work. Not ground
   truth — CUDA and ROCm can both be wrong in different ways.
4. **Pre-fix ROCm output.** Only valid when the fix is not supposed to change
   numerics. Useless when it is.

Say which one you used. `reference.kind: nv` means the comparison is against
CUDA behavior, which is a parity claim, not a correctness claim.

---

## Performance comparison

Numerical tolerance has a performance analogue and the same trap.

- **Warm up.** The first run includes JIT, autotuning, and allocator warm-up.
  Discard at least three iterations.
- **Repeat.** A single timing on a shared GPU is noise. Ten or more runs.
- **Report a statistic.** Median plus p90. Not the mean, which one outlier
  dominates.
- **Set a threshold.** Below roughly 5 percent, call it noise unless you can
  show otherwise with repeats.
- **Control the clock.** Thermal state and other tenants move results. Note
  whether the GPU was exclusive.

A performance claim from one run of each side is not a measurement.

---

## Writing the verdict

For `fix_confirmed: true`, all of these must hold:

1. The original failure reproduced before the fix.
2. It does not reproduce after.
3. Numerical output is within a stated, justified tolerance.
4. No performance regression beyond the stated threshold.
5. The evidence lives in referenceable artifacts, not in prose.

Miss any one and the answer is `null`, or `false` if something actively failed.
