"""Synthetic Antigravity caches and evidence only. No real session roots."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from collect import ParsedSession, SCHEMA_BY_AGENT, analysis_window, compute_meta, parse_ts

WINDOW = analysis_window(as_of="2026-10-01T00:00:00Z")
AGY = "antigravity"


class AntigravityReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def write(self, file, value):
        path = self.home / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def report(self, *args):
        def invoke(script, *extra):
            return subprocess.run([sys.executable, str(SCRIPTS / script), "--home", str(self.home), *extra],
                                  check=True, text=True, capture_output=True).stdout
        result = json.loads(invoke("aggregate.py", *args))
        invoke("render.py", "--out", str(self.home / "report.html"))
        return (result, json.loads((self.home / "work/aggregated.json").read_text()),
                (self.home / "work/insight-context.md").read_text(), (self.home / "report.html").read_text())

    def test_cache_respects_identity_channels_sources_and_unknown_metrics(self):
        keys = []
        for agent, sid, channel, minutes in [
            ("codex", "same", None, [1, 3]), (AGY, "same", "root", [2]),
            (AGY, "fork", "branch", [5]), (AGY, "cli", "cli", [6]), (AGY, "other", "root", [7]),
        ]:
            events = [{"kind": "user", "ts": parse_ts(f"2026-09-10T10:{m:02}:00Z"), "text": sid} for m in minutes]
            if agent == AGY:
                events.extend({"kind": "assistant_text", "ts": events[0]["ts"], "text": str(n),
                               "model": channel} for n in range(3))
            session = ParsedSession(agent, sid, "", events, events[0]["ts"], events[-1]["ts"],
                                    source=channel, source_audit={"channel": channel, "possible_automation": sid == "same"})
            meta = compute_meta(session, {"sha256": "a" * 64})
            meta.update(analysis_window=WINDOW)
            if agent == "codex":
                meta.update(models={"native": 2}, tool_errors=2, git_commits=3)
            self.write(f"cache/meta/{agent}/{sid}.json", meta)
            if sid != "other":
                keys.append([agent, sid])
        self.write("work/collect-summary.json", {"analysis_window": WINDOW, "facet_window_days": 30,
                                                "included_meta_keys": keys})
        self.assertEqual(SCHEMA_BY_AGENT[AGY], 16)  # The Codex-only change must not requeue AGY facets.
        facet = dict(_parser_schema_version=SCHEMA_BY_AGENT[AGY], _analysis_window=WINDOW, _source_sha256="a" * 64,
                     session_id="same", underlying_goal="task", outcome="fully_achieved", brief_summary="verified",
                     goal_categories={}, user_satisfaction_counts={}, friction_counts={})
        self.write(f"cache/facets/{AGY}/same.json", facet)
        self.write(f"cache/facets/{AGY}/fork.json", dict(facet, session_id="fork", _source_sha256="b" * 64))
        summary, agg, context, html = self.report()
        self.assertEqual(summary["by_agent"], {AGY: 2, "codex": 1})
        self.assertEqual(summary["facets_used"], 1)
        self.assertEqual(summary["stale_source_facets_ignored"], 1)
        self.assertEqual(summary["out_of_collection_metas_ignored"], 1)
        self.assertIsNone(summary["handoff_direction_counts"])
        self.assertEqual(summary["cross_tool_overlap_events"], 1)
        self.assertEqual(agg["cross_tool"]["project_tool_matrix"], {})
        self.assertEqual(agg["combined"]["models"], {"native": 2})
        self.assertEqual(agg["by_agent"][AGY]["agy_response_models"], {"root": 3, "branch": 3})
        self.assertEqual(agg["internal_model_effort"]["agy_response_models"], {"cli": 3})
        self.assertEqual(agg["internal_breakdown"]["auto_review"], 0)
        self.assertEqual(agg["by_agent"]["codex"]["total_tool_errors"], 2)
        for key in ("total_input_tokens", "total_tool_errors", "git_commits"):
            self.assertIsNone(agg["by_agent"][AGY][key])
            self.assertIsNone(agg["combined"][key])
        self.assertIn("verified", context)
        for text in ("主对话 1 个", "分支对话 1 个", "CLI 内部执行 1 个", "1 个会话可能来自自动化"):
            self.assertIn(text, html)
        self.write(f"cache/facets/{AGY}/same.json", dict(facet, _parser_schema_version=SCHEMA_BY_AGENT[AGY] - 1))
        self.write(f"cache/facets/{AGY}/fork.json", dict(facet, session_id="fork", _analysis_window={}))
        summary, _, context, _ = self.report()
        self.assertEqual(summary["stale_antigravity_facets_ignored"], 1)
        self.assertEqual(summary["stale_window_facets_ignored"], 1)
        self.assertEqual(summary["facets_used"], 0)
        self.assertNotIn("verified", context)

    def test_semantic_samples_survive_missing_or_partial_cross_tool_metrics(self):
        bundle = {"schema_version": 1, "generated_at": WINDOW["as_of"],
                  "selection": {"method": "sample", "limits": "bounded"},
                  "sources": [{"id": "S1", "locator": "synthetic"}],
                  "metrics": {"by_agent": {
                      AGY: {"agy_response_models": {"visible-model": 5}, "agy_channels": {"root": 2}},
                      "codex": {"models": {"native-model": 2}}, "claude-code": {"models": {"message-model": 3}}}}}
        self.write("work/insights/tool_comparison.json", {"narrative": "synthetic-comparison"})
        self.write("work/insights/cross_tool_workflows.json", {
            "observed_patterns": [{"title": "sample-workflow", "evidence": "bounded example（S1）"}]})
        for overlap in (None, 0, 2):
            if overlap is not None:
                bundle["metrics"]["cross_tool"] = {"overlap": {"cross_tool_overlap_events": overlap}}
            summary, _, context, html = self.report("--evidence-bundle", self.write("bundle.json", bundle))
            self.assertEqual(summary["cross_tool_overlap_events"], overlap)
            self.assertIsNone(summary["handoff_direction_counts"])
            for text in ("Antigravity", "visible-model", "native-model", "message-model"):
                self.assertIn(text, html)
                self.assertIn(text, context)
            self.assertIn("synthetic-comparison", html)
            self.assertNotIn("Claude Code vs Codex", html)
            self.assertIn("sample-workflow", html)
            self.assertIn('href="#source-S1"', html)
            self.assertIn("缺少总体交接统计", html)
            if overlap is None:
                self.assertNotIn("跨工具消息交错涉及", html)
            else:
                self.assertIn(f"跨工具消息交错涉及 {overlap} 对会话", html)
                self.assertIn("不能证明同一事项", html)


if __name__ == "__main__":
    unittest.main()
