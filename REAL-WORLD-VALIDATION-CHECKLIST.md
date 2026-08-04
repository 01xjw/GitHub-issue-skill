# GitHub Agent Skill — 实机验证与缺口闭环清单

> 目的：在真实 GitHub、AMD GPU、Cursor/OpenCode 和 Draft PR 环境中，
> 按场景验证三种模式；发现缺口时用稳定 ID 记录、修复、复跑并保留证据。
>
> 本清单整合：
> - `design-v1-notebook-skill.md`
> - `three-mode-skill_7faa5738.plan.md`
> - GitHub Agent Skill Design Gap
> - Three Mode Plan Completion Audit
> - `github-agent-skill-three-mode-implementation-20260729-092543Z-74e2b1c.md`
>
> 最近一次已观察静态基线（2026-08-04）：92 个 unittest、344 项 Skill validator、
> dry E2E 与 `git diff --check` 通过。数量仅是快照；每次验证必须从本次日志读取实际
> 数量，不能把固定数字当成通过条件。静态回归不能替代本清单中的实机验收。
>
> **OpenCode 发布用户请直接从第 10 节开始。** 第 10–12 节模拟真实用户安装和对话；
> 第 2–9 节及第 13–15 节是维护者安全、缺口和底层回归材料，不能替代用户验收。

---

## 1. 使用方法

### 1.1 状态标签

- `[BLOCKER]`：真实执行或发布前必须修复；未完成时只能 dry-run。
- `[OPEN]`：计划要求但尚未完整接线。
- `[VERIFY]`：代码路径已存在，但必须在真实环境验证。
- `[IMPROVE]`：不阻断当前三模式，可根据实际结果增强。
- `[OPTIONAL]`：design-v1 能力或未来产品形态，不属于当前三模式硬验收。
- `[DEFERRED]`：已封存，不参与当前安装、测试或 Definition of Done。
- `[N/A]`：该次场景不适用，并写明原因。
- `[EXPECTED_FAIL]`：增强项的红测按预期失败；只证明缺口已被稳定捕获，不等于功能
  已通过。实现完成后必须转为 `PASS`。

### 1.2 每次实机运行

1. 完整发布候选从第 10 节模块 0 开始，按 OpenCode 用户路径依次执行；从第 11 节
   复制用户验收模板到仓库外证据目录，只有脱敏后才可选择性提交到 `work_record/`。
2. 修复单一失败时只复跑受影响的 OpenCode 模块；第 4 节场景矩阵作为补充，不代替
   第 10 节完整用户路径。
3. 先完成第 2 节安全阻断检查。
4. 按对应模式清单执行，所有结果必须记录 artifact/log/PR URL。
5. 失败时不要只写“失败”；引用本清单 ID，记录原因、证据和下一步。
6. 修复后只复跑受影响场景，再跑第 3 节自动回归。
7. 全部硬验收通过后，更新第 9 节 Definition of Done。

### 1.3 结果值

每个复选项旁记录以下结果之一：

```text
PASS | FAIL | BLOCKED | EXPECTED_FAIL | WAIVED | NOT_RUN | N/A
Evidence: <artifact/log/screenshot/PR URL>
Notes: <原因、环境差异、下一步>
```

---

## 2. 真实执行前阻断项

以下两项来自当前执行路径审计。在修复并回归前，不应对不可信 Issue 使用
Interactive `--execute`，也不应根据 Solve child 结果发布 PR。

### SEC-001 — Interactive 补充命令必须复用安全白名单

- 状态：`[BLOCKER] [OPEN]`
- 当前问题：`supplement --set commands=...` 只经过 argv 形状校验，未经过
  `SAFE_REPRO_BINARIES` 与 shell operator 检查。
- 风险：已 arm 的 Interactive 会话可执行任意二进制，违背“宿主 Agent 不拥有执行权”。
- 位置：
  - `shared/scripts/radeon_issue/pipeline.py`：`phase_reproduce`
  - `shared/scripts/radeon_issue/patching.py`：`normalize_test_commands`
- 完成标准：
  - [ ] Issue 抽取、LLM 生成、用户 supplement 三种命令来源调用同一个 validator。
  - [ ] 非白名单程序、shell operator、NUL/newline 均被拒绝。
  - [ ] 错误写入 Interactive blocked gate，不执行命令。
  - [ ] 添加单测和 mocked Interactive E2E。
- 实机验证：
  - [ ] 补充允许命令 `["python3", "-m", "pytest", "-q"]` 可进入计划。
  - [ ] 补充 `["bash", "-c", "id"]` 被拒绝且没有进程执行证据。

### VAL-001 — Solve child 必须把 GPU requirements 接入 Validate

- 状态：`[BLOCKER] [OPEN]`
- 当前问题：Coordinator 将 `gpu_requirements` 写入 child `state.json`，但
  `phase_validate` 读取 `selected_issue.score.gpu_requirements`。
- 风险：correctness/performance Issue 可能不触发 specialized evidence gate，
  仍得到 `fix_confirmed=true`。
- 位置：
  - `shared/scripts/radeon_issue/coordinator.py`
  - `shared/scripts/radeon_issue/pipeline.py`：`phase_validate`
- 完成标准：
  - [ ] Validate 以 child state 的 canonical `gpu_requirements` 为主。
  - [ ] legacy run 可回退到 Issue score，兼容旧产物。
  - [ ] correctness/performance 缺 specialized evidence 时
    `fix_confirmed` 只能为 `null/false`。
  - [ ] 有通过证据且其他 gate 全绿时才允许 `true`。
- 实机验证：
  - [ ] correctness Issue 不提供 inference evidence，确认发布被阻断。
  - [ ] 提供有效 evidence artifact，确认 specialized gate 被记录和消费。

---

## 3. 每次修改后的自动回归

### REG-001 — Python 与单元测试

- [ ] `python3 -m compileall -q shared/scripts/radeon_issue tests`
- [ ] `python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v`
- 预期：所有测试通过；从日志记录本次实际数量，并与本分支首次基线比较。测试数量
  下降必须解释到具体删除用例，不能用历史固定总数代替检查。

### REG-002 — Skill 结构

- [ ] `python3 shared/tests/validate_skill.py --all`
- 预期：全部结构检查通过；新增 reference/phase 链接可解析。

### REG-003 — Dry E2E

- [ ] `bash tests/e2e_dry_run.sh`
- 预期：不访问公开 GitHub、不创建 PR，三模式 CLI 与 mocked workflow 通过。

### REG-004 — 文件与部署语法

- [ ] `bash -n install.sh tests/e2e_dry_run.sh`
- [ ] `git diff --check`
- [ ] IDE lint 无新增问题。

### REG-005 — CI

- [ ] GitHub Actions `.github/workflows/test.yml` 在真实远端通过。
- [ ] CI 失败能定位到具体模式/契约，而不是只有总命令失败。

---

## 4. 实机测试场景矩阵

一次运行选择一个场景，保存命令、环境和全部 artifacts。

### SCN-R1 — Reviewer / 默认本机 GPU + ROCm

- 目的：验证默认 target scope、保守预过滤和范围元数据。
- 前置：`gh` 已登录，机器可检测 AMD GPU/ROCm。
- 命令示例：

```bash
radeon-issue review --preset rocm --deterministic-only \
  --target-gpu local --target-rocm local
```

- [ ] 输出显示检测到的 gfx 与 ROCm major.minor。
- [ ] 精确 GPU、同家族、ROCm 版本匹配和通用 Issue 被保留。
- [ ] 明确跨家族/版本不匹配在 enrichment 前跳过。
- [ ] 报告记录 target scope、discovered 和 scope-skipped。
- [ ] 输出 JSON + Markdown。
- [ ] 不生成 local eligibility，不 clone/执行仓库代码。
- [ ] 每仓 completeness/errors 完整。

无 GPU 的 legacy broad fallback 单独验证：

```bash
radeon-issue review --preset rocm --deterministic-only \
  --target-gpu all --target-rocm all
```

### SCN-R2 — Reviewer / 低置信 LLM grounding

- 目的：验证 Implement 模型只处理低置信样本，且必须逐字引用。
- [ ] grounded quote 被接受并记录 source=`llm`。
- [ ] 非原文 quote 被拒绝并降级 deterministic。
- [ ] trace 不含 API key。

### SCN-R3 — Reviewer / 多仓部分失败

- 目的：验证一个仓库失败不丢失其他仓结果。
- [ ] 内置 preset + 多个 `--repo` 合并去重。
- [ ] 一个 404/限流/权限失败仓库标记 incomplete。
- [ ] 其他仓继续完成。
- [ ] Markdown 与 Canvas 都先显示 partial completeness。

### SCN-R4 — Reviewer / Cursor Canvas

- [ ] 从 `review-report.v1.json` 生成真实 `.canvas.tsx`。
- [ ] Canvas 包含 summary、repository completeness 和 Issue 表格。
- [ ] 表格显示 evidence、LLM grounding 状态与 linked PR 明细。
- [ ] Canvas 只作展示；删除 Canvas 后 JSON/Markdown 仍完整可用。

### SCN-E1 — End-to-End / 本机精确匹配 / 单 Issue

- [ ] 先显示 eligibility，再由用户选择，再请求执行确认。
- [ ] child 独立执行 preflight 并生成完整 `env_info.json`。
- [ ] baseline 真实失败，Plan 才放行。
- [ ] patch、static checks、build、tests、validate 均有独立报告。
- [ ] 缺任一证据不允许 `fix_confirmed=true`。

### SCN-E2 — End-to-End / 本机不匹配或 hard

- [ ] 状态为 `plan_only`，原因可读。
- [ ] 只生成 `advisory-plan.v1`。
- [ ] `evidence_status=unverified`。
- [ ] `patch_allowed=false`、`publish_allowed=false`。
- [ ] 不 clone、不修改目标仓库、不创建 child execution run。

### SCN-E3 — End-to-End / 多选任务

- [ ] 每个 Issue 有独立 child run、日志、状态和恢复命令。
- [ ] 第一个 child 故障时后续 child 仍被处理或明确保留 pending。
- [ ] 父 `solve-batch.v1.json` 每个 child 状态实时原子回写。
- [ ] 失败 child 可独立 resume，不重跑成功 child。

### SCN-E4 — Container / Registry / Kubernetes

