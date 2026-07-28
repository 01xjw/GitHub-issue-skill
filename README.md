# Radeon Issue Agent

面向 **Radeon RX 7900 XT/XTX（gfx1100）** 的轻量、独立
Issue-to-Draft-PR 工作流。

它从终端接收一个 `owner/repo`，默认扫描最近 7 天新建的 open Issue，执行
RX 7900 硬件门禁、代码定位、复现、修复方案、结构化修改、独立验证，并在证据
完整且用户明确允许时，把新分支推到个人 fork 后创建 Draft PR。

本仓库包含完整实现，不依赖另一套服务或流水线。

## 特性

- 单仓库、精确 UTC 7 天 `created_at` 窗口，不回退到内置白名单。
- 启动时严格要求本机 AMD 架构为 `gfx1100`。
- Screen 与 Locate 双重硬件门禁：`exact`、`generic`、`multi_arch`、
  `rejected`。
- 修改与验证使用两套强制隔离的 endpoint、model、family、API key。
- API key 只存于权限 `0600` 的本地 secrets 文件，不写日志、YAML 或运行产物。
- 精确 `old_string → new_string` 结构化编辑，路径越界和歧义匹配直接失败。
- 基线与修复后命令、测试、stdout/stderr、环境和判定证据全部落盘。
- 原子 `progress.json` / `state.json` / phase result，支持 resume 和
  `--from-phase`。
- 发布只走 `gh` 凭据存储、个人 fork、新分支、普通 push、Draft PR；不使用
  token URL 或 force push。

## 适用边界

这是一个有意收窄的工具：

- 只支持 Linux 单机上的 RX 7900 / `gfx1100`。
- Issue 若只针对其他 AMD gfx、NVIDIA、非 Linux、多节点、多 GPU，或显存需求
  超过本机，门禁会拒绝。
- 默认 dry-run；只有 `--execute` 才运行第三方仓库中的复现/测试命令。
- 只有完整证据得到 `fix_confirmed=true`，`--publish` 才能创建 Draft PR。

## 系统要求

必需：

