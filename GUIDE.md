# 使用指南

完整安装、配置和安全说明见 [README.md](README.md)。

最短流程：

```bash
./install.sh
export PATH="$HOME/.local/bin:$PATH"
radeon-issue setup
```

使用安全单文件一次配置两套模型与 GitHub：

```bash
cp config/bootstrap.example.json config/bootstrap.json
chmod 600 config/bootstrap.json
# 每个 API 只填写 key/model_id，再填写 github.token
./install.sh
radeon-issue auth-detect --repo owner/repository
```

`install.sh` 会从 `model_id` 自动匹配 provider、endpoint 和 family。私有的
`config/bootstrap.json` 已被 `.gitignore` 忽略且不会复制进 Skill；也可以通过
`--config-file` 读取仓库外文件。详细格式与安全约束见 README。

三个模式：

```bash
# 1. Reviewer：多仓语义审查；JSON+Markdown，Cursor 额外渲染 Canvas
radeon-issue review --preset amd-ai --repo owner/repo

# 2. End-to-End：基于 Reviewer 结果计算本机资格，用户选择后再解决
radeon-issue solve <review-run> --select owner/repo#123

# 3. Interactive：用户指定 Issue，逐阶段确认/补充/回退
radeon-issue interactive owner/repo --issue 123
radeon-issue step <run-dir>
radeon-issue approve <run-dir>
```

模式自检：

```bash
radeon-issue doctor --mode reviewer
radeon-issue doctor --mode end-to-end
radeon-issue doctor --mode interactive
```

配置过程中两个解决角色分别执行隔离的 `opencode auth login`。Reviewer 的低
置信度分类复用 Implement；Validate 使用不同 provider/family 独立验收。

通过 OpenCode 实时运行整个 Skill：

```bash
opencode auth login
opencode models

radeon-issue opencode-run owner/repo \
  --model <outer-provider>/<outer-model> \
  --execute
```

也可以直接启动 `opencode`，输入：

```text
Use radeon-issue-fix. Start by asking whether I want Reviewer, End-to-End, or
Interactive mode.
```

外层 OpenCode 使用默认 auth；内部 Implement/Validate 使用两个不同的
`XDG_DATA_HOME/XDG_CONFIG_HOME`，避免共用凭据、session 或 SQLite。

如果不能使用 OpenCode，仍可用 `configure implement-api` /
`configure validate-api` 配置直接 API backend。

默认不执行第三方命令。真实复现/测试需显式 `--execute`；创建 Draft PR 还需
`--publish` 且独立验证得到 `fix_confirmed=true`。

恢复：

```bash
radeon-issue resume <run-dir>
radeon-issue resume <run-dir> --from-phase reproduce
```

每个阶段的完整输出在 `<run-dir>/logs/`，结构化证据在
`<run-dir>/phases/`，最终摘要在 `<run-dir>/report/final-report.md`。

Reviewer 的正式数据是 `<run-dir>/report/review-report.v1.json`，Markdown 在
同目录。Cursor Canvas 必须由该 JSON 渲染；不能成为唯一产物。
