# gh-screen

`radeon-issue` 的 Preflight / Scan / Screen 薄交互层。只接受一个
`owner/repo`，默认扫描最近 7 天新建的 open Issue，并在本机 `gfx1100` 上执行
RX 7900 门禁和候选选择。

```bash
radeon-issue run owner/repo --days 7 --stop-after screen
```

产物位于运行目录的 `phases/01-scan/`、`phases/02-screen/` 和 `logs/`。
