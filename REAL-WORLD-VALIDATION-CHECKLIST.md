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
> 最近一次静态基线（2026-07-30）：72/72 unittest、344/344 Skill validator、
> dry E2E 与 `git diff --check` 通过。它们不能替代本清单中的实机验收。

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

### 1.2 每次实机运行

1. 复制第 10 节“运行记录模板”到 `work_record/`，文件名包含 UTC 时间和 commit。
2. 选择第 4 节中的一个场景，不要一次验证所有能力。
3. 先完成第 2 节安全阻断检查。
4. 按对应模式清单执行，所有结果必须记录 artifact/log/PR URL。
5. 失败时不要只写“失败”；引用本清单 ID，记录原因、证据和下一步。
6. 修复后只复跑受影响场景，再跑第 3 节自动回归。
7. 全部硬验收通过后，更新第 9 节 Definition of Done。

### 1.3 结果值

每个复选项旁记录以下结果之一：

```text
PASS | FAIL | BLOCKED | NOT_RUN | N/A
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
- 预期：所有测试通过；测试数量只增不因删除用例下降。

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

### SCN-R1 — Reviewer / 无 GPU / deterministic-only

- 目的：证明 Reviewer 与硬件和双模型配置解耦。
- 前置：`gh` 已登录，无需 GPU。
- 命令示例：

```bash
radeon-issue review --preset rocm --deterministic-only
```

- [ ] 无 GPU 环境能完成 collect/classify/report。
- [ ] 输出 JSON + Markdown。
- [ ] 不生成 local eligibility，不 clone/执行仓库代码。
- [ ] 每仓 completeness/errors 完整。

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

## 10. 单次运行记录模板

将本节复制到 `work_record/<scenario>-<UTC>-<commit>.md`。

```markdown
# Real-world validation run

## Metadata

- Scenario ID:
- Checklist IDs:
- UTC:
- Commit:
- Working tree clean/dirty:
- Mode:
- Command:
- Repository / Issue:
- Host:
- GPU / gfx / count / VRAM:
- ROCm / driver:
- Execution backend: local
- Implement model / family:
- Validate model / family:

## Preconditions

- [ ] Required config present
- [ ] Secrets not printed
- [ ] BLOCKER checks passed
- [ ] Expected local GPU selected

## Result

- Overall: PASS | FAIL | BLOCKED | NOT_RUN
- Failed phase:
- Error category:
- Repro outcome / rate:
- fix_confirmed:
- Publication status:

## Evidence

- Run directory:
- progress.json:
- state.json:
- Review report:
- Eligibility:
- Reproduction report:
- Change set / diff:
- Static/build/test reports:
- Validation report:
- Specialized evidence:
- Final report:
- Canvas:
- Draft PR:

## Checklist findings

- ID:
  - Result:
  - Evidence:
  - Notes:
  - Proposed fix:

## Follow-up

- Code changes required:
- Tests to add:
- Scenarios to rerun:
- New checklist item needed:
```

---

## 11. 快速命令索引

```bash
# Reviewer
radeon-issue doctor --mode reviewer
radeon-issue review --preset amd-ai --repo owner/repo

# End-to-End
radeon-issue doctor --mode end-to-end
radeon-issue solve <review-run>
radeon-issue solve <review-run> --select owner/repo#123 --execute

# Interactive
radeon-issue doctor --mode interactive
radeon-issue interactive owner/repo --issue 123
radeon-issue step <run-dir>
radeon-issue gate <run-dir>
radeon-issue supplement <run-dir> --set 'keywords=["symbol"]'
radeon-issue edit <run-dir> --edits edits.json
radeon-issue approve <run-dir>
radeon-issue reject <run-dir> --to-phase plan

# Regression
python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
python3 shared/tests/validate_skill.py --all
bash tests/e2e_dry_run.sh
```