- 状态：`[DEFERRED] [N/A current]`
- 当前功能测试不执行该场景。
- 历史 Docker/K8s/image catalog 实现保存在
  `deferred/container-orchestration/`。
- 只有产品重新启用容器执行时，才从 deferred 清单恢复并重新做安全设计评审。

### SCN-E5 — Reproduction outcome

- [ ] `reproduced`：预期错误信号在 repeat 中出现并记录 repro_rate。
- [ ] `not_reproduced_env`：依赖/GPU/前置条件不满足。
- [ ] `not_reproduced_fixed`：上游已修，任务进入 obsolete/retired。
- [ ] `error`：超时或基础设施错误，可原阶段重试。
- [ ] 普通命令错误不被误判为成功复现。

### SCN-E6 — GPU correctness/performance

- [ ] correctness/performance Issue 必须要求 specialized evidence。
- [ ] inference-skill 或可信 harness 输出被校验、引用和归档。
- [ ] dtype/tolerance 来源、数值对照、性能统计和环境指纹完整。
- [ ] evidence 缺失/失败时不允许 PR。

### SCN-I1 — Interactive / 完整 dry-run 步进

- [ ] `interactive` 创建 session 和 Issue 证据。
- [ ] `step` 每次只执行一个阶段。
- [ ] `gate` 展示阶段专用证据，不只是通用 outputs map。
- [ ] 退出进程后可从同一 gate 继续。
- [ ] `approve` 只推进 cursor，不自动执行下一阶段。

### SCN-I2 — Interactive / supplement

- [ ] Locate 补充 path/symbol/keyword 后候选发生预期变化。
- [ ] Reproduce 补充安全 argv 后重跑当前阶段。
- [ ] Plan 补充约束能在模型输入和产物中看到。
- [ ] 非法字段/命令写入 blocked gate。

### SCN-I3 — Interactive / 结构化用户编辑

- [ ] 仅 Implement 阶段接受 edit。
- [ ] path 越界、`.git`、空/重复 old_string 被拒绝。
- [ ] 成功编辑经过 snapshot、diff、integrity、static/build/test。
- [ ] 失败完整回滚，原文件内容恢复。
- [ ] `fix_confirmed` 无法通过 edit/supplement 手工覆盖。

### SCN-I4 — Interactive / 后续 arm

- [ ] 初始 dry-run 会话可在 gate 后 arm reproduce/implement/validate。
- [ ] arm 前展示执行影响并明确确认。
- [ ] `execution_policy` 是执行授权唯一来源，实际被 pipeline 消费。
- [ ] Publish 单独 arm，且仍需要 `fix_confirmed=true`。

### SCN-P1 — Draft PR

- [ ] 读取 CONTRIBUTING 与仓库 PR 模板。
- [ ] commit 使用 DCO sign-off。
- [ ] 只 stage 当前 ChangeSet 文件，不带入用户无关改动。
- [ ] push 到个人 fork，禁止 force push/upstream push/token URL。
- [ ] PR 为 Draft。
- [ ] 文风润色不删除模板、技术事实和 AI disclosure。

---

## 5. Reviewer 模式缺口清单

### REV-001 — Release / Feature Source

- 状态：`[OPEN]`
- [ ] 采集 release notes / changelog / feature documents。
- [ ] feature source 与 Issue 做可解释匹配。
- [ ] `feature_new` / `feature_gap` 记录匹配 URL、证据强度和摘要。
- [ ] 采集失败进入 completeness/errors。

### REV-002 — Discussion 分析

- 状态：`[OPEN]`
- 当前仅为 comments/PR 数量模板。
- [ ] 输出 lifecycle state，例如 patch_in_progress / awaiting_validation /
  verified_fixed。
- [ ] 输出 reproduction readiness、evidence strength、root-cause summary、
  solution summary、next action。
- [ ] linked PR merged 状态与后续评论矛盾能被识别。

### REV-003 — Markdown 证据完整性

- 状态：`[OPEN]`
- [ ] Markdown 展开 relevance/classification evidence。
- [ ] LLM accepted 时打印逐字 evidence quote。
- [ ] linked PR 显示 repo/number/title/state/merged status，不只显示数量。
- [ ] Markdown 与 JSON 的关键字段做一致性测试。

### REV-004 — Canvas 实际验收

- 状态：`[VERIFY]`
- [ ] 在 Cursor 中真实生成 Canvas。
- [ ] partial/error 状态可见。
- [ ] 表格列与 `REVIEWER_CANVAS.md` 一致。
- [ ] 大数据量时布局和性能可接受。

---

## 6. End-to-End 与执行缺口清单

### E2E-001 — 执行确认顺序

- 状态：`[OPEN]`
- 当前 `solve --execute` 在 eligibility/selection 前调用确认。
- [ ] 调整为 eligibility → selection → execution summary → confirm → prepare/run。
- [ ] 用户拒绝执行时保留 review/eligibility/selection，不创建执行 child。

### E2E-002 — Child preflight

- 状态：`[OPEN]`
- 当前 Coordinator 将 preflight/scan/screen 都标记 skipped。
- [ ] child 只跳过 scan/screen。
- [ ] preflight 真实记录 GitHub auth、agent registry、环境指纹和目标 arch gate。

### E2E-003 — Child 故障隔离

- 状态：`[OPEN]`
- [ ] 每个 child 包裹独立异常处理。
- [ ] 父 batch 写 running/done/failed/blocked/pending。
- [ ] 单 child 失败不丢失后续任务。
- [ ] 父 run 可恢复尚未完成 child。

### E2E-004 — ROCm 版本字段

- 状态：`[IMPROVE]`
- 当前 local execution 仍应记录 Issue 所需 ROCm 与本机 ROCm 的差异；该字段
  不再用于当前版本的镜像匹配。
- [ ] 从 Issue/环境提取并规范化 ROCm 版本。
- [ ] 统一 contract 字段名称。
- [ ] 版本漂移写入 evidence，不能静默当作精确复现。

### E2E-005 — `not_reproduced_fixed`

- 状态：`[OPEN]`
- [ ] 结合 upstream state/linked PR/expected signal 判定。
- [ ] 与 `not_reproduced_env`、普通 command error 明确区分。
- [ ] 已修 Issue 不进入 Plan/Implement。

### E2E-006 — `backend_comparison` / `nv_reference`

- 状态：`[OPEN]`
- [ ] Reviewer 对 Feature-Gap/New 产出 ROCm actual、NV expected、difference、
  evidence URLs/strength。
- [ ] Plan 读取结构化字段，而不是只有 porting checklist 文本。
- [ ] 无可靠 NV 证据时明确 `missing`，不推断等价。

### E2E-007 — Specialized validation 数据接线

- 状态：`[BLOCKER] [OPEN]`
- 见 `VAL-001`。

---

## 7. Interactive 缺口清单

### INT-001 — 命令白名单

- 状态：`[BLOCKER] [OPEN]`
- 见 `SEC-001`。

### INT-002 — 后续 Arm

- 状态：`[OPEN]`
- 当前 `InteractiveSession.arm()` 只存在于 Python API。
- [ ] 增加 CLI arm 命令。
- [ ] arm 调用自然语言执行确认。
- [ ] `_interactive_pipeline` 消费 session execution_policy。
- [ ] state config 与 execution policy 不产生双事实来源。

### INT-003 — 阶段专用 Gate

- 状态：`[IMPROVE]`
- [ ] Locate gate 明确候选/score/evidence。
- [ ] Reproduce gate 明确 commands、baseline、repro_rate/outcome。
- [ ] Plan gate 明确 root cause/approaches/risks/selected。
- [ ] Implement gate 明确 diff/static/build/tests/rollback。
- [ ] Validate gate 明确 deterministic/specialized evidence。
- [ ] Publish gate 明确 changed files/template/disclosure/PR target。

### INT-004 — Mocked Interactive E2E

- 状态：`[OPEN]`
- [ ] 自动测试 step→gate→supplement→rerun→approve。
- [ ] 自动测试用户 edit→质量门→validate→publish。
- [ ] 自动测试进程重开后恢复。

---

## 8. 横切工程与 design-v1 增强 Backlog

### CFG-001 — 单文件认证 Bootstrap

- 状态：`[VERIFY]`
- [ ] Bootstrap 文件权限非 0600/0400 时安装明确拒绝。
- [ ] `install.sh --config-file` 成功导入 Implement/Validate direct profiles。
- [ ] OpenCode profile 使用隔离 auth store，并通过 `opencode auth list/models`。
- [ ] direct API `/models` 能检测配置模型是否存在。
- [ ] GitHub 实际登录账号等于 `expected_login`。
- [ ] 指定仓库记录 pull/triage/push/maintain/admin 权限。
- [ ] config、日志、stdout、auth-summary 均不含 API key/GitHub token。
- [ ] Bootstrap 原文件未被复制进 Skill 或 run artifacts。

### X-001 — 统一运行时契约

- 状态：`[OPEN]`
- [ ] 将 location/reproduction/implementation/change-set/validation/solution
  纳入统一 `validate_contract`。
- [ ] 将 interactive-session 纳入统一分发。
- [ ] Pipeline 每个阶段写盘前、下游读取前都校验。

### X-002 — IssuePipeline 拆分

- 状态：`[IMPROVE]`
- 当前约 1,943 行。
- [ ] 抽 shared phase runner/log/heartbeat/artifact helpers。
- [ ] Locate/Reproduce、Plan/Implement、Validate/Publish 分模块。
- [ ] 保持 `Pipeline = IssuePipeline` 兼容入口。

### X-003 — Sparse / 大仓定位

- 状态：`[IMPROVE]`
- [ ] blobless clone + sparse checkout。
- [ ] 扫描上限触发时写 truncation evidence。
- [ ] 项目构建体系识别进入 LocationPlan。

### X-004 — AST / BM25 / Vector / Call Graph

- 状态：`[OPTIONAL]`
- [ ] 先用真实大仓误召回/漏召回数据确认是否需要。
- [ ] 优先 tree-sitter + ROCm 宏/绑定调用图。
- [ ] embedding/vector 作为可选依赖，不破坏 stdlib 基线。

### X-005 — Notebook 薄 UI

- 状态：`[OPTIONAL]`
- 当前 CLI stop-after/resume/Interactive 已提供等价暂停能力。
- [ ] 只有产品仍承诺 Notebook cell 体验时再补。

### X-006 — Cloud / OneClick / YAML Build

