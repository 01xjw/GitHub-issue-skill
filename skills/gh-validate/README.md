# gh-validate

A thin interaction layer over the `radeon-issue` Validate phase. It compares
baseline and fixed results under equivalent conditions, evaluates deterministic
gates first, and then asks the fully isolated Validate API to explain the
evidence in a fresh context.

```bash
radeon-issue resume <run-dir> --from-phase validate --stop-after validate
```

`fix_confirmed` is true, false, or null. It must remain null when real execution
evidence is unavailable.
