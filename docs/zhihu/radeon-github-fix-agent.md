# 一个面向 Radeon 开源生态的 GitHub 修复助手

> 从多仓库 Issue 审查，到本地复现、生成修复、独立验证，再到创建 Draft PR：我尝试把 AI 修 Bug 从一次不可控的对话，变成一条有证据、有门禁、可暂停、可恢复的工程流水线。

![GitHub Issue 经过 Radeon 环境、修复与验证后形成 Draft PR](assets/cover.png)

现在的 Coding Agent 已经很会写代码了。

把报错和代码贴给模型，它通常能快速给出一份看起来合理的 Patch。但如果希望它真正参与开源项目，问题就不再只是“能不能生成代码”：

- 它选中的 Issue 真的与当前 Radeon 环境有关吗？
- 问题没有复现出来时，是否仍会凭猜测修改代码？
- 测试变绿，是因为 Bug 被修复，还是因为断言被削弱了？
- 实现和验收都由同一个模型完成，它会不会自己说服自己？
- 如果中间失败或进程退出，能否从原位置继续，而不是重新开始？
- 最终推送分支、创建 PR 之前，谁拥有决定权？

围绕这些问题，我做了一个面向 AMD/Radeon 与 ROCm 开源生态的 GitHub 修复助手：**Radeon Issue Agent**。它以 `radeon-issue-fix` Skill 的形式接入 Cursor、OpenCode 和 Claude Code，也可以直接通过 `radeon-issue` CLI 独立运行。

它的目标不是承诺“AI 可以无人值守地修完所有 Bug”，而是先解决一个更实际的问题：

> 怎样让 AI 只处理有证据支持的任务，并把每一次判断、修改和验证都变成可以检查的工程产物？

## 它实际能做什么？

这个 Skill 提供三种工作模式。

![Reviewer、End-to-End 与 Interactive 三种模式](assets/three-modes.png)

### 1. Reviewer：先从大量 Issue 中找到值得处理的问题

Reviewer 可以同时审查内置仓库集合和用户指定的多个 `owner/repo`，按准确的 UTC 创建时间窗口采集 Issue，并输出：

- Issue 是否与 AMD/ROCm 相关；
- 属于 Bug、Feature Gap 还是 Feature New；
- 难度、价值、风险与优先级；
- 接受、延后或放弃的建议；
- 支撑分类结论的原文证据。

这一模式**不读取本机 GPU，也不执行目标仓库代码**。它适合维护者快速整理候选任务，也适合开发者先看看最近有哪些值得参与的 Radeon 开源问题。

如果确定性规则对某个 Issue 的判断置信度不足，可以调用模型辅助分类。但模型必须返回 Issue 标题或正文中能够逐字匹配的证据；证据对不上，系统就回退到确定性结果，而不是接受一个听起来合理的答案。

### 2. End-to-End：选择任务后走完整解决流程

End-to-End 模式读取 Reviewer 的结果，再单独检测本机 AMD GPU、gfx 架构、显存、ROCm 版本和拓扑要求，判断哪些任务能够在当前环境真实复现。

用户必须明确选择 Issue，系统才会继续：

- 当前硬件能够复现、范围可控的任务，进入独立的修复流水线；
- 难度过高或本机硬件不匹配的任务，只生成带有 `unverified` 标记的建议方案；
- 未验证建议不能进入代码修改阶段，也不能创建 PR。

这里有一个刻意的分层：**Reviewer 的语义判断与本机 GPU 资格是两份独立数据**。同一份审查报告可以带到其他 Radeon 环境重新计算资格，而不会被当前机器的硬件情况污染。

### 3. Interactive：像结对编程一样逐阶段推进

Interactive 模式一次处理一个用户指定的 Issue。

系统每执行完一个阶段都会暂停并展示证据。用户可以：

- `approve`：认可当前结果，进入下一阶段；
- `supplement`：补充路径、符号、关键词、复现命令或测试约束；
- `edit`：在实现阶段提供结构化修改；
- `reject`：拒绝结果并回退到指定阶段。

进程可以在任意审查点退出，之后从原位置继续。外层 Agent 负责解释结果和传递用户决定，但不能绕过引擎直接修改目标仓库。

这三种模式分别解决“发现问题”“自动解决”和“人机协作”，底层使用的是同一套确定性引擎和安全边界。

## 一条不能随意跳步的修复流水线

单个 Issue 的处理被拆成九个阶段：

![从 Issue 到 Draft PR 的九阶段证据流水线](assets/issue-pipeline.png)

1. **Preflight**：检查环境、权限与硬件；
2. **Scan**：采集时间窗口内的 Issue；
3. **Screen**：完成分类与初步筛选；
4. **Locate**：定位候选文件、符号与根因；
5. **Reproduce**：在本地执行最小复现并保存失败基线；
6. **Plan**：比较修复方案、风险和验证方式；
7. **Implement**：应用结构化修改，执行静态检查、构建和测试；
8. **Validate**：用独立角色比较修复前后证据；
9. **Publish / Report**：生成报告，并在条件满足时创建 Draft PR。

