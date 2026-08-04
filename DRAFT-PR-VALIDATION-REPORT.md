# 三个 Draft PR 修改与验证报告

更新时间：2026-08-05

## 总览

| 仓库与 Issue | Draft PR | 修改范围 | 主要修改 | 验证结果 |
| --- | --- | --- | --- | --- |
| `ROCm/aiter` [#4423](https://github.com/ROCm/aiter/issues/4423) | [#4559](https://github.com/ROCm/aiter/pull/4559) | `CONTRIBUTE.md`，`+1/-1` | 将贡献文档中的 Ruff 版本从 `0.15.7` 更新为 `0.16.0`，与 CI 实际使用版本保持一致。 | Black、Ruff、仓库依赖检查均通过。 |
| `ROCm/ROCm` [#6563](https://github.com/ROCm/ROCm/issues/6563) | [#6575](https://github.com/ROCm/ROCm/pull/6575) | `docs/install/include/100-prerequisites.rst`，`+36/-0` | 说明 Docker 场景下 udev、用户组和重启属于宿主机配置；容器创建时需传入 `/dev/kfd`、`/dev/dri` 及宿主机 GPU 组 ID。 | Markdown、拼写和 ReadTheDocs 构建均通过。 |
| `ROCm/cvs` [#262](https://github.com/ROCm/cvs/issues/262) | [#289](https://github.com/ROCm/cvs/pull/289) | 2 个文件，`+10/-4` | 将 CLI 帮助中的无效测试名 `agfhc` 修正为 `agfhc_cvs`，并增加帮助文本回归测试。 | 单元测试、容器 smoke test 和 ReadTheDocs 构建均通过。 |

## 简要说明

1. **AITER 文档版本对齐**
   这是最小范围的文档修复，避免贡献者使用旧版 Ruff 后无法复现 CI 检查结果。

2. **ROCm Docker 权限说明**
   修复了裸机步骤与容器步骤混淆的问题，明确哪些操作在宿主机执行，以及启动容器时必须传入的 GPU 设备和组权限。

3. **CVS CLI 帮助修复**
   更正了会直接误导用户的命令示例，并用自动化测试防止帮助文本再次回退到无效测试名。

## 当前状态

三个 PR 均为 **Open Draft PR**，端到端验证已完成，当前 GitHub CI 检查全部通过。
