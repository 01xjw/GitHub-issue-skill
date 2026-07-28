# radeon-issue-fix Skill

面向 Radeon RX 7900（`gfx1100`）的单入口 Issue-to-Draft-PR Skill。实际执行由
仓库自带的 `radeon-issue` 完成；Skill 只负责引导提问、展示阶段状态、确认危险
边界并解释产物。

```bash
radeon-issue doctor
radeon-issue run owner/repo --days 7
radeon-issue resume <run-dir>
```

默认是 dry-run。`--execute` 才会运行第三方仓库中的复现和测试命令；
`--publish` 仅在独立验证证据确认修复后创建 Draft PR。

详细约束见 [SKILL.md](SKILL.md)，交互问题见 [INTAKE.md](INTAKE.md)，运行变量
和恢复语义见 [RUNTIME.md](RUNTIME.md)。
