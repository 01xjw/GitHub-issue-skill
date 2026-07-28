# Radeon Issue Fix

面向 **Radeon RX 7900 XT/XTX（gfx1100）** 的轻量级 GitHub Issue 自动修复工具。

用户只需指定一个仓库，工具会抓取最近 7 天新建的 Issue，过滤掉无法在本机 RX 7900
复现的问题，然后依次完成：

```text
扫描 → RX7900 硬件筛选 → 定位 → 强制复现 → 修复方案
     → 代码修改与测试 → 独立验证 → Draft PR
```

本项目是 [`github-agent-project`](../github-agent-project) 的轻量、用户侧实现，但
**运行时完全独立**，不要求安装或启动完整项目。

## 设计目标

- 单个命令驱动完整 Issue-to-PR 流程；
- 只处理能够在 Linux RX 7900 / gfx1100 环境验证的问题；
- 任何难度等级都必须先复现，未复现不得进入修复方案；
- 修改代码与独立验证使用不同 endpoint、模型家族和 API key；
- 每个阶段都产生结构化 JSON、完整日志和可恢复进度；
- GitHub Token 不写入 remote URL、项目配置或运行日志；
- PR 默认使用个人 fork，并且只创建 Draft PR。

## 支持范围

当前版本只支持：

- Linux；
- Radeon RX 7900 XT / RX 7900 XTX；
- `gfx1100`；
- 单机、单 GPU；
- OpenAI-compatible LLM API；
- GitHub CLI 管理的认证账户。

以下问题会在 Screen 或 Locate 阶段被拒绝：

- 仅针对 MI300/MI350、gfx942/gfx950、gfx1201 等其他 AMD 架构；
- NVIDIA/CUDA-only；
- Windows/macOS-only；
- 多节点或多 GPU 才能复现；
- 模型或显存需求超过本机容量。

Issue 没有明确写卡型时，只要没有发现不兼容证据，可以作为 `generic` 候选在 RX 7900
上尝试复现。

## 安装

### 环境要求

