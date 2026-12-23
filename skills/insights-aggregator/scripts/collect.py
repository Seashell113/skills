#!/usr/bin/env python3
"""collect.py — 扫描 Claude Code / Codex / Antigravity 本地会话，计算统一 SessionMeta 并缓存。

确定性计算层（不调用任何 LLM）：
  1. 适配器解析各工具原生 JSONL → 统一事件流（user / assistant_text / tool_use / tool_result / interrupt / tokens）
  2. compute_meta() 在统一事件流上计算 SessionMeta（与 Claude Code /insights 源码逻辑对齐）
  3. 为待提取 facet 的会话生成格式化 transcript，输出 pending_facets.json 供 LLM 层消费

用法:
  python3 collect.py [--home ~/.agent-insights] [--days 30] [--max-load 200]
                     [--max-facets 50] [--claude-dir ~/.claude] [--codex-dir ~/.codex] [--agy-dir ~/.gemini]

窗口语义:
  - --since / --as-of 定义 (since, as_of]；--days 默认 30，0 表示不设起点。
  - SessionMeta、transcript 和 facet 共用活动窗口，缓存按窗口与来源状态失效。
  - 根会话统计需至少一次窗口内用户输入；facet 单独要求至少 2 次输入和 1 分钟，
    新→旧最多 --max-facets 条，不向窗口外回填。
  - 已缓存 facet 的会话若消息数显著增长（resume 续写 ≥5 条），会重新入队提取。

输出（写入 --home 目录）:
  cache/meta/{agent}/{session_id}.json     SessionMeta 缓存（按源文件 mtime 失效）
  cache/facets/{agent}/{session_id}.json   facet 缓存（由 LLM 层写入，本脚本只读）
  transcripts/{agent}/{session_id}.txt     待提取 facet 的格式化 transcript
  work/pending_facets.json                 待提取清单
  work/collect-summary.json                本次采集摘要（同时打印到 stdout）
"""

import argparse
import difflib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from review_evidence import index_session, index_valid
from agy import agy_scan, agy_parse
from codex_visible import ROLLOUT, combine_parts, group_rollouts, user_text, visible_events
from codex_segments import fork_parent_source, load_snapshot_sources, read_owned_codex_stream


SCHEMA_VERSION = 17
# Only Codex message filtering changed. Keep the other hosts' caches valid.
SCHEMA_BY_AGENT = {"codex": SCHEMA_VERSION, "antigravity": 16, "claude-code": 16}
INTERRUPT_MARKER = "[Request interrupted by user"
# Claude Code 把 /command 的本地执行记录也写成 user 消息，不是人类输入
CLAUDE_NOISE_RE = re.compile(
    r"^\s*<(command-name|command-message|command-args|local-command-stdout|"
    r"local-command-caveat|system-reminder)\b|^\s*Caveat: [Tt]he messages below")
TRANSCRIPT_CAP = 120_000  # 字符；超过则头 80k + 尾 40k 截断（divergence：源码用 LLM 分块摘要）
TRANSCRIPT_HEAD = 80_000
TRANSCRIPT_TAIL = 40_000

EXTENSION_TO_LANGUAGE = {
    ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".jsx": "JavaScript",
    ".py": "Python", ".rb": "Ruby", ".go": "Go", ".rs": "Rust", ".java": "Java",
    ".md": "Markdown", ".json": "JSON", ".yaml": "YAML", ".yml": "YAML",
    ".sh": "Shell", ".css": "CSS", ".html": "HTML",
}

# 跨工具归一化：工具名 → 行为类别，用于跨工具对比
CLAUDE_TOOL_CATEGORY = {
    "Bash": "shell", "BashOutput": "shell", "KillShell": "shell",
    "Read": "read", "Edit": "edit", "Write": "edit", "MultiEdit": "edit", "NotebookEdit": "edit",
    "Grep": "search", "Glob": "search", "LS": "search",
    "WebSearch": "web", "WebFetch": "web",
    "Task": "agent", "Agent": "agent", "Workflow": "agent",
    "TodoWrite": "plan", "TaskCreate": "plan", "TaskUpdate": "plan", "ExitPlanMode": "plan",
    "Skill": "skill",
}
ORCHESTRATION_TOOLS = {"functions.exec", "exec", "functions__exec", "functions_exec"}
CODEX_TOOL_CATEGORY = {
    **{name: "orchestration" for name in ORCHESTRATION_TOOLS},
    "exec_command": "shell", "shell": "shell", "local_shell": "shell",
    "write_stdin": "shell", "read_thread_terminal": "shell",
    "apply_patch": "edit", "view_image": "read",
    "web_search": "web", "update_plan": "plan",
    "spawn_agent": "agent", "wait_agent": "agent", "close_agent": "agent",
    "click": "browser", "navigate_page": "browser", "take_screenshot": "browser",
    "take_snapshot": "browser", "list_pages": "browser", "new_page": "browser",
    "evaluate_script": "browser", "list_console_messages": "browser",
    "list_network_requests": "browser", "type_text": "browser", "press_key": "browser",
    "resize_page": "browser", "set_value": "browser", "js": "browser",
}

ERROR_RULES = [  # (子串列表, 分类) — 与源码一致，顺序敏感
    (["exit code"], "Command Failed"),
    (["rejected", "doesn't want"], "User Rejected"),
    (["string to replace not found", "no changes"], "Edit Failed"),
    (["modified since read"], "File Changed"),
    (["exceeds maximum", "too large"], "File Too Large"),
    (["file not found", "does not exist"], "File Not Found"),
]


def tool_metric_coverage(wrapped_calls):
    """Top-level records cannot establish what happened inside orchestration code."""
    return {
        "tool_counts": "top_level_records",
        "tool_category_counts": "top_level_records",
        "git_commits": "direct_calls_only",
        "git_pushes": "direct_calls_only",
        "lines_added": "direct_calls_only",
        "lines_removed": "direct_calls_only",
        "files_modified": "direct_calls_only",
        "languages": "direct_calls_only",
        "tool_errors": "direct_results_only",
        "tool_error_categories": "direct_results_only",
        "uses_task_agent": "direct_calls_only",
        "uses_mcp": "direct_calls_only",
        "uses_web_search": "direct_calls_only",
        "uses_web_fetch": "direct_calls_only",
        "nested_tool_calls": "not_parsed",
        "has_unparsed_wrapped_calls": wrapped_calls > 0,
        "note": "提交、补丁行数、语言和工具错误仅识别直接记录；编排内嵌套调用未解析，不能代表完整工具活动。",
    }


