# gh-publish

`radeon-issue` Publish / Report 终端阶段的薄交互层。它总是生成本地报告；只有
显式 `--publish` 且 `fix_confirmed=true` 才创建新分支、signed-off commit、
个人 fork push 和 Draft PR。

```bash
radeon-issue resume <run-dir> --from-phase publish --publish
```

不会使用 token URL、force push 或 upstream push。
