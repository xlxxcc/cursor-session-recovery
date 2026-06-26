#!/usr/bin/env python3
"""
恢复 session 内被删除的部分对话（session 还在，只是某些 bubble 缺失）
适用场景：会话在 Cursor 侧边栏可见，但打开后 loading 卡住或部分消息缺失

工作在 globalStorage/state.vscdb 的 cursorDiskKV 表：
  - 读取 composerData 的 fullConversationHeadersOnly，找出缺失的 bubbleId
  - 从 jsonl 按顺序对齐，补全缺失的 bubble + checkpoint
  - 顺带补全 composerVirtualRowHeights 中缺失的行高（832 / 416 两套布局）

用法：
  python3 restore_partial_bubbles.py \\
    --db ~/Library/Application\\ Support/Cursor/User/globalStorage/state.vscdb \\
    --composer-id f2d1b0be-9a3b-43b4-9f67-7de527d5770e \\
    --jsonl ~/.cursor/projects/<project>/agent-transcripts/<composerId>.jsonl

  # 只检查不写入（dry-run）：
  python3 restore_partial_bubbles.py --db ... --composer-id ... --jsonl ... --dry-run
"""

import argparse, json, os, re, shutil, sqlite3, uuid, time
from pathlib import Path


# ─────────────────────────────────────────────
# 工具函数
# ─────────────────────────────────────────────

def load_jsonl(path):
    records = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    obj = json.loads(line)
                    if obj.get('role') in ('user', 'assistant'):
                        records.append(obj)
                except:
                    pass
    return records


def extract_text(content_blocks):
    parts = []
    for block in content_blocks:
        if not isinstance(block, dict):
            continue
        if block.get('type') == 'text':
            t = block.get('text', '')
            t = re.sub(r'\s*\[REDACTED\].*', '', t, flags=re.DOTALL)
            # 去掉 <user_query></user_query> 等包裹标签，保留内部文本
            t = re.sub(r'</?user_query>', '', t)
            t = re.sub(r'</?additional_data>.*?(?=</?user_query>|$)', '', t, flags=re.DOTALL)
            t = t.strip()
            if t:
                parts.append(t)
    return '\n'.join(parts).strip()


def make_checkpoint():
    return {
        "files": [], "nonExistentFiles": [], "newlyCreatedFolders": [],
        "activeInlineDiffs": [],
        "inlineDiffNewlyCreatedResources": {"files": [], "folders": []}
    }


