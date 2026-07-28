# gh-locate

`radeon-issue` 的 Locate / Reproduce 薄交互层。它重新检查硬件门禁、浅克隆仓库、
排序候选源码，并生成安全的复现 argv。默认不运行第三方命令。

```bash
radeon-issue resume <run-dir> --from-phase locate --stop-after reproduce
```

真实运行需显式保留或设置 `--execute`，推荐使用 Docker。