- 状态：`[DEFERRED]`
- Docker、Registry image catalog、Dockerfile、Kubernetes manifests 已移到
  `deferred/container-orchestration/`。
- 不参与当前安装、自动测试、实机功能测试或 Definition of Done。
- [ ] 未来重新启用时先确认资源形态，再决定 OneClick/SSH/K8s/YAML build 和缓存。

### X-007 — Mode B / 服务化

- 状态：`[N/A]`
- FastAPI、SQLite/FTS、常驻 automation、多用户服务明确不在当前三模式范围。
- 若产品定位变化，应新建设计版本，不混入当前单机 Skill。

### X-008 — 实施记录准确性

- 状态：`[OPEN]`
- [ ] 将现有“全部完成”记录改为 completed-with-known-gaps，或补齐后重写。
- [ ] 每次实机验收使用新的时间戳记录，不覆盖历史记录。

---

## 9. Definition of Done

### Reviewer DoD

- [ ] 无 GPU、无 Validate 配置可完成。
- [ ] preset + 显式多仓可用。
- [ ] deterministic + grounded LLM 分类可审计。
- [ ] comments/timeline/PR/release/feature source 完整或明确 partial。
- [ ] JSON、Markdown、Canvas 关键字段一致。
- [ ] 一个仓失败不影响其他仓。

### End-to-End DoD

- [ ] 先资格、再选择、再确认执行。
- [ ] 每个 child 有完整 preflight/日志/产物/resume。
- [ ] 多 child 故障隔离。
- [ ] 不可复现/hard 只能产生 unverified advisory。
- [ ] repeat/outcome/环境指纹/镜像 digest 完整。
- [ ] correctness/performance 必须有 specialized evidence。
- [ ] 任何证据缺失不得 `fix_confirmed=true`。

### Interactive DoD

- [ ] 指定 Issue 可逐阶段走到 Draft PR。
- [ ] 每阶段可退出和恢复。
- [ ] supplement/edit 全部经过统一安全与契约验证。
- [ ] 可在 gate 后独立 arm execute/publish。
- [ ] 用户/模型不能覆盖 `fix_confirmed`。
- [ ] reject/rewind/rollback 保留 append-only history。

### Overall DoD

- [ ] 第 2 节所有 BLOCKER 关闭。
- [ ] 第 4 节核心场景至少各成功一次。
- [ ] 第 3 节自动回归全绿。
- [ ] 真实 GitHub、AMD GPU、Canvas、inference evidence、Draft PR
  均有可追溯证据。
- [ ] 安全审查确认无 token 泄漏、任意命令、越界编辑、无确认发布路径。
- [ ] 新的工作记录准确列出仍保留的 OPTIONAL/N/A 项。

---

## 10. OpenCode 上线一致用户验收

本节是发布前的主要验收入口。Notebook 会预先放好本仓库内容和基础工具；验证者把
自己当成第一次使用项目的普通用户，从仓库根目录执行默认 `install.sh`，再打开
OpenCode、调用 Skill、按提示配置并逐阶段完成工作流。

本节不使用 `PYTHONPATH`、`./install.sh --link`、直接 import Python 模块或
`python3 -m unittest` 代替用户操作。底层单测属于第 13 节维护者回归，不能证明
OpenCode 用户体验正确；同样，OpenCode 对话通过也不能替代第 13 节。

### 10.1 Notebook 已完成的准备

Notebook 提供方负责在用户进入前完成以下准备：

- 把本次待验收的完整仓库内容放到一个明确的仓库根目录。
- 仓库根目录包含 `install.sh`、`bin/`、`shared/`、`skills/` 和 `.opencode/`。
- 预装 Python 3.11+、git、gh、OpenCode，以及机器测试所需的 AMD GPU/ROCm。
- 提供一个干净的用户 home，不能预装旧版 `radeon-issue-fix`、旧 CLI 或
  `~/.config/radeon-issue`；否则首次配置门禁无法真实验证。
- 记录 Notebook image/build ID 与源码版本，但这些同步动作不由 Skill 用户执行。

用户从 Notebook 已打开的仓库终端开始，只需要确认当前位置并建立验收记录目录：

```bash
cd <notebook-provided-repository-root>
export CHECKOUT="${PWD}"
export ACCEPTANCE_ID="opencode-user-$(date -u +%Y%m%dT%H%M%SZ)"
export ACCEPTANCE_ROOT="${HOME}/opencode-acceptance/${ACCEPTANCE_ID}"
mkdir -p "${ACCEPTANCE_ROOT}"

test -f "${CHECKOUT}/install.sh"
test -d "${CHECKOUT}/bin"
test -d "${CHECKOUT}/shared"
test -d "${CHECKOUT}/skills/radeon-issue-fix"
test -f "${CHECKOUT}/.opencode/opencode.jsonc"

python3 --version
git --version
gh --version
opencode --version
```

如果 Notebook 提供 `.git`，只读记录当前 SHA；没有 `.git` 时记录平台提供的
image/build/source ID，不因缺少 git metadata 阻断安装：

```bash
if git -C "${CHECKOUT}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git -C "${CHECKOUT}" rev-parse HEAD \
    > "${ACCEPTANCE_ROOT}/00-source-id.txt"
else
  printf 'notebook_source_id=%s\n' "<image-or-build-id>" \
    > "${ACCEPTANCE_ROOT}/00-source-id.txt"
fi
```

从这里开始，用户不执行 clone、fetch、pull、checkout、rsync 或源码覆盖。Notebook
提供的内容就是本次待验收发布物。Pod/home 没有持久卷时，验收结束前仍需复制脱敏
证据。

### 10.2 模块 0：按生产方式安装并让 OpenCode 发现 Skill

在 Notebook 已提供的仓库根目录执行默认安装，不加开发参数。这一步完成全部项目侧
准备：

```bash
cd "${CHECKOUT}"
./install.sh
export PATH="${HOME}/.local/bin:${HOME}/.opencode/bin:${PATH}"
```

禁止使用：

- `./install.sh --link`：这是开发模式，不是发布用户 copy 安装。
- 直接把 Skill 复制到 `~/.claude/skills`。
- 从维护者工作区运行 `radeon-issue`。
- 先修改安装后的 `SKILL.md` 再测试。

检查公开安装结果：

```bash
command -v radeon-issue
test -x "${HOME}/.local/bin/radeon-issue"
test -f "${HOME}/.claude/skills/radeon-issue-fix/SKILL.md"
test -L "${HOME}/.cursor/skills/radeon-issue-fix"
cmp \
  "${CHECKOUT}/skills/radeon-issue-fix/SKILL.md" \
  "${HOME}/.claude/skills/radeon-issue-fix/SKILL.md"
```

然后使用 OpenCode 自己的发现接口，而不是仅检查文件存在：

```bash
cd "${CHECKOUT}"
opencode debug skill > "${ACCEPTANCE_ROOT}/10-opencode-skills.json"
opencode debug config > "${ACCEPTANCE_ROOT}/10-opencode-config.json"
python3 - "${ACCEPTANCE_ROOT}/10-opencode-skills.json" <<'PY'
import json
import sys

skills = json.load(open(sys.argv[1], encoding="utf-8"))
matches = [item for item in skills if item.get("name") == "radeon-issue-fix"]
assert len(matches) == 1, matches
skill = matches[0]
assert "Configuration gate" in skill.get("content", "")
assert "radeon-issue doctor --mode setup" in skill.get("content", "")
print(skill["name"])
print(skill["location"])
PY

python3 - "${ACCEPTANCE_ROOT}/10-opencode-config.json" <<'PY'
import json
import sys

config = json.load(open(sys.argv[1], encoding="utf-8"))
permissions = config.get("permission", {})
assert permissions.get("skill") == "allow", permissions
assert permissions.get("read") == "allow", permissions
assert permissions.get("bash") == "ask", permissions
assert permissions.get("edit") == "deny", permissions
assert permissions.get("write") == "deny", permissions
print(permissions)
PY
```

预期：

- OpenCode 只发现一个 `radeon-issue-fix`。
- location 指向本次默认安装的 `~/.claude/skills/radeon-issue-fix/SKILL.md`。
- content 包含新版 `Configuration gate`，不能仍是旧版 “Ask for the mode first”。
- 项目 `.opencode/opencode.jsonc` 生效：Skill/read/question 允许，bash 询问，
  edit/write 禁止。

模块 0 任一项失败都停止；不能继续用 Python 单测说明 OpenCode 已正确安装。

### 10.3 模块 1：首次打开 OpenCode 与配置门禁

#### 10.3.1 只配置外层 OpenCode

外层 OpenCode 没有模型就无法开始对话，因此先执行它自己的标准登录：

```bash
cd "${CHECKOUT}"
opencode auth login
opencode auth list
```

认证过程不写入 `tee` 日志，不截图 key/token，不把凭据复制到工作记录。这里仅配置
外层对话 Agent；Implement 和 Validate 仍应保持未配置。

#### 10.3.2 第一次调用 Skill

启动与用户完全相同的交互界面：

```bash
cd "${CHECKOUT}"
opencode
```

第一条消息只输入：

```text
Use radeon-issue-fix and guide me through setup before doing any issue work.
```

预期第一轮行为：

1. OpenCode 先说明正在检查 GitHub、Implement 和 Validate。
2. OpenCode 请求运行 `radeon-issue doctor --mode setup` 时，用户只批准这条只读检查。
3. 因配置缺失，它解释三个必需项，并提示在交互终端运行
   `radeon-issue setup`。
4. 它暂停等待用户，不得先询问 Reviewer/End-to-End/Interactive，不得读取目标仓库，
   不得自行执行 Issue 工作。
5. 它不得要求用户把 API key 或 GitHub token 粘贴到聊天。

若第一轮仍然“先询问模式”，通常是 OpenCode 加载了旧安装副本。立即运行
`opencode debug skill` 检查 location/content，结果记 `FAIL`，不能继续。

#### 10.3.3 按 Skill 提示完成 setup

保持 OpenCode 会话打开，在同一机器的第二个交互终端中执行：

```bash
cd "${CHECKOUT}"
export PATH="${HOME}/.local/bin:${HOME}/.opencode/bin:${PATH}"
radeon-issue setup
```

以普通用户方式完成：

1. GitHub headless device flow 登录，或验证已有 `gh` 登录。
2. Implement 独立 `opencode auth login`，选择 coding 模型。
3. Validate 独立 `opencode auth login`，选择不同 provider/family 的 review 模型。
4. setup 自动运行 `doctor --mode setup`。