def classify_error(text):
    low = (text or "").lower()
    for needles, cat in ERROR_RULES:
        if any(n in low for n in needles):
            return cat
    return "Other"


def lang_of(path):
    _, ext = os.path.splitext(path or "")
    return EXTENSION_TO_LANGUAGE.get(ext.lower())


def parse_ts(s):
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except ValueError:
        return None


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def display_timezone_info(name=None, at=None):
    """Date/hour presentation timezone; event inclusion remains UTC-based."""
    name = name or "local"
    try:
        zone = ZoneInfo(name) if name != "local" else None
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown --timezone: {name}") from exc
    local = (at or datetime.now(timezone.utc)).astimezone(zone)
    return {"name": name, "label": local.tzname(), "utc_offset": local.strftime("%z")}


def analysis_window(days=30, since=None, as_of=None):
    """Canonical event window: exclusive since, inclusive as_of; naive ISO means UTC."""
    end = parse_ts(as_of) if as_of else datetime.now(timezone.utc)
    if end is None:
        raise ValueError("--as-of must be an ISO 8601 timestamp")
    if days < 0:
        raise ValueError("--days must be non-negative")
    start = parse_ts(since) if since else (end - timedelta(days=days) if days else None)
    if since and start is None:
        raise ValueError("--since must be an ISO 8601 timestamp")
    if start is not None and start >= end:
        raise ValueError("--since must be earlier than --as-of")
    return {"since": iso(start) if start else None, "as_of": iso(end)}


def project_window(session, window):
    """Project all metrics/transcripts together, never infer activity from creation time."""
    start, end = parse_ts(window["since"]), parse_ts(window["as_of"])
    events = [event for event in session.events if event.get("ts") is not None
              and (start is None or event["ts"] > start) and event["ts"] <= end]
    timestamps = [event["ts"] for event in events]
    projected = ParsedSession(session.agent, session.session_id, session.project_path, events,
                              min(timestamps) if timestamps else end,
                              max(timestamps) if timestamps else end,
                              # Native summary can describe out-of-window work.
                              summary=None, source=session.source, thread_source=session.thread_source,
                              source_audit=session.source_audit)
    return projected


def facet_matches_window(facet, meta):
    stamp = facet.get("_analysis_window")
    if stamp is not None:
        return stamp == meta.get("analysis_window")
    # Legacy lifecycle facets are safe only if the entire parsed history is in scope.
    return bool(meta.get("window_covers_session", not meta.get("analysis_window")))


# ============================================================================
# 统一事件流: 每个事件 {kind, ts(datetime|None), ...}
#   user: text         assistant_text: text       tool_use: tool, input(dict)
#   tool_result: is_error, error_text             interrupt: -
#   tokens: tokens_in, tokens_out
# ============================================================================

class ParsedSession:
    def __init__(self, agent, session_id, project_path, events, start, end,
                 summary=None, source=None, thread_source=None, source_audit=None):
        self.agent = agent
        self.session_id = session_id
        self.project_path = project_path
        self.events = events
        self.start = start
        self.end = end
        self.summary = summary
        self.source = source  # codex: vscode / Codex Desktop / cli
        self.thread_source = thread_source  # codex: user / subagent / None(旧版本无此字段)
        self.source_audit = source_audit or {}


# ---------------------------- Claude Code 适配器 ----------------------------

