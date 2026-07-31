# Radeon Issue Agent

面向 AMD/ROCm 生态的轻量、独立三模式 GitHub Issue 工作流：

- **Reviewer**：硬件无关的多仓语义审查，输出 JSON、Markdown 和 Cursor Canvas。
- **End-to-End**：在审查结果上叠加本机 GPU 资格，用户选择后解决可复现项，
  难题或本机不可复现项只生成明确的未验证建议。
- **Interactive**：用户指定 Issue，像 vibe coding 一样逐阶段确认、补充、修改、
  验证并在证据完整时打开 Draft PR。

本仓库包含完整实现，不依赖另一套服务或流水线。

## 特性

- Reviewer 支持内置仓库 preset 与用户提供的多个 `owner/repo`，按精确 UTC
  `created_at` 窗口采集。
- Reviewer 不读取本机 GPU；语义分类与本机 eligibility 是两份独立契约。
- End-to-End / Interactive 参数化检测当前 AMD gfx，不再全局硬编码 `gfx1100`。
- Bug / Feature-Gap / Feature-New 分类，带逐字证据、难度、价值、风险和
  accepted/deferred/dropped 决策。
- 修改与验证使用两套强制隔离的 endpoint、model、family、API key。
- API key 只存于权限 `0600` 的本地 secrets 文件，不写日志、YAML 或运行产物。
- 精确 `old_string → new_string` 结构化编辑，路径越界和歧义匹配直接失败。
- 基线与修复后命令、测试、stdout/stderr、环境和判定证据全部落盘。
- 原子 `progress.json` / `state.json` / phase result，支持 resume 和
  `--from-phase`。
- 发布只走 `gh` 凭据存储、个人 fork、新分支、普通 push、Draft PR；不使用
  token URL 或 force push。

## 适用边界

这是一个单机、单用户、顺序执行的 Skill：

- Reviewer 可在无 GPU 环境运行。
- End-to-End 只自动解决当前 Linux AMD GPU/拓扑真实可复现且用户明确选择的
  Issue；其余只生成 `unverified` advisory plan。
- Interactive 一次处理一个 Issue。
- 默认 dry-run；只有 `--execute` 才运行第三方仓库中的复现/测试命令。
- 只有完整证据得到 `fix_confirmed=true`，`--publish` 才能创建 Draft PR。

## 系统要求

必需：

