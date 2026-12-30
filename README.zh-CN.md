# agy Intent Keeper

[English](README.md) · [快速安装](#快速安装) · [如何验证](#如何验证) · [实测记录](VERIFICATION.md) · [正式版及说明](https://github.com/bjlfzs/agy-intent-keeper/releases/latest) · [MIT](LICENSE)

**给 Gemini Neon 的结构化上下文管理工具。** 在上下文用到约 80% 时，Intent Keeper 让 Neon 写下目标、当前约束和进度。压缩后，再把这份交接和选出的用户原话一起交还给 Neon，减少长任务中的需求遗漏。支持 macOS 上的 Antigravity 桌面端和交互式 `agy` CLI。

> 第一轮　把 CLI 和 Web 都迁到新版 API，迁完删掉旧客户端。<br>
> 后来　只迁 CLI，Web 暂停，保留旧客户端。<br>
> 又过了几十轮　恢复 Web 的兼容性测试，迁移仍然暂停。发布要等我确认。

这时只找回第一条任务可能导致误删旧客户端。只记得最后一句，也可能把「恢复测试」理解成「恢复迁移」。Intent Keeper 让 Neon 同时看到交接时的有效要求和用户修改过的原话。

**一次自动交接**　达到阈值 → Neon 总结 → 校验、写盘、回读 → 会话空闲后执行原生 `/compact` → 确认 `CHECKPOINT` → 回填并按需续做。保存失败时，Intent Keeper 不会提交压缩命令。

## 快速安装

本文对应 `main`。如果你下载了 [v0.2 安装包](https://github.com/bjlfzs/agy-intent-keeper/releases/tag/v0.2)，请使用[随包说明](https://github.com/bjlfzs/agy-intent-keeper/blob/v0.2/README.zh-CN.md)。下方的统一命名和共用模块在 `main` 上提供。

需要 macOS、可用的 `/usr/bin/python3`（3.9 或更高）和已经能运行 Neon 的 Antigravity。只用 Python 标准库，无需另外安装 Antimetro。

**启用范围**　对当前用户的所有项目生效。主动交接会增加一次可见的模型调用，原生压缩也会消耗额度。两个入口共用的原话恢复 Hook 还会在本机桌面端和 CLI 的兼容主会话中补回历史片段，即使你只开启了其中一端的主动压缩。若某个项目禁止把历史输入再次发给模型，请勿全局启用。

```sh
git clone https://github.com/bjlfzs/agy-intent-keeper.git
cd agy-intent-keeper
/usr/bin/python3 -I -B install.py enable --target desktop
/usr/bin/python3 -I -B install.py status
```

上面只启用**桌面主动压缩**。需要其他范围时，将 `desktop` 换为下列参数之一。再次启用另一端不会关闭已启用的入口。

| `--target` | 主动交接范围 | 安装后怎么用 |
| --- | --- | --- |
| `desktop` | Antigravity App | 打开 App，等几秒再查状态。正常在 Neon 主会话工作。 |
| `cli` | 交互式 agy | 先满足下方 CLI 条件。新开 zsh，照常输入 `agy`。 |
| `both` | 两端 | 分别检查桌面后台组件和 CLI 状态栏。 |

**从 v0.2 升级**　等当前任务结束后，在已有仓库运行 `git pull --ff-only`，或按上面的方式重新克隆。重复执行所需的 `enable` 命令。两端都在用时选 `both`，然后重启桌面端、新开 zsh 并运行 `status`。请关闭其他自动压缩器，避免重复触发。

安装器会就地替换未改动的旧 zsh 片段，把 CLI 注册名迁移到 `agy-intent-keeper-cli`，并复用原话恢复 Hook 和桌面组件 ID。手动编辑过的启动片段会让升级停止。原脚本和旧会话文件保留在本机。新版只在当前会话没有新交接文件时读取兼容的旧记录，并与原日志核对。

### 桌面端

`status` 应显示 `Recovery registered: True`，以及桌面行的 `registered`、`source matches`、`managed sidecar`、`enabled`、`heartbeat` 都为 `True`。后台组件由 App 管理，在 **Automations → Intent Keeper · Neon 任务交接** 中可见。如果心跳一直为 `False`，请确认 App 已启动、组件已启用，再完整退出并重开 App。无需单独运行 `worker.py`。

### CLI

需要默认位置 `~/.local/bin/agy`、交互式 zsh、至少 76 列的终端和已启用的[命令式状态栏](https://antigravity.google/docs/cli/statusline/)。检查 `status` 的 CLI 行是否显示 `registered: True`、`source matches: True`、`zsh: True`、`prerequisites: ready`。新终端中 `whence -w agy` 应显示 `agy: function`。

<details>
<summary>没有命令式状态栏时，如何配置</summary>

如果已有可用的命令式状态栏，直接保留它。否则可将下面的 `statusLine` 字段合并进 `~/.gemini/antigravity-cli/settings.json`。保留文件中的其他键。示例只向终端输出上下文百分比。

```json
{
  "statusLine": {
    "enabled": true,
    "type": "command",
    "command": "/usr/bin/python3 -I -B -S -c 'import json,sys; print(\"Ctx %.1f%%\" % ((json.load(sys.stdin).get(\"context_window\") or {}).get(\"used_percentage\") or 0))'"
  }
}
```

</details>

CLI 入口通过独立伪终端转发输入，只向自己启动的 agy 提交命令。检测到新按键、草稿、待审批操作或不认识的命令菜单时会放弃自动提交。自定义键位、Vim、共享服务、自定义压缩上限和部分特殊参数可能使入口直接运行原版。临时绕过主动交接可用 `command agy`，原话恢复仍然有效。

## 一次交接保留什么

| 记录 | 示例 |
| --- | --- |
| `Goal` 目标与验收条件 | CLI 迁入新版 API，兼容性测试通过 |
| `Constraints` 生效的约束与撤销项 | Web 迁移仍暂停，保留旧客户端，只恢复测试 |
| `Progress` 已验证进度、未完成项和等待条件 | CLI 已迁移，Web 兼容性测试待跑，发布等确认 |
| 同一会话的原话摘录（单独回填） | 首条实质请求、近期输入、优先选出的修订和最新任务清单 |

两端通过 [agy_intent_keeper.py](agy_intent_keeper.py) 共用三字段交接格式、阈值判断、日志校验、保存和恢复逻辑。CLI 负责判断终端是否能安全输入，桌面端负责通过空闲检查后提交命令。两端即使会话 ID 相同，也各自从独立目录读取交接。

主动交接检查最近一次模型调用的输入与缓存命中 token 之和。默认阈值为 **409,600**，按 512,000 的 80% 计算。CLI 还会参考新鲜的状态栏读数，任一条件先满足即可。界面估算、模型输入量和实际原生上限可能不同。检查发生在模型调用边界，大段输出可能越过阈值。

桌面 Sidecar 收到空闲事件后等待约一秒，重新核对会话、步骤和已保存内容，再向本机服务提交结构化的原生压缩命令。**若原请求尚未答完，会尝试自动续做。若本轮已答完，会等下一条正常输入再恢复**，不擅自启动新工作。应用自身的自动压缩仍可独立发生。

## 如何验证

1. 从仓库根目录运行 `/usr/bin/python3 -B -m unittest -q`。离线测试使用临时目录，无需模型配额。
2. 正常使用一个足够长的 Neon 主会话。达到阈值后，留意可见的 `[AGY-INTENT-KEEPER HANDOFF]` 交接记录。手动输入 `/compact` 只能检查原话恢复，不能验证主动交接。
3. 在当前会话的 `transcript_full.jsonl` 中依次核对交接记录、`/compact`、真正的 `CHECKPOINT`、`[AGY-INTENT-KEEPER RESTORE]`。再确认下一步遵守最新约束。`[AGY-TASK-RESTORE v1 …]` 是共用原话恢复的消息标记。

| 本机位置 | 用途 |
| --- | --- |
| `~/.gemini/config/hooks.json`、`~/.gemini/config/hooks/` | 注册 Hook、保存脚本副本。首次备份在 `~/.gemini/config/agy-task-recovery.before.json`。 |
| `~/.gemini/config/sidecars/agy-desktop-handoff/`、`~/.gemini/config/config.json` | 桌面后台组件及启用状态 |
| `~/.zshrc` | CLI 选项添加的有标记启动片段。不会替换 agy 二进制文件。 |
| `~/.gemini/antigravity/brain/<会话 ID>/.system_generated/logs/` | 桌面日志与 `.agy-intent-keeper.json` |
| `~/.gemini/antigravity-cli/brain/<会话 ID>/.system_generated/logs/` | CLI 日志与 `.agy-intent-keeper.json` |

**实测**　重构前的一次桌面 Neon XHigh 合成任务在 417,656 token 触发交接，压缩后的首次模型输入为 25,678 token。回答保留了改色、撤销、限范围恢复和待人工确认的事项。另一轮模拟写入失败时，没有发出压缩命令。详见[实测记录](VERIFICATION.md)。这些样例验证执行顺序，不能据此估计遗忘率下降多少。

## 限制与停用

交接内容由模型提取，可能遗漏信息。交接文件以 `0600` 权限保存，每个会话保留最新一份。历史摘录和交接会进入模型请求并留在会话历史中。敏感信息过滤可能漏检，请勿公开日志、交接文件或配置备份。

桌面端依赖可能随版本变动的本机接口。遇到客户端升级、日志异常、用户插入新输入、取消压缩或提交超时时，可能跳过操作或需要手动继续。原生压缩后的首次推理有时早于恢复。历史记录不能授权外部操作，续做前请核对写入回执。

在仓库根目录运行以下命令可停用全部组件。只停用一端可追加 `--target cli` 或 `--target desktop`，另一端仍启用时保留共用原话恢复。停用后重开客户端或终端。已安装的脚本、备份和会话文件会保留。

```sh
/usr/bin/python3 -I -B install.py disable
/usr/bin/python3 -I -B install.py status
```

本项目是独立实现，参考了 [Antimetro 的空闲检查](https://github.com/izomondo/antimetro/blob/v1.5.5/src/ui.html#L2963-L3034)和[原生命令提交方式](https://github.com/izomondo/antimetro/blob/v1.5.5/src/main.rs#L1964-L2013)。另见 Antigravity 官方文档中的 [Hooks](https://antigravity.google/docs/hooks/)、[Sidecars](https://antigravity.google/docs/sidecars/) 和 [压缩命令](https://antigravity.google/docs/commands/compact/)。