def claude_scan(claude_dir):
    projects = os.path.join(claude_dir, "projects")
    out = []
    if not os.path.isdir(projects):
        return out
    for d in os.listdir(projects):
        pdir = os.path.join(projects, d)
        if not os.path.isdir(pdir):
            continue
        for f in os.listdir(pdir):
            if f.endswith(".jsonl"):
                p = os.path.join(pdir, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                out.append({"agent": "claude-code", "session_id": f[:-6],
                            "path": p, "mtime": st.st_mtime, "size": st.st_size})
    return out


def _claude_best_branch(entries):
    """分支去重：从 leaf 回溯 parentUuid 链，保留人类消息最多的分支（平手取时长更长），与源码一致。"""
    by_uuid, referenced = {}, set()
    for e in entries:
        u = e.get("uuid")
        if u:
            by_uuid[u] = e
        if e.get("parentUuid"):
            referenced.add(e["parentUuid"])
    leaves = [e for e in entries if e.get("uuid") and e["uuid"] not in referenced]
    if not leaves:
        return entries

    def chain_of(leaf):
        chain, cur, seen = [], leaf, set()
        while cur is not None:
            u = cur.get("uuid")
            if u in seen:
                break
            seen.add(u)
            chain.append(cur)
            cur = by_uuid.get(cur.get("parentUuid"))
        chain.reverse()
        return chain

    def is_human(e):
        if e.get("type") != "user" or not isinstance(e.get("message"), dict):
            return False
        c = e["message"].get("content")
        if isinstance(c, str) and c.strip():
            return True
        if isinstance(c, list):
            return any(isinstance(b, dict) and b.get("type") == "text" for b in c)
        return False

    def span(ch):
        ts = [parse_ts(e.get("timestamp")) for e in ch]
        ts = [t for t in ts if t]
        return (max(ts) - min(ts)).total_seconds() if len(ts) >= 2 else 0

    best, best_key = None, None
    for leaf in leaves:
        ch = chain_of(leaf)
        key = (sum(1 for e in ch if is_human(e)), span(ch))
        if best is None or key > best_key:
            best, best_key = ch, key
    return best


def claude_parse(path, session_id):
    entries, summary = [], None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = o.get("type")
            if t == "summary":
                summary = o.get("summary") or summary
            elif t in ("user", "assistant", "system"):
                entries.append(o)
    if not entries:
        return None

    # 元会话过滤：facet 提取自身的 API 调用也会被记成会话，需排除（与源码一致）
    seen_user = 0
    for e in entries:
        if e.get("type") == "user" and isinstance(e.get("message"), dict):
            c = e["message"].get("content")
            if isinstance(c, str):
                if "RESPOND WITH ONLY A VALID JSON OBJECT" in c or "record_facets" in c:
                    return None
            seen_user += 1
            if seen_user >= 5:
                break

    chain = _claude_best_branch(entries)
    project_path = next((e.get("cwd") for e in chain if e.get("cwd")), "")
    events = []
    for e in chain:
        ts = parse_ts(e.get("timestamp"))
        msg = e.get("message")
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if e.get("type") == "assistant":
            usage = msg.get("usage") or {}
            if usage.get("input_tokens") or usage.get("output_tokens"):
                events.append({"kind": "tokens", "ts": ts,
                               "tokens_in": usage.get("input_tokens") or 0,
                               "tokens_out": usage.get("output_tokens") or 0})
            # 模型与深思信号：实际响应的模型（接国产模型时记录的是真实模型名）
            model = msg.get("model")
            has_thinking = isinstance(content, list) and any(
                isinstance(b, dict) and b.get("type") == "thinking" for b in content)
            if model and model != "<synthetic>":
                events.append({"kind": "turn", "ts": ts, "model": model,
                               "effort": None, "thinking": has_thinking})
            if isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text"):
                        events.append({"kind": "assistant_text", "ts": ts, "text": b["text"]})
                    elif b.get("type") == "tool_use" and b.get("name"):
                        events.append({"kind": "tool_use", "ts": ts, "tool": b["name"],
                                       "input": b.get("input") if isinstance(b.get("input"), dict) else {}})
        elif e.get("type") == "user":
            texts = []
            if isinstance(content, str) and content.strip():
                texts.append(content)
            elif isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text"):
                        texts.append(b["text"])
                    elif b.get("type") == "tool_result":
                        rc = b.get("content")
                        rc_text = rc if isinstance(rc, str) else json.dumps(rc, ensure_ascii=False)[:500] if rc else ""
                        events.append({"kind": "tool_result", "ts": ts,
                                       "is_error": bool(b.get("is_error")),
                                       "error_text": rc_text if b.get("is_error") else ""})
            for txt in texts:
                if INTERRUPT_MARKER in txt:
                    events.append({"kind": "interrupt", "ts": ts})
                if CLAUDE_NOISE_RE.match(txt):
                    continue  # /command 本地记录、注入提醒：不算人类消息
                events.append({"kind": "user", "ts": ts, "text": txt})

    tss = [ev["ts"] for ev in events if ev["ts"]]
    if not tss:
        return None
    return ParsedSession("claude-code", session_id, project_path, events,
                         min(tss), max(tss), summary=summary)


# ------------------------------- Codex 适配器 -------------------------------

EXIT_CODE_RE = re.compile(r"exited with code (\d+)")
PATCH_FILE_RE = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+)$", re.MULTILINE)
# 这些命令退出码 1 是预期语义（无匹配/有差异），不算工具失败
BENIGN_EXIT1_RE = re.compile(r"^\s*(rg|grep|egrep|fgrep|diff|cmp|test|\[)\b")


def codex_scan(codex_dir, snapshot_manifest=None, recovery_map=None):
    if snapshot_manifest:
        return load_snapshot_sources(snapshot_manifest, recovery_map)
    if recovery_map:
        raise ValueError("--codex-recovery-map requires --codex-snapshot-manifest")

    out = []
    for directory in ("sessions", "archived_sessions"):
        root = os.path.join(codex_dir, directory)
        if not os.path.isdir(root):
            continue
        for dirpath, _dirnames, filenames in os.walk(root):
            for filename in filenames:
                match = ROLLOUT.search(filename)
                if not match:
                    continue
                path = os.path.join(dirpath, filename)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                out.append({"agent": "codex", "session_id": match.group(1),
                            "path": path, "mtime": st.st_mtime,
                            "mtime_ns": st.st_mtime_ns, "size": st.st_size,
                            "byte_length": st.st_size})
    return group_rollouts(out)


def _codex_patch_stats(patch_text, events, ts):
    """解析 apply_patch 的 patch 文本 → 文件/语言/增删行，折算为统一 tool_use 事件的 input。"""
    files = [m.group(2).strip() for m in PATCH_FILE_RE.finditer(patch_text or "")]
    added = removed = 0
    for line in (patch_text or "").splitlines():
        if line.startswith("+") and not line.startswith("+++") and not line.startswith("*** "):
            added += 1
        elif line.startswith("-") and not line.startswith("---") and not line.startswith("*** "):
            removed += 1
    events.append({"kind": "tool_use", "ts": ts, "tool": "apply_patch",
                   "input": {"_files": files, "_added": added, "_removed": removed}})


def _deduplicate_codex_users(events):
    """Pair legacy/completed representations, never collapse same-source repeats."""
    result, identities, representations = [], set(), {}
    for event in events:
        if event["kind"] != "user":
            result.append(event)
            continue
        source = event.pop("_representation")
        turn_id, native_id = event.get("turn_id"), event.get("native_id")
        identity = (turn_id, native_id)
        if native_id and identity in identities:
            continue
        if native_id:
            identities.add(identity)
        # Without a native turn, text is not sufficient evidence to pair records.
        key = (turn_id, event["text"]) if turn_id else None
        matches = representations.get(key, []) if key else []
        match = next((entry for entry in matches
                      if source not in entry["sources"]
                      and (not native_id or not entry["event"].get("native_id")
                           or native_id == entry["event"]["native_id"])), None)
        if match:
            match["sources"].add(source)
            if native_id:
                match["event"]["native_id"] = native_id
            continue
        result.append(event)
        if key:
            representations.setdefault(key, []).append({"event": event, "sources": {source}})
    return result


