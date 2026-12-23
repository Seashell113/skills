"""Visible Codex text and physical continuations of a logical thread."""
import hashlib
import json
import os
import re

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
ROLLOUT = re.compile(rf"rollout-.*-({UUID})(?:_({UUID}))?\.jsonl(?:\.zst)?$")
WRAPPER = re.compile(r"^<(environment_context|user_instructions|permissions|turn_context|subagent_notification|turn_aborted|system_reminder|collaboration_mode|agent_message)\b", re.I)
HEARTBEAT_RUN_NOW = re.compile(
    r"automation_heartbeat_run_now|<automation_heartbeat_run_now(?:\s[^>]*)?/?>"
    r"(?:.*</automation_heartbeat_run_now>)?", re.I | re.S)


def _request(value):
    """UI snapshots can also occur *after* answer/annotation markup."""
    if "<in-app-browser-context" in value or "<appshot" in value:
        value = re.sub(r"<(in-app-browser-context|appshot)\b[^>]*>.*?</\1>", "", value, flags=re.S)
        if "<in-app-browser-context" in value or "<appshot" in value:
            return ""
        if ("# Applications mentioned by the user:" in value or "# In app browser:" in value):
            _, marker, request = value.partition("## My request:")
            if marker:
                return request.strip()
    return re.sub(r"^## My request:", "", value.strip()).strip()


def user_text(text):
    """Keep answers and annotations. Discard generated prompts and quoted UI state."""
    if not isinstance(text, str) or not text.strip():
        return ""
    value = text.strip()
    if WRAPPER.match(value) or re.match(r"^<heartbeat\b", value, re.I) or HEARTBEAT_RUN_NOW.fullmatch(value):
        return ""
    if re.match(r"^Automation(?: ID)?:", value, re.I) and re.search(r"(?m)^Automation ID:", value):
        return ""
    for tag, field in (("send_user_message_question_reply", "answer"),
                       ("response-annotations", "annotation")):
        start, end = f"<{tag}>", f"</{tag}>"
        if (value.startswith(start) if field == "answer" else start in value):
            body, close, extra = value.partition(start)[2].partition(end)
            if not close:
                return ""
            try:
                rows = json.loads(body)
            except ValueError:
                return ""
            if not isinstance(rows, list):
                return ""
            parts = [str(row[field]) for row in rows if isinstance(row, dict) and row.get(field)]
            parts.append(_request(extra))
            return "\n".join(parts).strip()
    if "<in-app-browser-context" in value or "<appshot" in value:
        return _request(value)
    return text


def visible_events(events):
    # Native display text wins over a raw response with the *same* ID.
    # A question or progress notification may only exist on the display channel.
    completed = {(e.get("turn_id"), e["native_id"]) for e in events
                 if e.get("_completed") and e.get("native_id")}
    calls = {e["call_id"]: e["tool"] for e in events if e["kind"] == "tool_use" and e.get("call_id")}
    for event in events:
        if event["kind"] == "assistant_text":
            if str(event.get("native_id")).startswith("call_"):
                event["native_phase"] = event.get("phase")
                event["phase"] = "interaction"
                event["interaction"] = calls.get(event["native_id"], "unknown")
            if not event.pop("_completed", False) and (event.get("turn_id"), event.get("native_id")) in completed:
                continue
            text = re.sub(r"<heartbeat>.*?</heartbeat>", "", event["text"], flags=re.S)
            text = re.sub(r"^::browser-complete\{[^\n]*\}$", "", text, flags=re.M).strip()
            if not text or HEARTBEAT_RUN_NOW.fullmatch(text):
                continue
            event["text"] = text
        yield event


def group_rollouts(scanned):
    """Resolve live/archive copies per physical fragment, then group continuations."""
    best = {}
    for info in scanned:
        match = ROLLOUT.search(os.path.basename(info["path"]))
        key = info["session_id"], match.group(2)
        if key not in best or info["mtime_ns"] > best[key]["mtime_ns"]:
            best[key] = info
    groups = {}
    for (sid, chunk), item in sorted(best.items(), key=lambda pair: (bool(pair[0][1]), os.path.basename(pair[1]["path"]))):
        if sid not in groups:
            groups[sid] = item
        else:
            groups[sid].setdefault("continuations", []).append(item)
    return list(groups.values())


def combine_parts(info, parse_part):
    """Read and authenticate each fragment independently. Never concatenate raw files."""
    parts = [info, *info.get("continuations", [])]
    sessions, audits, turns = [], [], set()
    for part in parts:
        if part.get("session_id") != info["session_id"]:
            raise ValueError("continuation session_id mismatch")
        parsed = parse_part(part)
        if parsed is None or not parsed.source_audit.get("identity_valid"):
            raise ValueError("unverified Codex fragment")
        native = {e["turn_id"] for e in parsed.events if e.get("turn_id") and e["kind"] == "turn"}
        if native & turns:
            raise ValueError("overlapping native turns in Codex fragments")
        turns.update(native)
        for event in parsed.events:
            if event.get("line"):
                event["file"] = os.path.basename(part["path"])
        sessions.append(parsed)
        audits.append(parsed.source_audit)
    session = sessions[0]
    if len(sessions) == 1:
        return session
    if len({s.thread_source for s in sessions}) > 1:
        raise ValueError("inconsistent Codex thread sources")
    session.events = sorted((e for s in sessions for e in s.events), key=lambda e: e["ts"] or session.start)
    session.start, session.end = min(s.start for s in sessions), max(s.end for s in sessions)
    audit = {"fragments": audits, "identity_valid": True, "lineage": audits[0]["lineage"],
             "imported_session_ids": sorted({i for a in audits for i in a["imported_session_ids"]}),
             "sha256": hashlib.sha256("".join(a["sha256"] for a in audits).encode()).hexdigest()}
    for key in ("invalid_json_lines", "orphan_valid_lines", "owner_leakage_lines",
                "results_with_call_id", "results_linked_to_owned_call"):
        audit[key] = sum(a[key] for a in audits)
    session.source_audit = audit
    return session
