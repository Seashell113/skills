#!/usr/bin/env python3
"""render.py — 将 aggregated.json + insights/*.json 渲染为自包含中文 HTML 报告。

用法: python3 render.py [--home ~/.agent-insights] [--out reports/report-YYYY-MM-DD.html]
"""

import argparse
import html
import json
import os
import re
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from knowledge_inventory import load_inventory, write_inventory, item_anchor, ANCHOR_NAV_JS

LABEL_MAP = {
    "orchestration": "编排调用（内部工具未展开）",
    # 目标类别
    "debug_investigate": "调试排查", "implement_feature": "实现功能", "fix_bug": "修 Bug",
    "write_script_tool": "写脚本/工具", "refactor_code": "重构代码", "configure_system": "配置系统",
    "create_pr_commit": "提交 PR/Commit", "analyze_data": "数据分析", "understand_codebase": "理解代码库",
    "write_tests": "写测试", "write_docs": "写文档", "deploy_infra": "部署/运维", "warmup_minimal": "预热会话",
    # 成功因素
    "fast_accurate_search": "搜索快且准", "correct_code_edits": "代码改得对",
    "good_explanations": "解释到位", "proactive_help": "主动补位",
    "multi_file_changes": "多文件改动", "handled_complexity": "多文件改动", "good_debugging": "调试给力",
    # 摩擦类型
    "misunderstood_request": "误解需求", "wrong_approach": "方法不对", "buggy_code": "代码有 Bug",
    "user_rejected_action": "用户拒绝操作", "claude_got_blocked": "Agent 被卡住",
    "user_stopped_early": "提前叫停", "wrong_file_or_location": "改错位置",
    "excessive_changes": "改动过度", "slow_or_verbose": "冗长拖沓", "tool_failed": "工具失败",
    "user_unclear": "需求不清", "external_issue": "外部问题",
    # 满意度
    "frustrated": "沮丧", "dissatisfied": "不满", "likely_satisfied": "大概满意",
    "satisfied": "满意", "happy": "开心", "unsure": "不确定", "neutral": "中性", "delighted": "惊喜",
    # 会话类型
    "single_task": "单任务", "multi_task": "多任务", "iterative_refinement": "迭代打磨",
    "exploration": "探索", "quick_question": "快问快答",
    # 结果
    "fully_achieved": "完全达成", "mostly_achieved": "基本达成",
    "partially_achieved": "部分达成", "not_achieved": "未达成", "unclear_from_transcript": "不明确",
    # 帮助程度
    "unhelpful": "没帮上", "slightly_helpful": "略有帮助", "moderately_helpful": "中等帮助",
    "very_helpful": "很有帮助", "essential": "不可或缺",
    # 工具行为类别
    "shell": "终端命令", "edit": "编辑文件", "read": "读取文件", "search": "搜索",
    "web": "联网", "agent": "子代理", "plan": "规划", "mcp": "MCP",
    "browser": "浏览器", "skill": "技能", "other": "其他",
    # 推理强度
    "low": "低", "medium": "中", "high": "高", "xhigh": "极高", "max": "max", "ultra": "ultra",
}
SATISFACTION_ORDER = ["frustrated", "dissatisfied", "likely_satisfied", "satisfied", "happy", "unsure"]
OUTCOME_ORDER = ["not_achieved", "partially_achieved", "mostly_achieved", "fully_achieved", "unclear_from_transcript"]
EFFORT_ORDER = ["low", "medium", "high", "xhigh", "max", "ultra"]
HIGH_EFFORTS = {"high", "xhigh", "max", "ultra"}
TEXT_SOURCE_ANCHORS = {}
AGENT_BADGE = {"claude-code": ("Claude Code", "#d97706"), "codex": ("Codex", "#0ea5e9"),
               "antigravity": ("Antigravity", "#0f766e")}


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def md_bold(s):
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(s))
    if TEXT_SOURCE_ANCHORS:
        escaped_ids = {esc(source_id): anchor for source_id, anchor in TEXT_SOURCE_ANCHORS.items()}
        ids = "|".join(re.escape(source_id) for source_id in sorted(escaped_ids, key=len, reverse=True))
        pattern = re.compile(r"(?<![\w.-])(?:" + ids + r")(?![\w.-])")
        def link_group(match):
            return match.group(1) + pattern.sub(
                lambda token: f'<a href="#{escaped_ids[token.group(0)]}">{token.group(0)}</a>',
                match.group(2)) + match.group(3)
        text = re.sub(r"([（(])([^()（）]+)([）)])", link_group, text)
    return text


def md_html(md):
    if not md:
        return ""
    return "\n".join(f"<p>{md_bold(p).replace(chr(10), '<br>')}</p>" for p in md.split("\n\n"))


def label(k):
    return LABEL_MAP.get(k, str(k).replace("_", " ").title())


def top_key(d):
    return max(d, key=d.get) if d else None


def bar_chart(data, color, max_items=6, fixed_order=None, raw_labels=False):
    if fixed_order:
        entries = [(k, data[k]) for k in fixed_order if data.get(k, 0) > 0]
        # 新档位不应因固定顺序表滞后而消失，已知档位后按出现次数展示。
        entries.extend(sorted(((k, v) for k, v in data.items()
                               if k not in fixed_order and v > 0), key=lambda kv: -kv[1]))
    else:
        entries = sorted(data.items(), key=lambda kv: -kv[1])[:max_items]
    if not entries:
        return '<p class="empty">暂无数据</p>'
    mx = max(v for _, v in entries) or 1
    rows = []
    for k, v in entries:
        lbl = str(k) if raw_labels else label(k)
        rows.append(
            f'<div class="bar-row"><div class="bar-label" title="{esc(lbl)}">{esc(lbl)}</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{v / mx * 100:.0f}%;background:{color}"></div></div>'
            f'<div class="bar-value">{v}</div></div>')
    return "".join(rows)


def high_effort_ratio(efforts):
    total = sum(efforts.values()) or 1
    return sum(efforts.get(k, 0) for k in HIGH_EFFORTS) * 100 // total


def rt_histogram(times):
    if not times:
        return '<p class="empty">暂无数据</p>'
    buckets = [("2-10秒", 2, 10), ("10-30秒", 10, 30), ("30秒-1分", 30, 60), ("1-2分", 60, 120),
               ("2-5分", 120, 300), ("5-15分", 300, 900), (">15分", 900, 1e9)]
    counts = {lbl: sum(1 for t in times if lo <= t < hi) for lbl, lo, hi in buckets}
    mx = max(counts.values()) or 1
    return "".join(
        f'<div class="bar-row"><div class="bar-label">{lbl}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{c / mx * 100:.0f}%;background:#6366f1"></div></div>'
        f'<div class="bar-value">{c}</div></div>'
        for lbl, c in counts.items())


def tod_chart(hours):
    if not hours:
        return '<p class="empty">暂无数据</p>'
    periods = [("上午 (6-12点)", range(6, 12)), ("下午 (12-18点)", range(12, 18)),
               ("晚间 (18-24点)", range(18, 24)), ("深夜 (0-6点)", range(0, 6))]
    counts = [(lbl, sum(1 for h in hours if h in rng)) for lbl, rng in periods]
    mx = max(c for _, c in counts) or 1
    return "".join(
        f'<div class="bar-row"><div class="bar-label">{lbl}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{c / mx * 100:.0f}%;background:#8b5cf6"></div></div>'
        f'<div class="bar-value">{c}</div></div>'
        for lbl, c in counts)