def codex_parse(path, session_id, byte_limit=None, expected_sha256=None, lineage_sources=None, recovery_source=None):
    events, project_path, source = [], "", None
    start, thread_source = None, None
    call_cmds = {}  # call_id → 命令字符串，用于报错豁免判断
    current_turn_id = None
    previous_usage = None
    owned = read_owned_codex_stream(
        path,
        session_id,
        byte_limit=byte_limit,
        expected_sha256=expected_sha256,
        lineage_sources=lineage_sources,
        recovery_source=recovery_source,
    )
    first_start = None
    if owned.audit.get("lineage", {}).get("forked_from_id"):
        # Some forks start with a parent cancellation carrying a turn_id of its own.
        # Preserve legacy streams without a later local start or with earlier owned context.
        first_start = next((r.line_number for r in owned.records if r.row.get("type") == "event_msg"
                            and (r.row.get("payload") or {}).get("type") == "task_started"), None)
        if first_start and any(r.line_number < first_start and (
                r.row.get("type") == "turn_context" or
                (r.row.get("payload") or {}).get("type") in ("user_message", "item_completed"))
                               for r in owned.records):
            first_start = None
    for record in owned.records:
        baseline = owned.audit.get("token_baselines", {}).get(str(record.line_number))
        if baseline:
            previous_usage = baseline
        o = record.row
        t, p = o.get("type"), o.get("payload") or {}
        ts = parse_ts(o.get("timestamp"))
        if t == "session_meta":
            # 只会收到物理会话自己的 segment；导入的父会话历史已在上层排除。
            project_path = project_path or p.get("cwd") or ""
            source = source or ("exec" if p.get("source") == "exec" else p.get("originator") or p.get("source"))
            thread_source = thread_source or p.get("thread_source")
            start = start or ts
        elif t == "turn_context":
            current_turn_id = p.get("turn_id") or current_turn_id
            project_path = project_path or p.get("cwd") or ""
            # 模型与推理强度配置。一个 native turn 可能重复写入相同 turn_context，
            # 计数在 compute_meta 中按 turn_id 去重。
            if p.get("model") or p.get("effort"):
                events.append({"kind": "turn", "ts": ts, "model": p.get("model"),
                               "effort": p.get("effort"), "thinking": None,
                               "turn_id": current_turn_id})
        elif t == "event_msg":
            pt = p.get("type")
            if (pt == "item_completed" and p.get("thread_id")
                    and p["thread_id"] != session_id):
                continue  # Explicit foreign ownership must not change this session's turn.
            current_turn_id = p.get("turn_id") or current_turn_id
            if pt == "user_message":
                txt = p.get("message") or ""
                txt = user_text(txt)
                if txt:
                    events.append({"kind": "user", "ts": ts, "text": txt, "line": record.line_number,
                                   "turn_id": current_turn_id,
                                   "native_id": p.get("id"), "_representation": "legacy"})
            elif pt == "item_completed":
                item = p.get("item") or {}
                if isinstance(item, dict) and item.get("type") == "UserMessage":
                    content = item.get("content") or []
                    if not isinstance(content, list):
                        continue
                    txt = "\n".join(block["text"] for block in content
                                    if isinstance(block, dict) and block.get("type") == "text"
                                    and isinstance(block.get("text"), str))
                    txt = user_text(txt)
                    if txt:
                        events.append({"kind": "user", "ts": ts, "text": txt, "line": record.line_number,
                                       "turn_id": current_turn_id,
                                       "native_id": item.get("id") or item.get("client_id"),
                                       "_representation": "completed"})
                elif isinstance(item, dict) and item.get("type") == "AgentMessage":
                    txt = "\n".join(b["text"] for b in item.get("content") or []
                                    if isinstance(b, dict) and b.get("type") in ("Text", "text")
                                    and isinstance(b.get("text"), str))
                    if txt.strip():
                        events.append({"kind": "assistant_text", "ts": ts, "text": txt,
                                       "turn_id": current_turn_id, "line": record.line_number,
                                       "native_id": item.get("id"), "_completed": True,
                                       "phase": item.get("phase")})
            elif pt == "token_count":
                info = p.get("info") or {}
                last = info.get("last_token_usage") or {}
                total = info.get("total_token_usage") or {}
                usage = None
                if total and previous_usage is not None:
                    # Cumulative counters can replay unchanged snapshots. Subtract the
                    # preceding owned snapshot, including snapshots before --since.
                    delta = {key: (total.get(key) or 0) - (previous_usage.get(key) or 0)
                             for key in ("input_tokens", "cached_input_tokens", "output_tokens")}
                    if all(value >= 0 for value in delta.values()):
                        usage = delta
                elif last:
                    usage = last
                previous_usage = total or None
                if usage is not None:
                    tin = max(0, (usage.get("input_tokens") or 0) - (usage.get("cached_input_tokens") or 0))
                    events.append({"kind": "tokens", "ts": ts, "tokens_in": tin,
                                   "tokens_out": usage.get("output_tokens") or 0,
                                   "turn_id": current_turn_id})
                elif info:
                    # No reliable baseline: do not charge a lifecycle cumulative total
                    # to the first window record. Report the missing measurement.
                    events.append({"kind": "tokens_missing", "ts": ts,
                                   "turn_id": current_turn_id})
            elif pt == "turn_aborted" and p.get("reason") == "interrupted":
                if first_start and record.line_number < first_start:
                    owned.audit.setdefault("orphan_interrupt_lines", []).append(record.line_number)
                    continue
                events.append({"kind": "interrupt", "ts": ts,
                               "turn_id": current_turn_id})
            elif pt == "web_search_end":
                events.append({"kind": "tool_use", "ts": ts, "tool": "web_search",
                               "input": {}, "turn_id": current_turn_id,
                               "call_id": p.get("call_id")})
        elif t == "response_item":
            pt = p.get("type")
            if pt == "message" and p.get("role") == "assistant":
                txt = " ".join(b.get("text", "") for b in p.get("content") or []
                               if isinstance(b, dict) and b.get("type") == "output_text")
                if txt.strip():
                    events.append({"kind": "assistant_text", "ts": ts, "text": txt, "line": record.line_number,
                                   "phase": p.get("phase"), "turn_id": current_turn_id,
                                   "native_id": p.get("id")})
            elif pt == "function_call":
                name = p.get("name") or "unknown"
                try:
                    args = json.loads(p.get("arguments") or "{}")
                    if not isinstance(args, dict):
                        args = {}
                except (json.JSONDecodeError, TypeError):
                    args = {}
                if name == "apply_patch":
                    _codex_patch_stats(args.get("input") or args.get("patch") or "", events, ts)
                    events[-1]["turn_id"] = current_turn_id
                    events[-1]["call_id"] = p.get("call_id")
                    events[-1]["native_id"] = p.get("id")
                else:
                    events.append({"kind": "tool_use", "ts": ts, "tool": name,
                                   "input": args, "turn_id": current_turn_id,
                                   "call_id": p.get("call_id"),
                                   "native_id": p.get("id")})
                cmd = args.get("cmd") or args.get("command") or ""
                if isinstance(cmd, list):
                    cmd = " ".join(str(x) for x in cmd)
                if cmd and p.get("call_id"):
                    call_cmds[p["call_id"]] = cmd
            elif pt == "custom_tool_call":
                name = p.get("name") or "unknown"
                if name == "apply_patch":
                    _codex_patch_stats(p.get("input") or "", events, ts)
                    events[-1]["turn_id"] = current_turn_id
                    events[-1]["call_id"] = p.get("call_id")
                    events[-1]["native_id"] = p.get("id")
                else:
                    events.append({"kind": "tool_use", "ts": ts, "tool": name,
                                   "input": {}, "turn_id": current_turn_id,
                                   "call_id": p.get("call_id"),
                                   "native_id": p.get("id")})
            elif pt in {"function_call_output", "custom_tool_call_output"}:
                out_text = p.get("output") or ""
                m = EXIT_CODE_RE.search(out_text if isinstance(out_text, str) else "")
                is_err = bool(m and m.group(1) != "0")
                # 豁免 rg/grep/diff/test 等退出码 1（无匹配/有差异是预期行为，非失败）。
                # Codex shell 带 pipefail：管道退出码可能来自首段（rg|head）或末段（ps|rg），两端都检查。
                if is_err and m.group(1) == "1":
                    segs = [x.strip() for x in call_cmds.get(p.get("call_id"), "").split("|")]
                    if BENIGN_EXIT1_RE.match(segs[0]) or BENIGN_EXIT1_RE.match(segs[-1]):
                        is_err = False
                events.append({"kind": "tool_result", "ts": ts, "is_error": is_err,
                               "error_text": ("exit code " + m.group(1) + " " + out_text[:300]) if is_err else "",
                               "turn_id": current_turn_id,
                               "call_id": p.get("call_id"),
                               "native_id": p.get("id")})
    events = _deduplicate_codex_users(visible_events(events))
    tss = [ev["ts"] for ev in events if ev["ts"]]
    if not tss:
        if start:
            return ParsedSession(
                "codex",
                session_id,
                project_path,
                events,
                start,
                start,
                source=source,
                thread_source=thread_source,
                source_audit=owned.audit,
            )
        return None
    return ParsedSession("codex", session_id, project_path, events,
                         start or min(tss), max(tss), source=source,
                         thread_source=thread_source, source_audit=owned.audit)


