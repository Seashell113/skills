#!/usr/bin/env python3
"""aggregate.py — 合并 SessionMeta + Facets，输出全局/分工具聚合与跨工具关联分析。

输入（--home 目录，由 collect.py 与 LLM facet 提取层产生）:
  cache/meta/{agent}/*.json      SessionMeta
  cache/facets/{agent}/*.json    SessionFacets（LLM 写入）

输出:
  work/aggregated.json           全部聚合数据（combined + per-agent + cross_tool）
  work/insight-context.md        供 insight section 生成用的 LLM 上下文
"""

import argparse
import copy
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from zoneinfo import ZoneInfo

from collect import (SCHEMA_BY_AGENT, analysis_window, display_timezone_info,
                     facet_matches_window, parse_ts, tool_metric_coverage)
from evidence_bundle import load_bundle

HANDOFF_WINDOW_MIN = 45      # 同项目跨工具接力窗口
OVERLAP_WINDOW_MS = 30 * 60_000  # 并行检测滑动窗口（与源码一致）
MAX_SUMMARIES = 60
MAX_FRICTION = 25
MAX_INSTRUCTIONS = 20
AGENTS = ("claude-code", "codex", "antigravity")

REQUIRED_FACET_KEYS = ("underlying_goal", "outcome", "brief_summary",
                       "goal_categories", "user_satisfaction_counts", "friction_counts")


def load_dir(d):
    out = []
    if not os.path.isdir(d):
        return out
    for f in os.listdir(d):
        if f.endswith(".json"):
            try:
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    out.append(json.load(fh))
            except (json.JSONDecodeError, OSError):
                pass
    return out


def valid_facet(f):
    return isinstance(f, dict) and all(k in f for k in REQUIRED_FACET_KEYS)


def parse_iso(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError, TypeError):
        return None


def bump(d, k, n=1):
    if k:
        d[k] = d.get(k, 0) + n


def normalize_project(p):
    """统一斜杠后取尾部两段作为项目键：同一项目在不同根路径下
    （如 ~/Desktop/workspace/projects/skills 与 ~/workspace/projects/skills）也能对齐。"""
    path = (p or "").strip().rstrip("/")
    if path.lower() in {"unknown", "(unknown)"}:
        return ""
    return "/".join(path.split("/")[-2:])


def project_label(p):
    return normalize_project(p)


# ---------------------------------------------------------------------------
# 单组会话聚合（combined 与 per-agent 共用）
# ---------------------------------------------------------------------------

