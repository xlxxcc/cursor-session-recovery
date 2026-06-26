# restore_partial_bubbles

恢复 Cursor IDE 中因 **Delete Old Chats** 操作而被删除的部分对话消息。

---

## 适用场景

Cursor 的 **Delete Old Chats** 功能会清理较早的对话消息，但**保留会话本身**（session 仍在侧边栏可见，标题、概要都在）。执行后，打开该会话会发现：

- 较早的消息不见了，或
- 会话打开后一直 `loading` 卡住

只要 `agent-transcripts` 下对应的 `.jsonl` 原始记录还在，本脚本就能把这些缺失的消息补回来。

> **与 `restore_full_session.py` 的区别**
>
> - 本脚本：session **还在**，只是内部部分消息（bubble）缺失 → 补全缺失 bubble
> - `restore_full_session.py`：整个 session 被**完全删除** → 重建整个会话

---

## 原理

Cursor 的会话消息存在 `globalStorage/state.vscdb` 的 `cursorDiskKV` 表里：

- `composerData:<id>` 记录了会话有哪些消息（`fullConversationHeadersOnly` 是消息清单）
- 每条消息单独存为 `bubbleId:<composerId>:<bubbleId>`

**Delete Old Chats** 删除了部分 `bubbleId` 记录，但 `composerData` 的清单还在。脚本做的是：

1. 读 `composerData` 的消息清单，逐条检查对应 `bubbleId` 是否还在 db 里
2. 找出缺失的 bubble
3. 从 `.jsonl` 按 user / assistant 顺序对齐，补回缺失消息内容
4. 顺带补全 `composerVirtualRowHeights`（消息行高）和 `checkpointId`

---

## 前置条件

- macOS（其他系统调整路径即可）
- Python 3.8+，无需额外依赖
- **Cursor 已完全退出**（⌘Q）再执行，否则 db 被锁或写入被覆盖

---

## Delete Old Chats 操作演示

### 1. 执行 Delete Old Chats

<!-- 图片：Cursor 中触发 Delete Old Chats 的菜单/操作界面 -->

![Delete Old Chats 操作](delete-old-chats.png)

### 2. 操作后，会话内的旧消息消失

<!-- 图片：会话还在侧边栏，但打开后消息缺失 / loading 卡住 -->

![旧消息消失](delete-old-chats-1.png)

### 3. 运行脚本恢复后，消息重新出现

<!-- 图片：运行脚本后，会话内消息完整恢复 -->

![恢复成功](delete-old-chats-2.png)

---

## 使用方法

### 第一步：找到 composer-id 和 jsonl 路径

`composer-id` 就是会话的唯一 id，也是 `.jsonl` 文件名（去掉扩展名）。在项目的 `agent-transcripts` 目录下查找：

```bash
ls ~/.cursor/projects/<project-encoded-path>/agent-transcripts/
# 输出形如：f2d1b0be-9a3b-43b4-9f67-7de527d5770e.jsonl
```

文件名 `f2d1b0be-9a3b-43b4-9f67-7de527d5770e` 即 composer-id。

### 第二步：先 dry-run 检查（推荐）

`--dry-run` 只检查缺失了哪些消息、会对齐到哪些文本，**不写入数据库**：

```bash
python3 restore_partial_bubbles.py \
  --db ~/Library/Application\ Support/Cursor/User/globalStorage/state.vscdb \
  --composer-id f2d1b0be-9a3b-43b4-9f67-7de527d5770e \
  --jsonl ~/.cursor/projects/<project>/agent-transcripts/f2d1b0be-9a3b-43b4-9f67-7de527d5770e/f2d1b0be-9a3b-43b4-9f67-7de527d5770e.jsonl \
  --dry-run
```

输出示例：

```
composerData 共 12 个 header（可渲染 12 个）
缺失 6 个 bubble: ['a1b2c3d4', 'e5f6g7h8', ...]
jsonl 共 12 条消息

[dry-run] 将恢复以下缺失 bubble：
  [user     ] a1b2c3d4  text='第三个问题...'
  [assistant] e5f6g7h8  text='第三个回答...'
  ...
[dry-run] 未写入任何数据。去掉 --dry-run 即可实际执行。
```

### 第三步：确认无误后实际执行

去掉 `--dry-run` 即可：

```bash
python3 restore_partial_bubbles.py \
  --db ~/Library/Application\ Support/Cursor/User/globalStorage/state.vscdb \
  --composer-id f2d1b0be-9a3b-43b4-9f67-7de527d5770e \
  --jsonl ~/.cursor/projects/<project>/agent-transcripts/f2d1b0be-9a3b-43b4-9f67-7de527d5770e.jsonl
```

执行完毕后 **⌘Q 完全退出 Cursor 再重开**。

---

## 参数说明

| 参数            | 必填 | 说明                                           |
| --------------- | ---- | ---------------------------------------------- |
| `--db`          | ✅   | `globalStorage/state.vscdb` 的绝对路径         |
| `--composer-id` | ✅   | 会话的 composerId（即 jsonl 文件名去掉扩展名） |
| `--jsonl`       | ✅   | `agent-transcripts` 下对应的 `.jsonl` 文件路径 |
| `--dry-run`     | ❌   | 只检查不写入，用于预览将恢复的内容             |

---

## 执行过程示例

```
composerData 共 12 个 header（可渲染 12 个）
缺失 6 个 bubble: ['a1b2c3d4', 'e5f6g7h8', ...]
jsonl 共 12 条消息
✓ 已备份: /Users/.../globalStorage/state.vscdb.bak-20260625-110643
  ✓ [user     ] a1b2c3d4  text='第三个问题...'
  ✓ [assistant] e5f6g7h8  text='第三个回答...'
  ...

✅ 完成！恢复了 6 个缺失 bubble
完全退出 Cursor（Cmd+Q）再重开
```

---

## 备份机制

每次实际执行（非 dry-run）会自动生成带时间戳的备份：

```
state.vscdb.bak-20260625-110643
state.vscdb.bak-20260625-113022
```

多次执行不会互相覆盖，可随时还原：

```bash
cp state.vscdb.bak-20260625-110643 state.vscdb
```

---

## 注意事项

- 脚本是**幂等**的：已存在的 bubble 会跳过，重复执行不会重复写入或破坏数据
- `[REDACTED]` 内容和 `<user_query>` 等包裹标签会被自动清理
- thinking 过程（`capabilityType: 30`）的文本不在 `.jsonl` 中，无法还原原文，仅占位标记，不影响正文显示
- 恢复的消息内容取自 `.jsonl`，若 `.jsonl` 本身就缺这部分，则无法补回

---

## 常见问题

**Q：提示 "composerData 不存在"？**

说明整个 session 被完全删除了，不是 Delete Old Chats 的情况。请改用 `restore_full_session.py`。

**Q：提示 "所有 bubble 都已存在，无需恢复"？**

db 里消息是完整的。如果 Cursor 仍显示异常，可能是其他原因（如缓存），尝试 ⌘Q 重启 Cursor。

**Q：dry-run 显示的文本对不上？**

检查 `--composer-id` 和 `--jsonl` 是否对应同一个会话。文件名（去扩展名）应当等于 composer-id。

**Q：恢复后消息顺序乱了？**

脚本按 `composerData` 里的 header 顺序 + jsonl 的 user/assistant 顺序对齐。若两者顺序本身不一致（极少见），可先用 `--dry-run` 核对再执行。