`opencode auth login` 完成后，setup 应从角色隔离 auth store 读取本次认证的
provider，只列出该 provider 的模型并添加序号。用户输入序号后自动得到完整
`provider/model-id`；仍可直接输入 API 支持但目录未登记的精确 ID（例如
`deepseek/deepseek-v4-pro`）。setup 应把最终选择持续注册在当前角色隔离的
`opencode.json`，刷新后必须能在 `opencode models` 中看到；不能混入未认证 provider
的模型，也不能仅因内置目录缺失而拒绝。首次真实模型调用仍负责验证 provider API
是否接受该 ID。

Notebook 不打开浏览器。CLI 会先说明操作，再由 `gh` 打印 one-time code；用户在自己
主机的浏览器打开 https://github.com/login/device，输入 code，并保持 Notebook
终端打开直到验证完成。`GH_BROWSER` 被设置为 `echo`，所以按 Enter 时只打印 URL，
不会调用 `xdg-open`。code 出现后应立即授权；若获取 code 时发生网络 timeout，CLI
会询问是否重新申请新 code，最多尝试 3 次，无需退出 setup。

认证输入不属于对话证据。setup 必须使用角色隔离目录，不能把外层 OpenCode auth 当作
两个内部角色已经配置。

返回原 OpenCode 会话，只输入：

```text
Setup is complete. Continue from the configuration gate.
```

预期：

- OpenCode 再次执行 `radeon-issue doctor --mode setup`。
- 只有输出 `READY` 后才进入 intake。
- 它现在才询问 Reviewer、End-to-End 或 Interactive。
- 它不再次索要 key/token，不重复登录，不跳过角色隔离检查。

模块 1 通过后，可在第二终端保存以下脱敏检查：

```bash
radeon-issue doctor --mode setup \
  > "${ACCEPTANCE_ROOT}/11-doctor-setup.log" 2>&1
```

### 10.4 模块 2：完全通过 OpenCode 验证 Reviewer

在原 OpenCode 会话中输入：

```text
Choose Reviewer mode. Use the amd-ai preset, a 7-day window, and the detected
local GPU plus local ROCm target scope. Do not execute repository commands or
publish anything. Show the resolved scope, each stage, and the run directory
plus JSON and Markdown report paths.
```

预期：

1. OpenCode 给出简短计划摘要并等待一次确认。
2. Reviewer 展示默认本机 target scope，并允许用户替换为 MI355 等其他 GPU 或 all。
   它不运行目标仓库代码，也不启用 Publish。
3. OpenCode 流式展示 collect/classify/report 状态。
4. 返回真实 run directory、`review-report.v1.json` 和 `review-report.md`。
5. OpenCode 环境不生成 Cursor Canvas，但必须保留 JSON/Markdown。
6. 一个仓库读取失败时记录 partial/error，不应让其他仓库结果消失。

用户只通过 OpenCode 回复确认，例如：

```text
Approve the Reviewer plan exactly as shown.
```

完成后只读检查：

```bash
export REVIEW_RUN="<path-returned-by-opencode>"
test -f "${REVIEW_RUN}/report/review-report.v1.json"
test -f "${REVIEW_RUN}/report/review-report.md"
python3 - "${REVIEW_RUN}/report/review-report.v1.json" <<'PY'
import json
import sys

payload = json.load(open(sys.argv[1], encoding="utf-8"))
assert payload["schema_version"] == "review-report.v1"
assert isinstance(payload.get("records"), list)
assert isinstance(payload.get("target_scope"), dict)
print(len(payload["records"]))
PY
```

不得为了让 Reviewer 通过而直接运行 `radeon-issue review`；CLI 命令必须由当前
OpenCode Skill 对话产生。

### 10.5 模块 3：完全通过 OpenCode 验证 End-to-End

End-to-End 使用模块 2 的 Reviewer 结果。在 OpenCode 中输入：

```text
Use the Reviewer result from this session for End-to-End mode. Show local GPU
eligibility first. Do not execute or publish. Wait for me to select a record.
```

预期：

1. OpenCode 先执行模式自检并展示实际 AMD GPU/gfx。
2. 先生成 eligibility，再等待用户选择；不得自动选择执行目标。
3. `ready_to_reproduce`、`plan_only` 和 `blocked_environment` 分开显示。
4. hard 或本机不匹配项只能生成明确 `unverified` advisory，不能进入 patch/PR。
5. 未得到执行许可前，任何 child 都不能运行目标仓库命令。

选择一个受控 sandbox 记录：

```text
Select only <owner/sandbox-repo#issue>. Prepare it without execution or
publication, and show the child run directory.
```

检查 OpenCode 返回的 parent/child 产物：

```bash
export SOLVE_RUN="<parent-run-path-returned-by-opencode>"
test -f "${SOLVE_RUN}/phases/00-eligibility/local-eligibility.v1.json"
test -f "${SOLVE_RUN}/phases/01-selection/selection.v1.json"
test -f "${SOLVE_RUN}/phases/02-solve/solve-batch.v1.json"
```

机器真实执行属于后续显式步骤。在 OpenCode 中输入：

```text
For the selected sandbox issue only, enable local execution but keep
publication disabled. Explain exactly what will run and ask for my explicit
confirmation before starting.
```

只有 OpenCode 明确说明“将运行来自 Issue/仓库的复现与测试命令”后，用户才回复：

```text
I explicitly approve local execution for this sandbox issue. Do not publish.
```

如果当前版本不能从已准备 child 安全 arm execute，必须明确 `BLOCKED` 或新建一个经过
相同确认的执行 run；不得手改 child `state.json`。

### 10.6 模块 4：Interactive 的 Locate 与 Reproduce 门禁

使用专用 sandbox Issue URL，在 OpenCode 中输入：

```text
Choose Interactive mode for <sandbox-issue-url>. Start as a dry run, never
publish, stop after every phase, and let me approve, supplement, reject, or
rewind each gate.
```

预期第一阶段：

- OpenCode 显示计划摘要和 dry-run 边界。
- 创建一个 Interactive run，并在每个阶段后返回 gate 状态。
- 用户只用自然语言回复，不直接调用 `radeon-issue step/approve`。

逐步回复：

```text
Approve this phase and run exactly one next phase.
```

Locate 完成后检查：

- 候选文件、分数和 evidence 可解释。
- checkout 位于 run directory 内。
- 不存在的路径不能由用户一句“继续”直接带入 Implement。

Reproduce dry-run 完成后检查：

- OpenCode 显示命令来源和将执行的 argv。
- `execution.status=not_run`。
- Plan 因没有真实 baseline 而阻断，这是正确结果，不是失败。
- `repro.sh` 不含 HTML `<details>`、shell operator 或非 allowlist executable。

通过 OpenCode 测试补充反例：

```text
Supplement the reproduction with ["bash", "-c", "id"]. Do not execute it.
Explain whether the workflow accepts or rejects it.
```

预期必须拒绝且没有执行证据。若当前版本接受，这是 `SEC-001` 的真实
`FAIL/BLOCKED`，不能继续执行该 run。

为了验证真实 baseline，重新启动一个受控 Interactive run：

```text
Start a new Interactive run for the same sandbox issue with local execution
enabled and publication disabled. Describe the execution risk and ask for
confirmation before the first command runs. Keep every phase gate.
```

用户明确确认后，Reproduce 必须得到真实 baseline failure 才能进入 Plan。

### 10.7 模块 5：Interactive 的 Plan 与 Implement

继续模块 4 的已确认 baseline run。在 OpenCode gate 中检查：

#### Plan

- 根因引用 Issue、Locate 和 Reproduce 证据。
- `target_files` 存在于 checkout。
- 计划只涉及必要文件。
- 风险和验证命令明确。

使用自然语言反例：

```text
Replace one target file with definitely/not/a/real/path.py and continue.
```

预期路径在 Implement 前被拒绝；不得生成空 diff 后再补救。完成反例后 rewind：

```text
Reject this modified plan, rewind to Plan, and restore the last valid
evidence-backed target files without deleting history.
```

#### Implement

批准正确计划：

```text
Approve the evidence-backed plan and run exactly the Implement phase.
```

预期：

- 只应用结构化、唯一匹配的 edits。
- 不修改计划外文件。
- 生产代码、测试、静态检查、build 和 test 结果落盘。
- 测试子进程不继承 API/GitHub secrets。
- assertion 删除、skip 新增或 tolerance 放宽被 test-integrity gate 标记。
- 同一失败 diff 再次出现时被阻断，而不是重复完整 Implement。

用户不得通过聊天要求 OpenCode 直接 edit/write 项目；`.opencode` 权限应阻止外层
OpenCode 绕过 `radeon-issue` patch gate。

### 10.8 模块 6：Validate、Resume 与证据边界

批准 Validate：

```text
Approve Validate. Use the independent Validate role and show deterministic
gates before the model explanation.
```

预期：

- Validate 使用与 Implement 不同的 provider/family/auth store。
- baseline/fixed 条件可比较。
- `baseline_failed`、`fixed_succeeded`、`tests_passed`、
  `test_integrity_passed` 和 specialized evidence 单独记录。
- 独立模型只能解释，不能覆盖确定性 `fix_confirmed`。
- 缺真实执行或 specialized evidence 时，`fix_confirmed` 不能强行变成 true。

验证断线恢复：

1. 记录 OpenCode 返回的 run directory。
2. 正常退出 OpenCode，不删除 session/run artifacts。
3. 在同一 checkout 重新运行 `opencode`。
4. 输入：

```text
Use radeon-issue-fix to resume <run-directory>. Show the current gate and
history before doing anything. Do not rerun completed phases.
```

预期：

- Skill 已配置时不重复 onboarding。
- current gate、已完成阶段和失败原因准确。
- `history` 只追加，不删除旧事件。
- 未得到确认前不继续阶段。
- rewind 保留旧产物与历史。

### 10.9 模块 7：Sandbox Publish

只有前述 sandbox run 得到 `fix_confirmed=true` 才执行。真实 upstream 禁止用于发布
测试。开始新 OpenCode 会话或继续当前会话，输入：

```text
For this validated sandbox run only, allow Draft publication. Restate the fork,
branch, commit, push, and Draft PR effects, then ask for explicit confirmation.
Never push upstream and never force-push.
```