def make_user_bubble(bubble_id, text, created_at, request_id=''):
    checkpoint_id = str(uuid.uuid4())
    bubble = {
        "_v": 3, "type": 1, "bubbleId": bubble_id,
        "approximateLintErrors": [], "lints": [], "codebaseContextChunks": [],
        "commits": [], "pullRequests": [], "attachedCodeChunks": [],
        "assistantSuggestedDiffs": [], "gitDiffs": [], "interpreterResults": [],
        "images": [], "attachedFolders": [], "attachedFoldersNew": [],
        "userResponsesToSuggestedCodeBlocks": [], "suggestedCodeBlocks": [],
        "diffsForCompressingFiles": [], "relevantFiles": [], "toolResults": [],
        "notepads": [], "capabilities": [], "multiFileLinterErrors": [],
        "diffHistories": [], "recentLocationsHistory": [], "recentlyViewedFiles": [],
        "isAgentic": False, "fileDiffTrajectories": [],
        "existedSubsequentTerminalCommand": False, "existedPreviousTerminalCommand": False,
        "docsReferences": [], "webReferences": [], "aiWebSearchResults": [],
        "requestId": request_id, "attachedFoldersListDirResults": [],
        "humanChanges": [], "attachedHumanChanges": False,
        "summarizedComposers": [], "cursorRules": [], "cursorCommands": [],
        "cursorCommandsExplicitlySet": False, "pastChats": [], "pastChatsExplicitlySet": False,
        "contextPieces": [], "editTrailContexts": [], "allThinkingBlocks": [],
        "diffsSinceLastApply": [], "deletedFiles": [], "supportedTools": [],
        "tokenCount": {"inputTokens": 0, "outputTokens": 0},
        "attachedFileCodeChunksMetadataOnly": [], "consoleLogs": [], "uiElementPicked": [],
        "isRefunded": False, "knowledgeItems": [], "documentationSelections": [],
        "externalLinks": [], "projectLayouts": [], "unifiedMode": 2,
        "capabilityContexts": [], "todos": [], "createdAt": created_at,
        "mcpDescriptors": [], "workspaceUris": [], "conversationState": "~",
        "richText": json.dumps({
            "type": "doc",
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]
        }),
        "text": text,
        "context": {
            "composers": [], "selectedCommits": [], "selectedPullRequests": [],
            "selectedImages": [], "selectedDocuments": [], "selectedVideos": [],
            "folderSelections": [], "fileSelections": [], "terminalFiles": [],
            "selections": [], "terminalSelections": [], "selectedDocs": [],
            "externalLinks": [], "cursorRules": [], "cursorCommands": [],
            "gitPRDiffSelections": [], "subagentSelections": [], "browserSelections": [],
            "extraContext": [],
            "mentions": {
                "composers": {}, "selectedCommits": {}, "selectedPullRequests": {},
                "gitDiff": [], "gitDiffFromBranchToMain": [], "selectedImages": {},
                "selectedDocuments": {}, "selectedVideos": {}, "folderSelections": {},
                "fileSelections": {}, "terminalFiles": {}, "selections": {},
                "terminalSelections": {}, "selectedDocs": {}, "externalLinks": {},
                "diffHistory": [], "cursorRules": {}, "cursorCommands": {},
                "uiElementSelections": [], "consoleLogs": [], "ideEditorsState": [],
                "gitPRDiffSelections": {}, "subagentSelections": {}, "browserSelections": {}
            }
        },
        "modelInfo": {"modelName": "default"},
        "isPlanExecution": False,
        "checkpointId": checkpoint_id
    }
    return bubble, checkpoint_id


def make_assistant_bubble(bubble_id, text, created_at,
                          thinking=None, thinking_duration=0, turn_duration=0):
    bubble = {
        "_v": 3, "type": 2, "bubbleId": bubble_id,
        "approximateLintErrors": [], "lints": [], "codebaseContextChunks": [],
        "commits": [], "pullRequests": [], "attachedCodeChunks": [],
        "assistantSuggestedDiffs": [], "gitDiffs": [], "interpreterResults": [],
        "images": [], "attachedFolders": [], "attachedFoldersNew": [],
        "userResponsesToSuggestedCodeBlocks": [], "suggestedCodeBlocks": [],
        "diffsForCompressingFiles": [], "relevantFiles": [], "toolResults": [],
        "notepads": [], "capabilities": [], "multiFileLinterErrors": [],
        "diffHistories": [], "recentLocationsHistory": [], "recentlyViewedFiles": [],
        "isAgentic": False, "fileDiffTrajectories": [],
        "existedSubsequentTerminalCommand": False, "existedPreviousTerminalCommand": False,
        "docsReferences": [], "webReferences": [], "aiWebSearchResults": [],
        "requestId": "", "attachedFoldersListDirResults": [],
        "humanChanges": [], "attachedHumanChanges": False,
        "summarizedComposers": [], "cursorRules": [], "cursorCommands": [],
        "cursorCommandsExplicitlySet": False, "pastChats": [], "pastChatsExplicitlySet": False,
        "contextPieces": [], "editTrailContexts": [], "allThinkingBlocks": [],
        "diffsSinceLastApply": [], "deletedFiles": [], "supportedTools": [],
        "tokenCount": {"inputTokens": 0, "outputTokens": 0},
        "attachedFileCodeChunksMetadataOnly": [], "consoleLogs": [], "uiElementPicked": [],
        "isRefunded": False, "knowledgeItems": [], "documentationSelections": [],
        "externalLinks": [], "projectLayouts": [], "unifiedMode": 2,
        "capabilityContexts": [], "todos": [], "createdAt": created_at,
        "mcpDescriptors": [], "workspaceUris": [], "conversationState": "~",
        "codeBlocks": [], "text": text,
    }
    if thinking is not None:
        bubble["capabilityType"] = 30
        bubble["thinkingStyle"] = 1
        bubble["thinking"] = {"text": thinking, "signature": ""}
        bubble["thinkingDurationMs"] = thinking_duration
    if turn_duration:
        bubble["turnDurationMs"] = turn_duration
    return bubble