# ============================================================================
# SessionMeta 计算（与 /insights 源码 extractToolStats / logToSessionMeta 对齐）
# ============================================================================

def compute_meta(s: ParsedSession, source_info, display_timezone=None):
    tool_counts, languages, error_cats = {}, {}, {}
    category_counts = {}
    git_commits = git_pushes = tokens_in = tokens_out = 0
    interruptions = tool_errors = 0
    lines_added = lines_removed = 0
    files_modified = set()
    response_times, message_hours, user_ts, message_dates = [], [], [], []
    display_timezone = display_timezone or display_timezone_info(at=s.end)
    zone_name = display_timezone["name"]
    display_zone = ZoneInfo(zone_name) if zone_name != "local" else None
    uses = {"task_agent": False, "mcp": False, "web_search": False, "web_fetch": False}
    user_count = assistant_count = tool_wrapped_calls = 0
    models, efforts, agy_response_models = {}, {}, {}
    thinking_turns = thinking_total = 0
    auto_review_turns = 0
    seen_turn_ids = set()
    first_prompt = ""
    cat_map = CLAUDE_TOOL_CATEGORY if s.agent == "claude-code" else CODEX_TOOL_CATEGORY
    last_assistant_ts = None

    for ev in s.events:
        k, ts = ev["kind"], ev["ts"]
        if k == "tokens":
            tokens_in += ev["tokens_in"]
            tokens_out += ev["tokens_out"]
        elif k == "assistant_text":
            assistant_count += 1
            if s.agent == "antigravity" and ev.get("model"):
                model = ev["model"]
                agy_response_models[model] = agy_response_models.get(model, 0) + 1
            if ts:
                last_assistant_ts = ts
        elif k == "tool_use":
            if ts:
                last_assistant_ts = ts
            name = ev["tool"]
            tool_counts[name] = tool_counts.get(name, 0) + 1
            if s.agent == "codex" and name in ORCHESTRATION_TOOLS:
                tool_wrapped_calls += 1
                category_counts["orchestration"] = category_counts.get("orchestration", 0) + 1
                # Do not infer shell/patch work from JavaScript strings or wrapper
                # arguments. The wrapper is the only directly observed tool here.
                continue
            cat = "mcp" if name.startswith("mcp__") else cat_map.get(name, "other")
            category_counts[cat] = category_counts.get(cat, 0) + 1
            if name in ("Task", "Agent", "spawn_agent"):
                uses["task_agent"] = True
            if name.startswith("mcp__"):
                uses["mcp"] = True
            if name in ("WebSearch", "web_search"):
                uses["web_search"] = True
            if name == "WebFetch":
                uses["web_fetch"] = True
            inp = ev.get("input") or {}
            fp = inp.get("file_path") or ""
            if fp:
                lg = lang_of(fp)
                if lg:
                    languages[lg] = languages.get(lg, 0) + 1
                if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    files_modified.add(fp)
            if name == "Edit":
                old = (inp.get("old_string") or "").splitlines()
                new = (inp.get("new_string") or "").splitlines()
                sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag in ("replace", "delete"):
                        lines_removed += i2 - i1
                    if tag in ("replace", "insert"):
                        lines_added += j2 - j1
            if name == "Write":
                c = inp.get("content") or ""
                if c:
                    lines_added += c.count("\n") + 1
            if name == "apply_patch":
                for f in inp.get("_files") or []:
                    files_modified.add(f)
                    lg = lang_of(f)
                    if lg:
                        languages[lg] = languages.get(lg, 0) + 1
                lines_added += inp.get("_added") or 0
                lines_removed += inp.get("_removed") or 0
            cmd = inp.get("command") or inp.get("cmd") or ""
            if isinstance(cmd, list):
                cmd = " ".join(str(x) for x in cmd)
            if "git commit" in cmd:
                git_commits += 1
            if "git push" in cmd:
                git_pushes += 1
        elif k == "tool_result":
            if ev.get("is_error"):
                tool_errors += 1
                cat = classify_error(ev.get("error_text"))
                error_cats[cat] = error_cats.get(cat, 0) + 1
        elif k == "interrupt":
            interruptions += 1
        elif k == "turn":
            # 实测同一 native turn_id 会重复出现相同的 turn_context；同一 native turn
            # 只保留一份模型/强度配置。没有 turn_id 的旧记录不能安全去重，仍按记录计。
            turn_id = ev.get("turn_id")
            if turn_id:
                if turn_id in seen_turn_ids:
                    continue
                seen_turn_ids.add(turn_id)
            if ev.get("model") == "codex-auto-review":
                # 自动评审通道：内部流量，不计入用户的模型/强度分布
                auto_review_turns += 1
            else:
                if ev.get("model"):
                    models[ev["model"]] = models.get(ev["model"], 0) + 1
                if ev.get("effort"):
                    efforts[ev["effort"]] = efforts.get(ev["effort"], 0) + 1
            if ev.get("thinking") is not None:
                thinking_total += 1
                if ev["thinking"]:
                    thinking_turns += 1
        elif k == "user":
            user_count += 1
            if not first_prompt:
                first_prompt = ev["text"].strip()[:200]
            if ts:
                local = ts.astimezone(display_zone)
                message_hours.append(local.hour)
                message_dates.append(local.date().isoformat())
                user_ts.append(iso(ts))
                if last_assistant_ts:
                    rt = (ts - last_assistant_ts).total_seconds()
                    if 2 < rt < 3600:
                        response_times.append(round(rt, 1))

    duration_min = round((s.end - s.start).total_seconds() / 60)
    # 内部会话判定：spawn_agent 的 worker/grader 子会话（thread_source=subagent），
    # 或纯自动评审会话（只有 auto-review 轮次、无用户主模型轮次）。
    # 这些不是用户发起的交互，计入统计会污染会话数/模型分布/并行检测。
    is_internal = (getattr(s, "thread_source", None) in {"subagent", "guardian_review"}
                   or (s.agent == "codex" and s.source == "exec")
                   or (s.agent == "antigravity" and s.source == "cli")
                   or (auto_review_turns > 0 and not models))
    # 活跃时长：事件间隔求和，单段 gap 封顶 15 分钟。跨天/跨周 resume 的会话
    # 用首尾跨度会严重虚高（一个会话挂一周 = 168h），聚合统计应使用本值。
    all_ts = sorted(ev["ts"] for ev in s.events if ev["ts"])
    active_sec = sum(min((b - a).total_seconds(), 900)
                     for a, b in zip(all_ts, all_ts[1:]))
    active_min = round(active_sec / 60)
    return {
        "schema_version": SCHEMA_BY_AGENT[s.agent],
        "agent": s.agent,
        "session_id": s.session_id,
        "source": s.source,
        "thread_source": getattr(s, "thread_source", None),
        "is_internal": is_internal,
        "auto_review_turns": auto_review_turns,
        "project_path": s.project_path,
        "start_time": iso(s.start),
        "end_time": iso(s.end),
        "duration_minutes": duration_min,
        "active_minutes": active_min,
        "user_message_count": user_count,
        "assistant_message_count": assistant_count,
        "tool_counts": tool_counts,
        "tool_category_counts": category_counts,
        "tool_wrapped_calls": tool_wrapped_calls,
        "metric_coverage": tool_metric_coverage(tool_wrapped_calls),
        "languages": languages,
        "git_commits": git_commits,
        "git_pushes": git_pushes,
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "token_usage_missing_events": sum(ev["kind"] == "tokens_missing" for ev in s.events),
        "first_prompt": first_prompt,
        "summary": s.summary,
        "user_interruptions": interruptions,
        "user_response_times": response_times,
        "tool_errors": tool_errors,
        "tool_error_categories": error_cats,
        "uses_task_agent": uses["task_agent"],
        "uses_mcp": uses["mcp"],
        "uses_web_search": uses["web_search"],
        "uses_web_fetch": uses["web_fetch"],
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "files_modified": len(files_modified),
        "message_hours": message_hours,
        "message_dates": message_dates,
        "display_timezone": display_timezone,
        "user_message_timestamps": user_ts,
        "agy_response_models": agy_response_models,
        "models": models,                    # Claude assistant 消息 / Codex 去重 native turn 配置记录
        "reasoning_effort": efforts,         # 仅 Codex：按 turn_id 去重的 native turn 配置记录
        "thinking_turns": thinking_turns,    # 仅 Claude：含 thinking 块的轮次
        "thinking_total": thinking_total,
        "src_mtime": source_info.get("mtime"),
        "src_mtime_ns": source_info.get("mtime_ns"),
        "src_size": source_info.get("size"),
        "src_sha256": s.source_audit.get("sha256") or source_info.get("sha256"),
        "continuations": source_info.get("continuations"),
        "source_expected_sha256": source_info.get("sha256"),
        "source_snapshot_id": source_info.get("source_snapshot_id"),
        "source_recovery": source_info.get("recovery_source"),
        "source_audit": s.source_audit,
    }