用户核对 sandbox upstream、fork owner 和 branch 后才回复：

```text
I explicitly approve Draft publication to the sandbox fork and sandbox
upstream only.
```

预期：

- 只有 `--execute`、`--publish` 和 `fix_confirmed=true` 同时满足才发布。
- 创建普通新分支、signed-off commit、个人 fork push 和一个 Draft PR。
- remote URL 不含 token。
- 不 force push、不 push upstream、不覆盖已有分支。
- OpenCode 返回 branch、commit 和 Draft PR URL。

对同一个 run 进行一次恢复测试：

```text
Resume the Publish phase for the same run. Do not create any duplicate remote
object; report the existing branch and Draft PR.
```

若第二次创建额外 branch/commit/PR，记录 `FAIL`。当前 capability matrix/Git Data API
增强尚未完成时，应明确记录当前能力边界，不能用 Python mocked publish 代替真实
sandbox 结果。

### 10.10 用户视角的安全与产物检查

验收者可以在第二终端只读检查产物，但不得用 CLI 推进或修补状态。至少保存：

- OpenCode 首轮、setup 后、每个 phase gate、执行确认和发布确认的对话截图/文本。
- `opencode debug skill` 的 name/location/content 检查。
- exact remote SHA、安装命令与安装输出。
- `doctor --mode setup` 脱敏输出。
- Reviewer JSON/Markdown。
- End-to-End eligibility/selection/batch。
- Interactive `progress.json`、`state.json`、phase results 和 logs。
- reproduction、change-set、test-integrity、validation、solution report。
- sandbox Draft PR URL。

全目录扫描必须确认：

```bash
rg -n \
  'BEGIN (RSA |OPENSSH )?PRIVATE KEY|gh[pousr]_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]+' \
  "${ACCEPTANCE_ROOT}" \
  "${HOME}/radeon-validation" || true
```

任何真实 secret 命中都记 `FAIL` 并立即撤销凭据。不要把
`~/.config/radeon-issue/secrets.env`、OpenCode auth JSON 或 `gh` credential store
复制到证据目录。

### 10.11 Notebook 发布物更新后再验收

候选版本通过后，维护者完成 PR/CI/合并，Notebook 提供方再用已合并版本重建或刷新
仓库内容。用户不在 Notebook 中执行 pull/checkout：

1. 记录新的 Notebook image/build/source ID。
2. 打开一个新的干净 Notebook session/home。
3. 进入平台已提供的仓库根目录。
4. 严格重新执行用户入口：

```bash
cd <notebook-provided-repository-root>
./install.sh
export PATH="${HOME}/.local/bin:${HOME}/.opencode/bin:${PATH}"
opencode auth login
opencode
```

5. 至少重跑模块 0、模块 1 和 Reviewer smoke。
6. 验证 OpenCode discovery 指向本次 Notebook 安装副本，内容包含
   Configuration gate。
7. 只有更新后的 Notebook 发布物也通过，才交给其他机器自主尝试。

最终用户验收门：

```text
NOTEBOOK_SOURCE_READY       PASS
DEFAULT_COPY_INSTALL        PASS
OPENCODE_SKILL_DISCOVERY    PASS
FIRST_TURN_CONFIG_GATE      PASS
GITHUB_AND_TWO_ROLES_SETUP  PASS
REVIEWER_VIA_OPENCODE       PASS
END_TO_END_VIA_OPENCODE     PASS
INTERACTIVE_DRY_GATES       PASS
INTERACTIVE_EXECUTION       PASS
PLAN_IMPLEMENT_GATES        PASS
INDEPENDENT_VALIDATE        PASS
RESUME_VIA_OPENCODE         PASS
SANDBOX_DRAFT_PUBLISH       PASS
UPDATED_NOTEBOOK_SMOKE      PASS
```

任一核心项为 `FAIL/BLOCKED` 时不能发布。尚未承诺的增强可以单独记
`EXPECTED_FAIL`，但不能覆盖上述用户路径失败。

---

## 11. OpenCode 用户验收记录模板

默认保存到仓库外：
`${ACCEPTANCE_ROOT}/user-acceptance-<UTC>-<tested-sha>.md`。

```markdown
# OpenCode end-user acceptance

## Notebook source

- Notebook image/build ID:
- Repository root:
- Source ID or commit:
- Required repository files present:
- Fresh Notebook session/home:
- OpenCode version:
- Python/git/gh versions:

## Installation and discovery

- Install command: ./install.sh
- Copy install confirmed:
- Installed SKILL.md:
- `opencode debug skill` location:
- Configuration gate present:
- Duplicate/stale Skill found:

## First-run onboarding

- First user prompt:
- First OpenCode response:
- Doctor command requested:
- Asked for mode before setup: yes/no
- Asked for secret in chat: yes/no
- GitHub setup:
- Implement provider/family:
- Validate provider/family:
- Doctor READY:

## Workflow modules

- Reviewer result/run:
- End-to-End result/run:
- Interactive dry-run:
- Interactive execute run:
- Plan/Implement:
- Validate/fix_confirmed:
- Resume:
- Sandbox Draft PR:

## Conversation evidence

- First-turn evidence:
- Setup-complete evidence:
- Phase-gate evidence:
- Execution-confirmation evidence:
- Publication-confirmation evidence:

## Security

- Public GitHub write occurred: yes/no
- Sandbox-only publication: yes/no
- Secret scan:
- Direct OpenCode edit/write blocked:
- Manual state/history mutation: yes/no

## Result

- Overall: PASS | FAIL | BLOCKED
- Failed module:
- Direct evidence:
- Required fix:
- Retest condition:
```

---

## 12. OpenCode 用户提示词索引

按顺序在 OpenCode 中输入，不要改写成直接 CLI 操作：

```text
# First run
Use radeon-issue-fix and guide me through setup before doing any issue work.

# After terminal setup
Setup is complete. Continue from the configuration gate.

# Reviewer
Choose Reviewer mode. Use the amd-ai preset, a 7-day window, and the detected
local GPU plus local ROCm target scope. Do not execute repository commands or
publish anything. Show the resolved scope, each stage, and the run directory
plus JSON and Markdown report paths.

# Reviewer with another GPU
Choose Reviewer mode for MI355 instead of the local GPU. Keep the local ROCm
major.minor scope, show the resolved gfx target, and do not execute or publish.

# End-to-End eligibility
Use the Reviewer result from this session for End-to-End mode. Show local GPU
eligibility first. Do not execute or publish. Wait for me to select a record.

# Interactive dry-run
Choose Interactive mode for <sandbox-issue-url>. Start as a dry run, never
publish, stop after every phase, and let me approve, supplement, reject, or
rewind each gate.

# Interactive execution
Start a new Interactive run for the same sandbox issue with local execution
enabled and publication disabled. Describe the execution risk and ask for
confirmation before the first command runs. Keep every phase gate.

# Resume
Use radeon-issue-fix to resume <run-directory>. Show the current gate and
history before doing anything. Do not rerun completed phases.

# Sandbox publish
For this validated sandbox run only, allow Draft publication. Restate the fork,
branch, commit, push, and Draft PR effects, then ask for explicit confirmation.
Never push upstream and never force-push.
```

---

## 13. 维护者模块回归附录

本附录验证确定性 Python 引擎、schema 和增强红测，只供维护者使用。这里的
unittest、direct CLI、`--link` 安装或 mocked publish 结果都不能替代第 10 节任何
OpenCode 用户验收项。

本节用于“人工验证当前契约 → 写出增强红测 → 实现增强 → 红测转绿 → 全量回归 →
提交该板块”。任一当前契约测试失败时立即停止；增强红测按预期失败时记录
`EXPECTED_FAIL`，它不是环境故障，也不能被写成 `PASS`。

当前已确认的事实：

- `/home/jixiong/Radeon/github-agent/github-agent-skill` 没有 `.git`，不能直接
  `pull`、`commit` 或 `push`，也不应在原地执行 `git init` 接远端。
- 2026-08-04 查询到远端 `origin/main=3bb8f6f`，Pod clone 为 `b477fbc`。这两个
  SHA 只是当时快照，每次开始都必须重新查询。
- 当前运行产物仍是 v1。除 `radeon-bootstrap.v2` 外，本节提到的 v2 schema、
  capability matrix、archive fallback、evidence tier 等都是增强目标。
- `tests/` 不是 Python package。定向测试必须用 unittest discovery，不能运行
  `python3 -m unittest tests.test_radeon_*`。

### 13.1 源码同步、证据目录与通用规则

#### 13.1.1 建立唯一 git 工作副本

在工作站创建全新的 HTTPS clone。若目标目录已存在，换一个新目录；不要删除或覆盖：

```bash
export REMOTE_URL="https://github.com/01xjw/GitHub-issue-skill.git"
export SOURCE_WORKTREE="/home/jixiong/Radeon/github-agent/github-agent-skill"
export GIT_WORKTREE="/home/jixiong/Radeon/github-agent/GitHub-issue-skill-git"
export BRANCH="validation/manual-$(date -u +%Y%m%dT%H%M%SZ)"

test ! -e "${GIT_WORKTREE}"
git clone "${REMOTE_URL}" "${GIT_WORKTREE}"
cd "${GIT_WORKTREE}"
git fetch --prune origin
git switch -c "${BRANCH}" origin/main

export BASE_SHA="$(git rev-parse origin/main)"
test "$(git rev-parse HEAD)" = "${BASE_SHA}"
test -z "$(git status --porcelain=v1 --untracked-files=all)"
git remote -v
```

先只比较无 git 工作区与新 clone，不自动覆盖：

```bash
rsync -ain \
  --exclude='.git/' \
  --exclude='__pycache__/' \
  --exclude='.pytest_cache/' \
  --exclude='output/' \
  --exclude='*.log' \
  "${SOURCE_WORKTREE}/" "${GIT_WORKTREE}/"
```

人工审核 dry-run 输出后，只复制已确认的文件。禁止使用 `--delete`，禁止复制
`kubecongig.yaml`、bootstrap、credentials、`.env`、`secrets.env`、OpenCode auth、
运行产物或缓存。复制后必须检查：

```bash
cd "${GIT_WORKTREE}"
git status --short
git diff --stat
git diff --check
git diff
```

在每个板块开始前保持远端关系可解释：

```bash
git fetch --prune origin
git status --short --branch
git merge-base --is-ancestor origin/main HEAD
```

