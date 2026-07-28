# gh-implement

`radeon-issue` Implement 阶段的薄交互层。它应用唯一匹配的结构化编辑，保存
snapshot 和真实 diff，并在执行已授权时运行 argv 测试。

```bash
radeon-issue resume <run-dir> --from-phase implement --stop-after implement
```

测试子进程不会继承 API 或 GitHub secret；测试通过也不会替代独立验证。