这不是让模型自由决定下一步的 Prompt Loop。阶段顺序、输入输出、失败行为和发布条件都由 Python 状态机控制，模型只在特定节点完成限定任务。

每个阶段都会生成带版本的结构化产物，例如定位报告、复现报告、实施方案、Change Set 和验证报告。`progress.json`、`state.json` 与阶段结果通过临时文件加原子替换写入，并保留追加式历史。

这意味着：

- 运行失败后可以从第一个未完成阶段继续；
- 可以回退到 Reproduce 或 Plan 重新执行；
- 旧产物不会被静默覆盖；
- 上一个阶段的无效 JSON 不能跨越阶段边界；
- 最终结论能够追溯到具体命令、日志和环境。

## 最重要的门禁：没有复现，就没有 Patch

我认为这套设计里最重要的规则不是“自动生成代码”，而是：

> 没有确认的 baseline reproduction，就不能进入 Plan，更不能生成 Patch。

这条规则对 easy、medium 和 hard 任务完全一致。

对于普通 Bug，系统必须在当前环境看到原始失败；对于 Feature Gap 或 Feature New，则需要构造目标行为测试，并证明当前基线因为能力缺失而失败。`not_run`、`no_command` 和 `not_reproduced` 都会阻断后续流程。

默认运行也是 dry-run。它可以完成扫描、筛选、定位和复现计划，但不会把“准备执行”伪装成“已经复现”。只有用户明确允许 `--execute`，第三方仓库中的复现与测试命令才会真正运行。

这会牺牲一点“看起来很自动”的体验，但能避免一种常见的伪成功：

> Agent 没有证明问题存在，只根据 Issue 描述猜了一个原因，再生成一份无法验证的修改。

如果重试后依然无法复现，系统保留失败证据并停止，不生成 Patch，也不创建 PR。

## 不让实现模型给自己打分

另一个核心设计，是把 Implement、Validate 和最终判定拆开。

![实现、独立验证与确定性判定的角色隔离](assets/evidence-validation.png)

**Implement** 负责：

- 根据定位和基线证据制定方案；
- 生成精确的结构化修改；
- 运行构建、静态检查和测试。

**Validate** 使用不同的 endpoint、模型、模型 family 和 API key，并在新的上下文中读取：

- Patch Diff；
- 修复前基线；
- 修复后执行结果；
- 测试与环境证据；
- 必要时的数值正确性或性能证据。

Validate 可以指出风险、测试削弱和证据缺口，但它不能直接决定 `fix_confirmed`。

最终判定由程序根据确定性证据计算：同一复现命令在修复前是否失败、修复后是否通过，测试和完整性检查是否满足要求。模型负责解释证据，不能覆盖证据。

因此，这里不是简单地“找第二个模型再看一遍”，而是同时做了三层隔离：

1. **身份隔离**：不同模型、provider、凭据与认证存储；
2. **上下文隔离**：验证者不继承实现者的推理上下文；
3. **权限隔离**：模型只能提供解释，最终布尔判定由引擎控制。

只有 `fix_confirmed=true`，并且用户显式允许发布，系统才会继续创建 Draft PR。

这里需要披露一个尚未闭环的实现缺口：当前 End-to-End Coordinator 把
`gpu_requirements` 写入 child state，但 Validate 仍从
`selected_issue.score.gpu_requirements` 读取。对于需要 correctness/performance
专项证据的 Issue，这可能导致专项验证没有被正确触发。该问题已作为
`VAL-001 [BLOCKER]` 登记；修复和回归完成前，不应根据 Solve child 的结果发布 PR。

## Patch 不是一段任意 Shell

代码修改采用精确的 `old_string → new_string` 结构化编辑，而不是让 Agent 在仓库里任意执行写文件命令。

引擎会检查：

- 修改路径必须位于 checkout 内；
- `old_string` 必须唯一匹配；
- 修改前创建文件快照；
- 静态检查、构建与受影响测试必须记录结果；
- 删除断言、添加 skip、放宽 tolerance 等测试削弱行为会被标记；
- 相同的失败 Patch 不会被无限重复尝试；
- 失败时可以回滚并把证据反馈到 Plan。

主流程中的复现和测试命令必须是 argv 数组。从 Issue 抽取或由模型生成的命令还会经过可执行文件白名单与 shell operator 检查，运行环境也会主动移除模型和 GitHub 的秘密变量。

不过，Interactive 的 `supplement --set commands=...` 当前只完成了 argv 形状校验，尚未复用同一套安全白名单。这是验收清单中的
`SEC-001 [BLOCKER]`。在它修复并完成回归前，不应对不可信 Issue 使用 Interactive
`--execute`；Reviewer 和默认 dry-run 不受该执行风险影响。

发布阶段只使用 GitHub CLI 的凭据存储，并遵守几个固定边界：

- 只推送到个人 fork 的新分支；
- 不使用携带 Token 的远程 URL；
- 不 force push；
- 不覆盖已有分支；
- 不直接推送 upstream；
- 只创建 Draft PR，留给人类最终 Review。

## 为什么专门面向 Radeon 与 ROCm？