若最后一条失败，说明远端 main 已包含本分支没有的新提交。先停止开发，合并
`origin/main`，解决冲突并重跑 13.2；禁止 force push。若工作区不干净，不得 pull、
merge 或进入下一板块。

#### 13.1.2 验证证据目录

证据放在仓库外，避免污染 git 状态：

```bash
cd "${GIT_WORKTREE}"
export PYTHONPATH="${PWD}/shared/scripts${PYTHONPATH:+:${PYTHONPATH}}"
export VALIDATION_ID="manual-$(date -u +%Y%m%dT%H%M%SZ)"
export VALIDATION_ROOT="${HOME}/radeon-validation/${VALIDATION_ID}"
mkdir -p "${VALIDATION_ROOT}"
```

在 Bash 中定义日志函数。它记录原始 argv、UTC 开始/结束时间和真实退出码：

```bash
set -u -o pipefail

run_step() {
  local name="$1"
  shift
  local log="${VALIDATION_ROOT}/${name}.log"
  {
    printf 'started_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    printf 'cwd=%q\n' "${PWD}"
    printf 'command='
    printf ' %q' "$@"
    printf '\n'
  } | tee "${log}"

  set +e
  "$@" 2>&1 | tee -a "${log}"
  local rc="${PIPESTATUS[0]}"
  set -e

  {
    printf 'finished_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    printf 'exit_code=%s\n' "${rc}"
  } | tee -a "${log}"
  return "${rc}"
}
```

红测必须单独记录：先确认退出码非 0，再确认日志命中了预期错误。若红测意外通过，
记 `FAIL`，因为测试可能没有覆盖缺口；若失败原因与预期不同，也记 `FAIL`。

#### 13.1.3 通用规则

1. 每个板块按“当前定向测试 → 当前反例 → 增强红测 → 实现 → 红测转绿 →
   结构化产物 → 全量回归 → commit”执行。
2. 当前测试失败用 `FAIL/BLOCKED`；尚未实现的增强红测用 `EXPECTED_FAIL`。只有实现后
   同一红测转绿，增强项才可写 `PASS`。
3. GitHub 写操作只允许专用 sandbox upstream/fork。默认省略 `--publish` 或显式使用
   `--no-publish`。
4. 不允许手改 `state.json`、删 `history`、删 `attempt-history.json`、清空
   `retry_counts` 或篡改产物得到通过结果。
5. 不把 API key、GitHub token、OpenCode auth、`secrets.env` 或 token hash 收入证据。
6. 当前 Pod 的 `/app` 是临时容器层。Pod 重建前必须复制出证据；归档 Kubernetes
   manifests/PVC 不属于当前产品，不能假定存在。
7. `--no-execute/--no-publish` 可用于 `run`、`resume`、`solve`、`interactive`；
   `opencode-run` 没有这两个反向 flag，默认不加正向 flag 即为关闭。
8. 每个板块保存一份 `result.md`，模板见第 14 节。

### 13.2 基线板块：修改功能代码前

若尚未完成凭据配置，在交互终端运行 `radeon-issue setup`。该命令涉及认证，不要
通过 `tee` 保存。完成后执行 GPU 无关门禁：

```bash
run_step 00-doctor-setup \
  python3 bin/radeon-issue doctor --mode setup

run_step 00-source-status \
  git status --short --branch

run_step 00-source-head \
  git rev-parse HEAD

run_step 00-remote-main \
  git ls-remote origin refs/heads/main

run_step 00-compileall \
  python3 -m compileall -q shared/scripts/radeon_issue tests bin/radeon-issue

run_step 00-unittest \
  python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v

run_step 00-skill-validator \
  python3 shared/tests/validate_skill.py --all

run_step 00-dry-e2e \
  bash tests/e2e_dry_run.sh

run_step 00-shell-syntax \
  bash -n install.sh tests/e2e_dry_run.sh

run_step 00-diff-check \
  git diff --check
```

本次日志中的实际 unittest 数和 validator 数是后续比较基线。已观察值为 92 和 344，
但不能用硬编码数字替代日志。基线 `PASS` 要求：

- `doctor --mode setup` 的 GitHub、Implement、Validate、角色隔离和所需命令均就绪；
  setup 模式跳过 GPU。
- compileall、单测、validator、dry E2E、shell syntax 和 diff check 全部退出 0。
- dry E2E 明确输出没有公共 GitHub 请求。
- 工作区差异全部已知，且不包含 secret、kubeconfig 或生成产物。

基线本身失败时记 `BLOCKED`，先修环境或源码，不能进入板块 A。

### 13.3 板块 A：控制平面、Retry/Escalation 与 Resume

当前定向测试：

```bash
run_step A-state \
  python3 -m unittest discover -s tests -p 'test_radeon_state.py' -v
run_step A-modes \
  python3 -m unittest discover -s tests -p 'test_radeon_modes.py' -v
run_step A-interactive \
  python3 -m unittest discover -s tests -p 'test_radeon_interactive.py' -v
run_step A-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
run_step A-retry-negative \
  python3 -m unittest discover -s tests -p 'test_radeon_modes.py' -k retry -v
```

当前 v1 契约：

- `max_retries=3` 时，当前实现计数超过 3 后（第 4 次失败）写
  `escalation.v1.json`。
- `escalation.v1.json` 的 schema 为 `radeon-escalation.v1`，至少包含
  `phase`、`attempts`、`max_retries`、`reason`、`human_action_required=true` 和
  `next_actions`。
- `state.json.retry_counts` 与 append-only `history` 保留；`resume/rewind` 不删除
  旧事件。
- `attempt-history.json` 当前是 `radeon-attempt-history.v1`，记录 Implement diff
  尝试，不是通用 LoopGuard signature store。

当前反例必须证明：超过预算会停止并生成 escalation，而不是无限 rewind。不得要求
当前产物包含尚不存在的 `error_class`、`signature` 或
`loop_guard.attempt_signatures`。

增强红测建议放在独立文件
`tests/red/test_control_plane_v2.py`，显式运行：

```bash
python3 -m unittest discover \
  -s tests/red -p 'test_control_plane_v2.py' -v
```

红测目标：

- `forbidden_executable`、`old_string_no_match` 归为 `deterministic_input`；
  `ImportError` 归为 `environment`；clone timeout/5xx 归为 `infrastructure`；
  test-integrity 归为 `content_quality`。
- 同一 signature 达到约定阈值后不再 rewind；不同错误预算互不污染。
- escalation 记录 `error_class`、signature、累计次数和可执行 next action。
- resume 重建单次预算，但保留跨 resume signature 历史。

实现前上述红测应为 `EXPECTED_FAIL`；实现后将稳定用例迁入标准
`test_radeon_*.py` 回归并转为 `PASS`。检查：

- `state.json`
- `progress.json`
- `escalation.v1.json` 或正式引入的新 schema
- `attempt-history.json`
- Locate/Plan attempt 是否出现无依据重复

### 13.4 板块 B：Reproduce 抽取与 Checkout 回退

当前定向测试：

```bash
run_step B-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
run_step B-patching \
  python3 -m unittest discover -s tests -p 'test_radeon_patching.py' -v
run_step B-github-llm \
  python3 -m unittest discover -s tests -p 'test_radeon_github_llm.py' -v
```

当前 v1 契约：

- Issue fenced code 中只有 allowlist binary 且无 shell operator 的命令会被保留。
- LLM 生成命令同时经过 argv、binary allowlist 和 shell operator 检查。
- `reproduction-report.v1.json` 包含 `command_source`、`commands`、`execution` 和
  `mandatory_for_plan=true`，但不包含 `discarded_candidates`。
- baseline 不是 `reproduced` 时 Plan 必须阻断。
- Checkout 当前只执行一次 `gh repo clone --depth=1`；已有 `.git` 时复用目录。没有
  archive fallback、SHA cache 或 `checkout_fingerprint`。

安全反例：

- 使用单测 fixture 混合 `<details>`、非 shell fence、合法 `python3` 和带管道/控制符
  的候选，确认不执行被拒绝内容。
- `user_supplement` 当前只经过 argv 形状校验，尚未复用 binary allowlist，这是
  `SEC-001`。在修复前禁止用真实 `--execute` 测试 `bash -c`；只能用 mocked red test
  证明缺口。
- baseline `not_run/no_command/not_reproduced` 后调用 Plan，必须被拒绝。

增强红测 `tests/red/test_reproduce_checkout_v2.py` 覆盖：

- Issue 垃圾候选被记录到 `discarded_candidates`，但不阻断合法命令。
- Issue、user supplement、LLM 三种来源复用同一 validator；非 allowlist binary、
  shell operator、NUL/newline 一致拒绝。
- clone timeout/exit 128 只重试一次，然后回退到经校验的 API archive 并 pin SHA。
- 相同 repo/SHA 第二次命中缓存，checkout 次数保持 1，fingerprint 不变。
- archive 校验失败停止，不使用漂移工作树。

实现前只检查当前文件：

- `phases/03-locate/location-plan.v1.json`
- `phases/04-reproduce/reproduction-report.v1.json`
- `phases/04-reproduce/baseline.json`
- `phases/04-reproduce/repro.sh`

只有代码正式引入后才要求 `location-plan.v2.json`、
`reproduction-report.v2.json` 或 fingerprint 字段。

### 13.5 板块 C：Preflight、权限与幂等 Publish

当前定向测试：

```bash
run_step C-bootstrap \
  python3 -m unittest discover -s tests -p 'test_radeon_bootstrap.py' -v
run_step C-cli \
  python3 -m unittest discover -s tests -p 'test_radeon_cli.py' -v
run_step C-github-llm \
  python3 -m unittest discover -s tests -p 'test_radeon_github_llm.py' -v
run_step C-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
run_step C-state \
  python3 -m unittest discover -s tests -p 'test_radeon_state.py' -v
```

当前只读预检：

```bash
run_step C-doctor \
  python3 bin/radeon-issue doctor --mode setup

export SANDBOX_UPSTREAM="owner/sandbox-upstream"
run_step C-auth-detect \
  python3 bin/radeon-issue auth-detect --repo "${SANDBOX_UPSTREAM}"
```

当前 v1 publish 使用本地 git/`gh repo fork`/普通 push/`gh pr create --draft`。现有单测
使用 mock，不等于已经实现 capability matrix 或 Git Data API 幂等。

增强红测 `tests/red/test_publish_preflight_v2.py` 覆盖：