def format_transcript(s: ParsedSession, meta):
    lines = [
        f"Agent: {s.agent}",
        f"Session: {s.session_id}",
        f"Date: {meta['start_time']}",
        f"Project: {meta['project_path']}",
        f"Duration: {meta['duration_minutes']} min",
        "",
    ]
    for ev in s.events:
        if ev["kind"] in ("user", "assistant_text"):
            user = ev["kind"] == "user"
            label, limit = ("User", 500) if user else ("Assistant", 300)
            anchor = f" L{ev['line']}" if ev.get("line") else ""
            if meta.get("continuations") and ev.get("file"):
                anchor = " " + ev["file"] + anchor
            if ev.get("interaction"):
                anchor += " " + ev["interaction"]
            cut = " […truncated]" if len(ev["text"]) > limit else ""
            lines.append(f"[{label}]: {ev['text'][:limit]}{cut} ({iso(ev['ts'])}{anchor})")
        elif ev["kind"] == "tool_use":
            lines.append(f"[Tool: {ev['tool']}]")
        elif ev["kind"] == "interrupt":
            lines.append("[User interrupted the agent]")
    text = "\n".join(lines)
    if len(text) > TRANSCRIPT_CAP:
        text = (text[:TRANSCRIPT_HEAD]
                + "\n\n[... middle of long session truncated ...]\n\n"
                + text[-TRANSCRIPT_TAIL:])
    return text