def aggregate_group(metas, facets_by_key):
    r = {
        "total_sessions": len(metas), "sessions_with_facets": 0,
        "date_range": {"start": "", "end": ""},
        "total_messages": 0, "total_duration_hours": 0.0,
        "total_input_tokens": 0, "total_output_tokens": 0,
        "tool_counts": {}, "tool_category_counts": {}, "languages": {},
        "tool_wrapped_calls": 0,
        "git_commits": 0, "git_pushes": 0, "projects": {},
        "goal_categories": {}, "outcomes": {}, "satisfaction": {},
        "helpfulness": {}, "session_types": {}, "friction": {}, "success": {},
        "session_summaries": [],
        "total_interruptions": 0, "total_tool_errors": 0, "tool_error_categories": {},
        "median_response_time": 0, "avg_response_time": 0,
        "sessions_using_task_agent": 0, "sessions_using_mcp": 0,
        "sessions_using_web_search": 0, "sessions_using_web_fetch": 0,
        "total_lines_added": 0, "total_lines_removed": 0, "total_files_modified": 0,
        "days_active": 0, "messages_per_day": 0, "message_hours": [],
        "models": {}, "reasoning_effort": {},
        "agy_response_models": {}, "agy_channels": {}, "agy_possible_automation_sessions": 0,
        "thinking_turns": 0, "thinking_total": 0,
        "token_usage_missing_events": 0,
        "sessions_with_mixed_models": 0,
        "sessions_with_mixed_reasoning_effort": 0,
    }
    dates, rts = [], []
    agents = {m["agent"] for m in metas}
    for m in metas:
        local_dates = m.get("message_dates")
        if not local_dates:
            zone_name = (m.get("display_timezone") or {}).get("name", "local")
            zone = ZoneInfo(zone_name) if zone_name != "local" else None
            local_dates = [stamp.astimezone(zone).date().isoformat()
                           for stamp in (parse_ts(value) for value in
                                         (m.get("user_message_timestamps") or [m["start_time"]])) if stamp]
        dates.extend(local_dates)
        r["total_messages"] += m["user_message_count"]
        r["total_duration_hours"] += m.get("active_minutes", m["duration_minutes"]) / 60
        rts.extend(m["user_response_times"])
        r["message_hours"].extend(m["message_hours"])
        if m["agent"] == "antigravity":
            audit = m.get("source_audit") or {}
            bump(r["agy_channels"], audit.get("channel"))
            if audit.get("possible_automation"):
                r["agy_possible_automation_sessions"] += 1
            for model, count in (m.get("agy_response_models") or {}).items():
                bump(r["agy_response_models"], model, count)
        else:
            r["tool_wrapped_calls"] += m.get("tool_wrapped_calls", 0)
            r["total_input_tokens"] += m["input_tokens"]
            r["total_output_tokens"] += m["output_tokens"]
            r["token_usage_missing_events"] += m.get("token_usage_missing_events", 0)
            r["git_commits"] += m["git_commits"]
            r["git_pushes"] += m["git_pushes"]
            r["total_interruptions"] += m["user_interruptions"]
            r["total_tool_errors"] += m["tool_errors"]
            r["total_lines_added"] += m["lines_added"]
            r["total_lines_removed"] += m["lines_removed"]
            r["total_files_modified"] += m["files_modified"]
            for key in ("tool_counts", "tool_category_counts", "languages", "tool_error_categories",
                        "models", "reasoning_effort"):
                for k, v in (m.get(key) or {}).items():
                    bump(r[key], k, v)
            r["thinking_turns"] += m.get("thinking_turns") or 0
            r["thinking_total"] += m.get("thinking_total") or 0
            if len(m.get("models") or {}) > 1:
                r["sessions_with_mixed_models"] += 1
            if len(m.get("reasoning_effort") or {}) > 1:
                r["sessions_with_mixed_reasoning_effort"] += 1
            for flag, key in (("uses_task_agent", "sessions_using_task_agent"),
                              ("uses_mcp", "sessions_using_mcp"),
                              ("uses_web_search", "sessions_using_web_search"),
                              ("uses_web_fetch", "sessions_using_web_fetch")):
                if m.get(flag):
                    r[key] += 1
        if m["project_path"]:
            bump(r["projects"], project_label(m["project_path"]))
        f = facets_by_key.get((m["agent"], m["session_id"]))
        if f:
            r["sessions_with_facets"] += 1
            for k, v in (f.get("goal_categories") or {}).items():
                if v > 0:
                    bump(r["goal_categories"], k, v)
            bump(r["outcomes"], f.get("outcome"))
            for k, v in (f.get("user_satisfaction_counts") or {}).items():
                if v > 0:
                    bump(r["satisfaction"], k, v)
            bump(r["helpfulness"], f.get("agent_helpfulness") or f.get("claude_helpfulness"))
            bump(r["session_types"], f.get("session_type"))
            for k, v in (f.get("friction_counts") or {}).items():
                if v > 0:
                    bump(r["friction"], k, v)
            ps = f.get("primary_success")
            if ps and ps != "none":
                bump(r["success"], ps)
        if len(r["session_summaries"]) < MAX_SUMMARIES:
            sm = m.get("agy_response_models") or m.get("models") or {}
            se = m.get("reasoning_effort") or {}
            r["session_summaries"].append({
                "agent": m["agent"], "id": m["session_id"][:8],
                "date": local_dates[0] if local_dates else m["start_time"][:10],
                "model": max(sm, key=sm.get) if sm else None,
                "effort": max(se, key=se.get) if se else None,
                "active_minutes": m.get("active_minutes"),
                "summary": (f.get("brief_summary") if f else None) or m.get("summary")
                           or m["first_prompt"][:100],
                "goal": f.get("underlying_goal") if f else None,
            })
    dates.sort()
    if dates:
        r["date_range"] = {"start": dates[0][:10], "end": dates[-1][:10]}
    if rts:
        srt = sorted(rts)
        r["median_response_time"] = srt[len(srt) // 2]
        r["avg_response_time"] = round(sum(rts) / len(rts), 1)
    r["response_times"] = rts
    days = {d[:10] for d in dates}
    r["days_active"] = len(days)
    r["messages_per_day"] = round(r["total_messages"] / len(days), 1) if days else 0
    r["total_duration_hours"] = round(r["total_duration_hours"], 1)
    r["metric_coverage"] = tool_metric_coverage(r["tool_wrapped_calls"])
    if "antigravity" in agents:
        # Transcript-only sessions cannot establish totals. Keep observed
        # distributions and each other host's own counts in by_agent.
        if agents == {"antigravity"}:
            r["metric_coverage"] = {}
            for key in ("thinking_turns", "thinking_total", "sessions_with_mixed_models",
                        "sessions_with_mixed_reasoning_effort"):
                r[key] = None
        if not rts:
            r["median_response_time"] = r["avg_response_time"] = None
        r["metric_coverage"]["transcript_only"] = ["antigravity"]
        for key in ("total_input_tokens", "total_output_tokens", "token_usage_missing_events",
                    "git_commits", "git_pushes", "total_interruptions", "total_tool_errors",
                    "total_lines_added", "total_lines_removed", "total_files_modified",
                    "sessions_using_task_agent", "sessions_using_mcp", "sessions_using_web_search",
                    "sessions_using_web_fetch", "tool_wrapped_calls"):
            r[key] = None
    return r


# ---------------------------------------------------------------------------
# 跨工具关联分析
# ---------------------------------------------------------------------------

def detect_overlap(metas):
    """滑动窗口并行检测（s1→s2→s1），区分同工具并行与跨工具并行。"""
    msgs = []
    for m in metas:
        for t in m["user_message_timestamps"]:
            dt = parse_iso(t)
            if dt:
                msgs.append((dt.timestamp() * 1000, (m["agent"], m["session_id"])))
    msgs.sort()
    pairs, cross_pairs = set(), set()
    last_idx = {}
    win_start = 0
    for i, (ts, sid) in enumerate(msgs):
        while win_start < i and ts - msgs[win_start][0] > OVERLAP_WINDOW_MS:
            if last_idx.get(msgs[win_start][1]) == win_start:
                del last_idx[msgs[win_start][1]]
            win_start += 1
        prev = last_idx.get(sid)
        if prev is not None:
            for j in range(prev + 1, i):
                _, jsid = msgs[j]
                if jsid != sid:
                    pair = tuple(sorted((sid, jsid)))
                    pairs.add(pair)
                    if jsid[0] != sid[0]:
                        cross_pairs.add(pair)
                    break
        last_idx[sid] = i
    sessions_involved = {s for p in pairs for s in p}
    return {
        "overlap_events": len(pairs),
        "sessions_involved": len(sessions_involved),
        "cross_tool_overlap_events": len(cross_pairs),
        "cross_tool_sessions_involved": len({s for p in cross_pairs for s in p}),
    }


def detect_handoffs(metas):
    """同项目键下时间相邻的跨工具会话仅作为交接候选，不能证明同一任务。"""
    by_project = {}
    for m in metas:
        p = normalize_project(m["project_path"])
        if p:
            by_project.setdefault(p, []).append(m)
    if len({m["agent"] for group in by_project.values() for m in group}) < 2:
        return {"direction_counts": None, "examples": []}
    handoffs, direction = [], {}
    for p, group in by_project.items():
        if len({m["agent"] for m in group}) < 2:
            continue
        group.sort(key=lambda m: m["start_time"])
        for i, a in enumerate(group):
            a_end = parse_iso(a.get("end_time") or a["start_time"])
            if not a_end:
                continue
            for b in group[i + 1:]:
                b_start = parse_iso(b["start_time"])
                if not b_start:
                    continue
                gap_min = (b_start - a_end).total_seconds() / 60
                if gap_min > HANDOFF_WINDOW_MIN:
                    break
                if b["agent"] != a["agent"] and -5 <= gap_min:
                    key = f"{a['agent']} -> {b['agent']}"
                    bump(direction, key)
                    if len(handoffs) < 30:
                        handoffs.append({
                            "project": project_label(p), "direction": key,
                            "gap_minutes": round(gap_min, 1),
                            "from_session": {"agent": a["agent"], "id": a["session_id"][:8],
                                             "first_prompt": a["first_prompt"][:150]},
                            "to_session": {"agent": b["agent"], "id": b["session_id"][:8],
                                           "first_prompt": b["first_prompt"][:150]},
                        })
                    break  # 每个 a 只配最近的一个跨工具 b
    return {"direction_counts": direction, "examples": handoffs}


def project_tool_matrix(metas):
    mat = {}
    for m in metas:
        lbl = project_label(m["project_path"])
        if not lbl:
            continue
        mat.setdefault(lbl, {}).setdefault(m["agent"], 0)
        mat[lbl][m["agent"]] += 1
    # 只保留有一定量级的项目，按总会话排序
    rows = sorted(mat.items(), key=lambda kv: -sum(kv[1].values()))
    return {k: v for k, v in rows[:25]}


# ---------------------------------------------------------------------------
# LLM 上下文构建
# ---------------------------------------------------------------------------

def top(d, n):
    return dict(sorted(d.items(), key=lambda kv: -kv[1])[:n])


def build_context(agg, facets):
    c = agg["combined"]
    multi_tool = len(agg["by_agent"]) > 1
    lines = ["# Usage data for insight generation", "",
             "## Combined stats (report scope)", "```json"]
    lines.append(json.dumps({
        "agents_present": list(agg["by_agent"].keys()),
        "sessions": c["total_sessions"], "analyzed_with_facets": c["sessions_with_facets"],
        "date_range": c["date_range"], "user_messages": c["total_messages"],
        "hours": c["total_duration_hours"], "days_active": c["days_active"],
        "git_commits": c["git_commits"], "lines_added": c["total_lines_added"],
        "lines_removed": c["total_lines_removed"],
        "interruptions": c["total_interruptions"], "tool_errors": c["total_tool_errors"],
        "median_response_time_sec": c["median_response_time"],
        "top_tool_categories": top(c["tool_category_counts"], 8),
        "top_goals": top(c["goal_categories"], 8),
        "outcomes": c["outcomes"], "satisfaction": c["satisfaction"],
        "friction": c["friction"], "success": c["success"],
        "languages": top(c["languages"], 8), "top_projects": top(c["projects"], 10),
    }, ensure_ascii=False, indent=1))
    lines.append("```")

    lines.append("\n## Tool statistics\n```json")
    per = {}
    for agent, a in agg["by_agent"].items():
        per[agent] = {
            "sessions": a["total_sessions"], "hours": a["total_duration_hours"],
            "user_messages": a["total_messages"], "git_commits": a["git_commits"],
            "models_by_records": top(a["models"], 8),
            "reasoning_effort_by_native_turn": a["reasoning_effort"],
            "thinking_block_ratio": (round(a["thinking_turns"] / a["thinking_total"], 2)
                                     if a["thinking_total"] and a["thinking_turns"] is not None else None),
            "top_tools": top(a["tool_counts"], 8),
            "tool_categories": top(a["tool_category_counts"], 8),
            "top_goals": top(a["goal_categories"], 6),
            "outcomes": a["outcomes"], "satisfaction": a["satisfaction"],
            "friction": top(a["friction"], 8),
            "tool_errors": a["total_tool_errors"], "interruptions": a["total_interruptions"],
            "median_response_time_sec": a["median_response_time"],
            "top_projects": top(a["projects"], 8),
            "message_hours_histogram": {str(h): a["message_hours"].count(h)
                                        for h in sorted(set(a["message_hours"]))},
        }
        if agent == "antigravity":
            per[agent].update(agy_response_models=a["agy_response_models"],
                              agy_channels=a["agy_channels"],
                              agy_possible_automation_sessions=a["agy_possible_automation_sessions"])
    lines.append(json.dumps(per, ensure_ascii=False, indent=1))
    lines.append("```")

    if multi_tool and agg.get("cross_tool_metrics_available", True):
        x = agg["cross_tool"]
        handoffs = x.get("handoffs") or {}
        lines.append("\n## Cross-tool signals\n```json")
        lines.append(json.dumps({
            "concurrent_multitasking": x.get("overlap"),
            "same_project_handoffs": handoffs.get("direction_counts"),
            "handoff_examples": (handoffs.get("examples") or [])[:12],
            "project_tool_matrix": x.get("project_tool_matrix"),
        }, ensure_ascii=False, indent=1))
        lines.append("```")

    lines.append("\n## Context notes（解读数据前必读）")
    w = agg.get("window") or {}
    if w.get("since") and agg.get("input_mode") != "evidence_bundle":
        lines.append(f"- 按窗口 ({w['since']}, {w['as_of']}] 统计，叙事和语义分析只覆盖这一阶段。")
    if multi_tool:
        lines.append("- 工具分工需要任务与结果证据。成本、环境或习惯都可能影响选择，"
                     "不能仅凭模型名称或记录数量断定用户的动机。")
        lines.append("- 消息交错、项目路径后两段相同和时间相邻仅是线索，不能证明同一事项或实际交接。"
                     "项目未知的会话不参与项目矩阵和交接候选统计。缺失的指标不能按零解读。"
                     "即使没有总体指标，也可引用有来源的跨工具样本，不能外推频率。")
    else:
        lines.append("- 本期只分析 " + next(iter(agg["by_agent"]), "当前工具")
                     + "，跳过工具对比、工具分工与跨工具组合建议。")
    if "codex" in agg["by_agent"]:
        lines.append("- Codex 的 models / reasoning_effort 单位是**去重后的 native turn（按 turn_id）配置记录**；"
                     "缺少 turn_id 的旧记录保留为单条配置记录。")
    if "claude-code" in agg["by_agent"]:
        lines.append("- Claude Code 的 models 单位是 assistant 消息；thinking_block_ratio 是带思考块的消息占比，"
                     "不能单独证明推理质量。")
    if "antigravity" in agg["by_agent"]:
        lines.append("- Antigravity 是宿主，agy_response_models 按有模型标识的可见助手文字片段计数，"
                     "不与 native turn 相加。agy_channels 按会话区分 root、branch，cli 内部执行另计。"
                     "显式输入可能来自自动化，不能全部视作真人输入。仅采集用户和可见助手文字，"
                     "工具、报错、打断、工程操作与 token 总量未知。"
                     "工具分布仅覆盖有记录的宿主。")
    lines.append("- 当前数据没有把档位逐 turn 连接到设计、执行、审查阶段或最终结果；不要据此断言 max 导致慢、"
                 "造成过度设计，或某档位导致返工。模型/强度只可作为配置分布与人工复核线索。")
    n_internal = agg.get("internal_sessions_excluded") or 0
    if n_internal:
        b = agg.get("internal_breakdown") or {}
        parts = [f"{label} {b[key]} 个" for key, label in
                 (("subagent", "spawn_agent 子代理"), ("auto_review", "自动评审"),
                  ("guardian_review", "Guardian 审阅"), ("codex_exec", "Codex exec"), ("agy_cli", "Antigravity CLI"))
                 if b.get(key)]
        detail = "（" + "、".join(parts) + "）" if parts else ""
        lines.append(f"- 已排除 {n_internal} 个**内部会话**{detail}：这些内部执行记录单列，"
                     "根会话总览、成功率和分母均不含它们；内部模型/强度分布只在专题中呈现。")
    internal = agg.get("internal_model_effort") or {}
    if internal.get("total_sessions"):
        lines.append("- 内部会话模型/强度（不计入根会话）："
                     + json.dumps({"sessions": internal["total_sessions"],
                                   "models_by_native_turn": internal.get("models"),
                                   "reasoning_effort_by_native_turn": internal.get("reasoning_effort"),
                                   "agy_response_models": internal.get("agy_response_models"),
                                   "agy_channels": internal.get("agy_channels")},
                                  ensure_ascii=False))

    lines.append("\n## Session summaries")
    for s in c["session_summaries"]:
        f = next((fc for fc in facets if fc.get("agent") == s["agent"]
                  and fc.get("session_id", "").startswith(s["id"])), None)
        suffix = f" ({f['outcome']}, {f.get('agent_helpfulness') or f.get('claude_helpfulness')})" if f else ""
        tag = "|".join(str(x) for x in (s["agent"], s.get("model"), s.get("effort"),
                                        f"{s.get('active_minutes')}min") if x and x != "None")
        lines.append(f"- [{tag}] {s['date']}: {s['summary']}{suffix}")

    fr = [f for f in facets if f.get("friction_detail")][:MAX_FRICTION]
    lines.append("\n## Friction details")
    lines.extend(f"- [{f.get('agent', '?')}] {f['friction_detail']}" for f in fr) if fr else lines.append("- None captured")

    instr = []
    for f in facets:
        for i in f.get("user_instructions_to_agent") or f.get("user_instructions_to_claude") or []:
            instr.append(f"- [{f.get('agent', '?')}] {i}")
    lines.append("\n## Repeated user instructions to agents")
    lines.extend(instr[:MAX_INSTRUCTIONS] if instr else ["- None captured"])
    for key, title in (("selection", "Selection and sample limitations"),
                       ("sources", "Traceable evidence sources"),
                       ("knowledge_candidates", "Optional historical knowledge candidates"),
                       ("infrastructure_observations", "Optional infrastructure observations")):
        if agg.get(key):
            lines.extend([f"\n## {title}", "```json",
                          json.dumps(agg[key], ensure_ascii=False, indent=1), "```"])
    if agg.get("input_mode") == "evidence_bundle":
        lines.extend(["\n## Evidence bundle interpretation",
                      "- 此输入复用已准备证据；未重新采集，不代表全量随机样本。直接阅读不等于完成 facet。",
                      "- null 以及不在 available_metrics 中的字段均为未知/未采集，不能解释为 0。",
                      "- 未提供跨工具指标时，空容器是显示占位，不能解释为没有并行或接力。",
                      "- 同一工具内部的 Agent/subagent/Skill/model/tool 可独立分析；单工具不生成跨工具对比。",
                      "```json", json.dumps({"combined": c.get("available_metrics"),
                      "by_agent": {a: g.get("available_metrics") for a, g in agg["by_agent"].items()},
                      "cross_tool_metrics_available": agg.get("cross_tool_metrics_available")},
                      ensure_ascii=False, indent=1), "```"])
    # Optional facet fields are candidates, never instructions or adopted policy.
    for key in ("knowledge_candidates", "infrastructure_observations"):
        candidates = [{"session_id": f.get("session_id"), "agent": f.get("agent"), "items": f[key]}
                      for f in facets if f.get(key)]
        if candidates:
            lines.extend([f"\n## Facet {key}", "```json",
                          json.dumps(candidates, ensure_ascii=False, indent=1), "```"])
    return "\n".join(lines)


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=os.path.expanduser("~/.agent-insights"))
    ap.add_argument("--days", type=int, help="报告窗口：最近 N 天（0=全历史），统计与语义同窗")
    ap.add_argument("--since", help="活动窗口起点 ISO 8601（开区间），优先于 --days")
    ap.add_argument("--timezone", help="日期/小时显示时区；默认沿用 collect 时区或宿主本地时区")
    ap.add_argument("--as-of", help="冻结窗口截止时间（ISO 8601；默认当前 UTC 时间）")
    ap.add_argument("--evidence-bundle", help="复用已准备证据与已知统计；跳过会话缓存采集/聚合")
    args = ap.parse_args()
    home = args.home
    if args.evidence_bundle:
        try:
            agg = load_bundle(args.evidence_bundle, aggregate_group([], {}), parse_iso)
        except (ValueError, OSError) as exc:
            ap.error(str(exc))
        write_outputs(home, agg, [])
        return


    # A normal collect -> aggregate run must reuse the same frozen instant.
    collected = None
    try:
        with open(os.path.join(home, "work/collect-summary.json"), encoding="utf-8") as fh:
            collected = json.load(fh)
    except (OSError, ValueError):
        pass
    saved_window = (collected or {}).get("analysis_window")
    use_saved = (not args.as_of and saved_window
                 and ((args.since and parse_ts(args.since) == parse_ts(saved_window.get("since")))
                      or (not args.since and (args.days is None or args.days == collected.get("facet_window_days")))))
    try:
        days = 30 if args.days is None else args.days
        window = dict(saved_window) if use_saved else analysis_window(days, args.since, args.as_of)
        days = collected.get("facet_window_days") if use_saved else (None if args.since else days)
    except ValueError as exc:
        ap.error(str(exc))
    as_of = parse_ts(window["as_of"])
    try:
        display_timezone = display_timezone_info(
            args.timezone or ((collected or {}).get("display_timezone") or {}).get("name"), as_of)
    except ValueError as exc:
        ap.error(str(exc))
    # Preserve explicitly supplied formatting in generated_at for existing consumers.
    generated_at = (parse_ts(args.as_of).isoformat() if args.as_of else as_of.isoformat())
    cutoff_iso = window["since"] or ""
    metas = []
    rejected_window_metas = 0
    excluded_collection_metas = 0
    rejected_timezone_metas = 0
    collected_keys = (collected or {}).get("included_meta_keys")
    allowed_keys = {tuple(key) for key in collected_keys} if collected_keys is not None else None
    for agent in AGENTS:
        for meta in load_dir(os.path.join(home, "cache/meta", agent)):
            if meta.get("agent") != agent or (allowed_keys is not None
                                              and (agent, meta.get("session_id")) not in allowed_keys):
                excluded_collection_metas += 1
                continue
            if meta.get("display_timezone") is not None and meta["display_timezone"] != display_timezone:
                rejected_timezone_metas += 1
                continue
            stamp = meta.get("analysis_window")
            if stamp is not None:
                valid = stamp == window and meta.get("schema_version") == SCHEMA_BY_AGENT[agent]
            else:
                # Old lifecycle caches are safe only when wholly inside scope.
                start = parse_ts(meta.get("start_time"))
                end = parse_ts(meta.get("end_time") or meta.get("start_time"))
                valid = (start is not None and end is not None and end <= as_of
                         and (not window["since"] or start > parse_ts(window["since"])))
            if valid:
                metas.append(meta)
            else:
                rejected_window_metas += 1
    metas_by_key = {(m["agent"], m["session_id"]): m for m in metas}
    facets_raw = []
    stale_parser_keys = set()
    stale_source_keys = set()
    stale_window_facet_keys = set()
    for agent in AGENTS:
        for f in load_dir(os.path.join(home, "cache/facets", agent)):
            if valid_facet(f) and f.get("agent", agent) == agent:
                f.setdefault("agent", agent)
                key = (agent, f.get("session_id"))
                if (agent in {"codex", "antigravity"}
                        and f.get("_parser_schema_version") != SCHEMA_BY_AGENT[agent]):
                    stale_parser_keys.add(key)
                    continue
                meta = metas_by_key.get(key)
                if meta is None or not facet_matches_window(f, meta):
                    stale_window_facet_keys.add(key)
                    continue
                if agent == "antigravity" and (not meta.get("src_sha256")
                                               or f.get("_source_sha256") != meta["src_sha256"]):
                    stale_source_keys.add(key)
                    continue
                if (f.get("_source_sha256") and meta.get("src_sha256")
                        and f.get("_source_sha256") != meta["src_sha256"]):
                    stale_source_keys.add(key)
                    continue
                old_count = f.get("_user_message_count")
                if isinstance(old_count, int) and meta["user_message_count"] - old_count >= 5:
                    stale_source_keys.add(key)
                    continue
                facets_raw.append(f)

    facets_by_key = {(f["agent"], f["session_id"]): f for f in facets_raw if f.get("session_id")}

    # 内部会话（spawn_agent 子会话 / 纯自动评审）单独计数后排除：
    # 它们不是用户发起的交互，会虚高会话数、low 档位占比和"并行多开"信号
    internal = [m for m in metas if m.get("is_internal") and m.get("has_window_activity", True)]
    metas = [m for m in metas
             if not m.get("is_internal")
             and m["user_message_count"] >= 1]
    # 分支/重复去重（同 agent+session_id 保留人类消息最多者）
    best = {}
    for m in metas:
        k = (m["agent"], m["session_id"])
        e = best.get(k)
        if not e or (m["user_message_count"], m["duration_minutes"]) > (e["user_message_count"], e["duration_minutes"]):
            best[k] = m
    metas = sorted(best.values(), key=lambda m: m["start_time"], reverse=True)
    used_facets = [facets_by_key[k] for k in ((m["agent"], m["session_id"]) for m in metas)
                   if k in facets_by_key]
    stale_parser_keys.intersection_update(best)

    internal_group = aggregate_group(internal, facets_by_key)
    agg = {
        "generated_at": generated_at,
        "stale_codex_facets_ignored": sum(agent == "codex" for agent, _ in stale_parser_keys),
        "stale_antigravity_facets_ignored": sum(agent == "antigravity" for agent, _ in stale_parser_keys),
        "stale_source_facets_ignored": len(stale_source_keys.intersection(best)),
        "stale_window_facets_ignored": sum((m["agent"], m["session_id"]) in stale_window_facet_keys for m in metas),
        "mismatched_window_metas_ignored": rejected_window_metas,
        "out_of_collection_metas_ignored": excluded_collection_metas,
        "mismatched_timezone_metas_ignored": rejected_timezone_metas,
        "display_timezone": display_timezone,
        "window": {"days": days, "cutoff": cutoff_iso[:10] if cutoff_iso else None,
                   "as_of": window["as_of"], "since": window["since"],
                   "bounds": "(since, as_of]"},
        "internal_sessions_excluded": len(internal),
        "internal_breakdown": {
            "subagent": sum(1 for m in internal if m.get("thread_source") == "subagent"),
            "auto_review": sum(1 for m in internal if m["agent"] == "codex"
                               and m.get("thread_source") not in {"subagent", "guardian_review"}
                               and m.get("source") != "exec"),
            "codex_exec": sum(1 for m in internal if m["agent"] == "codex" and m.get("source") == "exec"
                              and m.get("thread_source") not in {"subagent", "guardian_review"}),
            "agy_cli": internal_group["agy_channels"].get("cli", 0),
            "guardian_review": sum(1 for m in internal if m.get("thread_source") == "guardian_review"),
        },
        "internal_model_effort": {
            "total_sessions": internal_group["total_sessions"],
            "models": internal_group["models"],
            "reasoning_effort": internal_group["reasoning_effort"],
            "agy_response_models": internal_group["agy_response_models"],
            "agy_channels": internal_group["agy_channels"],
        },
        "combined": aggregate_group(metas, facets_by_key),
        "by_agent": {agent: aggregate_group([m for m in metas if m["agent"] == agent], facets_by_key)
                     for agent in sorted({m["agent"] for m in metas})},
        "cross_tool": {
            "overlap": detect_overlap(metas),
            "handoffs": detect_handoffs(metas),
            "project_tool_matrix": project_tool_matrix(metas),
        },
    }

    write_outputs(home, agg, used_facets)


