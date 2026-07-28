# gh-fix-plan

`radeon-issue` Plan 阶段的薄交互层。它只使用 Implement API，根据 Issue、Locate
和 Reproduce 证据生成结构化根因与修改方案，不改代码。

```bash
radeon-issue resume <run-dir> --from-phase plan --stop-after plan
```

输出为 `phases/05-plan/implementation-plan.v1.json`，旧计划通过运行历史保留。