# ============================================================================
# 主流程
# ============================================================================

def parse_source(info, lineage_sources):
    if info["agent"] == "antigravity":
        return agy_parse(info, ParsedSession)
    if info["agent"] == "claude-code":
        return claude_parse(info["path"], info["session_id"])
    def parse_part(part):
        return codex_parse(part["path"], part["session_id"],
                           byte_limit=part.get("byte_length"), expected_sha256=part.get("sha256"),
                           lineage_sources=lineage_sources, recovery_source=part.get("recovery_source"))
    return combine_parts(info, parse_part)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=os.path.expanduser("~/.agent-insights"))
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude")))
    ap.add_argument("--codex-dir", default=os.path.expanduser("~/.codex"))
    ap.add_argument("--review-index", action="store_true", help="缓存窗口内可见对话全文，供按稿件或会话查证后续反馈")
    ap.add_argument("--agy-dir", help="另读 Antigravity 本地导出及索引的共同根，如 ~/.gemini")
    ap.add_argument("--days", type=int, default=30, help="活动窗口：最近 N 天（0=不限），--since 优先")
    ap.add_argument("--since", help="活动窗口起点 ISO 8601（开区间）")
    ap.add_argument("--as-of", help="活动窗口终点 ISO 8601（闭区间；默认当前 UTC）")
    ap.add_argument("--timezone", help="日期和小时显示时区，如 Asia/Shanghai；默认宿主本地时区")
    ap.add_argument("--max-load", type=int, default=200, help="单次最多解析的未缓存会话数")
    ap.add_argument("--max-facets", type=int, default=50, help="窗口内最多提取的 facet 数")
    ap.add_argument(
        "--codex-snapshot-manifest",
        help="使用冻结的 Codex rollout 清单（path/byte_length/sha256），而非实时扫描",
    )
    ap.add_argument("--codex-recovery-map", help="旧 JSONL 到压缩后继的认证恢复映射；不修改原 manifest")
    args = ap.parse_args()

    try:
        window = analysis_window(args.days, args.since, args.as_of)
        display_timezone = display_timezone_info(args.timezone, parse_ts(window["as_of"]))
    except ValueError as exc:
        ap.error(str(exc))

    os.umask(0o077)
    home = args.home
    for sub in ("cache/meta/claude-code", "cache/meta/codex",
                "cache/facets/claude-code", "cache/facets/codex",
                "transcripts/claude-code", "transcripts/codex", "work"):
        os.makedirs(os.path.join(home, sub), exist_ok=True)

    scanned = claude_scan(args.claude_dir) + codex_scan(
        args.codex_dir, args.codex_snapshot_manifest, args.codex_recovery_map
    )
    agy_diagnostics = None
    if args.agy_dir:
        for sub in ("cache/meta", "cache/facets", "transcripts"):
            os.makedirs(os.path.join(home, sub, "antigravity"), exist_ok=True)
        agy_sources, agy_diagnostics = agy_scan(os.path.expanduser(args.agy_dir))
        scanned.extend(agy_sources)
    scanned.sort(key=lambda x: -max([x["mtime"]] + [p["mtime_ns"] / 1e9 for p in x.get("continuations", [])]))
    lineage_sources = {item["session_id"]: item for item in scanned if item["agent"] == "codex"}

    metas = []
    loaded = skipped_cache = failed = 0
    window_start, window_end = parse_ts(window["since"]), parse_ts(window["as_of"])
    failure_details = []
    for info in scanned:
        meta_path = os.path.join(home, "cache/meta", info["agent"], info["session_id"] + ".json")
        cached = None
        if os.path.exists(meta_path):
            try:
                with open(meta_path, encoding="utf-8") as fh:
                    cached = json.load(fh)
                old_fork = (cached.get("source_audit") or {}).get("fork_history") or {}
                parent_source = fork_parent_source(lineage_sources.get(old_fork.get("parent_session_id")))
                if (cached.get("analysis_window") != window
                        or cached.get("display_timezone") != display_timezone
                        or cached.get("schema_version") != SCHEMA_BY_AGENT[info["agent"]]
                        or cached.get("src_mtime") != info["mtime"]
                        or cached.get("src_mtime_ns") != info.get("mtime_ns")
                        or cached.get("src_size") != info.get("size")
                        or cached.get("source_snapshot_id") != info.get("source_snapshot_id")
                        or cached.get("source_recovery") != info.get("recovery_source")
                        or cached.get("continuations") != info.get("continuations")
                        or old_fork.get("parent_source") != parent_source
                        or cached.get("source_expected_sha256") != info.get("sha256")):
                    cached = None  # 源文件有更新或 schema 升级 → 重算
            except (json.JSONDecodeError, OSError):
                cached = None
        if cached and args.review_index and cached.get("has_window_activity") and not cached.get("is_internal"):
            review_path = os.path.join(home, "cache/review", info["agent"], info["session_id"] + ".jsonl")
            if not index_valid(review_path, cached.get("review_sha256")):
                cached = None
        if cached:
            metas.append(cached)
            skipped_cache += 1
            continue
        if loaded >= args.max_load:
            continue
        loaded += 1
        try:
            s = parse_source(info, lineage_sources)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            s = None
            failure_details.append({
                "agent": info["agent"],
                "session_id": info["session_id"],
                "error": str(exc),
            })
        if s is None:
            if not any(
                detail["agent"] == info["agent"]
                and detail["session_id"] == info["session_id"]
                for detail in failure_details
            ):
                failure_details.append({
                    "agent": info["agent"],
                    "session_id": info["session_id"],
                    "error": "parser returned no timestamped owned session",
                })
            failed += 1
            continue
        source_start, source_end = iso(s.start), iso(s.end)
        covers_session = all((window_start is None or event["ts"] > window_start)
                             and event["ts"] <= window_end for event in s.events if event.get("ts"))
        s = project_window(s, window)
        meta = compute_meta(s, info, display_timezone)
        meta.update(analysis_window=window, source_start_time=source_start,
                    source_end_time=source_end, window_covers_session=covers_session,
                    has_window_activity=bool(s.events))
        if args.review_index and s.events and not meta["is_internal"]:
            index_session(os.path.join(home, "cache/review"), s, meta)
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.chmod(meta_path, 0o600)
        metas.append(meta)
        # Keep only one parsed session in memory; transcripts are reparsed on demand.
        del s

    # Statistics include every root with real in-window input; facet cost keeps
    # its independent substantive threshold.
    substantive = [m for m in metas if m["user_message_count"] >= 2 and m["duration_minutes"] >= 1
                   and not m.get("is_internal")]
    internal_count = sum(1 for m in metas if m.get("is_internal") and m.get("has_window_activity"))
    in_window = sorted(substantive, key=lambda m: m["start_time"], reverse=True)
    candidates = in_window[:args.max_facets]
    pending, cached_facets_in_window = [], 0
    for m in candidates:
        facet_path = os.path.join(home, "cache/facets", m["agent"], m["session_id"] + ".json")
        if os.path.exists(facet_path):
            stale = False
            try:
                with open(facet_path, encoding="utf-8") as fh:
                    facet = json.load(fh)
                    old_count = facet.get("_user_message_count")
                if not facet_matches_window(facet, m):
                    stale = True
                if m["agent"] in ("codex", "antigravity") and facet.get("_parser_schema_version") != m["schema_version"]:
                    stale = True  # Parser fixes can change transcript meaning without +5 messages.
                if m["agent"] == "antigravity" and (
                        not m.get("src_sha256") or facet.get("_source_sha256") != m["src_sha256"]):
                    stale = True  # Edits and changed parent context may keep the input count.
                elif (facet.get("_source_sha256") and m.get("src_sha256")
                        and facet.get("_source_sha256") != m["src_sha256"]):
                    stale = True  # Resumed or rewritten source digest changed since extraction.
                if old_count is not None and m["user_message_count"] - old_count >= 5:
                    stale = True  # resume 后大幅续写，语义结论可能已过期
            except (json.JSONDecodeError, OSError):
                stale = True
            if not stale:
                cached_facets_in_window += 1
                continue
        key = (m["agent"], m["session_id"])
        src = next((i for i in scanned if (i["agent"], i["session_id"]) == key), None)
        if not src:
            continue
        try:
            s = parse_source(src, lineage_sources)
        except (OSError, UnicodeDecodeError, ValueError):
            s = None
        if s is None:
            continue
        s = project_window(s, window)
        tpath = os.path.join(home, "transcripts", m["agent"], m["session_id"] + ".txt")
        with open(tpath, "w", encoding="utf-8") as fh:
            fh.write(format_transcript(s, m))
        os.chmod(tpath, 0o600)
        pending.append({"agent": m["agent"], "session_id": m["session_id"],
                        "transcript_path": tpath, "facet_path": facet_path,
                        "user_message_count": m["user_message_count"],
                        "parser_schema_version": m["schema_version"],
                        "source_sha256": m.get("src_sha256"),
                        "analysis_window": window,
                        "chars": os.path.getsize(tpath)})

    with open(os.path.join(home, "work/pending_facets.json"), "w", encoding="utf-8") as fh:
        json.dump(pending, fh, ensure_ascii=False, indent=1)

    by_agent = {}
    for m in metas:
        by_agent[m["agent"]] = by_agent.get(m["agent"], 0) + 1
    codex_audits = [
        m.get("source_audit") or {}
        for m in metas
        if m.get("agent") == "codex"
    ]
    results_with_call_id = sum(
        audit.get("results_with_call_id") or 0 for audit in codex_audits
    )
    linked_results = sum(
        audit.get("results_linked_to_owned_call") or 0 for audit in codex_audits
    )
    summary = {
        "home": home,
        "scanned_files": len(scanned),
        "metas_total": len(metas),
        # Binding to this collection prevents retained files from earlier manifests
        # or max-load skips leaking into an otherwise identical analysis window.
        "included_meta_keys": [[m["agent"], m["session_id"]] for m in metas],
        "metas_by_agent": by_agent,
        "review_index": {m["agent"] + "/" + m["session_id"]: m["review_sha256"]
                         for m in metas if m.get("review_sha256")} if args.review_index else None,
        "antigravity_scan": agy_diagnostics,
        "from_cache": skipped_cache,
        "parsed_now": loaded - failed,
        "parse_failed_or_meta": failed,
        "failure_details": failure_details,
        "codex_snapshot_id": next(
            (
                info.get("source_snapshot_id")
                for info in scanned
                if info.get("agent") == "codex" and info.get("source_snapshot_id")
            ),
            None,
        ),
        "codex_ownership": {
            "fork_lineage_unverified": [
                {"session_id": m["session_id"], "is_internal": m.get("is_internal"),
                 "user_message_count": m["user_message_count"],
                 "has_window_activity": m.get("has_window_activity"),
                 "status": m["source_audit"]["fork_history"]["status"]}
                for m in metas if m.get("agent") == "codex"
                and (m.get("source_audit") or {}).get("fork_history")
                and m["source_audit"]["fork_history"]["status"] != "native_anchored_exact_prefix"
            ],
            "files_with_imported_history": sum(
                bool(audit.get("imported_session_ids")) for audit in codex_audits
            ),
            "owner_leakage_lines": sum(
                audit.get("owner_leakage_lines") or 0 for audit in codex_audits
            ),
            "orphan_valid_lines": sum(
                audit.get("orphan_valid_lines") or 0 for audit in codex_audits
            ),
            "invalid_json_lines": sum(
                audit.get("invalid_json_lines") or 0 for audit in codex_audits
            ),
            "results_with_call_id": results_with_call_id,
            "results_linked_to_owned_call": linked_results,
            "result_call_link_rate": (
                round(linked_results / results_with_call_id, 6)
                if results_with_call_id
                else None
            ),
        },
        "facet_window_days": args.days if not args.since else None,
        "analysis_window": window,
        "display_timezone": display_timezone,
        "root_sessions_in_window": sum(not m.get("is_internal") and m["user_message_count"] >= 1 for m in metas),
        "internal_sessions_excluded": internal_count,
        "substantive_total": len(substantive),
        "substantive_in_window": len(in_window),
        "facet_candidates": len(candidates),
        "facets_already_cached": cached_facets_in_window,
        "pending_facets": len(pending),
        "pending_facets_file": os.path.join(home, "work/pending_facets.json"),
        "note_remaining_uncached": max(0, len(scanned) - skipped_cache - loaded),
    }
    with open(os.path.join(home, "work/collect-summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
