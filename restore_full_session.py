#!/usr/bin/env python3
"""
恢复被完全删除的 Cursor session
更新 globalStorage/state.vscdb：
  - cursorDiskKV 表：composerData、bubbleId、checkpointId、composerVirtualRowHeights
  - ItemTable 表：composer.composerHeaders（isArchived=false）

用法：
  python3 restore_full_session.py \\
    --global-db ~/Library/Application\\ Support/Cursor/User/globalStorage/state.vscdb \\
    --jsonl ~/.cursor/projects/<project>/agent-transcripts/<composerId>.jsonl \\
    --workspace-id 09d7c863c46369e984e38db84be89bf3 \\
    --workspace-path /Users/xlxxcc/Downloads/stock \\
    --title "会话标题（可选）"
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


def make_workspace_uri(workspace_id, workspace_path):
    return {
        "id": workspace_id,
        "uri": {
            "$mid": 1,
            "fsPath": workspace_path,
            "external": f"file://{workspace_path}",
            "path": workspace_path,
            "scheme": "file"
        }
    }


# ─────────────────────────────────────────────
# Bubble 构造
# ─────────────────────────────────────────────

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


def make_assistant_bubble(bubble_id, text, created_at, turn_duration=0):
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
    if turn_duration:
        bubble["turnDurationMs"] = turn_duration
    return bubble


# ─────────────────────────────────────────────
# composerData 构造
# ─────────────────────────────────────────────

def make_composer_data(composer_id, headers, workspace_uri, title, subtitle,
                       created_at_ms, now_ms, latest_uuid):
    return {
        "_v": 16,
        "composerId": composer_id,
        "richText": "{\"type\":\"doc\",\"content\":[{\"type\":\"paragraph\"}]}",
        "hasLoaded": True,
        "text": "",
        "fullConversationHeadersOnly": headers,
        "conversationMap": {},
        "status": "completed",
        "context": {
            "composers": [], "selectedCommits": [], "selectedPullRequests": [],
            "selectedImages": [], "selectedDocuments": [], "selectedVideos": [],
            "folderSelections": [], "fileSelections": [], "selections": [],
            "terminalSelections": [], "selectedDocs": [], "externalLinks": [],
            "cursorRules": [], "cursorCommands": [], "gitPRDiffSelections": [],
            "subagentSelections": [], "browserSelections": [], "extraContext": [],
            "mentions": {
                "composers": {}, "selectedCommits": {}, "selectedPullRequests": {},
                "gitDiff": [], "gitDiffFromBranchToMain": [], "selectedImages": {},
                "folderSelections": {}, "fileSelections": {}, "terminalFiles": {},
                "selections": {}, "terminalSelections": {}, "selectedDocs": {},
                "externalLinks": {}, "diffHistory": [], "cursorRules": {},
                "cursorCommands": {}, "uiElementSelections": [], "consoleLogs": [],
                "ideEditorsState": [], "gitPRDiffSelections": {}, "subagentSelections": {},
                "browserSelections": {}
            }
        },
        "generatingBubbleIds": [], "isReadingLongFile": False,
        "codeBlockData": {}, "originalFileStates": {},
        "newlyCreatedFiles": [], "newlyCreatedFolders": [],
        "lastUpdatedAt": now_ms,
        "conversationCheckpointLastUpdatedAt": now_ms,
        "createdAt": created_at_ms,
        "hasChangedContext": True, "activeTabsShouldBeReactive": True,
        "capabilities": [
            {"type": 15, "data": {"bubbleDataMap": "{}"}},
            {"type": 19, "data": {}}, {"type": 33, "data": {}},
            {"type": 32, "data": {}}, {"type": 23, "data": {}},
            {"type": 16, "data": {}}, {"type": 24, "data": {}},
            {"type": 21, "data": {}}
        ],
        "name": title,
        "isFileListExpanded": False, "canvasPillCollapsed": False,
        "browserChipManuallyDisabled": False, "browserChipManuallyEnabled": False,
        "unifiedMode": "agent", "forceMode": "edit", "usageData": {},
        "contextUsagePercent": 0,
        "promptTokenBreakdown": {"totalUsedTokens": 0, "maxTokens": 200000, "categories": []},
        "promptContextUsageTree": {"schemaVersion": 1, "nodes": []},
        "allAttachedFileCodeChunksUris": [],
        "modelConfig": {"modelName": "default", "maxMode": False,
                        "selectedModels": [{"modelId": "default", "parameters": []}]},
        "subComposerIds": [], "subagentComposerIds": [],
        "capabilityContexts": [], "todos": [],
        "isQueueExpanded": True, "hasUnreadMessages": False, "gitHubPromptDismissed": False,
        "totalLinesAdded": 0, "totalLinesRemoved": 0,
        "addedFiles": 0, "removedFiles": 0, "isDraft": False,
        "isCreatingWorktree": False, "isApplyingWorktree": False,
        "isUndoingWorktree": False, "applied": False, "pendingCreateWorktree": False,
        "worktreeStartedReadOnly": False, "isBestOfNSubcomposer": False,
        "isBestOfNParent": False, "isSpec": False, "isProject": False,
        "isSpecSubagentDone": False, "isContinuationInProgress": False,
        "stopHookLoopCount": 0, "trackedGitRepos": [],
        "isNAL": True, "agentBackend": "cursor-agent",
        "planModeSuggestionUsed": False, "debugModeSuggestionUsed": False,
        "conversationState": "~",
        "speculativeSummarizationEncryptionKey": "",
        "blobEncryptionKey": "",
        "queueItems": [],
        "latestChatGenerationUUID": latest_uuid,
        "isAgentic": True,
        "subtitle": subtitle,
        "filesChangedCount": 0,
        "workspaceIdentifier": workspace_uri,
        "applyAgentBackendTypeRestrictions": False,
        "restrictAgentModeSwitching": False
    }


# ─────────────────────────────────────────────
# 构造完整 head（用于 composer.composerHeaders）
# ─────────────────────────────────────────────

def make_full_head(composer_id, workspace_uri, title, subtitle, created_at_ms, now_ms):
    return {
        "type": "head",
        "composerId": composer_id,
        "name": title,
        "subtitle": subtitle,
        "lastUpdatedAt": now_ms,
        "conversationCheckpointLastUpdatedAt": now_ms,
        "createdAt": created_at_ms,
        "unifiedMode": "agent",
        "forceMode": "edit",
        "hasUnreadMessages": False,
        "contextUsagePercent": 0,
        "totalLinesAdded": 0,
        "totalLinesRemoved": 0,
        "filesChangedCount": 0,
        "hasBlockingPendingActions": False,
        "hasPendingPlan": False,
        "isArchived": False,          # ← 关键
        "isDraft": False,
        "isWorktree": False,
        "worktreeStartedReadOnly": False,
        "isSpec": False,
        "isProject": False,
        "isBestOfNSubcomposer": False,
        "numSubComposers": 0,
        "referencedPlans": [],
        "trackedGitRepos": [],
        "workspaceIdentifier": workspace_uri,
        "agentLocation": {            # ← 必须有
            "type": "local",
            "environment": workspace_uri,
            "status": "active"
        },
        "agentLocationHistory": [     # ← 必须有
            {
                "id": str(uuid.uuid4()),
                "timestamp": created_at_ms,
                "destination": {"type": "local"},
                "location": {
                    "type": "local",
                    "environment": workspace_uri,
                    "status": "active"
                },
                "reason": "created"
            }
        ]
    }


# ─────────────────────────────────────────────
# 更新 composer.composerHeaders（写 globalStorage 的 ItemTable 表）
# ─────────────────────────────────────────────

def update_composer_headers(global_conn, composer_id,
                             workspace_uri, title, subtitle, created_at_ms, now_ms):
    """更新 globalStorage 的 ItemTable 表里的 composer.composerHeaders"""
    new_head = make_full_head(composer_id, workspace_uri, title, subtitle, created_at_ms, now_ms)

    # 确保 ItemTable 表存在
    global_conn.execute("CREATE TABLE IF NOT EXISTS ItemTable (key TEXT PRIMARY KEY, value TEXT)")

    row = global_conn.execute(
        "SELECT value FROM ItemTable WHERE key='composer.composerHeaders'"
    ).fetchone()
    if row:
        val = row[0]
        if isinstance(val, bytes): val = val.decode('utf-8')
        data = json.loads(val)
    else:
        data = {"allComposers": []}

    data['allComposers'] = [h for h in data['allComposers']
                            if h.get('composerId') != composer_id]
    data['allComposers'].insert(0, new_head)

    global_conn.execute(
        "INSERT OR REPLACE INTO ItemTable (key, value) VALUES (?, ?)",
        ('composer.composerHeaders', json.dumps(data, ensure_ascii=False))
    )
    print('  ✓ globalStorage ItemTable composer.composerHeaders 已更新（isArchived=false）')
def main():
    parser = argparse.ArgumentParser(description='恢复被完全删除的 Cursor session')
    parser.add_argument('--global-db', required=True,
                        help='globalStorage/state.vscdb 路径')
    parser.add_argument('--jsonl', required=True,
                        help='agent-transcripts 下的 jsonl 文件')
    parser.add_argument('--workspace-id', required=True,
                        help='workspaceStorage 的 hash id')
    parser.add_argument('--workspace-path', required=True,
                        help='项目绝对路径，如 /Users/xxx/Downloads/stock')
    parser.add_argument('--title', default='',
                        help='会话标题（可选，默认用 jsonl 文件名）')
    args = parser.parse_args()

    global_db = Path(os.path.expanduser(args.global_db))
    jsonl_path = Path(os.path.expanduser(args.jsonl))

    for p, name in [(global_db, 'global-db'), (jsonl_path, 'jsonl')]:
        if not p.exists():
            print(f'❌ {name} 不存在: {p}'); return

    # 备份（带时间戳，避免覆盖之前的好备份）
    ts_tag = time.strftime('%Y%m%d-%H%M%S')
    bak = global_db.with_name(global_db.name + f'.bak-{ts_tag}')
    shutil.copy2(global_db, bak)
    print(f'✓ 已备份: {bak}')

    # 从文件名提取 composerId
    stem = jsonl_path.stem
    uuid_pat = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    matches = re.findall(uuid_pat, stem)
    composer_id = matches[-1] if matches else str(uuid.uuid5(uuid.NAMESPACE_DNS, stem))
    print(f'composerId: {composer_id}')

    records = load_jsonl(jsonl_path)
    print(f'共 {len(records)} 条消息')

    workspace_uri = make_workspace_uri(args.workspace_id, args.workspace_path)

    global_conn = sqlite3.connect(str(global_db))

    now_ms = int(time.time() * 1000)
    created_at_ms = now_ms - len(records) * 5000
    latest_uuid = str(uuid.uuid4())

    headers = []
    row_heights = {}
    subtitle = ''
    restored = 0

    for i, rec in enumerate(records):
        role = rec.get('role')
        content = rec.get('message', {}).get('content', [])
        text = extract_text(content)
        bubble_id = str(uuid.uuid4())
        ts_ms = created_at_ms + i * 5000
        ts_iso = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(ts_ms / 1000))

        if role == 'user':
            bubble, checkpoint_id = make_user_bubble(bubble_id, text, ts_iso, latest_uuid)
            headers.append({
                "bubbleId": bubble_id, "type": 1,
                "grouping": {
                    "isRenderable": True,
                    "hasText": bool(text),
                    "isShortPlainText": len(text) < 100
                },
                "contentHeightHint": 41,
                "createdAt": ts_iso
            })
            global_conn.execute(
                "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
                (f"checkpointId:{composer_id}:{checkpoint_id}",
                 json.dumps(make_checkpoint(), ensure_ascii=False))
            )
            row_heights[f"border-box-v1:832:msg-{bubble_id}@human|{bubble_id}"] = 46
            row_heights[f"border-box-v1:416:msg-{bubble_id}@human|{bubble_id}"] = 55
        else:
            bubble = make_assistant_bubble(bubble_id, text, ts_iso, turn_duration=5000)
            headers.append({
                "bubbleId": bubble_id, "type": 2,
                "grouping": {
                    "isRenderable": True,
                    "hasText": bool(text),
                    "turnDurationMs": 5000,
                    "isKeptFinalAiVisibleOutsideWorkedForGroup": True
                },
                "contentHeightHint": 41,
                "createdAt": ts_iso
            })
            row_heights[f"border-box-v1:832:msg-{bubble_id}@ai-bubble|{bubble_id}"] = 100
            row_heights[f"border-box-v1:416:msg-{bubble_id}@ai-bubble|{bubble_id}"] = 125
            if not subtitle and text:
                subtitle = text[:60]

        global_conn.execute(
            "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
            (f"bubbleId:{composer_id}:{bubble_id}",
             json.dumps(bubble, ensure_ascii=False))
        )
        print(f'  ✓ [{role}] {bubble_id[:8]} text={repr(text[:40])}')
        restored += 1

    title = args.title or stem[:60]

    # composerData → globalStorage cursorDiskKV
    cd = make_composer_data(composer_id, headers, workspace_uri, title, subtitle,
                            created_at_ms, now_ms, latest_uuid)
    global_conn.execute(
        "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
        (f"composerData:{composer_id}", json.dumps(cd, ensure_ascii=False))
    )
    print('  ✓ composerData 写入完成')

    # 补充 synthetic 行（agent-loop-phase 和 simulated-thinking），对齐真实布局
    row_heights["border-box-v1:832:synthetic:agent-loop-phase@agent-loop-phase|"] = 6
    row_heights["border-box-v1:832:synthetic:simulated-thinking@simulated-thinking|"] = 27
    row_heights["border-box-v1:416:synthetic:agent-loop-phase@agent-loop-phase|"] = 6
    row_heights["border-box-v1:416:synthetic:simulated-thinking@simulated-thinking|"] = 27

    # composerVirtualRowHeights → globalStorage cursorDiskKV
    global_conn.execute(
        "INSERT OR REPLACE INTO cursorDiskKV (key, value) VALUES (?, ?)",
        (f"composerVirtualRowHeights:{composer_id}",
         json.dumps(row_heights, ensure_ascii=False))
    )
    print('  ✓ composerVirtualRowHeights 写入完成')

    # composer.composerHeaders → 同时更新 global + workspace
    update_composer_headers(global_conn, composer_id,
                             workspace_uri, title, subtitle, created_at_ms, now_ms)

    global_conn.commit()
    global_conn.close()

    print(f'\n✅ 完成！共恢复 {restored} 条消息')
    print('完全退出 Cursor（Cmd+Q）再重开')


if __name__ == '__main__':
    main()