def load_json_kv(conn, key):
    """读取 cursorDiskKV 的某个 key，返回 (存在?, 解析后的对象 或 '__INVALID__')"""
    row = conn.execute("SELECT value FROM cursorDiskKV WHERE key=?", (key,)).fetchone()
    if not row:
        return False, None
    val = row[0]
    if isinstance(val, bytes):
        val = val.decode('utf-8')
    try:
        return True, json.loads(val)
    except json.JSONDecodeError:
        return True, '__INVALID__'


# ─────────────────────────────────────────────
# 主流程
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='恢复 session 内被删除的部分 bubble')
    parser.add_argument('--db', required=True, help='globalStorage/state.vscdb 路径')
    parser.add_argument('--composer-id', required=True, help='会话的 composerId')
    parser.add_argument('--jsonl', required=True, help='agent-transcripts 下的 jsonl 文件')
    parser.add_argument('--dry-run', action='store_true', help='只检查缺失项，不写入数据库')
    args = parser.parse_args()

    db_path = Path(os.path.expanduser(args.db))
    jsonl_path = Path(os.path.expanduser(args.jsonl))
    composer_id = args.composer_id

    if not db_path.exists():
        print(f'❌ db 不存在: {db_path}'); return
    if not jsonl_path.exists():
        print(f'❌ jsonl 不存在: {jsonl_path}'); return

    conn = sqlite3.connect(str(db_path))

    # ── 检查 composerData ──
    exists, cd = load_json_kv(conn, f"composerData:{composer_id}")
    if not exists:
        print('❌ composerData 不存在。该 session 可能被完全删除，请改用 restore_full_session.py')
        conn.close(); return
    if cd == '__INVALID__':
        print('❌ composerData 存在但 JSON 解析失败（格式损坏）。')
        print('   建议用 restore_full_session.py 重建，或手动修复 composerData 的 JSON。')
        conn.close(); return

    headers = cd.get('fullConversationHeadersOnly', [])
    renderable = [h for h in headers if h.get('grouping', {}).get('isRenderable')]
    print(f'composerData 共 {len(headers)} 个 header（可渲染 {len(renderable)} 个）')

    # ── 找出缺失的 bubble ──
    missing = []
    for h in renderable:
        bid = h['bubbleId']
        row = conn.execute(
            "SELECT 1 FROM cursorDiskKV WHERE key=?",
            (f"bubbleId:{composer_id}:{bid}",)
        ).fetchone()
        if not row:
            missing.append(bid)

    if not missing:
        print('✅ 所有 bubble 都已存在，无需恢复')
        conn.close(); return

    missing_set = set(missing)
    print(f'缺失 {len(missing)} 个 bubble: {[b[:8] for b in missing]}')

    # ── 加载 jsonl ──
    records = load_jsonl(jsonl_path)
    print(f'jsonl 共 {len(records)} 条消息')

    # ── 按 role 顺序对齐 header 与 jsonl record ──
    # 分别为 user / assistant 建立有序队列，按出现顺序逐个配对，
    # 避免单一游标在空 text 时错位。
    user_texts = [extract_text(r.get('message', {}).get('content', []))
                  for r in records if r.get('role') == 'user']
    asst_texts = [extract_text(r.get('message', {}).get('content', []))
                  for r in records if r.get('role') == 'assistant']

    plan = []  # [(bid, role, text, header)]
    ui = ai = 0
    for h in renderable:
        btype = h['type']
        if btype == 1:
            text = user_texts[ui] if ui < len(user_texts) else ''
            ui += 1
            plan.append((h['bubbleId'], 'user', text, h))
        else:
            text = asst_texts[ai] if ai < len(asst_texts) else ''
            ai += 1
            plan.append((h['bubbleId'], 'assistant', text, h))

    # ── dry-run：仅打印将要恢复的内容 ──
    if args.dry_run:
        print('\n[dry-run] 将恢复以下缺失 bubble：')
        for bid, role, text, h in plan:
            if bid in missing_set:
                print(f'  [{role:9}] {bid[:8]}  text={repr(text[:50])}')
        print('\n[dry-run] 未写入任何数据。去掉 --dry-run 即可实际执行。')
        conn.close(); return

    # ── 备份（带时间戳，避免覆盖之前的好备份）──
    ts_tag = time.strftime('%Y%m%d-%H%M%S')
    bak = db_path.with_name(db_path.name + f'.bak-{ts_tag}')
    shutil.copy2(db_path, bak)
    print(f'✓ 已备份: {bak}')

    # ── 读取现有 row_heights（补全用）──
    rh_exists, row_heights = load_json_kv(conn, f"composerVirtualRowHeights:{composer_id}")
    if not rh_exists or row_heights == '__INVALID__' or not isinstance(row_heights, dict):
        row_heights = {}

    restored = 0
    for bid, role, text, h in plan:
        if bid not in missing_set:
            continue

        if role == 'user':
            bubble, checkpoint_id = make_user_bubble(bid, text, h.get('createdAt', ''))
            conn.execute(
                "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
                (f"checkpointId:{composer_id}:{checkpoint_id}",
                 json.dumps(make_checkpoint(), ensure_ascii=False))
            )
            # 补行高（832 / 416）
            row_heights[f"border-box-v1:832:msg-{bid}@human|{bid}"] = 46
            row_heights[f"border-box-v1:416:msg-{bid}@human|{bid}"] = 55
        else:
            grouping = h.get('grouping', {})
            has_thinking = grouping.get('hasThinking', False)
            thinking_duration = grouping.get('thinkingDurationMs', 0)
            turn_duration = grouping.get('turnDurationMs', 0)
            # jsonl 不含 thinking 文本，缺失时给占位（仅当 header 标记 hasThinking）
            thinking_text = '（thinking 内容已丢失）' if has_thinking else None
            bubble = make_assistant_bubble(
                bid, text, h.get('createdAt', ''),
                thinking=thinking_text,
                thinking_duration=thinking_duration,
                turn_duration=turn_duration
            )
            row_heights[f"border-box-v1:832:msg-{bid}@ai-bubble|{bid}"] = 100
            row_heights[f"border-box-v1:416:msg-{bid}@ai-bubble|{bid}"] = 125

        conn.execute(
            "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
            (f"bubbleId:{composer_id}:{bid}", json.dumps(bubble, ensure_ascii=False))
        )
        print(f'  ✓ [{role:9}] {bid[:8]}  text={repr(text[:50])}')
        restored += 1

    # ── 写回补全后的 row_heights ──
    conn.execute(
        "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
        (f"composerVirtualRowHeights:{composer_id}",
         json.dumps(row_heights, ensure_ascii=False))
    )

    conn.commit()
    conn.close()
    print(f'\n✅ 完成！恢复了 {restored} 个缺失 bubble')
    print('完全退出 Cursor（Cmd+Q）再重开')


if __name__ == '__main__':
    main()