def badge(agent):
    name, color = AGENT_BADGE.get(agent, (agent, "#64748b"))
    return f'<span class="tool-badge" style="background:{color}">{esc(name)}</span>'


def copy_block(text, lbl="粘贴给你的 Agent："):
    return (f'<div class="copyable-prompt-section"><div class="prompt-label">{esc(lbl)}</div>'
            f'<div class="copyable-prompt-row"><code class="copyable-prompt">{esc(text)}</code>'
            f'<button class="copy-btn" onclick="copyText(this)">复制</button></div></div>')


def metric(value, spec="", suffix=""):
    return "未知" if value is None else format(value, spec) + suffix


def source_anchors(sources):
    # Preserve readable ids (E16), encode arbitrary ids without using them as markup.
    return {source["id"]: "source-" + (source["id"] if re.fullmatch(r"[A-Za-z0-9_.-]+", source["id"])
                                      else ":" + source["id"].encode("utf-8").hex())
            for source in sources}


def evidence_sections(ins, sources, inventory_ids=None):
    anchors = source_anchors(sources)

    def references(ids):
        refs = []
        for source_id in ids or []:
            if source_id in anchors:
                refs.append(f'<a href="#{anchors[source_id]}">{esc(source_id)}</a>')
            else:
                refs.append(f'{esc(source_id)}（来源未提供）')
        return '<div class="feedback-evidence">依据：' + ('、'.join(refs) or '未知') + '</div>'

    sections = []
    for key, anchor, title, items_key, fields in (
        ("knowledge_findings", "section-knowledge", "历史知识与经验", "findings",
         (("finding", "结论"), ("reuse", "复用场景"), ("status", "结论状态"), ("limits", "边界"))),
        ("infrastructure_effectiveness", "section-infrastructure", "Agent 与基建效果", "assessments",
         (("purpose", "目的"), ("observed_result", "观察结果"),
          ("alternative_and_cost", "替代方案与成本"), ("decision", "处置建议"),
          ("next_check", "下次核验"), ("limits", "边界"))),
    ):
        section = ins.get(key) or {}
        if not section:
            sections.append("")
            continue
        cards = []
        for item in section.get(items_key) or []:
            primary = {"finding"} if key == "knowledge_findings" else {"observed_result", "decision"}
            rows, details = [], []
            for field, lbl in fields:
                row = f'<div class="card-line"><strong>{lbl}：</strong>{md_bold(item.get(field) or "未知")}</div>'
                (rows if field in primary else details).append(row)
            expanded = ''.join(rows)
            extra = ('<details><summary class="card-line">复用场景、状态与边界</summary>'
                     if key == "knowledge_findings" else
                     '<details><summary class="card-line">目的、替代成本与后续验证</summary>')
            extra += ''.join(details) + '</details>'
            inventory_links = ""
            if key == "knowledge_findings" and inventory_ids is not None:
                selected = item.get("inventory_ids") or ([item["candidate_id"]] if item.get("candidate_id") else [])
                if isinstance(selected, str):
                    selected = [selected]
                links = [f'<a href="knowledge-inventory.html#{item_anchor(item_id)}">{esc(item_id)}</a>'
                         for item_id in dict.fromkeys(selected) if item_id in inventory_ids]
                if links:
                    inventory_links = '<div class="feedback-evidence">盘点条目：' + '、'.join(links) + '</div>'
            cards.append(f'<div class="pattern-card"><div class="card-title">{esc(item.get("title") or item.get("name"))}</div>'
                         + expanded + references(item.get("evidence")) + inventory_links + extra + '</div>')
        sections.append(f'<h2 id="{anchor}">{title}</h2><p class="section-intro">{esc(section.get("intro"))}</p>'
                        + '<div class="patterns-section">' + ''.join(cards) + '</div>')
    sources_html = ""
    if sources:
        cards = ''.join(f'<details class="project-area" id="{anchors[source["id"]]}" tabindex="-1">'
                        f'<summary class="card-title">{esc(source["id"])} · {esc(source.get("title"))}</summary>'
                        f'<div class="card-line">会话：{esc(source.get("session_id"))}</div>'
                        f'<div class="card-line">{esc(source.get("summary"))}</div>'
                        f'<div class="feedback-evidence" data-source-backlinks="{anchors[source["id"]]}"></div>'
                        f'<details><summary class="card-line">原文定位</summary><div class="card-line">{esc(source.get("locator"))}</div></details></details>'
                        for source in sources)
        sources_html = '<h2 id="section-sources">来源与核验入口</h2><div class="project-areas">' + cards + '</div>'
    return *sections, sources_html


def link_source_returns(doc):
    """Give every citation a return path, including source links in narrative prose."""
    references = {}
    def citation(match):
        target = match.group(1)
        refs = references.setdefault(target, [])
        ref_id = "ref-" + target + "-" + str(len(refs) + 1)
        refs.append(ref_id)
        return f'<a href="#{target}" id="{ref_id}"' + match.group(2) + '>'
    doc = re.sub(r'<a href="#(source-[^"]+)"([^>]*)>', citation, doc)
    def backlinks(match):
        refs = references.get(match.group(1), [])
        return ('<div class="feedback-evidence">返回正文：' + '、'.join(
            f'<a href="#{ref_id}">引用 {n}</a>' for n, ref_id in enumerate(refs, 1)) + '</div>') if refs else ''
    return re.sub(r'<div class="feedback-evidence" data-source-backlinks="([^"]+)"></div>', backlinks, doc)