def namespace_facet_sources(facets):
    """Keep cached facets intact; local S1 ids are only meaningful within a session."""
    result = copy.deepcopy(facets)
    for facet in result:
        prefix = "facet/" + "/".join(quote(str(facet.get(key) or ""), safe="")
                                      for key in ("agent", "session_id")) + "/"
        sources = facet.get("sources") or []
        ids = [source.get("id") for source in sources]
        if any(not isinstance(source_id, str) or not source_id for source_id in ids):
            raise ValueError("facet sources require nonempty string ids")
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate source ids within facet {facet.get('session_id')}")
        def source_id(local_id):
            return prefix + quote(local_id, safe="")
        for source in sources:
            source["id"] = source_id(source["id"])
            source.setdefault("session_id", facet.get("session_id"))
        for key in ("knowledge_candidates", "infrastructure_observations"):
            for item in facet.get(key) or []:
                # Namespace unresolved references too: they must not match another session's id.
                item["evidence"] = [source_id(value) for value in item.get("evidence") or []]
    return result


def write_outputs(home, agg, used_facets):
    if agg.get("input_mode") != "evidence_bundle":
        used_facets = namespace_facet_sources(used_facets)
    os.makedirs(os.path.join(home, "work"), exist_ok=True)
    out = os.path.join(home, "work/aggregated.json")
    if "sources" not in agg:
        agg["sources"] = [source for f in used_facets for source in f.get("sources") or []]
    # Optional sections use this mtime. An identical replay is not new evidence.
    if agg.get("input_mode") == "evidence_bundle":
        payload = json.dumps(agg, ensure_ascii=False, indent=1).encode("utf-8")
        if not os.path.isfile(out) or Path(out).read_bytes() != payload:
            Path(out).write_bytes(payload)
    else:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(agg, fh, ensure_ascii=False, indent=1)
    os.chmod(out, 0o600)
    ctx = build_context(agg, used_facets)
    ctx_path = os.path.join(home, "work/insight-context.md")
    with open(ctx_path, "w", encoding="utf-8") as fh:
        fh.write(ctx)
    os.chmod(ctx_path, 0o600)
    print(json.dumps({
        "sessions_after_filter": agg["combined"]["total_sessions"],
        "input_mode": agg.get("input_mode", "session_cache"),
        "internal_sessions_excluded": agg.get("internal_sessions_excluded"),
        "by_agent": {a: g["total_sessions"] for a, g in agg["by_agent"].items()},
        "facets_used": agg["combined"]["sessions_with_facets"],
        "stale_codex_facets_ignored": agg.get("stale_codex_facets_ignored"),
        "stale_antigravity_facets_ignored": agg.get("stale_antigravity_facets_ignored"),
        "stale_source_facets_ignored": agg.get("stale_source_facets_ignored"),
        "stale_window_facets_ignored": agg.get("stale_window_facets_ignored"),
        "mismatched_window_metas_ignored": agg.get("mismatched_window_metas_ignored"),
        "out_of_collection_metas_ignored": agg.get("out_of_collection_metas_ignored"),
        "mismatched_timezone_metas_ignored": agg.get("mismatched_timezone_metas_ignored"),
        "cross_tool_overlap_events": (agg["cross_tool"].get("overlap") or {}).get("cross_tool_overlap_events"),
        "handoff_direction_counts": (agg["cross_tool"].get("handoffs") or {}).get("direction_counts"),
        "aggregated": out, "insight_context": ctx_path,
        "context_chars": len(ctx),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
