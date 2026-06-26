# restore_full_session

恢复 Cursor IDE 中被完全删除的聊天 session。

![](delete.png)

---

## 适用场景

在 Cursor 中手动删除了一个会话，但 `agent-transcripts` 目录下的 `.jsonl` 原始记录还在，可以用本脚本将该会话完整恢复，使其重新出现在 Cursor 侧边栏。

> **不适用**：若 `.jsonl` 文件也已被清除，则无法恢复消息内容。

---

## 原理

Cursor 删除会话时，会把 `globalStorage/state.vscdb` 里的相关记录全部清除，并将 `composer.composerHeaders` 中对应 head 的 `isArchived` 置为 `true`。

本脚本对同一个 db 文件执行以下操作：

| 表             | 操作                                                                         |
| -------------- | ---------------------------------------------------------------------------- |
| `cursorDiskKV` | 写入 `bubbleId`、`checkpointId`、`composerData`、`composerVirtualRowHeights` |
| `ItemTable`    | 更新 `composer.composerHeaders`，将 `isArchived` 改回 `false`                |

---

## 前置条件

- macOS（路径以 macOS 为准，其他系统调整路径即可）
- Python 3.8+，无需额外依赖
- **Cursor 已完全退出**（⌘Q）再执行脚本，否则 db 会被锁定或写入被覆盖

---

## 文件位置说明

```
~/Library/Application Support/Cursor/User/
├── globalStorage/
│   └── state.vscdb                ← --global-db 参数指向这里
└── workspaceStorage/
    └── <workspace-id>/            ← --workspace-id 参数（目录名即 hash）

~/.cursor/projects/
└── <project-encoded-path>/
    └── agent-transcripts/<composerId>/
        └── <composerId>.jsonl     ← --jsonl 参数指向这里
```

### 如何找到 workspace-id

Cursor 把项目路径编码成一个 hash 作为目录名，打开 `workspaceStorage/` 找到对应项目的目录名即可：

```bash
ls ~/Library/Application\ Support/Cursor/User/workspaceStorage/
```

也可以在 `globalStorage/state.vscdb` 里查 `composer.composerHeaders`，找到对应 composerId 的 `workspaceIdentifier.id` 字段。

---

## 安装 / 使用

无需安装，直接运行：

```bash
python3 restore_full_session.py \
  --global-db ~/Library/Application\ Support/Cursor/User/globalStorage/state.vscdb \
  --jsonl ~/.cursor/projects/<project>/agent-transcripts/<composerId>.jsonl \
  --workspace-id <workspace-hash> \
  --workspace-path /absolute/path/to/your/project \
  --title "会话标题（可选）"
```

### 参数说明

| 参数               | 必填 | 说明                                           |
| ------------------ | ---- | ---------------------------------------------- |
| `--global-db`      | ✅   | `globalStorage/state.vscdb` 的绝对路径         |
| `--jsonl`          | ✅   | `agent-transcripts` 下对应的 `.jsonl` 文件路径 |
| `--workspace-id`   | ✅   | workspaceStorage 目录的 hash id                |
| `--workspace-path` | ✅   | 项目绝对路径，如 `/Users/xxx/Downloads/stock`  |
| `--title`          | ❌   | 会话标题，缺省时使用 jsonl 文件名              |

### 实际示例

```bash
python3 restore_full_session.py \
  --global-db ~/Library/Application\ Support/Cursor/User/globalStorage/state.vscdb \
  --jsonl ~/.cursor/projects/Users-xlxxcc-Downloads-stock/agent-transcripts/f2d1b0be-9a3b-43b4-9f67-7de527d5770e.jsonl \
  --workspace-id 09d7c863c46369e984e38db84be89bf3 \
  --workspace-path /Users/xlxxcc/Downloads/stock \
  --title "Greeting conversation"
```

---

## 执行过程示例

```
✓ 已备份: /Users/.../globalStorage/state.vscdb.bak-20260625-143012
composerId: f2d1b0be-9a3b-43b4-9f67-7de527d5770e
共 6 条消息
  ✓ [user]      a1b2c3d4 text='你好'
  ✓ [assistant] e5f6g7h8 text='你好，我是你的编程助手。...'
  ✓ [user]      ...
  ✓ [assistant] ...
  ✓ composerData 写入完成
  ✓ composerVirtualRowHeights 写入完成
  ✓ globalStorage ItemTable composer.composerHeaders 已更新（isArchived=false）

✅ 完成！共恢复 6 条消息
完全退出 Cursor（Cmd+Q）再重开
```

---

## 备份机制

每次执行会自动对 `state.vscdb` 生成带时间戳的备份：

```
state.vscdb.bak-20260625-143012
state.vscdb.bak-20260625-153045
```

多次执行不会互相覆盖，可随时用备份还原：

```bash
cp state.vscdb.bak-20260625-143012 state.vscdb
```

---

## 注意事项

- 脚本从 `.jsonl` 逐行读取消息，`[REDACTED]` 内容会被自动过滤
- thinking 过程（`capabilityType: 30`）不会被还原，因为 `.jsonl` 不包含 thinking 内容，不影响正文显示
- 若原会话有文件修改记录（`totalLinesAdded` 等），这些统计数据不会被还原
- subtitle 取自 assistant 第一条回复的前 60 个字符

---

## 常见问题

**Q：执行后 Cursor 还是看不到会话？**

先确认完全退出了 Cursor（不是关窗口，是 ⌘Q），再重新打开。

**Q：消息显示 "loading" 卡住？**

通常是 composerData 的 JSON 格式有问题。检查脚本写入的内容是否是合法 JSON，`json.loads()` 能否正常解析。

**Q：只恢复了部分消息？**

`.jsonl` 里的消息数量决定了能恢复多少。如果 `.jsonl` 本身不完整，消息就会缺失。

**Q：能不能批量恢复多个会话？**

可以对不同的 `.jsonl` 多次执行脚本，每次指定对应的 `--jsonl` 路径即可。