- Python 3.11+；
- `git`；
- [GitHub CLI](https://cli.github.com/)；
- Radeon RX 7900 XT/XTX 与可用 ROCm 驱动；
- 两套独立的 OpenAI-compatible API；
- 可选：Docker，用于隔离执行第三方仓库代码。

### 从 GitHub 安装

```bash
git clone https://github.com/01xjw/GitHub-issue-skill.git
cd GitHub-issue-skill
./install.sh
```

开发时使用软链接安装：

```bash
./install.sh --link
```

安装完成后应能运行：

```bash
radeon-issue --help
```

在仓库内也可以直接使用：

```bash
python3 bin/radeon-issue --help
```

## 第一次配置

### 1. 配置修改代码 API

```bash
radeon-issue configure implement-api \
  --endpoint https://implement.example.com/v1 \
  --model coder-model \
  --family coder
```

命令会在终端中无回显读取 API key。

这套 API 只用于：

- 生成强制复现测试；
- 根因和方案分析；
- 生成结构化代码修改。

### 2. 配置独立验证 API

```bash
radeon-issue configure validate-api \
  --endpoint https://validate.example.com/v1 \
  --model reviewer-model \
  --family reviewer
```

系统会强制验证以下项目均不相同：

- endpoint；
- model；
- model family；
- API key 实值。

验证 Agent 使用全新上下文，只读取 patch、测试结果、baseline/fixed 证据和硬件指纹，
不会读取修改 Agent 的对话或自我评价。

### 3. 登录 GitHub

浏览器登录：

```bash
radeon-issue configure github
```

也可以通过标准输入提供 fine-grained token：

```bash
printf '%s\n' "$MY_GITHUB_TOKEN" |
  radeon-issue configure github --token-stdin
```

不要把 Token 写成：

```text
https://ghp_xxx@github.com/owner/repo.git
```

工具只使用 `gh` credential store 和不含凭据的 HTTPS remote。

### 4. 环境检查

```bash
radeon-issue doctor
```

检查内容包括：

- 两套 API 是否完整隔离；
- secrets 文件权限是否为 `0600`；
- `git` / `gh` 是否可用；
- GitHub 当前登录账户；
- 本机是否精确检测为 `gfx1100`；
- RX 7900 显存信息。

只有全部通过才能开始工作流。

## 使用方法

### 完整运行

```bash
radeon-issue run vllm-project/vllm --execute
```

默认行为：

- 只抓取该仓库最近 7 天新建的 open Issue；
- 只显示通过 RX7900 硬件门禁的候选；
- 让用户选择一个 Issue；
- 在进入 Plan 前强制完成 baseline reproduction；
- 应用结构化 patch 并运行测试；
- 使用第二套 API 独立验证；
- 不自动发布 PR。

### 指定 Issue

```bash
radeon-issue run vllm-project/vllm \
  --issue 12345 \
  --execute
```

如果该 Issue 未通过 RX7900 门禁，命令会直接说明拒绝原因。

### 执行并创建 Draft PR

```bash
radeon-issue run vllm-project/vllm \
  --issue 12345 \
  --execute \
  --publish
```

只有同时满足以下条件才允许发布：

- baseline 已复现；
- fixed run 不再复现；
- 实现侧测试通过；
- 本机确认为 gfx1100；
- 独立验证的确定性门禁为 `fix_confirmed=true`。

发布流程：

1. 使用当前 `gh` 登录账户；
2. 创建或复用该账户下的个人 fork；
3. 新建时间戳分支；
4. 使用 DCO `Signed-off-by` commit；
5. push 到 `fork` remote；
6. 对上游仓库创建 Draft PR。

工具不会 force-push，也不会复用已有 PR 分支。

### Dry run

不加 `--execute`：

```bash
radeon-issue run owner/repo
```

会完成扫描、硬件筛选、代码定位并生成 reproduction artifact，但不会执行第三方代码。

由于本项目规定“所有难度都必须先复现”，dry run 会在 Plan 前阻塞。确认命令后继续：

```bash
radeon-issue resume <run-dir> \
  --execute \
  --from-phase reproduce
```

### 从中断点继续

```bash
radeon-issue resume ./radeon_issue_owner__repo_20260728_120000
```

失败后默认从失败阶段继续。

指定阶段重新开始：

```bash
radeon-issue resume <run-dir> \
  --from-phase reproduce \
  --execute
```

只运行到某个阶段：

```bash
radeon-issue run owner/repo \
  --execute \
  --stop-after validate
```

## 强制复现门禁

难度不会改变复现要求：

- `easy`：必须复现；
- `medium`：必须复现；
- `hard`：必须复现；
- Bug：复现原始失败；
- Feature Gap / Feature New：构造 expected-behavior test，并证明 baseline 当前失败。

以下状态都不能进入 Plan：

- `not_run`；
- `no_command`；
- `not_reproduced`；
- 环境或硬件不匹配。

若 Issue 没有提供安全的复现命令，Implement API 会根据 Issue 和 Locate 证据生成最小
argv 命令。只允许：

- `python` / `python3`；
- `pytest`；
- `cmake` / `ninja` / `make` / `ctest`；
- `cargo`。

不接受 shell operator、系统包安装或任意 shell 字符串。

## 九阶段结构

```text
Phase 0  preflight   双 API / GitHub / gfx1100 / 工具检查
Phase 1  scan        单仓库最近 7 天 created_at 扫描
Phase 2  screen      RX7900 硬件门禁与候选选择
Phase 3  locate      clone 与候选代码定位，再次硬件复核
Phase 4  reproduce   RX7900 baseline 强制复现
Phase 5  plan        Implement API 生成根因与方案
Phase 6  implement   结构化 patch、测试和完整 diff
Phase 7  validate    独立 Validate API + deterministic evidence gates
Phase 8  publish     结构化报告与可选 Draft PR
```

每个阶段都会输出：

- `STARTING / DONE / FAILED` 状态；
- 开始/结束时间；
- 执行耗时；
- 阶段指标；
- 完整日志路径；
- 结构化 `result.json`；
- 下一阶段。

长任务每 30 秒输出 heartbeat。

## 运行目录

```text
radeon_issue_<owner>__<repo>_<timestamp>/
├── config.redacted.json
├── env_info.json
├── progress.json
├── state.json
├── agents.runtime.yaml
├── phases/
│   ├── 00-preflight/
│   ├── 01-scan/
│   │   ├── issues.jsonl
│   │   └── scan-manifest.json
│   ├── 02-screen/
│   │   ├── candidates.json
│   │   ├── hardware-gate.json
│   │   └── report.md
│   ├── 03-locate/location-plan.v1.json
│   ├── 04-reproduce/
│   │   ├── reproduction-report.v1.json
│   │   ├── baseline.json
│   │   └── repro.sh
│   ├── 05-plan/implementation-plan.v1.json
│   ├── 06-implement/
│   │   ├── change-set.v1.json
│   │   ├── patch.diff
│   │   └── test-report.json
│   ├── 07-validate/
│   │   ├── validation-report.v1.json
│   │   ├── baseline.json
│   │   └── fixed.json
│   └── 08-publish/
│       ├── solution-report.v1.json
│       ├── pr-body.md
│       └── publish.json
├── logs/
├── llm-traces/
│   ├── implement/
│   └── validate/
└── report/final-report.md
```

API key 和 GitHub token 不会写入该目录。

## 安全模型

### Secret 隔离

- API key 存放于 `~/.config/radeon-issue/secrets.env`；
- 文件权限强制 `0600`；
- run 配置和 LLM trace 自动脱敏；
- 第三方仓库命令使用移除 Token/API key 的环境；
- Git remote 永远不包含 Token。

### Patch 安全

- 只接受结构化 `{path, old_string, new_string}`；
- 路径必须在 checkout 内；
- 禁止修改 `.git`；
- `old_string` 必须唯一匹配；
- 修改前保存 snapshot；
- 任意中途失败自动恢复已修改文件；
- 测试命令必须是 argv 数组，不通过 shell 执行。

### 独立验证

Validate Agent 不决定最终真值。确定性门禁先计算：

```text
target_gfx1100
AND baseline_failed
AND fixed_succeeded
AND tests_passed
AND complete_evidence
```

LLM 只能解释这些证据，不能把 `null/false` 改成 `true`。

## 配置文件

非秘密配置：

```text
~/.config/radeon-issue/config.yaml
```

秘密配置：

```text
~/.config/radeon-issue/secrets.env
```

虽然扩展名是 YAML，配置内容使用 JSON 兼容子集，因此不需要额外 YAML 依赖。

## 开发与测试

运行全部 standalone 测试：

```bash
python3 -m unittest discover \
  -s tests \
  -p 'test_radeon_*.py'
```

结构校验：

```bash
python3 shared/tests/validate_skill.py --all
```

测试覆盖：

- 两套 API endpoint/model/family/key 隔离；
- secret 权限和脱敏；
- 最近 7 天 `created_at` 边界；
- RX7900 exact/generic/multi_arch/rejected；
- 其他 AMD/NVIDIA/非 Linux/多 GPU/超显存拒绝；
- state merge、resume 和 rewind；
- mocked GitHub + mocked LLM 的完整九阶段流程；
- easy/medium/hard 全部强制 reproduction。

真实 GitHub 发布与真实 RX 7900 执行只做人工 acceptance，不在默认测试中产生网络副作用。

## 当前限制

- 只支持 OpenAI-compatible LLM endpoint；
- 只支持 Linux 单卡 gfx1100；
- Locate 使用轻量级静态文本/符号召回，不是完整 AST 调用图；
- 复现结果以命令退出状态为核心证据，复杂精度/性能问题仍需仓库特定测试；
- 不会自动处理需要私有数据、私有模型或多节点拓扑的问题；
- Draft PR 创建后仍必须由用户人工 Review。

## License

当前仓库尚未添加正式 License。公开分发前应由维护者选择并加入合适的许可证。