- Python 3.11+
- `git`
- [GitHub CLI (`gh`)](https://cli.github.com/)
- Reviewer 不需要 GPU；End-to-End/Interactive 真实执行需要 KFD/`rocminfo`
  可检测的 AMD GPU
- 两套相互独立的模型凭据：两个 OpenCode provider/auth（推荐），或两个
  OpenAI-compatible API

可选：

- [OpenCode](https://opencode.ai/) 1.3+：用于 Skill 交互宿主和推荐的角色模型
  后端。**不装也能用**——`radeon-issue` CLI 在 direct API 后端下完全独立运行，
  `doctor` 只在确实使用 OpenCode 后端时才要求它。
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

安装内容：

- `~/.local/bin/radeon-issue`
- `~/.local/share/radeon-issue/`
- `~/.claude/skills/<name>/`
- `~/.cursor/skills/<name>/`
- `~/.cursor/rules/<name>.mdc`

## 快速开始（首次使用）

三步即可，全程不需要理解 backend、family 或阶段参数：

```bash
./install.sh
export PATH="$HOME/.local/bin:$PATH"
radeon-issue setup
```

`radeon-issue setup` 是引导式配置，它会：

1. 检查 `git` / `gh`，缺少时直接给出安装方式；
2. 检测 GitHub 是否已登录，未登录时代为执行 `gh auth login`；
3. 自动选择模型后端——装了 OpenCode 就用 OpenCode 登录，否则用直连 API；
4. 依次配置 Implement 和 Validate 两个角色，已配置的会先询问再覆盖；
5. 最后自动运行 `doctor`，失败项会附上应执行的命令。

配置完成后选择模式：

```bash
# Reviewer：内置仓库 + 用户仓库；不使用 GPU，不执行仓库代码
radeon-issue review --preset amd-ai --repo owner/repo

# End-to-End：先查看本机资格，再选择 Issue
radeon-issue solve <review-run>
radeon-issue solve <review-run> --select owner/repo#123 --execute

# Interactive：指定 Issue，每阶段暂停
radeon-issue interactive owner/repo --issue 123
radeon-issue step <run-dir>
radeon-issue approve <run-dir>
```

Reviewer 总会输出 `<run-dir>/report/review-report.v1.json` 与
`review-report.md`；Cursor Skill 会从同一 JSON 额外生成 Canvas。需要真正复现或
发 PR 时才加 `--execute` / `--publish`；两者都会先说明将要发生什么并请求确认。

想跳过提问、直接指定后端：

```bash
radeon-issue setup --backend opencode
radeon-issue setup --backend direct
```

`setup` 需要交互式终端。CI 或脚本请改用下面的分步配置命令。

## 单文件安全配置（可选）

`inference-skill` 不负责 OpenCode 认证导入：它假设
`opencode auth login` 已完成，并用 `opencode debug skill` 检查 Skill 是否可发现。
本项目在此基础上额外提供：

- `opencode auth list`：检查每个隔离角色的认证存储；
- `opencode models`：列出常规 OpenCode provider/model，并验证已选择模型存在；
- OpenAI-compatible `/models`：检查 direct API 与可用模型；
- `gh api user`：确认 GitHub 登录账号；
- GitHub repository permissions：检查指定仓库的 pull/triage/push/maintain/admin。

如果希望安装时一次导入 Implement API、Validate API 和 GitHub token，可使用本地
bootstrap JSON。每套 API 只需要填写 `key` 和 `model_id`；安装程序会从模型 ID
自动匹配 provider、OpenAI-compatible endpoint 和 family。

```bash
cp config/bootstrap.example.json config/bootstrap.json
chmod 600 config/bootstrap.json
# 编辑两个 API 的 key/model_id 和 github.token

./install.sh
```

`config/bootstrap.json` 已被 `.gitignore` 忽略；存在时 `install.sh` 会自动读取。
如果希望把凭据放在仓库外，使用显式路径：

```bash
cp config/bootstrap.example.json ~/.config/radeon-bootstrap.json
chmod 600 ~/.config/radeon-bootstrap.json
./install.sh --config-file ~/.config/radeon-bootstrap.json
```

也可以安装后单独导入：

```bash
radeon-issue bootstrap --file ~/.config/radeon-bootstrap.json
radeon-issue auth-detect --repo owner/repository
radeon-issue auth-detect --repo owner/repository --json
```

安全规则：

1. bootstrap 必须为 JSON，schema 为 `radeon-bootstrap.v2`。
2. 文件必须是 `0600`/`0400` 等无 group/other 权限；否则拒绝读取。
3. 文件只在原位置读取，`install.sh` 不复制、不打印、不写入 Skill。
4. 导入后非秘密配置写到 `~/.config/radeon-issue/config.yaml`，API key 写到
   `secrets.env`（0600），GitHub token 交给 `gh` credential store。
5. `auth-summary.json` 只保存账号、模型标识和仓库权限，不保存 token/key。
6. Implement/Validate 必须匹配到不同 provider/model，并使用不同的真实 key。
7. 不要提交真实 bootstrap；`.gitignore` 已忽略常见 bootstrap/credentials 文件名。

自动匹配支持以下官方 OpenAI-compatible provider：

- `deepseek`：裸模型 ID 如 `deepseek-chat`，或 `deepseek/<model-id>`；
- `minimax`：裸模型 ID 如 `MiniMax-M3`，或 `minimax/<model-id>`；
- `kimi` / `moonshot`：裸模型 ID 或 `kimi/<model-id>`；
- `openai`：`gpt-*`、`o1-*`、`o3-*`、`o4-*` 或 `openai/<model-id>`；
- `gemini` / `google`：`gemini-*` 或 `gemini/<model-id>`。

`provider/model-id` 写法中的 provider 只用于选择 endpoint，发送请求前会被去掉。
必须填写 provider 实际公布的完整模型 ID；未知 ID 会在安装时直接报错，不会猜测
自定义网关。旧的 `radeon-bootstrap.v1` 文件仍可导入，但建议改用简化的 v2 格式。

GitHub token 应仅授予实际需要的仓库权限。Bootstrap 会验证 `expected_login`，并对
`github.repositories` 中每个仓库记录当前账号的 pull/triage/push/maintain/admin
权限；这两个字段都是可选的。配置中只填写 token 时，安装程序仍会通过
`gh api user` 验证登录。

## 分步配置（进阶）

### 推荐：通过 OpenCode 配置两个角色

每个角色执行一次独立的 `opencode auth login`：

```bash
radeon-issue configure opencode --role implement
radeon-issue configure opencode --role validate
```

配置时会现场显示该独立认证目录可用的模型，并提示：

- **Implement**：选择强代码理解、长上下文和结构化修改能力，例如 DeepSeek
  Coder、MiniMax coding、GPT/Claude coding 类模型；
- **Validate**：选择独立推理和代码审查能力，且 provider 与 model family 必须和
  Implement 不同。

两个角色分别使用：

```text
~/.config/radeon-issue/opencode-implement/
~/.config/radeon-issue/opencode-validate/
```

其中 auth、session 和 SQLite 数据完全分开。即使外层正在运行 OpenCode，内部两个角色
也不会共用登录身份或锁同一个数据库。

非交互配置：

```bash
radeon-issue configure opencode \
  --role implement \
  --model minimax/<coding-model> \
  --family minimax

radeon-issue configure opencode \
  --role validate \
  --model deepseek/<reasoning-model> \
  --family deepseek
```

如果独立 auth 已完成，可追加 `--skip-login`。

### 通过 OpenCode 实时运行整个 Skill

先为外层交互 Agent 登录并选择可用模型：

```bash
opencode auth login
opencode models
```

交互模式：

```bash
cd GitHub-issue-skill
opencode
```

然后输入：

```text
Use radeon-issue-fix for vllm-project/vllm.
Run the RX7900 workflow, stream every phase, and stop for required confirmations.
```

单命令实时运行：

```bash
radeon-issue opencode-run vllm-project/vllm \
  --model <outer-provider>/<outer-model> \
  --execute
```

允许最终 Draft PR：

```bash
radeon-issue opencode-run owner/repo \
  --model <outer-provider>/<outer-model> \
  --execute \
  --publish
```

外层 OpenCode 负责 Skill 交互、问题确认和实时阶段展示；内部 Implement/Validate
调用使用各自隔离的 OpenCode auth store。

项目内的 [`.opencode/opencode.jsonc`](.opencode/opencode.jsonc) 允许加载 Skill、
提问和读取，但直接编辑文件被禁止；代码修改只能通过 `radeon-issue` 的结构化 patch
门禁完成。

### 兼容：直接 API 配置

#### 配置 Implement / Validate API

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

### 配置 GitHub

推荐浏览器/device flow：

```bash
radeon-issue configure github
```

也支持只经 stdin 传入 token：

```bash
printf '%s\n' "$GITHUB_TOKEN" | radeon-issue configure github --token-stdin
```

token 交给 `gh` 的 credential store，本工具不会复制到自身配置。

### 环境自检

```bash
radeon-issue doctor
```

自检按模式输出所需角色、跨角色隔离、secrets 权限、`git` / `gh` /
`opencode`、`gh api user` 和本机 AMD GPU。Reviewer 模式会跳过 GPU 与 Validate：

```bash
radeon-issue doctor --mode reviewer
radeon-issue doctor --mode end-to-end
radeon-issue doctor --mode interactive
```

- 每个失败项都会在末尾的 **Next steps** 中给出应执行的命令。
- `opencode` 只在确实有角色使用 OpenCode 后端时才是必需项；纯 direct API 配置下
  显示为 `SKIP`，不会把可用的环境判为 NOT READY。
- 输出不会显示 key 或 key hash。

### 直接运行 CLI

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
radeon-issue run owner/repo --execute
```

当前正式版本仅支持 local execution。Docker、镜像目录和 Kubernetes 部署方案已
封存在 `deferred/container-orchestration/`，不参与安装、功能测试或当前验收。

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
├── ReviewerPipeline → JSON / Markdown / Cursor Canvas
├── EndToEndCoordinator → eligibility → selection → child runs/advisories
├── InteractiveSession → gate / supplement / edit / approve / rewind
├── multi-gfx hardware inventory + GPU requirements
├── atomic mode-aware RunState
├── structured patch / static check / build / test runner
└── IssuePipeline
    preflight → locate → reproduce → plan → implement → validate → publish
```

角色边界：

- **Implement API**：只负责 Plan 与 Implement。
- **Validate API**：使用新上下文，只读取 diff、基线、修复后结果、测试和环境
  证据；只能解释确定性判定，不能修改 `fix_confirmed`。
- **Reviewer**：确定性筛选优先；低置信度分类复用 Implement，但必须逐字证据
  grounding，失败即回退确定性结果。

## 配置与秘密

```text
~/.config/radeon-issue/
├── config.yaml   # endpoint/model/family/env 名，0600
└── secrets.env   # API key 值，严格 0600
```

每次运行还会生成 `agents.runtime.yaml`。它只包含 endpoint/key 的环境变量名和
非秘密模型标识，不包含任何 key 值或派生 hash。

## 运行产物

Reviewer：

```text
radeon_review_<n>repos_<timestamp>/
├── phases/{00-collect,01-classify,02-report}/
├── report/review-report.v1.json
└── report/review-report.md
```

End-to-End 父 run：

```text
radeon_solve_<n>issues_<timestamp>/
├── phases/00-eligibility/local-eligibility.v1.json
├── phases/01-selection/selection.v1.json
├── phases/02-solve/{solve-batch.v1.json,advisories/}
├── children/<one independent Issue run per selection>/
└── report/solve-report.md
```

单 Issue / Interactive：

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

- Reviewer：完全硬件无关，只提取 Issue 声明的 AMD/ROCm 目标。
- End-to-End：`gpu_requirements` 区分 packaging/import/config/API/build/device
  runtime、单卡/多卡/多节点及 validation 类型，并与本机所有 gfx 比较。
- `ready_to_reproduce` 才能在用户确认后进入 IssuePipeline。
- hard 或本机不可复现项进入 `plan_only`，只生成明确 `unverified` 的 advisory。
- 原有 `radeon-issue run` 保留 gfx1100 门禁，作为向后兼容入口。

## 安全模型

1. API key 不接受命令行参数，避免进入 shell history。
2. 日志和 LLM trace 在写盘前按真实 secret 值脱敏，不记录 hash。
3. 复现/测试环境主动移除 LLM 和 GitHub token 变量。
4. Issue 中的 shell operator 不会被执行；测试必须是 argv 数组。
5. 编辑只能发生在 checkout 内，且 `old_string` 必须唯一匹配。
6. GitHub 发布需要显式 `--publish` 和 `fix_confirmed=true`。
7. 不 force push，不覆盖现有分支，不推 upstream。

## Skill 列表

默认只安装第一个；其余六个是 legacy/进阶入口，需要 `./install.sh --legacy`。

| Skill | 范围 |
|---|---|
| `radeon-issue-fix` | 全流程单入口（默认安装） |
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
- End-to-End 内置小型 JSON 镜像目录并解析实际 digest；未命中时仍需用户提供镜像。
- PR 发布尚不自动解释每个仓库的全部贡献政策；创建的是 Draft，必须人工审查。

## 开发

```bash
python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
python3 shared/tests/validate_skill.py --all
bash tests/e2e_dry_run.sh
```

测试使用 mock GitHub/LLM 和本地临时 Git 仓库，不访问公共 GitHub，也不会创建
真实 PR。