def grounded_item(item, sources, inventory):
    if not isinstance(item, dict):
        return False
    if "evidence" in item:
        refs = item["evidence"]
        return isinstance(refs, list) and bool(refs) and all(isinstance(i, str) and i in sources for i in refs)
    # Legacy inventory-only cards. A matching inventory link never repairs bad evidence.
    ids = item.get("inventory_ids") or item.get("candidate_id")
    if isinstance(ids, str):
        ids = [ids]
    return isinstance(ids, list) and bool(ids) and all(isinstance(i, str) and i in inventory for i in ids)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=os.path.expanduser("~/.agent-insights"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--knowledge-inventory", help="Separately render an evidence inventory JSON alongside the report")
    args = ap.parse_args()
    home = args.home
    inventory = load_inventory(args.knowledge_inventory) if args.knowledge_inventory else None

    agg_path = os.path.join(home, "work/aggregated.json")
    agg_mtime_ns = os.stat(agg_path).st_mtime_ns
    with open(agg_path, encoding="utf-8") as fh:
        agg = json.load(fh)
    ins = {}
    ins_dir = os.path.join(home, "work/insights")
    optional_sections = {"knowledge_findings": "findings", "infrastructure_effectiveness": "assessments"}
    current_source_ids = {s.get("id") for s in (agg.get("sources") or []) if isinstance(s, dict) and s.get("id")}
    current_inventory_ids = {item.get("id") for item in (inventory.get("items") or []) if isinstance(item, dict) and item.get("id")} if inventory else set()
    has_current_sources = bool(current_source_ids) or bool(current_inventory_ids)
    if os.path.isdir(ins_dir):
        for f in os.listdir(ins_dir):
            if f.endswith(".json"):
                name = f[:-5]
                fpath = os.path.join(ins_dir, f)
                try:
                    # Prevent stale optional sections from a prior run reusing default --home.
                    if name in optional_sections:
                        if os.stat(fpath).st_mtime_ns < agg_mtime_ns or not has_current_sources:
                            continue
                    with open(fpath, encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if name in optional_sections:
                        field = optional_sections[name]
                        if not isinstance(loaded, dict) or not isinstance(loaded.get(field), list):
                            continue
                        kept = [item for item in loaded[field]
                                if grounded_item(item, current_source_ids, current_inventory_ids)]
                        omitted = len(loaded[field]) - len(kept)
                        if omitted:
                            print(f"{name}: skipped {omitted} unverified item(s)", file=sys.stderr)
                            if not kept:
                                continue
                            # The original intro may summarize the omitted claims.
                            loaded = {field: kept, "intro": f"另有 {omitted} 条依据不全，暂未展示。"}
                    ins[name] = loaded
                except (json.JSONDecodeError, OSError):
                    pass

    TEXT_SOURCE_ANCHORS.clear()
    TEXT_SOURCE_ANCHORS.update(source_anchors(agg.get("sources") or []))
    c = agg["combined"]
    # Wrapper calls do not expose every nested command/edit as a native event.
    # Keep observed counters in data, but never present them as complete totals.
    partial_tools = bool(c.get("tool_wrapped_calls") or any(
        group.get("tool_wrapped_calls") for group in agg["by_agent"].values()))
    if partial_tools:
        import copy
        agg = copy.deepcopy(agg)
        c = agg["combined"]
        for group in [c, *agg["by_agent"].values()]:
            if group is c or group.get("tool_wrapped_calls"):
                for key in ("git_commits", "git_pushes", "total_lines_added", "total_lines_removed", "total_files_modified", "total_tool_errors"):
                    group[key] = None
                group["languages"] = {}
                group["tool_error_categories"] = {}
    by_agent = agg["by_agent"]
    agy = by_agent.get("antigravity")
    internal = agg.get("internal_model_effort") or {}
    cross = agg["cross_tool"]
    multi_tool = len(by_agent) > 1
    window = agg.get("window") or {}
    evidence_mode = agg.get("input_mode") == "evidence_bundle"
    selection = agg.get("selection") or {}
    full_statistics = selection.get("statistics_scope") == "window"
    timezone = agg.get("display_timezone") or {}
    timezone_name = timezone.get("name") if isinstance(timezone, dict) else timezone

    def window_date(value):
        if not value:
            return "未知"
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo and timezone_name:
                parsed = parsed.astimezone(ZoneInfo(timezone_name))
            return parsed.date().isoformat()
        except (ValueError, ZoneInfoNotFoundError):
            return str(value)

    window_label = (f"{'统计范围' if full_statistics or not evidence_mode else '选样范围'} {window_date(window.get('since') or window.get('cutoff'))} 至 {window_date(window.get('as_of') or agg.get('generated_at'))}"
                    if evidence_mode or (window.get("since") and window.get("days") is None) else
                    (f"近 {window['days']} 天" if window.get("days") else "全部历史"))

    # ---- 顶部统计 ----
    semantic_stat = ((metric(selection.get("direct_read_sessions")), "直接阅读材料")
                     if evidence_mode and "direct_read_sessions" in selection else
                     (f"{metric(c['sessions_with_facets'])}/{metric(c['total_sessions'])}", "语义深析"))
    stats = [
        (metric(c['total_sessions']), "活跃会话" if full_statistics else ("选样会话" if evidence_mode else "会话")),
        semantic_stat,
        (metric(c['total_messages'], ","), "用户消息"),
        (metric(c['total_duration_hours'], ".0f", "h"), "活跃时长估计"),
        (metric(c['git_commits']), "提交命令记录"),
        ((f"+{c['total_lines_added']:,}/-{c['total_lines_removed']:,}"
          if c['total_lines_added'] is not None and c['total_lines_removed'] is not None else "未知"), "补丁行数"),
        (metric(c['days_active']), "用户活跃天数" if evidence_mode else "活跃天数"),
    ]
    scope_html = ""
    method_html = ""
    if evidence_mode:
        unknown_stats = [name for value, name in stats if value == "未知"]
        stats = [(value, name) for value, name in stats if value != "未知"]
        scope_html = (f'<p class="section-intro">统计覆盖 {metric(c["total_sessions"])} 个'
                      f'{"窗口内活跃会话" if full_statistics else "选中会话"}；'
                      f'正文深入阅读 {metric(selection.get("direct_read_sessions"))} 份会话材料。</p>')
        if selection.get("focus_note"):
            scope_html += '<p class="section-intro">' + esc(selection["focus_note"]) + '</p>'
        method_label = "分析范围与方法：" if selection.get("semantic_metrics_scope") == "window" else "选样方法："
        method_html = ('<div class="narrative"><p>' + method_label + esc(selection.get("method"))
                       + '</p><p>覆盖与限制：' + esc(selection.get("limits"))
                       + '</p><p>仅展示已提供的统计；未知不代表零。直接阅读材料不计作 facet 提取。</p>'
                       + ('<p>未采集：' + esc('、'.join(unknown_stats)) + '。</p>' if unknown_stats else '')
                       + (f'<p>{esc(selection["scope_note"])}</p>' if selection.get("scope_note") else '') + '</div>')
    if args.knowledge_inventory:
        scope_html += '<p class="section-intro"><a href="knowledge-inventory.html">单独阅读：历史知识与经验盘点 →</a> · <a href="knowledge-inventory.md">Markdown</a> · <a href="knowledge-inventory.json">结构化数据</a></p>'
    if agy or internal.get("agy_channels"):
        channels = (agy or {}).get("agy_channels") or {}
        channel_counts = [f"{label} {metric(channels[key])} 个" for key, label in
                          (("root", "主对话"), ("branch", "分支对话")) if key in channels]
        possible = (agy or {}).get("agy_possible_automation_sessions")
        if possible:
            channel_counts.append(f"其中 {possible} 个会话可能来自自动化")
        cli_count = (internal.get("agy_channels") or {}).get("cli", channels.get("cli"))
        if cli_count is not None:
            channel_counts.append(f"CLI 内部执行 {metric(cli_count)} 个（不计入主会话）")
        if channel_counts:
            scope_html += '<p class="section-intro">Antigravity ' + esc("，".join(channel_counts)) + '。</p>'
        method_html += ('<div class="narrative"><p>Antigravity 仅采集用户和可见助手文字，'
                        '显式输入可能来自自动化。'
                        '工具调用、报错、打断、工程操作与 token 总量未知。工具分布仅覆盖有记录的宿主。'
                        '项目未知的会话不计入项目矩阵和交接候选。</p></div>')
        stats = [(value, name) for value, name in stats if value != "未知"]
    if partial_tools:
        method_html += ('<div class="narrative"><p>工具统计按顶层日志记录计数。exec 编排内部的工具未完整展开，'
                        '提交、补丁行数、语言和工具报错总量暂不展示；不能把少量直接调用当作全部工程活动。'
                        '活跃时长按会话累加，相邻事件间隔最多计 15 分钟，包含并行和等待，不能推算人的投入或净节省时间。</p></div>')
    stats_html = "".join(f'<div class="stat"><div class="stat-value">{esc(v)}</div>'
                         f'<div class="stat-label">{esc(l)}</div></div>' for v, l in stats)

    # ---- At a Glance ----
    g = ins.get("at_a_glance") or {}
    glance_items = [("行之有效", g.get("whats_working"), "#section-wins"),
                    ("卡点所在", g.get("whats_hindering"), "#section-friction"),
                    ("工具分工", g.get("tool_division"), "#section-toolcmp"),
                    ("值得做的", g.get("quick_wins"), "#section-features" if (ins.get("suggestions") or {}).get("config_additions") else ("#section-patterns" if (ins.get("suggestions") or {}).get("usage_patterns") else None)),
                    ("未来规划", g.get("ambitious_workflows"), "#section-horizon")]
    glance_html = ""
    if any(v for _, v, _ in glance_items):
        rows = "".join(f'<div class="glance-section"><strong>{t}：</strong>{md_bold(v)}'
                       + (f' <a href="{a}" class="see-more">详见 →</a>' if a else '') + '</div>'
                       for t, v, a in glance_items if v and (multi_tool or t != "工具分工"))
        glance_html = f'<div class="at-a-glance"><div class="glance-title">速览</div><div class="glance-sections">{rows}</div></div>'

    # ---- 工具总览表 ----
    tool_rows = ""
    show_outcomes = any(a["satisfaction"] or a["outcomes"] for a in by_agent.values())
    for agent, a in by_agent.items():
        pos = sum(v for k, v in a["satisfaction"].items() if k in ("satisfied", "happy", "likely_satisfied", "delighted"))
        tot_sat = sum(a["satisfaction"].values()) or 1
        ach = sum(v for k, v in a["outcomes"].items() if k in ("fully_achieved", "mostly_achieved"))
        tot_out = sum(a["outcomes"].values()) or 1
        main_model = top_key(a.get("agy_response_models" if agent == "antigravity" else "models")) or "—"
        if a.get("reasoning_effort"):
            eff = a["reasoning_effort"]
            depth = f"高强度 {high_effort_ratio(eff)}%"
        elif a.get("thinking_total") and a.get("thinking_turns") is not None:
            depth = f"深思 {a['thinking_turns'] * 100 // a['thinking_total']}%"
        else:
            depth = "—"
        patch = (f"+{a['total_lines_added']:,}/-{a['total_lines_removed']:,}"
                 if a['total_lines_added'] is not None and a['total_lines_removed'] is not None else "未知")
        engineering_cells = (f"<td>{metric(a['git_commits'])}</td><td>{patch}</td>"
                             f"<td>{metric(a['total_tool_errors'])}</td>") if not partial_tools else ""
        outcome_cells = (f"<td>{str(pos * 100 // tot_sat) + '%' if a['satisfaction'] else '未知'}</td>"
                         f"<td>{str(ach * 100 // tot_out) + '%' if a['outcomes'] else '未知'}</td>") if show_outcomes else ""
        tool_rows += (f"<tr><td>{badge(agent)}</td><td><code class='model-name'>{esc(main_model)}</code></td>"
                      f"<td>{depth}</td><td>{metric(a['total_sessions'])}</td>"
                      f"<td>{metric(a['total_duration_hours'], '.0f', 'h')}</td><td>{metric(a['total_messages'], ',')}</td>"
                      + engineering_cells + f"<td>{metric(a['total_interruptions'])}</td>" + outcome_cells + "</tr>")
    tool_table = (f'<h2 id="section-tools">工具概览</h2><div style="overflow-x:auto"><table class="tool-table"><thead><tr>'
                  f"<th>工具</th><th>主力模型</th><th>推理深度</th><th>会话</th><th>时长</th><th>消息</th>"
                  + ("<th>提交命令</th><th>补丁行数</th><th>报错</th>" if not partial_tools else "") + "<th>打断</th>"
                  + ("<th>满意度+</th><th>达成率</th>" if show_outcomes else "") +
                  f"</tr></thead><tbody>{tool_rows}</tbody></table></div>") if multi_tool else ""

    # ---- 项目领域 ----
    areas = (ins.get("project_areas") or {}).get("areas") or []
    areas_html = ""
    if areas:
        rows = ""
        for a in areas:
            tools = "".join(badge(t) for t in a.get("tools_used") or [])
            rows += (f'<div class="project-area"><div class="area-header"><span class="area-name">{esc(a.get("name"))}</span>'
                     f'<span>{tools}<span class="area-count">约 {esc(a.get("session_count"))} 个会话</span></span></div>'
                     f'<div class="area-desc">{md_bold(a.get("description"))}</div></div>')
        area_scope = ('以下按窗口内全部已读主会话的主要用途归类；同一事项可能跨多个会话，会话数不等于独立项目数。'
                      if selection.get("semantic_metrics_scope") == "window" else
                      '以下按直接阅读样本归纳，用于理解工作内容，不代表全部会话的主题占比。')
        areas_html = f'<h2 id="section-work">工作版图</h2>' + (f'<p class="section-intro">{area_scope}</p>' if full_statistics else '') + f'<div class="project-areas">{rows}</div>'

    # ---- 交互风格 ----
    style = ins.get("interaction_style") or {}
    style_html = ""
    if style.get("narrative"):
        kp = f'<div class="key-insight"><strong>关键模式：</strong>{md_bold(style.get("key_pattern"))}</div>' if style.get("key_pattern") else ""
        style_html = f'<h2 id="section-usage">和Agent的协作方式</h2><div class="narrative">{md_html(style["narrative"])}{kp}</div>'

    # ---- 工具对比（跨工具）----
    tc = ins.get("tool_comparison") or {}
    tc_html = ""
    if multi_tool and tc.get("narrative"):
        division = ""
        for d in tc.get("division_of_labor") or []:
            models_line = f'<div class="card-line"><strong>模型：</strong><code class="model-name">{esc(d["models"])}</code></div>' if d.get("models") else ""
            division += (f'<div class="division-card">{badge(d.get("tool", ""))}{models_line}'
                         f'<div class="card-line"><strong>擅长：</strong>{md_bold(d.get("best_at_for_you", ""))}</div>'
                         f'<div class="card-line"><strong>注意：</strong>{md_bold(d.get("watch_out", ""))}</div></div>')
        fit = ""
        for o in tc.get("model_fit_observations") or []:
            fit += (f'<div class="fit-card"><div class="card-line">{md_bold(o.get("observation", ""))}</div>'
                    f'<div class="card-line fit-suggest"><strong>建议：</strong>{md_bold(o.get("suggestion", ""))}</div></div>')
        fit_html = f'<h3 class="sub-h3">任务与模型的适配观察</h3><div class="fit-row">{fit}</div>' if fit else ""
        rec = f'<div class="key-insight"><strong>建议：</strong>{md_bold(tc.get("recommendation", ""))}</div>' if tc.get("recommendation") else ""
        tc_html = (f'<h2 id="section-toolcmp">工具分工与适用场景</h2>'
                   f'<div class="narrative">{md_html(tc["narrative"])}</div>'
                   f'<div class="division-row">{division}</div>{fit_html}{rec}')

    # ---- 做得漂亮的地方 ----
    ww = ins.get("what_works") or {}
    ww_html = ""
    if ww.get("impressive_workflows"):
        intro = f'<p class="section-intro">{esc(ww.get("intro"))}</p>' if ww.get("intro") else ""
        cards = "".join(f'<div class="big-win"><div class="card-title">{esc(w.get("title"))}</div>'
                        f'<div class="card-line">{md_bold(w.get("description", ""))}</div></div>'
                        for w in ww["impressive_workflows"])
        ww_html = f'<h2 id="section-wins">使用亮点</h2>{intro}<div class="big-wins">{cards}</div>'

    # ---- 摩擦 ----
    fa = ins.get("friction_analysis") or {}
    fr_html = ""
    if fa.get("categories"):
        intro = f'<p class="section-intro">{esc(fa.get("intro"))}</p>' if fa.get("intro") else ""
        cats = ""
        for cat in fa["categories"]:
            ex = "".join(f"<li>{md_bold(e)}</li>" for e in cat.get("examples") or [])
            cats += (f'<div class="friction-category"><div class="friction-title">{esc(cat.get("category"))}</div>'
                     f'<div class="friction-desc">{md_bold(cat.get("description"))}</div>'
                     f'<ul class="friction-examples">{ex}</ul></div>')
        fr_html = f'<h2 id="section-friction">摩擦与症结</h2>{intro}<div class="friction-categories">{cats}</div>'

    # ---- 建议 ----
    sg = ins.get("suggestions") or {}
    sg_html = ""
    if sg:
        parts = []
        adds = sg.get("config_additions") or []
        if adds:
            items = ""
            for i, a in enumerate(adds):
                tgt = esc(a.get("target_file") or "配置位置待确认")
                data_text = esc(f"[{a.get('target_file', '')}] {a.get('prompt_scaffold') or ''}\\n\\n{a.get('addition', '')}")
                items += (f'<div class="claude-md-item"><input type="checkbox" id="cmd-{i}" class="cmd-checkbox" checked data-text="{data_text}">'
                          f'<label for="cmd-{i}"><code class="cmd-code"><span class="cmd-target">{tgt}</span> {esc(a.get("addition"))}</code>'
                          f'<button class="copy-btn" onclick="copyCmdItem({i})">复制</button></label>'
                          f'<div class="cmd-why">{esc(a.get("why"))}</div></div>')
            parts.append(f'<h2 id="section-features">沉淀与进阶</h2>'
                         f'<div class="claude-md-section"><h3>持久配置建议</h3>'
                         f'<p class="hint">勾选后可复制建议。写入前请核对对应工具实际读取的配置位置。</p>'
                         f'<div class="claude-md-actions"><button class="copy-all-btn" onclick="copyAllCheckedClaudeMd()">复制选中项</button></div>{items}</div>')
        feats = sg.get("features_to_try") or []
        if feats:
            fcards = ""
            for f in feats:
                code = copy_block(f["example_code"], "复制使用：") if f.get("example_code") else ""
                fcards += (f'<div class="feature-card"><div class="card-title">{esc(f.get("feature"))} {badge(f.get("applies_to", "")) if f.get("applies_to") not in (None, "both") else ""}</div>'
                           f'<div class="card-line">{esc(f.get("one_liner"))}</div>'
                           f'<div class="card-line"><strong>对你的价值：</strong>{esc(f.get("why_for_you"))}</div>{code}</div>')
            parts.append(f'<h3 class="sub-h3">待解锁的功能</h3><div class="features-section">{fcards}</div>')
        pats = sg.get("usage_patterns") or []
        if pats:
            pcards = ""
            for p in pats:
                cp = copy_block(p["copyable_prompt"]) if p.get("copyable_prompt") else ""
                pcards += (f'<div class="pattern-card"><div class="card-title">{esc(p.get("title"))}</div>'
                           f'<div class="card-line">{md_bold(p.get("suggestion"))}</div>'
                           f'<div class="card-line">{md_bold(p.get("detail"))}</div>{cp}</div>')
            parts.append(f'<h2 id="section-patterns">用法进阶</h2><div class="patterns-section">{pcards}</div>')
        sg_html = "".join(parts)

    # ---- 跨工具组合 ----
    cw = ins.get("cross_tool_workflows") or {}
    cw_html = ""
    observed = [o for o in cw.get("observed_patterns") or [] if o.get("evidence")]
    if multi_tool and (observed or cw.get("combination_suggestions")):
        intro = f'<p class="section-intro">{md_bold(cw.get("intro"))}</p>' if cw.get("intro") else ""
        obs = ""
        for o in observed:
            evidence = o["evidence"]
            if isinstance(evidence, list):
                evidence = "（" + "、".join(map(str, evidence)) + "）"
            ev = f'<div class="feedback-evidence"><em>证据：</em>{md_bold(evidence)}</div>'
            obs += (f'<div class="horizon-card"><div class="card-title">{esc(o.get("title"))}</div>'
                    f'<div class="card-line">{md_bold(o.get("description", ""))}</div>{ev}</div>')
        sug = ""
        for s in cw.get("combination_suggestions") or []:
            cp = copy_block(s["copyable_prompt"]) if s.get("copyable_prompt") else ""
            sug += (f'<div class="pattern-card"><div class="card-title">{esc(s.get("title"))}</div>'
                    f'<div class="card-line">{md_bold(s.get("suggestion", ""))}</div>{cp}</div>')
        overlap = (cross.get("overlap") or {}).get("cross_tool_overlap_events")
        dirs = (cross.get("handoffs") or {}).get("direction_counts")
        signals = []
        if overlap is not None:
            signals.append(f"跨工具消息交错涉及 {overlap} 对会话。")
        if dirs:
            directions = "，".join(f"{k} × {metric(v)}" for k, v in dirs.items())
            signals.append(f"同项目键的交接候选为 {directions}。")
        elif dirs == {}:
            signals.append("可比项目中未检出时间相邻的跨工具会话。")
        if signals:
            signals.append("时间相邻或消息交错不能证明同一事项或实际交接。")
        if dirs is None:
            signals.append("缺少总体交接统计，不能从样本推断交接频率。")
        facts = '<div class="key-insight">' + esc("".join(signals)) + '</div>'
        cw_html = (f'<h2 id="section-crosstool">跨工具协同</h2>{intro}{facts}'
                   f'<div class="horizon-section">{obs}</div>'
                   + (f'<h3 class="sub-h3">组合建议</h3><div class="patterns-section">{sug}</div>' if sug else ""))

    # ---- 项目 × 工具矩阵 ----
    matrix_html = ""
    if multi_tool and cross.get("project_tool_matrix"):
        agents = sorted(by_agent.keys())
        head = "".join(f"<th>{esc(AGENT_BADGE.get(a, (a,))[0])}</th>" for a in agents)
        rows = ""
        for proj, counts in list(cross["project_tool_matrix"].items())[:15]:
            cells = "".join(f"<td>{esc(metric(counts[a])) if a in counts else '·'}</td>" for a in agents)
            rows += f'<tr><td class="proj-name">{esc(proj)}</td>{cells}</tr>'
        matrix_html = (f'<div class="chart-card matrix-card"><div class="chart-title">项目 × 工具（会话数）</div>'
                       f'<table class="tool-table small"><thead><tr><th>项目</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>')

    # ---- 未来可期 ----
    oh = ins.get("on_the_horizon") or {}
    oh_html = ""
    if oh.get("opportunities"):
        intro = f'<p class="section-intro">{esc(oh.get("intro"))}</p>' if oh.get("intro") else ""
        cards = ""
        for o in oh["opportunities"]:
            tip = f'<div class="horizon-tip"><strong>如何开始：</strong>{md_bold(o.get("how_to_try"))}</div>' if o.get("how_to_try") else ""
            cp = copy_block(o["copyable_prompt"]) if o.get("copyable_prompt") else ""
            cards += (f'<div class="horizon-card"><div class="card-title">{esc(o.get("title"))}</div>'
                      f'<div class="card-line">{md_bold(o.get("whats_possible"))}</div>{tip}{cp}</div>')
        oh_html = f'<h2 id="section-horizon">未来可期</h2>{intro}<div class="horizon-section">{cards}</div>'

    # ---- 图表 ----
    agent_sessions = {AGENT_BADGE.get(a, (a,))[0]: g2["total_sessions"] for a, g2 in by_agent.items() if g2["total_sessions"] is not None}
    codex_effort = (by_agent.get("codex") or {}).get("reasoning_effort") or {}
    root_mix = ""
    if not agy or multi_tool:
        scope = "、".join(AGENT_BADGE.get(a, (a,))[0] for a in by_agent
                         if a != "antigravity") if agy else "主会话"
        if c.get("sessions_with_mixed_models") is not None:
            root_mix += f"{scope}中使用过多个模型的有 {c['sessions_with_mixed_models']} 个会话。"
        if "codex" in by_agent and c.get("sessions_with_mixed_reasoning_effort") is not None:
            root_mix += f"Codex 中混用推理强度的有 {c['sessions_with_mixed_reasoning_effort']} 个会话。"
    internal_mix = ("内部会话统计未知。" if internal.get("total_sessions") is None else f"内部会话：{internal['total_sessions']} 个；"
                    "其模型/强度单独统计，未混入根会话总览、成功率或分母。")
    internal_charts = []
    if internal.get("models"):
        internal_charts.append(("内部会话模型配置记录", bar_chart(internal["models"], "#0ea5e9", 8, raw_labels=True)))
    if internal.get("reasoning_effort"):
        internal_charts.append(("内部会话 Codex 推理强度", bar_chart(internal["reasoning_effort"], "#a855f7", fixed_order=EFFORT_ORDER)))
    if internal.get("agy_response_models"):
        internal_charts.append(("Antigravity 内部执行模型（可见助手文字片段）",
                                bar_chart(internal["agy_response_models"], "#0f766e", 8, raw_labels=True)))
    internal_charts_html = "".join(
        f'<div class="chart-card"><div class="chart-title">{esc(title)}</div>{body}</div>'
        for title, body in internal_charts
    )
    model_units = ("Codex 按轮次统计模型与推理强度配置；缺少 turn_id 的历史记录按单条配置计数。"
                   if "codex" in by_agent else "")
    if "claude-code" in by_agent:
        model_units += "Claude Code 的模型配置按助手消息计数。"
    if agy or internal.get("agy_response_models"):
        model_units += "Antigravity 按有模型标识的可见助手文字片段计数，与轮次配置分开。"
    model_effort_html = (f'<h2 id="section-model-effort">模型与推理强度</h2>'
                         f'<div class="narrative"><p>以下用于核对本期使用过的模型与推理配置，以及主会话中的混用情况。</p><p>{esc(root_mix)}</p>'
                         f'<p>{esc(model_units)}统计未关联任务阶段及结果，配置记录不能单独证明效果或解释返工原因。</p></div>'
                         f'<details><summary>内部会话统计细节</summary><p class="section-intro">{esc(internal_mix)}</p>'
                         f'<div class="charts-row">{internal_charts_html}</div></details>')
    model_charts = [(f"{AGENT_BADGE.get(name, (name,))[0]} 主会话的模型配置记录",
                     bar_chart(group["models"], "#14b8a6", 8, raw_labels=True))
                    for name, group in by_agent.items() if name != "antigravity" and group.get("models")]
    if not model_charts and c.get("models"):
        model_charts.append(("主会话的模型配置记录", bar_chart(c["models"], "#14b8a6", 8, raw_labels=True)))
    if agy and agy.get("agy_response_models"):
        model_charts.append(("Antigravity 模型（可见助手文字片段）",
                             bar_chart(agy["agy_response_models"], "#0f766e", 8, raw_labels=True)))
    charts = [
        ("各工具会话数", bar_chart(agent_sessions, "#0ea5e9", raw_labels=True)) if multi_tool else None,
        *model_charts,
        ("主会话的 Codex 推理强度", bar_chart(codex_effort, "#a855f7", fixed_order=EFFORT_ORDER)) if codex_effort else None,
        ("顶层工具调用类别" if partial_tools else "工具行为类别", bar_chart(c.get("tool_category_counts") or {}, "#3b82f6", 9)),
        ("项目分布（会话数）", bar_chart(c.get("projects") or {}, "#6366f1", 8, raw_labels=True)),
        ("阅读样本的任务目标" if selection.get("semantic_metrics_scope") == "sample" else "任务目标", bar_chart(c["goal_categories"], "#10b981", 8)),
        ("涉及语言", bar_chart(c["languages"], "#f59e0b", 8)),
        ("任务结果", bar_chart(c["outcomes"], "#22c55e", fixed_order=OUTCOME_ORDER)),
        ("满意度信号", bar_chart(c["satisfaction"], "#eab308", fixed_order=SATISFACTION_ORDER)),
        ("摩擦类型", bar_chart(c["friction"], "#ef4444", 8)),
        ("工具报错类别", bar_chart(c["tool_error_categories"], "#f97316", 7, raw_labels=True)),
        ("助手活动至下次用户输入间隔", rt_histogram(c.get("response_times") or [])),
        ("使用时段" + (f"（{(agg['display_timezone'].get('name') or agg['display_timezone'].get('label')) if isinstance(agg['display_timezone'], dict) else agg['display_timezone']}）" if agg.get("display_timezone") else ""), tod_chart(c["message_hours"])),
    ]
    if evidence_mode or partial_tools or agy:
        charts = [item for item in charts if item and 'class="empty"' not in item[1]]
        if not model_charts and not codex_effort and not internal_charts and not internal.get("total_sessions"):
            model_effort_html = ""
    detail_titles = {"顶层工具调用类别", "工具行为类别", "涉及语言", "工具报错类别", "助手活动至下次用户输入间隔"}
    def is_detail(chart):
        return chart[0] in detail_titles or chart[0].startswith("使用时段")
    def render_charts(entries):
        return "".join(f'<div class="chart-card"><div class="chart-title">{esc(t)}</div>{b}</div>' for t, b in entries)
    charts_html = render_charts([chart for chart in charts if chart and not is_detail(chart)])
    chart_details_html = render_charts([chart for chart in charts if chart and is_detail(chart)])

    # ---- 趣味结尾 ----
    fe = ins.get("fun_ending") or {}
    fe_html = ""
    if fe.get("headline"):
        det = f'<div class="fun-detail">{md_bold(fe.get("detail"))}</div>' if fe.get("detail") else ""
        fe_html = f'<div class="fun-ending"><div class="fun-headline">{esc(fe["headline"])}</div>{det}</div>'

    knowledge_html, infrastructure_html, sources_html = evidence_sections(ins, agg.get("sources") or [], {item["id"] for item in inventory["items"]} if inventory else None)
    if method_html:
        if sources_html:
            sources_html = sources_html.replace('来源与核验入口</h2>', '来源与方法</h2>' + method_html, 1)
        else:
            sources_html = '<h2 id="section-sources">来源与方法</h2>' + method_html
    chart_section_html = ('<h2 id="section-charts">数据全景</h2>'
                          + ('<p class="section-intro">任务目标来自阅读样本，其余图表来自窗口内记录。未重新提取全量 facet，任务结果、满意度与摩擦分布暂缺。</p>' if selection.get("semantic_metrics_scope") == "sample" else '')
                          + '<p class="section-intro">项目与任务目标图帮助回看工作重心；模型与强度图用于配置盘点。结果、满意度及摩擦图在有语义数据时呈现样本中的信号。</p>'
                          + '<div class="charts-row">' + charts_html + matrix_html + '</div>'
                          + ('<details><summary>工具调用、记录量与使用节奏的统计细节</summary>'
                             '<p class="section-intro">用于核对记录构成与使用节奏；输入间隔不等于响应耗时或等待时长。编排调用未展开时，各工具类别的记录粒度不同。</p>'
                             '<div class="charts-row">' + chart_details_html + '</div></details>' if chart_details_html else '')
                          ) if charts_html or chart_details_html or matrix_html else ''

    section_nodes = [("section-tools", "工具总览", tool_table), ("section-work", "项目领域", areas_html),
                     ("section-usage", "协作风格", style_html), ("section-toolcmp", "分工对比", tc_html),
                     ("section-wins", "亮点", ww_html), ("section-friction", "摩擦", fr_html),
                     ("section-features", "建议", sg_html if sg.get("config_additions") else ""),
                     ("section-patterns", "用法进阶", sg_html if sg.get("usage_patterns") else ""),
                     ("section-crosstool", "跨工具组合", cw_html), ("section-horizon", "未来", oh_html),
                     ("section-knowledge", "历史知识", knowledge_html),
                     ("section-infrastructure", "基建效果", infrastructure_html),
                     ("section-model-effort", "模型口径", model_effort_html),
                     ("section-charts", "图表", chart_section_html), ("section-sources", "来源", sources_html)]
    toc_html = ''.join(f'<a href="#{anchor}">{title}</a>' for anchor, title, node in section_nodes if node)
    # Glance links may target an optional section absent from a sparse evidence bundle.
    rendered_anchors = {anchor for anchor, _, node in section_nodes if node}
    glance_html = re.sub(r' <a href="#([^"]+)" class="see-more">详见 →</a>',
                         lambda m: m.group(0) if m.group(1) in rendered_anchors else '', glance_html)

    css = """
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', -apple-system, sans-serif; background: #f8fafc; color: #334155; line-height: 1.7; padding: 48px 24px; }
    .container { max-width: 880px; margin: 0 auto; }
    h1 { font-size: 30px; font-weight: 700; color: #0f172a; margin-bottom: 8px; }
    h2 { font-size: 20px; font-weight: 600; color: #0f172a; margin-top: 48px; margin-bottom: 16px; }
    .sub-h3 { font-size: 15px; font-weight: 600; color: #334155; margin: 20px 0 12px; }
    .subtitle { color: #64748b; font-size: 14px; margin-bottom: 24px; }
    .hint { font-size: 12px; color: #64748b; margin-bottom: 12px; }
    .nav-toc { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0 28px; padding: 14px; background: white; border-radius: 8px; border: 1px solid #e2e8f0; }
    .nav-toc a { font-size: 12px; color: #64748b; text-decoration: none; padding: 6px 12px; border-radius: 6px; background: #f1f5f9; }
    .nav-toc a:hover { background: #e2e8f0; color: #334155; }
    .stats-row { display: flex; gap: 24px; margin-bottom: 36px; padding: 18px 0; border-top: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; flex-wrap: wrap; }
    .stat { text-align: center; }
    .stat-value { font-size: 22px; font-weight: 700; color: #0f172a; }
    .stat-label { font-size: 12px; color: #64748b; }
    .at-a-glance { background: linear-gradient(135deg, #fef3c7, #fde68a); border: 1px solid #f59e0b; border-radius: 12px; padding: 20px 24px; margin-bottom: 32px; }
    .glance-title { font-size: 16px; font-weight: 700; color: #92400e; margin-bottom: 14px; }
    .glance-sections { display: flex; flex-direction: column; gap: 12px; }
    .glance-section { font-size: 14px; color: #78350f; }
    .glance-section strong { color: #92400e; }
    .see-more { color: #b45309; text-decoration: none; font-size: 13px; white-space: nowrap; }
    .tool-badge { display: inline-block; color: white; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 10px; margin-right: 6px; }
    .model-name { font-family: monospace; font-size: 12px; background: #f1f5f9; padding: 1px 6px; border-radius: 4px; color: #0f766e; }
    .tool-table { width: 100%; border-collapse: collapse; background: white; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; font-size: 13px; }
    .tool-table th { background: #f1f5f9; text-align: left; padding: 8px 10px; font-size: 12px; color: #64748b; white-space: nowrap; }
    .tool-table td { padding: 8px 10px; border-top: 1px solid #f1f5f9; }
    .tool-table.small { font-size: 12px; }
    .proj-name { font-family: monospace; font-size: 11px; }
    .project-areas, .big-wins, .friction-categories, .features-section, .patterns-section, .horizon-section { display: flex; flex-direction: column; gap: 12px; margin-bottom: 24px; }
    .project-area { background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }
    .area-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
    .area-name { font-weight: 600; font-size: 15px; color: #0f172a; }
    .area-count { font-size: 12px; color: #64748b; background: #f1f5f9; padding: 2px 8px; border-radius: 4px; }
    .area-desc { font-size: 14px; color: #475569; }
    .narrative { background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 20px; margin-bottom: 16px; }
    .narrative p { margin-bottom: 12px; font-size: 14px; color: #475569; line-height: 1.8; }
    .key-insight { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 12px 16px; margin: 12px 0; font-size: 14px; color: #166534; }
    .section-intro { font-size: 14px; color: #64748b; margin-bottom: 16px; }
    .card-title { font-weight: 600; font-size: 15px; color: #0f172a; margin-bottom: 6px; }
    .card-line { font-size: 13px; color: #475569; margin-bottom: 6px; line-height: 1.6; }
    .big-win { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 16px; }
    .big-win .card-title { color: #166534; }
    .friction-category { background: #fef2f2; border: 1px solid #fca5a5; border-radius: 8px; padding: 16px; }
    .friction-title { font-weight: 600; font-size: 15px; color: #991b1b; margin-bottom: 6px; }
    .friction-desc { font-size: 13px; color: #7f1d1d; margin-bottom: 10px; }
    .friction-examples { margin-left: 20px; font-size: 13px; color: #334155; }
    .division-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 12px 0; }
    .division-card { background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px; }
    .fit-row { display: flex; flex-direction: column; gap: 10px; margin-bottom: 12px; }
    .fit-card { background: #fffbeb; border: 1px solid #fcd34d; border-radius: 8px; padding: 12px 16px; }
    .fit-suggest { color: #92400e; }
    .claude-md-section { background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 16px; margin-bottom: 20px; }
    .claude-md-section h3 { font-size: 14px; font-weight: 600; color: #1e40af; margin-bottom: 8px; }
    .claude-md-actions { margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px solid #dbeafe; }
    .copy-all-btn { background: #2563eb; color: white; border: none; border-radius: 4px; padding: 6px 12px; font-size: 12px; cursor: pointer; font-weight: 500; }
    .copy-all-btn.copied { background: #16a34a; }
    .claude-md-item { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 8px; padding: 10px 0; border-bottom: 1px solid #dbeafe; }
    .claude-md-item:last-child { border-bottom: none; }
    .claude-md-item label { display: flex; flex: 1; gap: 8px; align-items: flex-start; }
    .cmd-code { background: white; padding: 8px 12px; border-radius: 4px; font-size: 12px; color: #1e40af; border: 1px solid #bfdbfe; font-family: inherit; display: block; white-space: pre-wrap; word-break: break-word; flex: 1; }
    .cmd-target { background: #1e40af; color: white; border-radius: 3px; padding: 1px 6px; font-size: 10px; margin-right: 4px; font-family: monospace; }
    .cmd-why { font-size: 12px; color: #64748b; width: 100%; padding-left: 24px; }
    .feature-card { background: #f0fdf4; border: 1px solid #86efac; border-radius: 8px; padding: 16px; }
    .pattern-card { background: #f0f9ff; border: 1px solid #7dd3fc; border-radius: 8px; padding: 16px; }
    .copyable-prompt-section { margin-top: 10px; padding-top: 10px; border-top: 1px solid #e2e8f0; }
    .copyable-prompt-row { display: flex; align-items: flex-start; gap: 8px; }
    .copyable-prompt { flex: 1; background: #f8fafc; padding: 10px 12px; border-radius: 4px; font-family: inherit; font-size: 12px; color: #334155; border: 1px solid #e2e8f0; white-space: pre-wrap; }
    .prompt-label { font-size: 11px; font-weight: 600; color: #64748b; margin-bottom: 6px; }
    .copy-btn { background: #e2e8f0; border: none; border-radius: 4px; padding: 4px 10px; font-size: 11px; cursor: pointer; color: #475569; flex-shrink: 0; }
    .charts-row { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin: 20px 0; }
    .chart-card { background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }
    .matrix-card { grid-column: 1 / -1; }
    .chart-title { font-size: 13px; font-weight: 600; color: #64748b; margin-bottom: 12px; }
    .bar-row { display: flex; align-items: center; margin-bottom: 6px; }
    .bar-label { width: 130px; font-size: 11px; color: #475569; flex-shrink: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .bar-track { flex: 1; height: 6px; background: #f1f5f9; border-radius: 3px; margin: 0 8px; }
    .bar-fill { height: 100%; border-radius: 3px; }
    .bar-value { width: 40px; font-size: 11px; font-weight: 500; color: #64748b; text-align: right; }
    .empty { color: #94a3b8; font-size: 13px; }
    .horizon-card { background: linear-gradient(135deg, #faf5ff, #f5f3ff); border: 1px solid #c4b5fd; border-radius: 8px; padding: 16px; }
    .horizon-card .card-title { color: #5b21b6; }
    .horizon-tip { font-size: 13px; color: #6b21a8; background: rgba(255,255,255,.6); padding: 8px 12px; border-radius: 4px; margin-top: 8px; }
    .feedback-evidence { font-size: 12px; color: #64748b; margin-top: 8px; }
    .fun-ending { background: linear-gradient(135deg, #fef3c7, #fde68a); border: 1px solid #fbbf24; border-radius: 12px; padding: 24px; margin-top: 40px; text-align: center; }
    .fun-headline { font-size: 18px; font-weight: 600; color: #78350f; margin-bottom: 8px; }
    .fun-detail { font-size: 14px; color: #92400e; }
    @media (max-width: 640px) { .charts-row, .division-row { grid-template-columns: 1fr; } }
    """

    js = """
    function copyText(btn) {
      const code = btn.parentElement.querySelector('code') || btn.previousElementSibling;
      navigator.clipboard.writeText(code.textContent).then(() => {
        btn.textContent = '已复制!'; setTimeout(() => { btn.textContent = '复制'; }, 2000);
      });
    }
    function copyCmdItem(i) {
      const cb = document.getElementById('cmd-' + i);
      navigator.clipboard.writeText(cb.dataset.text.replace(/\\\\n/g, '\\n'));
      const btn = cb.parentElement.querySelector('.copy-btn');
      btn.textContent = '已复制!'; setTimeout(() => { btn.textContent = '复制'; }, 2000);
    }
    function copyAllCheckedClaudeMd() {
      const texts = [...document.querySelectorAll('.cmd-checkbox:checked')].map(cb => cb.dataset.text.replace(/\\\\n/g, '\\n'));
      navigator.clipboard.writeText(texts.join('\\n\\n---\\n\\n'));
      const btn = document.querySelector('.copy-all-btn');
      btn.textContent = '已复制 ' + texts.length + ' 条!'; btn.classList.add('copied');
      setTimeout(() => { btn.textContent = '复制选中项'; btn.classList.remove('copied'); }, 2500);
    }
    """

    js += ANCHOR_NAV_JS

    agents_label = " + ".join(AGENT_BADGE.get(a, (a,))[0] for a in by_agent)
    report_title = (agents_label if not multi_tool else "Agent") + " 使用洞察报告"
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent 使用洞察 — {esc(agents_label)}</title>
<style>{css}</style></head>
<body><div class="container">
<h1>{esc(report_title)}</h1>
<div class="subtitle">{esc(window_label)} · 生成于 {esc((agg.get('generated_at') or date.today().isoformat())[:10])}</div>
<div class="nav-toc">{toc_html}</div>
<div class="stats-row">{stats_html}</div>
{scope_html}
{glance_html}
{tool_table}
{areas_html}
{style_html}
{tc_html}
{ww_html}
{fr_html}
{sg_html}
{cw_html}
{oh_html}
{knowledge_html}
{infrastructure_html}
{model_effort_html}
{chart_section_html}
{fe_html}
{sources_html}
<script>{js}</script>
</div></body></html>"""

    doc = link_source_returns(doc)

    out = args.out or os.path.join(home, "reports", f"report-{date.today().isoformat()}.html")
    inventory_outputs = []
    if args.knowledge_inventory:
        inventory_outputs = write_inventory(inventory, os.path.dirname(os.path.abspath(out)), css, os.path.basename(out))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(doc)
    os.chmod(out, 0o600)
    print(json.dumps({"report": out, "bytes": len(doc),
                      "sections_rendered": sorted(ins.keys()), "inventory_outputs": inventory_outputs}, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
