# gh-validate

`radeon-issue` Validate 阶段的薄交互层。它在相同条件下比较 baseline/fixed，
先计算确定性门禁，再由完全分离的 Validate API 在新上下文中解释证据。

```bash
radeon-issue resume <run-dir> --from-phase validate --stop-after validate
```

`fix_confirmed` 为 true / false / null；缺少真实执行证据时只能是 null。
