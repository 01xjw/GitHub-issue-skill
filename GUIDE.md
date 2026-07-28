# 使用指南

完整安装、配置和安全说明见 [README.md](README.md)。

最短流程：

```bash
./install.sh
export PATH="$HOME/.local/bin:$PATH"
radeon-issue configure implement-api
radeon-issue configure validate-api
radeon-issue configure github
radeon-issue doctor
radeon-issue run owner/repo --days 7
```

默认不执行第三方命令。真实复现/测试需显式 `--execute`；创建 Draft PR 还需
`--publish` 且独立验证得到 `fix_confirmed=true`。

恢复：

```bash
radeon-issue resume <run-dir>
radeon-issue resume <run-dir> --from-phase reproduce
```

每个阶段的完整输出在 `<run-dir>/logs/`，结构化证据在
`<run-dir>/phases/`，最终摘要在 `<run-dir>/report/final-report.md`。
