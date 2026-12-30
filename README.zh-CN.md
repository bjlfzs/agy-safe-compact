# agy-safe-compact

[English](README.md) · [快速安装](#快速安装) · [验证记录](VERIFICATION.md) · [下载 v0.2.1](https://github.com/bjlfzs/agy-safe-compact/releases/tag/v0.2.1) · [MIT](LICENSE)

**面向 macOS 上 Antigravity（`agy`）的低损上下文压缩工具**（支持 Desktop 与交互式 CLI，仅限 Gemini Neon）。长对话压缩前先做结构化交接，压缩后再结合你的原话恢复，尽量不让中途改过的需求、约束和进度被压没。

> **第一轮：** 把 CLI 和 Web 都迁到新版 API，迁完删掉旧客户端。<br>
> **后来：** 暂停 Web 迁移，旧客户端先留着。<br>
> **又过了五十轮：** 只恢复 Web 兼容性测试，等我确认后再发布。

原生 `/compact` 之后，Neon 是乖乖只跑测试，还是顺手重启 Web 迁移、把旧客户端删了？长对话一压成摘要，中途那句「先暂停」「别删」最容易被吞掉。`agy-safe-compact` 做的就是这件事：趁上下文还没爆先留好交接单，压完再连同关键原话一起塞回去，降低模型“压缩失忆”的风险。

## 怎么做到低损

1. **用到 ~80% 先写交接单** — 快触顶前（仅针对 `gemini-4-neon*`，默认阈值 `409,600` tokens，约 512K 窗口的 80%；CLI 也会看状态栏读数），让 Neon 先把当前真正有效的要求理成三个字段：

   | 字段 | 压缩后要继续守住的内容 |
   | --- | --- |
   | `Goal` 目标 | CLI 迁到新版 API，并通过兼容性测试。 |
   | `Constraints` 约束 | 保留旧客户端；Web 迁移保持暂停；发布前必须等确认。 |
   | `Progress` 进度 | CLI 已迁完，Web 兼容性测试待做。 |

2. **存稳、核对后再压** — 三个字段校验通过后，写入当前会话的 `.agy-smart-compact.json`（权限 `0600`）并回读确认；等会话空闲时才触发原生 `/compact`。**只要保存失败，绝不发起压缩。**
3. **看到 `CHECKPOINT` 后双路恢复** — 原生压缩完成后，把交接单和筛选出的用户原话（首条实质请求、近期输入、变更/撤销语句、最新任务计划）一并恢复给模型。被打断的轮次会尝试自动续跑；已经答完的会话会等你发下一句时再恢复。

<details>
<summary>底层实现与本机文件位置</summary>

- [agy_smart_compact.py](agy_smart_compact.py) 负责交接格式、`gemini-4-neon*` 阈值判定（按模型输入 + 缓存读取总量对比 `409,600` tokens；CLI 也可在状态栏最新读数达到 80% 时触发）、日志校验与交接恢复。桌面端收到空闲事件后会等约 1 秒，再次核对交接文件再发 `/compact`。
- [recovery.py](recovery.py) 负责从会话记录中挑出关键原话。Desktop 与 CLI 各自独立存储，即便会话 ID 相同也不会串用交接文件。
- 为保持已有用户无缝升级，内部模块、sidecar 与日志标记继续沿用原 `agy-smart-compact` / `agy-desktop-handoff` 命名。

| 本机路径 | 用途 |
| --- | --- |
| `~/.gemini/config/hooks.json`、`~/.gemini/config/hooks/` | Hook 注册与脚本（首次备份在 `~/.gemini/config/agy-task-recovery.before.json`）。 |
| `~/.gemini/config/sidecars/agy-desktop-handoff/`、`~/.gemini/config/config.json` | 桌面端托管组件与启用状态（内部 sidecar ID 升级时保持不变）。 |
| `~/.zshrc` | CLI 启动包装片段，不改动原有 `agy` 可执行文件。 |
| `~/.gemini/antigravity/brain/<id>/.system_generated/logs/` | 桌面端会话日志与 `.agy-smart-compact.json`。 |
| `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/` | CLI 会话日志与 `.agy-smart-compact.json`。 |

</details>

## 快速安装

**环境要求：** macOS、`/usr/bin/python3` 3.9+（纯标准库，无需另装 Antimetro），以及已可正常使用 Gemini Neon 的 Antigravity。

```sh
git clone https://github.com/bjlfzs/agy-safe-compact.git
cd agy-safe-compact
/usr/bin/python3 -I -B install.py enable --target desktop
/usr/bin/python3 -I -B install.py status
```

下载 ZIP 的话，解压后进入目录执行最后两行即可。按需把 `desktop` 换成 `cli` 或 `both`：

| 目标 | 安装后怎么用 | `status` 正常长什么样 |
| --- | --- | --- |
| `desktop` | 打开 Antigravity → **Automations → `agy-smart-compact · Neon 任务交接`** | 桌面端注册、源码匹配、托管组件、启用状态和心跳全为 `True`。 |
| `cli` | 新开一个 zsh 终端，照常敲 `agy`。 | CLI 注册、源码匹配和 zsh 为 `True`，前置条件为 `ready`。 |
| `both` | 两端都能用。 | 上述两行均正常，且 `Recovery registered: True`。 |

桌面端后台进程由应用托管，启动后等几秒再看心跳；如果 `heartbeat` 一直是 `False`，确认自动化组件已启用后完整重开应用即可。

**用 CLI 的前置条件：** 交互式 zsh、默认路径 `~/.local/bin/agy`、终端宽度 ≥ 76 列、开启[命令式状态栏](https://antigravity.google/docs/cli/statusline/)（新终端运行 `whence -w agy` 应输出 `agy: function`）。想临时绕过主动交接一次，直接跑 `command agy`（公用的原话恢复仍生效）。

<details>
<summary>CLI 命令式状态栏配置 & 伪终端包装说明</summary>

已有命令式状态栏的话保持不变即可；没有的话，把下面这段 `statusLine` 合并进 `~/.gemini/antigravity-cli/settings.json`（保留文件里其他配置）：

```json
{
  "statusLine": {
    "enabled": true,
    "type": "command",
    "command": "/usr/bin/python3 -I -B -S -c 'import json,sys; print(\"Ctx %.1f%%\" % ((json.load(sys.stdin).get(\"context_window\") or {}).get(\"used_percentage\") or 0))'"
  }
}
```

CLI 包装器通过独立伪终端（PTY）转发输入，只向自己拉起的子进程发送命令。一旦检测到新按键、未发草稿、待审批操作或不认识的命令菜单，会自动取消提交。自定义键位、Vim 模式、共享服务、自定义压缩覆盖或部分特殊参数会直接退回原版 `agy`。

</details>

## 更新、停用与验证

停用全部组件（只想关一端可追加 `--target cli` 或 `--target desktop`，然后重启对应客户端；只要还有一端开着，公用的原话恢复 Hook 会继续保留）：

```sh
/usr/bin/python3 -I -B install.py disable
/usr/bin/python3 -I -B install.py status
```

<details>
<summary>如何更新已有安装</summary>

1. 先等手头任务跑完。
2. 在原仓库目录跑 `git pull --ff-only`（或重新 clone 一份），对正在用的目标重跑一遍 `enable`。
3. 重启 Antigravity，新开一个终端。

安装器会就地迁移未改动的托管 shell 片段、保留无关配置，遇到注册冲突时主动停下。旧脚本与历史记录会留在本地，读取兼容的旧交接前会先核对原始会话日志。

</details>

**验证是否生效：**

1. 跑离线单测（无需模型账号）：`/usr/bin/python3 -B -m unittest -q`
2. 在一条较长、不含敏感信息的 Neon 对话里，留意是否出现 `[AGY-SMART-COMPACT HANDOFF]`（手动敲 `/compact` 会绕过自动触发）。
3. 在同一份日志里按顺序确认：交接记录 → `/compact` → 已完成的 `CHECKPOINT` → `[AGY-SMART-COMPACT RESTORE]`（原话恢复会带独立标记 `[AGY-TASK-RESTORE v1 …]`），并观察 Neon 是否遵守了最新变更。

**v0.2.1 验证记录：** 94 项离线测试通过；回放 3 个此前录制的 Neon 压缩检查点均准确恢复一次，三个字段完整无缺。回放只验证“存下的交接有没有完整还回去”，无法衡量模型写交接时漏了多少细节，详见 [VERIFICATION.md](VERIFICATION.md)。

## 注意事项与隐私边界

- **作用范围与开销：** 对当前 macOS 用户的所有项目生效；即便只装一端，公用的原话恢复 Hook（`recovery.py`）也会在**两端**符合条件的主会话里补回历史片段。每次主动交接会多一次可见的模型调用，原生 `/compact` 也可能额外消耗额度，请不要同时开其他自动压缩器。
- **不是 100% 无损：** 模型写交接单仍可能漏掉细节；阈值只在模型调用边界检查，单次超大输出可能直接越线，导致 Antigravity 先跑自带压缩。客户端升级、新输入或待审批操作也可能打断自动流程。交接提示词目前为中文。重复执行会影响外部状态的操作前（如提交、发消息、部署），请先核对回执。
- **隐私与安全：** 交接文件按会话隔离并设为 `0600` 权限，但恢复出的内容会发给模型并留在聊天记录里；敏感词过滤并非万无一失，请保管好本地日志与备份，禁止重发历史输入的项目请保持停用。

---

本项目为独立实现，参考了 Antimetro 的[空闲检查](https://github.com/izomondo/antimetro/blob/v1.5.5/src/ui.html#L2963-L3034)与[原生命令分发](https://github.com/izomondo/antimetro/blob/v1.5.5/src/main.rs#L1964-L2013)。另见 Antigravity 官方文档：[Hooks](https://antigravity.google/docs/hooks/) · [Sidecars](https://antigravity.google/docs/sidecars/) · [Compaction](https://antigravity.google/docs/commands/compact/)。
