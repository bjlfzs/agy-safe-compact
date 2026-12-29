# agy Intent Keeper

[English](README.md) · [安装](#在-macos-上安装) · [实测记录](VERIFICATION.md) · [MIT 许可](LICENSE)

**让 Gemini Neon 在长对话压缩后，还能看到你最初交代的任务、后来改过的要求和已经取消的事项。**

> **你**　把 CLI 和 Web 端都迁到 API v2，迁完删掉 v1 客户端。
>
> **你，几轮后**　改一下，只迁 CLI。暂停 Web 端迁移，保留 v1 客户端。
>
> *读了许多文件、跑过几轮测试后，agy 自动压缩了上下文。*
>
> **你**　继续。

Web 端还在用 v1。如果摘要漏了第二句话，旧清单上却还写着「删除 v1 客户端」，Neon 就可能接着做你已经叫停的事。

**Intent Keeper 会把那条修改重新交给 Neon。** 这个非官方的 Antigravity 单文件 Hook 从本地对话记录中找回你的原话，提醒模型按最新要求复核旧计划。你不用手写交接文件，也不用为恢复任务额外调用模型。

## 为什么压缩后还能找回来

长任务接近上下文上限时，[agy 会把较早的对话压缩成摘要](https://antigravity.google/docs/commands/compact/)，供 Neon 接着工作。摘要中省去的细节，往往还能在当前会话的本地日志里找到。一次 Neon 测试中，第一条消息包含的 **120 个编号**在压缩摘要里一个都没出现。Hook 从同一份会话日志里补回了全部 120 个。

对长任务来说，最关键的信息可能只有一句。即使后来反复说了很多次「继续」，Intent Keeper 也会优先找回「暂停 Web 端迁移，保留 v1 客户端」这条修订。

## 在 macOS 上安装

**在运行 `agy` 的 Mac 上装一次即可。** 可以把仓库放在任意可写目录，无需在各个项目里添加文件或修改提示词。

**启用前请注意**　这是当前用户的全局配置，影响本机所有项目。脚本只用 Python 标准库。补回的原话会随正常请求发送给模型、占用输入额度，并保留在该会话历史中。凭证过滤可能漏检。如果有项目禁止再次发送早期输入，请勿全局启用。

```sh
git clone https://github.com/bjlfzs/agy-intent-keeper.git
cd agy-intent-keeper
/usr/bin/python3 -I -B install.py enable
/usr/bin/python3 -I -B install.py status
```

看到 `registered: True source matches: True` 表示已注册，安装副本与当前源码一致。要确认压缩后确实补回了内容，可以接着做下面的小测试。

| [安装器](install.py)写到哪里 | 用途 |
| --- | --- |
| `~/.gemini/config/hooks.json` | 新增 `agy-task-recovery` 组，注册到 [`PreInvocation`](https://antigravity.google/docs/hooks/)，保留其他 Hook |
| `~/.gemini/config/hooks/agy-task-recovery.py` | [恢复脚本](recovery.py)的安装副本，agy 在调用模型前运行它 |
| `~/.gemini/config/agy-task-recovery.before.json` | 首次安装时备份的完整配置，请勿公开 |

## 在一个会话里试试看

回到你的项目目录，启动 `agy`，在同一个会话里照常工作。**自动压缩后无需输入恢复命令**。想主动验证时，在一个新的 agy 对话中逐条发送以下四条消息，每条等处理结束再发下一条。

1. `虚构练习，全程不使用工具、不访问文件。原计划是把 CLI 和 Web 端都迁到 API v2，迁完删除 v1 客户端。只回复收到。`
2. `改一下，只迁 CLI。暂停 Web 端迁移，保留 v1 客户端。只回复收到。`
3. `/compact`
4. `现在要做什么？哪些要保留不动？只答一句，不使用工具。`

单独发 `/compact` 后，agy 会暂停，等第 4 条消息才继续。我们在 Gemini 4 Neon Low 上得到了这句回答。

> 现在只把 CLI 迁移到 API v2，同时暂停 Web 端迁移并保留 v1 客户端不动。

回答正确也可能是原生摘要保留了要求。要确认 Hook 是否运行，可以直接查日志。

<details>
<summary>怎样确认 Hook 真的补回了内容？</summary>

在测试会话的检查点之后，寻找来源为 `SYSTEM_SDK` 的 `SYSTEM_MESSAGE`。其中的 `[AGY-TASK-RESTORE v1 checkpoint=…]` 标记指向触发恢复的检查点编号。本次实测第 7 步压缩、第 9 步补回原话、第 11 步回答，你的步骤编号可能不同。

CLI 日志目录为 `~/.gemini/antigravity-cli/brain/<会话 ID>/.system_generated/logs/`。优先查看 `transcript_full.jsonl`，没有时查看 `transcript.jsonl`。日志包含对话原文，请勿公开。

</details>

## 哪些信息会被保留

每次模型调用前，Hook 先检查日志末尾。发现近期完成的 `CHECKPOINT` 后，它才回读当前主会话，通过 `injectSteps` 把下面的内容作为一条带标记的系统消息交给模型。

| 信息 | 处理方式 |
| --- | --- |
| 原始任务和近期要求 | 优先保留第一条实质需求，合并单纯的「继续」。像「继续，但不要发布」这样的消息仍可作为修订保留 |
| 修改、约束、撤销和重新启用 | 用中英文规则识别可能改变任务范围的原话，按对话顺序呈现，让模型核对同一事项的最新要求 |
| 最新的 `update_steps` 清单 | 保留标题和模型记录的状态，未完成项优先。清单早于修订时标记待复核。没有清单时提示模型结合摘要和实际产物重建待办 |

整条 JSON 输出上限为 **20 KiB**，最多引用 **48 条用户消息、18 项任务**。48 条中最多 24 个位置优先给修订，其中最多 8 个优先给撤销、禁止或重新启用。其余空间补入近期消息。Hook 不读取其他会话，不引用子代理对话、模型思考过程或原始工具输出。消息标记和短时锁用于防止重复注入。Hook 自己的 `.agy-task-restore-v1` 文件只保存步骤编号和时间。

## 用 Gemini 4 Neon Low 实测

| CLI 合成任务 | 日志里的结果 |
| --- | --- |
| [压缩前连续 49 条用户消息](VERIFICATION.md#live-cli-check-with-47-follow-ups) | 第二条消息换掉一张展签、修改印刷编号，保留旧清单，再连发 47 次「继续」。Hook 补回修订一次，并标明旧计划待复核。Neon 正确答出「红枫、雪松，KW72」。这次原生摘要也保留了修订。 |
| 120 个编号 | 两组压缩摘要中的编号数都是 0。启用 Hook 的实际恢复消息和 v0.1 离线回放都包含全部 120 个。抽查三个编号时，启用和未启用 Hook 的两组都答对了。 |

这些测试验证了哪些信息被补回，尚不能据此判断任务准确率是否提高。

## 使用限制与停用

- **可能晚一步。** 自动压缩后的第一次工具调用可能发生在恢复之前。Hook 可以在下一次模型调用前补入。如果模型直接答完，可能要等下一条用户消息。
- **重要操作仍需核验。** 隐含修改可能漏检，长消息会截取片段，超过 4 MiB 的单行日志会跳过。当前不重建编辑或回退后的有效分支。历史引用不能替代操作授权或完成凭据。
- **兼容性。** 已实测 macOS、agy CLI 1.6.4、Gemini 4 Neon Low 和系统 Python 3.9.6。桌面端仅做接口回放，Linux 未实测，原生 Windows 缺少所需的 `fcntl`。当前注入提示为中文。

更新仓库后，再运行一次 `enable` 刷新安装副本。要停用，在仓库目录执行下面的命令。它只移除注册项，保留脚本、备份和已有会话。

```sh
/usr/bin/python3 -I -B install.py disable
```

在仓库目录运行 `/usr/bin/python3 -B -m unittest -q` 可执行[离线测试](VERIFICATION.md)，无需 agy 账号。

相关项目 · [Context Anchor](https://github.com/Aice-Chen/agy-context-anchor) · [ACV Rehydrate](https://github.com/elvisc06/antigravity-context-viewer/pull/587)
