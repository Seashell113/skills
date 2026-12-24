"""Local fixtures for the cross-tool review and fragmented Codex rollouts."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from collect import codex_parse, codex_scan, compute_meta, parse_source
from codex_visible import user_text
from review_evidence import review, stamp

A, B = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


def row(minute, kind, **payload):
    return dict(timestamp=f"2026-02-01T10:{minute:02d}:00Z", type=kind, payload=payload)


def completed(minute, who, text, turn="t1", uid="u1", **kwargs):
    return row(minute, "event_msg", type="item_completed", turn_id=turn, thread_id=A,
               item=dict(type=who, id=uid, content=[dict(type="text" if who == "UserMessage" else "Text",
                                                         text=text)], **kwargs))


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")


class VisibleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "out"
        self.sessions = self.root / "sessions"
        self.sessions.mkdir()
        self.base = self.sessions / f"rollout-test-{A}.jsonl"
        self.part = self.sessions / f"rollout-test-{A}_{B}.jsonl"
        self.meta = row(0, "session_meta", id=A, thread_source="user")
        write(self.base, [self.meta, row(1, "turn_context", turn_id="t1", model="model"),
                          completed(1, "UserMessage", "article-7"),
                          row(2, "response_item", type="message", role="assistant", id="a1",
                              content=[dict(type="output_text", text="raw copy")]),
                          completed(2, "AgentMessage", "visible revision", uid="a1"),
                          row(3, "response_item", type="function_call", call_id="call_q",
                              name="request_user_input_async", arguments='{"detail":"not indexed"}'),
                          completed(3, "AgentMessage", "which one?", uid="call_q", phase="final_answer")])
        write(self.part, [self.meta, row(5, "turn_context", turn_id="t2", model="model"),
                          completed(5, "UserMessage", "revise the title", turn="t2", uid="u2")])

    def collect(self, *args):
        return json.loads(subprocess.check_output(
            [sys.executable, "-B", str(SCRIPTS / "collect.py"), "--home", str(self.home),
             "--claude-dir", str(self.root / "empty"), "--codex-dir", str(self.root),
             "--since", "2026-02-01T09:00:00Z", "--as-of", "2026-02-01T11:00:00Z", *args]))

    def test_visible_revisions_and_interactions_in_one_logical_thread(self):
        info, = codex_scan(self.root)
        session = parse_source(info, {A: info})
        self.assertEqual(compute_meta(session, info)["user_message_count"], 2)
        summary = self.collect("--review-index")
        self.assertEqual(summary["root_sessions_in_window"], 1)
        transcript = (self.home / "transcripts/codex" / (A + ".txt")).read_text()
        self.assertIn(self.part.name, transcript)
        self.assertNotIn("raw copy", transcript)
        hits = review(self.home, [], ["ARTICLE-7"], 3)
        self.assertEqual([r["role"] for r in hits], ["user", "assistant", "assistant", "user"])
        self.assertEqual((hits[2]["phase"], hits[2]["native_phase"], hits[2]["interaction"]),
                         ("interaction", "final_answer", "request_user_input_async"))
        self.assertNotIn("not indexed", str(hits))
        self.assertEqual(hits[-1]["file"], self.part.name)
        self.assertEqual([r["text"] for r in review(self.home, ["codex/" + A], [], 0,
                                                   stamp("2026-02-01T18:03:00+08:00"))],
                         ["revise the title"])
        with self.assertRaises(ValueError):
            review(self.home, ["antigravity/" + A], [], 0)
        subprocess.run([sys.executable, "-B", str(SCRIPTS / "aggregate.py"), "--home", str(self.home)],
                       check=True, capture_output=True)
        agg = json.loads((self.home / "work/aggregated.json").read_text())
        self.assertIsNone(agg["window"]["days"])
        self.assertEqual(agg["by_agent"]["codex"]["total_messages"], 2)

    def test_index_integrity_cache_and_changed_continuation(self):
        self.collect()
        with self.assertRaises(ValueError):
            review(self.home, [], ["title"], 0)
        self.assertEqual(self.collect("--review-index")["parsed_now"], 1)
        self.assertEqual(self.collect("--review-index")["from_cache"], 1)
        dest = self.home / "cache/review/codex" / (A + ".jsonl")
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        dest.write_bytes(b"")
        with self.assertRaises(ValueError):
            review(self.home, [], ["title"], 0)
        self.assertEqual(self.collect("--review-index")["parsed_now"], 1)
        write(self.part, [self.meta, completed(6, "UserMessage", "newer reply", "t3", "u3")])
        self.assertEqual(self.collect("--review-index")["parsed_now"], 1)
        self.assertEqual(review(self.home, [], ["reply"], 0)[0]["line"], 2)

    def test_reject_ambiguous_fragment_and_mismatched_id(self):
        write(self.part, [self.meta, row(1, "turn_context", turn_id="t1", model="model")])
        self.assertEqual(self.collect()["parse_failed_or_meta"], 1)
        write(self.part, [row(1, "session_meta", id=B)])
        self.assertEqual(self.collect()["root_sessions_in_window"], 0)

    def test_fork_orphan_abort_and_legacy_stream(self):
        start = row(2, "event_msg", type="task_started", turn_id="local")
        abort = row(1, "event_msg", type="turn_aborted", reason="interrupted", turn_id="parent")
        header = row(0, "session_meta", id=A, forked_from_id=B)
        write(self.base, [header, abort, start,
                          row(3, "event_msg", type="turn_aborted", reason="interrupted", turn_id="local")])
        session = codex_parse(self.base, A)
        self.assertEqual(session.source_audit["orphan_interrupt_lines"], [2])
        self.assertEqual(compute_meta(session, {})["user_interruptions"], 1)
        write(self.base, [header, abort])
        self.assertEqual(compute_meta(codex_parse(self.base, A), {})["user_interruptions"], 1)

    def test_exec_is_not_a_user_session(self):
        write(self.base, [row(0, "session_meta", id=A, source="exec", originator="Desktop"),
                          completed(1, "UserMessage", "automated")])
        self.assertTrue(compute_meta(codex_parse(self.base, A), {})["is_internal"])

    def test_heartbeat_run_now_is_not_a_user_input_in_either_format(self):
        for marker in ("automation_heartbeat_run_now", "<automation_heartbeat_run_now>",
                       '<automation_heartbeat_run_now id="job">run\nnow</automation_heartbeat_run_now>'):
            with self.subTest(marker=marker):
                write(self.base, [self.meta, row(1, "event_msg", type="user_message", message=marker),
                                  completed(1, "UserMessage", marker)])
                self.assertEqual(compute_meta(codex_parse(self.base, A), {})["user_message_count"], 0)

    def test_heartbeat_run_now_keeps_one_delivery_and_real_followup(self):
        marker = "<automation_heartbeat_run_now>run</automation_heartbeat_run_now>"
        question = "automation_heartbeat_run_now 是什么？"
        write(self.base, [self.meta, completed(1, "UserMessage", marker),
                          completed(1, "AgentMessage", marker, uid="control"),
                          row(2, "response_item", type="message", role="assistant", id="a1",
                              content=[dict(type="output_text", text="result")]),
                          completed(2, "AgentMessage", "result", uid="a1", phase="final_answer"),
                          completed(3, "UserMessage", question, uid="u2")])
        session = codex_parse(self.base, A)
        meta = compute_meta(session, {})
        self.assertEqual((meta["user_message_count"], meta["assistant_message_count"]), (1, 1))
        self.assertEqual(meta["first_prompt"], question)
        self.assertEqual([e["text"] for e in session.events], ["result", question])
        mention = "请解释 <automation_heartbeat_run_now> 标签"
        self.assertEqual(user_text(mention), mention)

    def test_cached_heartbeat_count_is_recomputed_before_facet_selection(self):
        write(self.base, [self.meta, completed(1, "UserMessage", "automation_heartbeat_run_now")])
        self.collect("--review-index")
        path = self.home / "cache/meta/codex" / (A + ".json")
        old = json.loads(path.read_text())
        old.update(schema_version=16, user_message_count=2)
        path.write_text(json.dumps(old))
        summary = self.collect("--review-index")
        self.assertEqual(summary["parsed_now"], 1)
        self.assertEqual(summary["pending_facets"], 0)
        self.assertEqual(json.loads(path.read_text())["user_message_count"], 1)
        self.assertEqual([r["text"] for r in review(self.home, ["codex/" + A], [], 0)],
                         ["revise the title"])

    def test_keep_only_feedback(self):
        self.assertEqual(user_text('<send_user_message_question_reply>[{"answer":"yes","q":"no"}]</send_user_message_question_reply>'), "yes")
        self.assertEqual(user_text('context<response-annotations>[{"annotation":"fix","quote":"ignore"}]</response-annotations>## My request: here'), "fix\nhere")
        self.assertEqual(user_text('<appshot>hidden</appshot>## My request: here'), "here")
        self.assertEqual(user_text('<in-app-browser-context>other</in-app-browser-context> keep'), "keep")
        self.assertFalse(user_text('Automation: scheduled\nAutomation ID: job'))
        self.assertFalse(user_text('<heartbeat>scheduled</heartbeat>'))
        self.assertEqual(user_text('Automation: please discuss'), 'Automation: please discuss')

    def test_feedback_with_following_browser_context_or_multiple_appshots(self):
        annotation = '<response-annotations>[{"annotation":"earlier"}]</response-annotations>'
        browser = '# In app browser:\n<in-app-browser-context>hidden</in-app-browser-context>\n'
        self.assertEqual(user_text(annotation + browser + '## My request: fix'), 'earlier\nfix')
        self.assertEqual(user_text(annotation + browser + '## My request:'), 'earlier')
        screens = '# Applications mentioned by the user:\n<appshot>first</appshot><appshot>second</appshot>'
        self.assertEqual(user_text(screens + '## My request: only'), 'only')
        reply = '<send_user_message_question_reply>[{"answer":"yes"}]</send_user_message_question_reply>'
        self.assertEqual(user_text(reply + screens + '## My request: only'), 'yes\nonly')