- Python 3.11+
- `git`
- [GitHub CLI (`gh`)](https://cli.github.com/)
- ROCm 可见的 RX 7900（KFD/`rocminfo` 能检测为 `gfx1100`）
- 两个 OpenAI-compatible Chat Completions API

可选：

- Docker（隔离执行第三方复现与测试）
- `rocminfo`、`rocm-smi`（KFD sysfs 不可用时辅助检测）

运行时主体只使用 Python 标准库。

## 安装

```bash
git clone https://github.com/01xjw/GitHub-issue-skill.git
cd GitHub-issue-skill
./install.sh
export PATH="$HOME/.local/bin:$PATH"
```

默认只安装面向用户的 `radeon-issue-fix` Skill 和 CLI。原先拆分的六个阶段 Skill
作为 legacy/高级入口保留，需要时显式安装：

```bash
./install.sh --legacy
```

开发时可使用软链接安装：

```bash
./install.sh --link
```

默认安装 CLI 与主入口 `radeon-issue-fix`。如需六个分阶段 Skill：

```bash
./install.sh --legacy
```

安装内容：

- `~/.local/bin/radeon-issue`
- `~/.local/share/radeon-issue/`
- `~/.claude/skills/<name>/`
- `~/.cursor/skills/<name>/`
- `~/.cursor/rules/<name>.mdc`

## 快速开始

### 1. 配置两套 API

```bash
radeon-issue configure implement-api
radeon-issue configure validate-api
```

命令交互式读取 endpoint、model、family，并通过 `getpass` 无回显读取 API
key。脚本或 CI 可将 key 单独送入 stdin：

```bash
printf '%s\n' "$IMPLEMENT_KEY" | \
  radeon-issue configure implement-api \
    --endpoint https://implement.example/v1 \
    --model coder-model \
    --family coder-family \
    --api-key-stdin
```

Validate 必须使用不同的 endpoint、model、family 和真实 key 值；任一相同都会
拒绝保存或启动。

### 2. 配置 GitHub

推荐浏览器/device flow：

```bash
radeon-issue configure github
```

也支持只经 stdin 传入 token：

```bash
printf '%s\n' "$GITHUB_TOKEN" | radeon-issue configure github --token-stdin
```

token 交给 `gh` 的 credential store，本工具不会复制到自身配置。

### 3. 自检

```bash
radeon-issue doctor
```

自检会验证双 API 隔离、secrets 权限、`git`/`gh`、`gh api user` 和本机
`gfx1100`。输出不会显示 key 或 key hash。

### 4. 运行

安全的 dry-run：

```bash
radeon-issue run vllm-project/vllm
```

Dry-run 会完成筛选、定位和复现计划，但不会伪造 baseline；因此 Plan 门禁会停在
`not_run`，直到用户以 `--execute` 从 Reproduce 重跑。这个规则对 easy /
medium / hard 一致。

指定窗口和 Issue：

```bash
radeon-issue run owner/repo --days 7 --issue 1234
```

本机真实执行：

```bash
radeon-issue run owner/repo --execute --backend local
```

Docker 隔离执行：

```bash
radeon-issue run owner/repo \
  --execute --backend docker --docker-image rocm/dev-ubuntu-24.04
```

允许最终 Draft PR：

```bash
radeon-issue run owner/repo --execute --publish
```

`--publish` 不会绕过证据门禁。

## 所有难度都必须先复现

`easy`、`medium`、`hard` 使用同一条硬规则：**没有确认的 baseline reproduction，
就不能进入 Plan。**

- Bug：必须让原始失败在 RX 7900 baseline 上出现；
- Feature Gap / Feature New：必须生成 expected-behavior test，并证明当前 baseline
  因能力缺失而失败；
- `not_run`、`no_command`、`not_reproduced` 都会阻断方案生成；
- Issue 没有提供安全命令时，Implement API 会生成受限的 argv 命令；
- dry-run 会停在 Plan 前，可确认后用以下命令继续：

```bash
radeon-issue resume <run-dir> --execute --from-phase reproduce
```

重试后仍无法复现时，只保留结构化失败证据，不生成 patch 或 PR。

## 恢复与重跑

从第一个失败/未完成阶段继续：

```bash
radeon-issue resume ./radeon_issue_owner__repo_20260728_160000
```

从指定阶段重跑，并保留旧产物与历史：

```bash
radeon-issue resume <run-dir> --from-phase reproduce
```

调试或 Skill 分段执行可使用：

```bash
radeon-issue resume <run-dir> --from-phase validate --stop-after validate
```

## 架构

```text
radeon-issue CLI
├── secure config + role isolation
├── GitHub CLI adapter
├── gfx1100 detector + issue hardware gate
├── atomic run state
├── structured patch/test runner
├── Implement OpenAI-compatible client
├── independent Validate client
└── nine-phase pipeline
    preflight → scan → screen → locate → reproduce
              → plan → implement → validate → publish/report
```

角色边界：

- **Implement API**：只负责 Plan 与 Implement。
- **Validate API**：使用新上下文，只读取 diff、基线、修复后结果、测试和环境
  证据；只能解释确定性判定，不能修改 `fix_confirmed`。
- **Screen/Locate/发布文案**：确定性本地逻辑和证据模板，不引入第三套模型。

## 配置与秘密

```text
~/.config/radeon-issue/
├── config.yaml   # endpoint/model/family/env 名，0600
└── secrets.env   # API key 值，严格 0600
```

每次运行还会生成 `agents.runtime.yaml`。它只包含 endpoint/key 的环境变量名和
非秘密模型标识，不包含任何 key 值或派生 hash。

## 运行产物

```text
radeon_issue_<owner>__<repo>_<timestamp>/
├── config.redacted.json
├── env_info.json
├── progress.json
├── state.json
├── agents.runtime.yaml
├── checkout/
├── phases/
│   ├── 00-preflight/result.json
│   ├── 01-scan/{issues.jsonl,scan-manifest.json,result.json}
│   ├── 02-screen/{candidates.json,hardware-gate.json,report.md,result.json}
│   ├── 03-locate/{location-plan.v1.json,hardware-gate.json,result.json}
│   ├── 04-reproduce/{repro.sh,baseline.json,reproduction-report.v1.json}
│   ├── 05-plan/implementation-plan.v1.json
│   ├── 06-implement/{change-set.v1.json,patch.diff,test-report.json}
│   ├── 07-validate/{baseline.json,fixed.json,validation-report.v1.json}
│   └── 08-publish/{solution-report.v1.json,pr-body.md,publish.json}
├── logs/phase_N_<name>.log
├── llm-traces/{implement,validate}/
└── report/final-report.md
```

所有 phase result、progress 和 state 更新采用临时文件 + 原子替换。

## 硬件门禁

- `exact`：Issue 明确包含 RX 7900 / XT / XTX / `gfx1100`。
- `generic`：未指定卡型，且没有不兼容 OS、拓扑或显存证据。
- `multi_arch`：明确包含 `gfx1100` 和其他架构；允许继续，但 Locate 再检查。
- `rejected`：其他 AMD gfx、NVIDIA-only、非 Linux、多节点、多 GPU、超显存。

门禁结果同时写入 JSON 与中文 Markdown，拒绝原因不会丢失。

## 安全模型

1. API key 不接受命令行参数，避免进入 shell history。
2. 日志和 LLM trace 在写盘前按真实 secret 值脱敏，不记录 hash。
3. 复现/测试环境主动移除 LLM 和 GitHub token 变量。
4. Issue 中的 shell operator 不会被执行；测试必须是 argv 数组。
5. 编辑只能发生在 checkout 内，且 `old_string` 必须唯一匹配。
6. GitHub 发布需要显式 `--publish` 和 `fix_confirmed=true`。
7. 不 force push，不覆盖现有分支，不推 upstream。

## 七个 Skill

| Skill | 范围 |
|---|---|
| `radeon-issue-fix` | 全流程单入口 |
| `gh-screen` | Preflight / Scan / Screen |
| `gh-locate` | Locate / Reproduce |
| `gh-fix-plan` | Plan |
| `gh-implement` | Implement |
| `gh-validate` | Validate |
| `gh-publish` | Publish / Report |

所有 Skill 都是同一个 `radeon-issue` 引擎的薄交互层，共享完全相同的运行目录
和恢复语义。

## 已知限制

- GitHub 采集依赖本机 `gh`，目前不实现 GraphQL 批量评论富化。
- Locate 是轻量关键词/符号/路径排序，不是完整 AST 或跨语言调用图。
- 自动复现只接受有限的安全命令入口；复杂步骤需要人工整理后重跑。
- OpenAI-compatible 网关必须支持 `/chat/completions`。
- Docker 镜像、ROCm 用户态依赖和目标仓库依赖由使用者准备。
- PR 发布尚不自动解释每个仓库的全部贡献政策；创建的是 Draft，必须人工审查。

## 开发

```bash
python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
python3 shared/tests/validate_skill.py --all
bash tests/e2e_dry_run.sh
```

测试使用 mock GitHub/LLM 和本地临时 Git 仓库，不访问公共 GitHub，也不会创建
真实 PR。