通用 Coding Agent 可以理解 Python 和常见 Web 项目，但 Radeon/ROCm 问题往往还包含额外变量：

- 同一段代码在 CUDA 上正常，在 ROCm 上失败；
- HIP 条件编译分支隐藏在 C++、Kernel 或绑定层；
- Python 调用经过 `torch.ops`、pybind 再进入 C++/HIP；
- 问题只出现在特定 gfx 架构、显存或多卡拓扑；
- 数值 tolerance、dtype 与性能回归必须结合 GPU 证据判断。

因此，这个 Skill 增加了 ROCm 定向能力：

- 检测本机所有 AMD gfx、GPU 数量、显存、ROCm 与驱动信息；
- 区分 packaging、import、build、device runtime 和多卡/多节点要求；
- 优先识别 ROCm 后端路径、HIP 宏、Kernel 文件、绑定与 traceback 符号；
- 把架构匹配、数值验证和性能证据写入资格与验证结果；
- 当前机器无法验证的任务明确降级为 advisory，而不是假装已经修复。

它并不试图替代完整的编译器、性能分析器或 GPU 测试平台，而是把这些真实工程条件纳入 Agent 的决策边界。

## 实际使用并不复杂

项目安装后，第一次使用只需要一个引导命令：

```bash
git clone https://github.com/01xjw/GitHub-issue-skill.git
cd GitHub-issue-skill
./install.sh
export PATH="$HOME/.local/bin:$PATH"
radeon-issue setup
```

之后可以选择需要的模式。

只审查 Issue，不使用 GPU、不执行仓库代码：

```bash
radeon-issue review --preset amd-ai --repo owner/repo
```

根据审查结果选择可在本机解决的任务：

```bash
radeon-issue solve <review-run>
radeon-issue solve <review-run> --select owner/repo#123 --execute
```

逐阶段处理指定 Issue：

```bash
radeon-issue interactive owner/repo --issue 123
radeon-issue step <run-dir>
radeon-issue approve <run-dir>
```

`--execute` 表示允许在本机执行目标仓库的复现和测试命令；`--publish` 表示在证据完整后允许推送个人 fork 并创建 Draft PR。两者都会再次说明影响并请求确认。

运行时主体只依赖 Python 标准库。OpenCode 是推荐的交互宿主和模型后端，但不是强制依赖：配置两个 OpenAI-compatible API 后，CLI 也可以独立运行。

## 当前做到什么程度？

在写这篇文章时，项目的本地自动化验证结果是：

- **76 项单元测试通过**；
- **344 项 Skill 结构与契约检查通过**；
- dry E2E 通过，覆盖 CLI、Reviewer、End-to-End、Interactive 与原有单 Issue 流程；
- 测试确认不会访问公共 GitHub，也不会创建真实 PR。

这些结果证明了状态机、数据契约、安全门禁、三种模式和模拟流水线能够按设计工作，但它们不等于所有外部集成都已经验证。

当前真实执行路径审计还发现两个公开的阻断项：

- **SEC-001**：Interactive 用户补充的复现命令尚未复用安全白名单；修复前不应对不可信 Issue 使用 Interactive `--execute`；
- **VAL-001**：Solve child 的 GPU requirements 尚未接入 Validate 的正确读取路径；修复前不应根据 Solve child 结果发布 PR。

这两项不会改变 Reviewer、dry-run 和现有模拟测试的结果，但会影响真实执行与发布边界，因此不能用“所有安全门禁都已闭环”来描述当前版本。

目前仍需继续完成真实环境测试的部分包括：

- 公共 GitHub 多仓库采集与真实 API 限流；
- 真实 Radeon GPU 上的复杂 ROCm Issue 复现；
- 数值正确性与性能回归证据；
- 真实 fork、push 和 Draft PR 创建；
- 不同大型开源仓库的贡献规范兼容性。

另外，当前正式版本是**本地执行**。Docker、镜像目录与 Kubernetes 编排方案已经被移到 deferred 目录，不属于当前安装和验收范围。Locate 目前也以轻量路径、关键词和符号排序为主，不是完整的跨语言调用图分析器。

我更愿意把这些边界直接写清楚。对于一个强调“证据”的工具，宣传本身也应该遵守同样的原则：已经通过自动化测试的，就给出测试；尚未真机验证的，就明确标记为待验证。

## 最后

Radeon Issue Agent 最想解决的，并不是“怎样让模型一次生成更漂亮的 Patch”，而是：

> 怎样把 Issue 筛选、硬件适配、失败复现、方案生成、代码修改、独立验证和 PR 发布，连接成一条可信、可检查、可恢复的工作流。

它仍然需要真实 Radeon 环境、可靠测试和人类 Review，也不会把所有复杂 ROCm 问题都包装成可以自动解决。

但如果它能帮助维护者更快发现值得处理的问题，帮助开发者少花时间在重复的环境确认和证据整理上，并让 AI 生成的修复更容易被审查，那么它就已经具备了实际价值。

项目地址：

[GitHub - 01xjw/GitHub-issue-skill](https://github.com/01xjw/GitHub-issue-skill)