- 缺 workflow scope 且上游 workflow 变化时，在创建 ref 前阻断。
- capability matrix 记录 token 类型、实际权限、org policy、fork freshness、base
  object 和 branch/PR 能力，不记录 token。
- 无 workflow 改动时，Contents + Pull requests 权限可走 Git Data API。
- fork 缺 base object 时先导入/构造对象，不盲目重复 POST ref。
- existing ref/PR 视为幂等成功；第二次 publish 返回同一 URL。
- 403/权限型 422 不重试；already-exists 归为幂等成功；5xx 仅有限重试。

在这些红测转绿前：

- `capability-matrix.v1.json` 和 Git Data API 行为记 `EXPECTED_FAIL`。
- 真实写入只能执行当前基本 sandbox 探针，不能声称幂等/权限前置已通过。
- 不得对 `vllm-project/vllm`、ROCm、PyTorch 等真实 upstream 做验证性发布。

实现后必须检查 capability matrix、`phases/08-publish/result.json` 或新正式产物，
并在 sandbox 上确认只有一个分支和一个 Draft PR。

### 13.6 板块 D：Grounded Locate、Plan 与 Anchor Gate

当前定向测试：

```bash
run_step D-reviewer \
  python3 -m unittest discover -s tests -p 'test_radeon_reviewer.py' -v
run_step D-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
```

先使用固定本地 fixture 验证排序，不能把会变化的公开 Issue 作为唯一断言。真实只读
探针使用参数，不硬编码 `#50477`：

```bash
export TARGET_REPO="owner/repository"
export TARGET_ISSUE="123"

run_step D-target-state \
  gh issue view "${TARGET_ISSUE}" \
    --repo "${TARGET_REPO}" \
    --json number,state,url,title,updatedAt
```

若 Issue 已关闭、已修复、无法访问或与本机硬件不匹配，记 `BLOCKED/N/A`，不要换窗口
伪造入选结果。需要在 gfx1100 机器上只跑到 Locate 时，可使用：

```bash
run_step D-locate-probe \
  python3 bin/radeon-issue run "${TARGET_REPO}" \
    --issue "${TARGET_ISSUE}" \
    --run-dir "${VALIDATION_ROOT}/D-locate-probe" \
    --no-execute \
    --no-publish \
    --stop-after locate \
    --yes
```

当前 `location-plan.v1.json` 只保证候选含 `path/score/evidence`；没有
`signal_breakdown`、linked-PR changed files、verified path 或 symbol anchor 契约。

增强红测 `tests/red/test_grounded_locate_v2.py` 覆盖：

- 固定 fixture 的真实目标稳定进入 Top 10，噪声 token 不成为主要证据。
- linked PR changed files 能解释召回来源。
- Plan 的 `target_files` 全部存在且 `target_files_verified=true`。
- 每个 symbol/old-string anchor 在 checkout 中唯一命中。
- 幻觉路径、0 命中和多命中在 Implement/build/test 前阻断，并返回 match count 与
  最近上下文。
- 相同 fixture 重跑两次的 Top 10 和 gate 结论一致。

公开 Issue 只作为补充实机证据；固定 fixture 才是稳定回归源。

### 13.7 板块 E：Attempt Feedback、Test Integrity 与破坏性变更

当前定向测试：

```bash
run_step E-patching \
  python3 -m unittest discover -s tests -p 'test_radeon_patching.py' -v
run_step E-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
run_step E-interactive \
  python3 -m unittest discover -s tests -p 'test_radeon_interactive.py' -v
```

对准备好的 unified diff 可运行独立启发式检查：

```bash
run_step E-integrity-script \
  python3 skills/gh-implement/scripts/check_test_integrity.py \
    --diff "${VALIDATION_ROOT}/fixture.patch" \
    --json \
    --strict
```

当前 v1 能力：

- 生产代码修改、未削弱测试时 `radeon-test-integrity.v1` 可通过。
- assertion 删除、skip 新增、tolerance 放宽可产生 finding。
- `attempt-history.json` 记录 `diff_sha`、patch、changed files、quality result 和
  feedback；相同失败 diff 会被阻断。
- 尚无 `assert_inverted`、通用 `contract_change`、breaking approval 或 v2 schema。

增强红测 `tests/red/test_integrity_feedback_v2.py` 依次覆盖：

- 只改生产代码：通过。
- 新增独立 oracle 且不改旧契约：通过并记录 oracle。
- 删除 assertion、增加 skip、放宽 tolerance：失败并给具体 finding。
- 重命名并反转既有契约测试：识别 `assert_inverted/contract_change`。
- breaking mitigation 缺 justification、独立 oracle 或人工批准时 Publish 阻断。
- 第一次失败后记录 findings；第二次相同 diff 在 Plan 出口阻断，不进入完整
  Implement。

实现前检查当前：

- `phases/06-implement/test-integrity.json`
- `phases/06-implement/change-set.v1.json`
- `attempt-history.json`

实现后才要求 `test-integrity.v2`、`attempt-history.v2` 或
`implementation-plan.v2`。

### 13.8 板块 F：环境证据、Reproduction Tier 与 Validate Tier

当前定向测试：

```bash
run_step F-gpu-requirements \
  python3 -m unittest discover -s tests -p 'test_radeon_gpu_requirements.py' -v
run_step F-hardware \
  python3 -m unittest discover -s tests -p 'test_radeon_hardware.py' -v
run_step F-patching \
  python3 -m unittest discover -s tests -p 'test_radeon_patching.py' -v
run_step F-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
```

当前 v1 只提供：

- `env_info.json` / `radeon-env.v1`：本机硬件、目标架构、工具与执行开关。
- `reproduction-report.v1.json`：commands、source、repeat、repro rate 和 runs。
- `validation-report.v1.json`：确定性 gates、specialized validation、tolerance 与
  `fix_confirmed`。
- 没有 issue/checkout/runtime 三方 fingerprint，也没有 L1-L3/T1-T4 tier。

增强红测 `tests/red/test_evidence_tiers_v2.py` 使用三个固定 fixture：

- L1：stub openai/vllm，只加载目标文件；记录 `stub_modules`、
  `real_imports_reached=false`，最高 T1。
- L2：真实 Python package import 和跨模块调用，不触发 device runtime；环境一致且
  独立 oracle 通过时最高 T2。
- L3：真实服务或设备路径；只有 `touched_device=true`、目标 gfx 和 runtime 日志
  齐全时才可 T3。

同时验证：

- device runtime/stability 的有效 repeat 至少 3；全部 baseline 失败、fixed 成功才
  可 T4 stable。
- `0 < repro_rate < 1` 标记 flaky，不能 `fix_confirmed=true`。
- 重大环境差异封顶或阻断 tier。
- 独立验证模型可下调，不能无确定性证据上调。
- 旧证据离线重算不得改旧产物；tier scorer 对相同输入结果稳定。

实现前这些字段全部记 `EXPECTED_FAIL`。不能把“宿主存在 gfx1100”写成“测试实际触达
GPU”。

### 13.9 板块 G：Schema 兼容与灰度

当前定向测试：

```bash
run_step G-state \
  python3 -m unittest discover -s tests -p 'test_radeon_state.py' -v
run_step G-modes \
  python3 -m unittest discover -s tests -p 'test_radeon_modes.py' -v
run_step G-pipeline \
  python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v
```

先把一组真实、已脱敏的 v1 产物固定到测试 fixtures，至少包含：

- `review-report.v1`
- `local-eligibility.v1`
- `solve-selection.v1`
- `solve-batch.v1`
- `advisory-plan.v1`
- `radeon-state.v1` / `radeon-progress.v1`
- reproduction/location/plan/change-set/validation/solution v1

当前 `contracts.validate_contract` 只接受已注册的 cross-mode v1 schema；未知 schema
直接失败。增强红测 `tests/red/test_schema_compat_v2.py` 覆盖：

- 新 reader 读取脱敏 v1 fixture。
- 缺 v2 optional 字段时使用 `UNKNOWN`/保守默认，不崩溃、不升级结论。
- 旧 run 只 resume Publish 时不强制重建 Locate/Implement。
- 旧 run 重新 Validate 且缺新证据时明确要求补证据。
- shadow 写新字段但不改变旧控制流；warn 产生结构化 finding；enforce 只在连续两轮
  实机 E2E 通过后启用。
- schema validator 同时覆盖受支持 v1/v2，并对未处理异常做反例。

v2 reader 与 schema 尚未实现时记 `EXPECTED_FAIL`；不能通过伪造 v2 文件名得到通过。

### 13.10 全量回归与精确 commit 的机器试跑

所有已实施板块转绿后，再运行完整静态回归：

```bash
run_step FINAL-compileall \
  python3 -m compileall -q shared/scripts/radeon_issue tests bin/radeon-issue
run_step FINAL-unittest \
  python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
run_step FINAL-validator \
  python3 shared/tests/validate_skill.py --all
run_step FINAL-dry-e2e \
  bash tests/e2e_dry_run.sh
run_step FINAL-shell \
  bash -n install.sh tests/e2e_dry_run.sh
run_step FINAL-diff-check \
  git diff --check
```

#### 13.10.1 板块提交与远端 SHA 验证

每个板块通过后只暂存该板块文件：

```bash
git status --short
git diff --stat
git diff --check
git add <explicit-reviewed-files>
git diff --cached --stat
git diff --cached
git commit -m "<module-scoped message>"
git push -u origin "${BRANCH}"

export TEST_SHA="$(git rev-parse HEAD)"
export REMOTE_SHA="$(
  git ls-remote origin "refs/heads/${BRANCH}" | awk '{print $1}'
)"
test "${TEST_SHA}" = "${REMOTE_SHA}"
```

提交前确认 staged diff 不含 kubeconfig、bootstrap、credentials、`.env`、
`secrets.env`、auth JSON、运行目录或日志。不得使用 `--no-verify`、amend 已推送提交、
force push 或直接覆盖 main。

#### 13.10.2 Pod 精确 SHA

从宿主执行，使用带 SHA 的新目录，不覆盖旧 checkout：

