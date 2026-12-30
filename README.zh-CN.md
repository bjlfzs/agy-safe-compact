# agy-smart-compact

[English](README.md) · [快速安装](#快速安装) · [验证记录](VERIFICATION.md) · [下载 v0.2.1](https://github.com/bjlfzs/agy-smart-compact/releases/tag/v0.2.1) · [MIT](LICENSE)

**面向 Gemini Neon 的结构化上下文管理工具。** 在 macOS 上的 Antigravity 桌面端和交互式 `agy` CLI 中，让长任务压缩后仍能接上你最后确认的要求。

> **第一轮**　把 CLI 和 Web 都迁到新版 API，迁完删掉旧客户端。<br>
> **后来**　暂停 Web 迁移，保留旧客户端。<br>
> **又过了五十轮**　只恢复 Web 兼容性测试。等我确认后再发布。

压缩后，Neon 还记得「恢复测试」和「恢复迁移」的区别吗？如果摘要遗漏了中间那次修改，旧客户端就可能被误删。

当上下文用到约 **80%** 时，agy-smart-compact 会请 Neon 把有效要求整理成三个字段。压缩后，Hook 会把这份交接和选出的用户原话一起交还给 Neon，减少遗漏变更、撤销项和待办的风险。

| 交接字段 | 压缩后需要记住的内容 |
| --- | --- |
| `Goal` 目标 | CLI 迁入新版 API，通过兼容性测试。 |
| `Constraints` 约束 | 保留旧客户端，Web 迁移仍暂停。发布前需要确认。 |
| `Progress` 进度 | CLI 已迁移，Web 兼容性测试尚未完成。 |

Hook 先检查三个字段，写入本地文件并回读确认。等会话空闲后，才会请求原生 `/compact`。**保存失败时，插件不会发起压缩。** 看到已完成的 `CHECKPOINT` 后，未答完的请求会尝试自动继续。已答完的会话会等你下次正常输入时再恢复。

## 快速安装

需要 macOS、可用的 `/usr/bin/python3` 3.9 或更高版本，以及能正常使用 Neon 的 Antigravity。仅使用 Python 标准库，无需另装 Antimetro。

```sh
git clone https://github.com/bjlfzs/agy-smart-compact.git
cd agy-smart-compact
/usr/bin/python3 -I -B install.py enable --target desktop
/usr/bin/python3 -I -B install.py status
```

如果使用 ZIP，解压后进入目录，运行最后两行即可。按需要把 `desktop` 换成下方参数。

| 参数 | 安装后怎么用 | `status` 中应看到什么 |
| --- | --- | --- |
| `desktop` | 打开 Antigravity，在 **Automations → agy-smart-compact · Neon 任务交接** 中查看组件。 | 桌面端的注册、源码匹配、托管组件、启用状态和心跳均为 `True`。 |
| `cli` | 新开 zsh 终端，照常输入 `agy`。 | CLI 注册、源码匹配和 zsh 均为 `True`，前置条件显示 `ready`。 |
| `both` | 两端都可使用。 | 分别检查两端的状态，以及 `Recovery registered: True`。 |

桌面端启动后请等几秒再检查心跳。若 `heartbeat` 一直为 `False`，请确认自动化组件已启用，再完整退出并重开应用。后台进程由应用管理。

**生效范围和成本**　主动交接对当前用户的所有项目生效。即便只启用一端，公用的原话恢复 Hook 也可能在**两端**符合条件的主会话里补回历史片段。每次主动交接会增加一次可见的模型调用，原生压缩也可能消耗额度。请关闭其他自动压缩器，避免重复触发。

### CLI 使用条件

需要交互式 zsh、默认路径 `~/.local/bin/agy`、至少 76 列的终端和已启用的[命令式状态栏](https://antigravity.google/docs/cli/statusline/)。新终端中运行 `whence -w agy` 应显示 `agy: function`。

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

## 更新与停用

请先等当前任务结束。如果已有仓库指向本项目，可以运行 `git pull --ff-only`，也可以按上面的方式重新克隆。对正在使用的入口重新执行 `enable`，然后重开应用和终端。安装器会就地迁移未修改的启动片段，保留无关配置，遇到注册冲突时停止。旧脚本和会话记录会留在本机。读取旧交接时，会先核对原始会话日志。

要停用所有组件，请在仓库根目录运行下面的命令，然后重启对应客户端。只停用一端时，在第一条命令后追加 `--target cli` 或 `--target desktop`。只要还有一端启用，公用的原话恢复 Hook 就会保留。

```sh
/usr/bin/python3 -I -B install.py disable
/usr/bin/python3 -I -B install.py status
```

## 如何验证

1. 在仓库根目录运行 `/usr/bin/python3 -B -m unittest -q`。离线测试无需模型账号。
2. 在一个足够长、没有敏感内容的 Neon 会话中观察 `[AGY-SMART-COMPACT HANDOFF]`。手动输入 `/compact` 会跳过自动触发流程。
3. 在同一份日志中依次确认交接记录、`/compact`、已完成的 `CHECKPOINT` 和 `[AGY-SMART-COMPACT RESTORE]`。检查下一步是否符合最新修改。`[AGY-TASK-RESTORE v1 …]` 是独立的原话恢复标记。

**v0.2.1 验证结果**　94 项离线测试通过。回放 3 个此前录制的 Neon 压缩检查点时，每次都只恢复一次，三个字段与保存内容完全一致。这能验证交接数据的恢复，无法据此判断模型在写摘要时遗漏了多少要求。详见[验证方法和先前的在线实测](VERIFICATION.md)。

## 工作原理

[agy_smart_compact.py](agy_smart_compact.py) 负责交接格式、阈值判断、日志校验和恢复。默认阈值 **409,600 token** 来自参考窗口 512,000 的 80%，按模型输入与缓存读取量之和计算。CLI 还可以根据最新的状态栏读数在达到 80% 时触发。桌面端在收到空闲事件后等待约一秒，再次核对记录后提交命令。

[recovery.py](recovery.py) 单独挑选第一条实质请求、近期输入、重要修订和最新任务计划。两端使用独立目录，即使会话 ID 相同也不会共用交接文件。

| 本机位置 | 用途 |
| --- | --- |
| `~/.gemini/config/hooks.json` 和 `~/.gemini/config/hooks/` | Hook 注册和脚本。首次备份在 `~/.gemini/config/agy-task-recovery.before.json`。 |
| `~/.gemini/config/sidecars/agy-desktop-handoff/` 和 `~/.gemini/config/config.json` | 桌面组件和启用状态。升级时保持组件内部 ID 不变。 |
| `~/.zshrc` | CLI 启动片段，保留原有 agy 二进制文件。 |
| `~/.gemini/antigravity/brain/<id>/.system_generated/logs/` | 桌面日志和 `.agy-smart-compact.json` |
| `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/` | CLI 日志和 `.agy-smart-compact.json` |

**限制和隐私**　模型可能遗漏细节。检查发生在模型调用边界，大段输出可能直接越过阈值，Antigravity 自身的自动压缩也可能先于恢复发生。客户端升级、用户插入新输入或等待审批可能会中断自动流程。交接提示词目前为中文。重复执行外部操作前，请先核对回执。

每个会话单独保留交接文件，权限为 `0600`。恢复的内容会发给模型并留在会话历史中。敏感信息过滤可能漏检，请勿公开日志或备份。项目禁止重新发送历史输入时，请勿启用。

本项目是独立实现，参考了 [Antimetro 的空闲检查](https://github.com/izomondo/antimetro/blob/v1.5.5/src/ui.html#L2963-L3034)和[原生命令提交方式](https://github.com/izomondo/antimetro/blob/v1.5.5/src/main.rs#L1964-L2013)。另见 Antigravity 官方文档中的 [Hooks](https://antigravity.google/docs/hooks/)、[Sidecars](https://antigravity.google/docs/sidecars/) 和 [压缩命令](https://antigravity.google/docs/commands/compact/)。
