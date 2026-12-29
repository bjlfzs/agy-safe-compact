# agy Intent Keeper · 压缩后保留关键要求

[English](README.md) · [验证记录](VERIFICATION.md) · [MIT 许可](LICENSE)

一个非官方的 Antigravity 单文件 Hook。上下文压缩后，把同一主会话的原始任务、修改、撤销和最近的任务清单交给模型核对。它在本地运行，只用 Python 标准库，不额外调用模型。

## 为什么需要它

最初的要求是「制作 A 和 B 两张展签」。第二条消息改成「取消 B，只做 A」。如果之后发了 47 条「继续」，只保留首条和最近 47 条消息的做法就会丢掉取消要求。

Intent Keeper 会合并简单的续做提示，优先给关键修订留位置。原目标与修订按时间顺序一同返回。如果清单比修订更早，会标明整份清单待复核。

## 试用

已实测 macOS 系统 Python 3.9.6 和 agy CLI 1.6.4。先在可写的项目目录中运行离线测试，无需登录 agy。

```sh
git clone https://github.com/bjlfzs/agy-intent-keeper.git
cd agy-intent-keeper
/usr/bin/python3 -B -m unittest -q
```

**启用前请注意**　这是当前用户的全局 Hook，会影响本机各项目。恢复内容作为系统消息保留在会话里，随正常请求发送给模型并占用输入额度。常见凭证过滤可能漏检。若敏感项目不允许历史内容再次发送，请勿全局启用。

```sh
/usr/bin/python3 -I -B install.py enable
/usr/bin/python3 -I -B install.py status
```

[安装器](install.py) 在 `~/.gemini/config/hooks.json` 中注册 `agy-task-recovery`，将 [恢复脚本](recovery.py) 复制到同级的 `hooks/` 目录，并保留其他组。首次备份 `agy-task-recovery.before.json` 含完整配置，请妥善保管。更新代码后再次执行 `enable`。状态命令只核对配置与文件是否一致。

停用只移除本组，保留脚本、备份和既有消息。

```sh
/usr/bin/python3 -I -B install.py disable
```

## 工作原理

1. 在 [PreInvocation](https://antigravity.google/docs/hooks/) 检查当前主会话日志末尾，发现近期完成的系统检查点时才扫描该会话的完整日志，跳过子会话。
2. 最多保留 48 条用户输入。优先保留初始任务，并为中英文规则识别的修订预留最多 24 个位置，其中最多 8 个优先给撤销、禁止或重新启用等消息。余下空间按近到远补齐，最终按对话顺序呈现。规则只决定引用哪些内容。
3. 补回最近一次 `update_steps` 的标题和状态，最多 18 项，未完成项优先。以用户最新要求和可验证结果为准。缺少清单时提示模型自行重建。
4. 整条输出 JSON 上限 20 KiB。用消息标记与短时锁去重。会话日志目录中的 `.agy-task-restore-v1` 只存检查点编号和时间，不另存对话副本。

## 使用限制

- [压缩由 agy 执行](https://antigravity.google/docs/commands/compact/)。单发 `/compact` 会暂停，正常发下一条消息即可。自动压缩可能先执行一次模型调用，然后在下一次调用前补入。若模型直接答完，可能等到下一次用户发言才补入。
- 隐含修改、密集修订仍可能遗漏，长消息会截取片段，超过 4 MiB 的单行日志会跳过。当前不重建编辑或回退后的有效分支。注入提示为中文。
- 历史内容只作参考，不能当作授权。涉及写入、提交或计费时，仍应独立检查权限与回执。
- 桌面端只做了接口回放。Linux 未验证。原生 Windows 缺少所需的 Unix 模块 `fcntl`。

[验证记录](VERIFICATION.md) 区分了记录是否成功补回与模型是否按要求完成任务。其他方案可参考 [Context Anchor](https://github.com/Aice-Chen/agy-context-anchor) 和 [ACV Rehydrate](https://github.com/elvisc06/antigravity-context-viewer/pull/587)。