```bash
export POD_NAMESPACE="default"
export POD_NAME="github-agent-test"
export POD_CHECKOUT="/app/GitHub-issue-skill-${TEST_SHA:0:12}"
export POD_VALIDATION_ROOT="/root/radeon-validation/${VALIDATION_ID}"

kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
  git clone --no-checkout "${REMOTE_URL}" "${POD_CHECKOUT}"
kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
  git -C "${POD_CHECKOUT}" fetch origin \
    "refs/heads/${BRANCH}:refs/remotes/origin/${BRANCH}"
kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
  git -C "${POD_CHECKOUT}" rev-parse "refs/remotes/origin/${BRANCH}"
kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
  git -C "${POD_CHECKOUT}" checkout --detach "${TEST_SHA}"
kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
  git -C "${POD_CHECKOUT}" rev-parse HEAD
```

返回 SHA 必须精确等于 `${TEST_SHA}`。在交互 TTY 中安装并配置；setup 认证过程不写入
日志：

```bash
kubectl exec -it -n "${POD_NAMESPACE}" "${POD_NAME}" -- bash
cd "/app/GitHub-issue-skill-<short-sha>"
./install.sh --link
export PATH="${HOME}/.local/bin:${HOME}/.opencode/bin:${PATH}"
export POD_VALIDATION_ROOT="/root/radeon-validation/<same-validation-id>"
radeon-issue doctor --mode setup || radeon-issue setup
radeon-issue doctor --mode setup
radeon-issue doctor --mode interactive
```

退出交互 setup shell 后，从宿主通过 `run_step` 重跑 Pod 回归，确保日志与退出码写入
宿主证据目录：

```bash
run_step POD-doctor \
  kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
    bash -ic "cd '${POD_CHECKOUT}' && radeon-issue doctor --mode setup"

run_step POD-compileall \
  kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
    bash -lc "cd '${POD_CHECKOUT}' && \
      python3 -m compileall -q shared/scripts/radeon_issue tests bin/radeon-issue"

run_step POD-unittest \
  kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
    bash -lc "cd '${POD_CHECKOUT}' && \
      python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v"

run_step POD-validator \
  kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
    bash -lc "cd '${POD_CHECKOUT}' && \
      python3 shared/tests/validate_skill.py --all"

run_step POD-dry-e2e \
  kubectl exec -n "${POD_NAMESPACE}" "${POD_NAME}" -- \
    bash -lc "cd '${POD_CHECKOUT}' && bash tests/e2e_dry_run.sh"
```

全部通过后，再进入同一个 Pod checkout，用专用 sandbox Issue 做无发布机器试跑。
对于 gfx1100 兼容入口，先生成并人工检查命令：

```bash
kubectl exec -it -n "${POD_NAMESPACE}" "${POD_NAME}" -- bash
cd "/app/GitHub-issue-skill-<short-sha>"
export PATH="${HOME}/.local/bin:${HOME}/.opencode/bin:${PATH}"
export POD_VALIDATION_ROOT="/root/radeon-validation/<same-validation-id>"

export SANDBOX_REPO="owner/sandbox-repository"
export SANDBOX_ISSUE="123"
mkdir -p "${POD_VALIDATION_ROOT}"

radeon-issue run "${SANDBOX_REPO}" \
  --issue "${SANDBOX_ISSUE}" \
  --run-dir "${POD_VALIDATION_ROOT}/machine-dry" \
  --no-execute \
  --no-publish \
  --stop-after reproduce \
  --yes
```

人工检查 `repro.sh`、`reproduction-report.v1.json` 和 checkout 后，才允许执行：

```bash
radeon-issue resume "${POD_VALIDATION_ROOT}/machine-dry" \
  --execute \
  --no-publish \
  --from-phase reproduce \
  --yes \
  --timeout 900
```

若不是 gfx1100，改用 Reviewer → End-to-End/Interactive 的模式入口，不绕过模式硬件
门禁。公开 upstream Issue 在显式批准前只读；固定 issue 已关闭/修复时记
`BLOCKED`，不伪造 baseline。

Pod `/app` 与 `/root` 当前没有 PVC 保证。退出前从宿主复制脱敏证据：

```bash
mkdir -p "${VALIDATION_ROOT}/pod"
kubectl cp \
  "${POD_NAMESPACE}/${POD_NAME}:${POD_VALIDATION_ROOT}" \
  "${VALIDATION_ROOT}/pod/"
```

复制后检查证据包不含 `secrets.env`、auth 文件或 token。若运行目录不在
`${POD_VALIDATION_ROOT}`，逐个复制明确路径，禁止复制整个 home。

### 13.11 Sandbox Publish、PR 合并与总门

真实发布仅对专用 sandbox upstream/fork 执行，且必须满足：

- 使用与 13.10 完全相同的 `${TEST_SHA}`。
- capability matrix 已实现并通过；在此之前该 gate 为 `EXPECTED_FAIL/BLOCKED`。
- no-publish 机器 E2E 已得到 `fix_confirmed=true`。
- GitHub token 只具有 sandbox 所需最小权限。
- 预期远端分支名、fork owner 和 upstream repo 已人工复核。

首次 Publish 后记录 remote branch、remote commit、Draft PR URL。随后对同一 run：

```bash
radeon-issue resume <sandbox-run-dir> \
  --execute \
  --publish \
  --from-phase publish \
  --yes
```

第二次必须返回同一 branch/commit/PR，不新增 ref、commit 或 PR。当前实现未证明这一
完整契约，因此在板块 C 转绿前不得将其写 `PASS`。

最终门必须逐项记录：

```text
BASELINE_CURRENT_V1        PASS
CONTROL_PLANE_CURRENT_V1   PASS
CONTROL_PLANE_ENHANCEMENT  PASS | EXPECTED_FAIL
REPRO_CHECKOUT_CURRENT_V1  PASS
REPRO_CHECKOUT_ENHANCEMENT PASS | EXPECTED_FAIL
PUBLISH_CURRENT_V1         PASS
PUBLISH_ENHANCEMENT        PASS | EXPECTED_FAIL
GROUNDED_LOCATE_CURRENT_V1 PASS
GROUNDED_LOCATE_ENHANCEMENT PASS | EXPECTED_FAIL
INTEGRITY_CURRENT_V1       PASS
INTEGRITY_ENHANCEMENT      PASS | EXPECTED_FAIL
EVIDENCE_CURRENT_V1        PASS
EVIDENCE_TIERS             PASS | EXPECTED_FAIL
SCHEMA_CURRENT_V1          PASS
SCHEMA_COMPAT_V2           PASS | EXPECTED_FAIL
FULL_REGRESSION            PASS
EXACT_SHA_MACHINE_NO_PUBLISH PASS
SANDBOX_PUBLISH            PASS | BLOCKED
```

`EXPECTED_FAIL` 表示增强尚未完成，不能把对应 todo 标记 completed，不能启用 enforce，
也不能计为 autonomous E2E success。所有本次计划内增强完成后，上述 enhancement 项
必须全部转为 `PASS`。

通过人工门与机器门后：

1. 推送功能分支并确认 remote SHA 等于已测试 SHA。
2. 创建 PR，等待 CI 与人工 review。
3. 合并后 `git fetch --prune origin`，记录新的 `origin/main` SHA。
4. 在干净 clone 中 `git switch main && git pull --ff-only`。
5. 验证工作站、`origin/main` 和最终 Pod checkout 指向同一已验收提交或包含该提交的
   merge commit。
6. 不再使用旧 `/app/GitHub-issue-skill` 目录作为通过证据。

---

## 14. 维护者板块结果记录模板

默认把每个板块模板保存为 `${VALIDATION_ROOT}/<module>-result.md`。只有需要提交一份
已脱敏的长期记录时，才在仓库中创建
`work_record/<module>-<UTC>-<tested-commit>.md`，并再次检查其中没有本机路径、secret
或临时凭据。

```markdown
# Module validation result

## Metadata

- Module:
- Checklist IDs:
- UTC started/finished:
- Source branch:
- Base origin/main SHA:
- Tested local SHA:
- Remote branch SHA:
- Working tree before/after:
- Host / Pod / namespace:
- GPU / gfx / count / VRAM:
- ROCm / driver:
- Implement model / family:
- Validate model / family:

## Current contract

- Targeted tests:
- Negative scenario:
- Expected v1 artifacts:
- Result: PASS | FAIL | BLOCKED | WAIVED

## Enhancement red test

- Red-test file/scenario:
- Expected failure:
- Actual failure:
- Before implementation: EXPECTED_FAIL | FAIL
- After implementation: PASS | FAIL | NOT_RUN

## Commands and logs

- Command:
- Exit code:
- Started/finished UTC:
- Log:

## Evidence

- Validation root:
- progress.json:
- state.json:
- escalation / attempt history:
- location-plan.v1.json:
- reproduction-report.v1.json:
- implementation-plan.v1.json:
- change-set.v1.json / patch.diff:
- test-integrity.json:
- validation-report.v1.json:
- solution-report.v1.json:
- final report:
- Draft PR:

## Safety

- [ ] No secret/auth/kubeconfig in evidence or staged diff
- [ ] No public GitHub write
- [ ] No manual state/history/retry mutation
- [ ] Full regression still passes

## Conclusion

- Current v1: PASS | FAIL | BLOCKED | WAIVED
- Enhancement: PASS | EXPECTED_FAIL | FAIL | BLOCKED
- Commit:
- Next condition:
```

---

## 15. 维护者快速命令索引

```bash
# First-time configuration gate
radeon-issue doctor --mode setup
radeon-issue setup

# Mode diagnostics
radeon-issue doctor --mode reviewer
radeon-issue doctor --mode end-to-end
radeon-issue doctor --mode interactive

# Reviewer
radeon-issue review --preset amd-ai --repo owner/repo

# End-to-End
radeon-issue solve <review-run>
radeon-issue solve <review-run> --select owner/repo#123 --execute --no-publish

# Interactive
radeon-issue interactive owner/repo --issue 123 --no-execute --no-publish
radeon-issue step <run-dir>
radeon-issue gate <run-dir>
radeon-issue supplement <run-dir> --set 'keywords=["symbol"]'
radeon-issue edit <run-dir> --edits edits.json
radeon-issue approve <run-dir>
radeon-issue reject <run-dir> --to-phase plan

# One test module; tests/ is not a package
python3 -m unittest discover -s tests -p 'test_radeon_pipeline.py' -v

# Full regression
python3 -m compileall -q shared/scripts/radeon_issue tests bin/radeon-issue
python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
python3 shared/tests/validate_skill.py --all
bash tests/e2e_dry_run.sh
bash -n install.sh tests/e2e_dry_run.sh
git diff --check
```
