"""Synthetic Antigravity indexes, protobuf metadata and JSONL. No installed host needed."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from agy import agy_parse, agy_scan
from collect import ParsedSession, analysis_window, project_window


START = "2025-02-01T00:00:00Z"
MID = "2025-02-01T00:01:00Z"
END = "2025-02-01T00:02:00Z"


def user(step, text, stamp=MID):
    return dict(step_index=step, type="USER_INPUT", created_at=stamp, source="USER_EXPLICIT",
                content=f"<USER_REQUEST>{text}</USER_REQUEST>hidden context", status="DONE")


def reply(step, text, stamp=END, **attrs):
    return dict(dict(step_index=step, type="PLANNER_RESPONSE", created_at=stamp,
                     content=text, model="model-A", status="DONE"), **attrs)


def write(path, rows):
    path.write_bytes(b"".join((json.dumps(r).encode() if r else b"") + b"\n" for r in rows))


def sql(path, query, args=()):
    with closing(sqlite3.connect(path)) as db:
        db.execute(query, args)
        db.commit()


def field(tag, value):
    """Short length-delimited protobuf fields used by these fixtures."""
    return tag + bytes([len(value)]) + value


class AntigravityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "test # home"
        self.main = self.base / "antigravity"
        self.cli = self.base / "antigravity-cli"
        for host in (self.main, self.cli):
            (host / "conversations").mkdir(parents=True)
            db = host / "conversation_summaries.db"
            sql(db, "CREATE TABLE conversation_summaries(conversation_id, nesting_depth, "
                    "parent_conversation_id, source)")
            sql(db, "CREATE TABLE conversation_parents(conversation_id, parent_id)")

    def index(self, sid, host=None, depth=0, parent="", source=""):
        sql((host or self.main) / "conversation_summaries.db",
            "INSERT INTO conversation_summaries VALUES(?,?,?,?)", (sid, depth, parent, source))

    def export(self, sid, rows, host=None, fork=None, branch=None, trajectory_source=1):
        host = host or self.main
        path = host / "brain" / sid / ".system_generated/logs/transcript_full.jsonl"
        path.parent.mkdir(parents=True)
        write(path, rows)
        db = host / "conversations" / (sid + ".db")
        sql(db, "CREATE TABLE trajectory_meta(source)")
        sql(db, "INSERT INTO trajectory_meta VALUES(?)", (trajectory_source,))
        sql(db, "CREATE TABLE parent_references(idx, data)")
        sql(db, "CREATE TABLE steps(idx, step_type, metadata)")
        if branch:
            sql(host / "conversation_summaries.db", "INSERT INTO conversation_parents VALUES(?,?)",
                (sid, branch))
        if branch or fork:
            blob = field(b"\x0a", b"trajectory") + field(b"\x32", (branch or fork).encode())
            sql(db, "INSERT INTO parent_references VALUES(0,?)", (blob,))
        return path, db

    def scan(self):
        infos, diag = agy_scan(str(self.base))
        # Simulate a round-trip through a JSON cache.
        return {i["session_id"]: json.loads(json.dumps(i)) for i in infos}, diag

    def test_revisions_visible_fragments_and_window(self):
        self.index("main")
        path, db = self.export("main", [
            user(0, "past", START), None, user(1, "old"), user(1, "edited"),
            reply(2, "visible", tool_calls=[{"input": "hidden"}], thinking="hidden"),
            reply(3, "partial", status="ERROR"), reply(4, "second", model="model-B"),
            user(5, "replaced"), user(5, "future", "2025-02-01T00:02:01Z"),
        ], fork="main")
        sql(db, "INSERT INTO steps VALUES(6,15,NULL)")
        infos, diag = self.scan()
        self.assertFalse(diag["issues"])
        info = infos["main"]
        self.assertNotIn("edited", json.dumps(info))
        self.assertEqual(info["transcript_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        session = agy_parse(info, ParsedSession)
        data = project_window(session, analysis_window(since=START, as_of=END))
        self.assertEqual((data.source, data.thread_source), ("root", "user"))
        self.assertEqual([(e["step"], e["line"], e["text"]) for e in data.events],
                         [(1, 4, "edited"), (2, 5, "visible"), (4, 7, "second")])
        self.assertEqual([e["model"] for e in data.events[1:]], ["model-A", "model-B"])
        self.assertTrue(data.events[1]["has_tools"])
        self.assertNotIn("hidden", repr(data.events))
        self.assertEqual([e["kind"] for e in data.events], ["user", "assistant_text", "assistant_text"])
        audit = json.loads(json.dumps(session.source_audit))
        self.assertEqual(audit["superseded_user_lines"], [3, 8])
        self.assertEqual(audit["unrepresented_db_steps"], [6])
        self.assertFalse(audit["end_with_text"])

    def test_fork_exact_pairs_with_parent_cache_dependency_and_separate_branch(self):
        self.index("parent")
        self.index("fork")
        parent, _ = self.export("parent", [user(0, "same"), reply(1, "answer")])
        self.export("fork", [user(0, "same"), reply(1, "answer"), user(2, "same"),
                             user(3, "same", END)], fork="parent")
        _, db = self.export("branch", [user(5, "same")], branch="parent")
        origin = field(b"\xa2\x01", field(b"\x22", b"parent"))
        sql(db, "INSERT INTO steps VALUES(0,14,?)", (origin,))
        infos, _ = self.scan()
        fork = agy_parse(infos["fork"], ParsedSession)
        self.assertEqual((fork.source, fork.source_audit["parent_id"]), ("root", "parent"))
        self.assertEqual([e["line"] for e in fork.events], [3, 4])
        self.assertEqual(fork.source_audit["inherited_inputs"], 1)
        self.assertEqual(fork.source_audit["inherited_lines"], [1, 2])
        branch = agy_parse(infos["branch"], ParsedSession)
        self.assertEqual(branch.source, "branch")
        self.assertEqual([e["step"] for e in branch.events], [5])
        self.assertEqual(branch.source_audit["unrepresented_db_steps"], [])
        write(parent, [user(0, "changed")])
        with self.assertRaisesRegex(ValueError, "changed after scan"):
            agy_parse(infos["fork"], ParsedSession)
        new, _ = self.scan()
        self.assertNotEqual(new["fork"]["sha256"], infos["fork"]["sha256"])
        self.assertEqual(new["fork"]["transcript_sha256"], infos["fork"]["transcript_sha256"])
        parent.unlink()
        new, diag = self.scan()
        self.assertNotIn("fork", new)
        self.assertIn("missing_fork_parent", {issue["reason"] for issue in diag["issues"]})

    def test_native_origin_survives_rewritten_references_and_blank_responses(self):
        self.index("parent")
        self.index("fork")
        self.export("parent", [user(0, "same"), reply(1, "path/parent")])
        _, db = self.export("fork", [user(0, "same"), reply(1, "path/fork"), reply(2, " ")],
                            fork="parent")
        for step, source in enumerate((b"fork", b"parent")):
            origin = field(b"\xa2\x01", field(b"\x22", source))
            sql(db, "INSERT INTO steps VALUES(?,?,?)", (step, 14 + step, origin))
        infos, _ = self.scan()
        session = agy_parse(infos["fork"], ParsedSession)
        self.assertEqual([e["line"] for e in session.events], [1])
        self.assertEqual(session.source_audit["origin_only_lines"], [2])
        self.assertEqual(session.source_audit["blank_response_lines"], [3])
        self.assertFalse(session.source_audit["end_with_text"])

    def test_cli_mirrors_and_uncertain_ownership(self):
        for sid in ("main", "cli"):
            self.index(sid, self.cli)
            self.index(sid, source="CORTEX_TRAJECTORY_SOURCE_CLI" if sid == "cli" else "")
        self.export("main", [user(0, "request")], trajectory_source=19)
        self.export("cli", [user(0, "command")], host=self.cli, trajectory_source=17)
        mirror, _ = self.export("cli", [user(0, "command")])
        self.index("child", depth=1, parent="main")
        self.export("child", [user(0, "internal")])
        self.index("nested")
        _, db = self.export("nested", [user(0, "internal")])
        sql(db, "CREATE TABLE trajectory_metadata_blob(data)")
        sql(db, "INSERT INTO trajectory_metadata_blob VALUES(?)", (field(b"\x2a", b"main") + b"\x40\x01",))
        self.export("unindexed", [user(0, "unknown")])
        self.index("unsupported", source="NEW_SOURCE")
        self.export("unsupported", [user(0, "unknown")])
        infos, diag = self.scan()
        self.assertEqual(set(infos), {"main", "cli"})
        self.assertEqual(diag["summary_mirrors"], 2)
        self.assertEqual(diag["children_excluded"], 2)
        self.assertEqual(diag["duplicate_exports"], 1)
        self.assertEqual(diag["channels"], {"root": 1, "cli": 1})
        self.assertEqual({i["reason"] for i in diag["issues"]}, {"unknown_owner", "unknown_source"})
        self.assertEqual(agy_parse(infos["cli"], ParsedSession).thread_source, "exec")
        self.assertTrue(agy_parse(infos["main"], ParsedSession).source_audit["possible_automation"])
        write(mirror, [user(0, "other")])
        infos, diag = self.scan()
        self.assertNotIn("cli", infos)
        self.assertIn("conflicting_exports", {i["reason"] for i in diag["issues"]})

    def test_missing_corrupt_and_non_explicit(self):
        for sid in ("valid", "bad", "absent", "missing", "damaged", "empty"):
            self.index(sid)
        self.export("empty", [])
        _, db = self.export("missing", [user(0, "ignored")])
        db.unlink()
        _, db = self.export("damaged", [user(0, "ignored")])
        db.write_bytes(b"not sqlite")
        path, _ = self.export("bad", [user(0, "ignored")])
        with path.open("ab") as out:
            out.write(b'{"step_index":')
        self.export("valid", [user(0, "  "), dict(user(1, "internal"), source="SYSTEM"),
                              dict(user(2, "missing wrapper"), content="plain"), reply(3, "unpaired")])
        infos, diag = self.scan()
        self.assertEqual({i["reason"] for i in diag["issues"]},
                         {"missing_export", "missing_database", "unreadable_database", "empty_export"})
        with self.assertRaisesRegex(ValueError, "line 2"):
            agy_parse(infos["bad"], ParsedSession)
        session = agy_parse(infos["valid"], ParsedSession)
        self.assertEqual([e["kind"] for e in session.events], ["assistant_text"])
        self.assertEqual(session.source_audit["empty_user_lines"], [1])
        self.assertEqual(session.source_audit["non_explicit_input_lines"], [2])
        self.assertEqual(session.source_audit["missing_request_lines"], [3])
        self.assertTrue(session.source_audit["no_explicit_inputs"])
        self.assertFalse(db.with_name("missing.db").exists())
        infos, diag = agy_scan(self.base / "missing")
        self.assertFalse(infos)
        self.assertEqual([i["reason"] for i in diag["issues"]], ["missing_index"] * 2)
        self.assertFalse((self.base / "missing").exists())

    def test_read_only_index_with_uncheckpointed_wal(self):
        self.export("active", [user(0, "latest")])
        index = self.main / "conversation_summaries.db"
        with closing(sqlite3.connect(index)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("INSERT INTO conversation_summaries VALUES('active',0,'','')")
            conn.commit()
            files = [p for p in self.main.iterdir() if p.is_file()]
            before = {p: p.read_bytes() for p in files}
            infos, _ = self.scan()
            self.assertIn("active", infos)
            self.assertEqual(before, {p: p.read_bytes() for p in files})

            self.export("new", [user(0, "live")])
            copy = shutil.copyfile

            def during_copy(src, dest):
                result = copy(src, dest)
                if src == index and conn.total_changes == 1:
                    conn.execute("INSERT INTO conversation_summaries VALUES('new',0,'','')")
                    conn.commit()
                return result

            with patch("agy.shutil.copyfile", side_effect=during_copy):
                infos, diag = self.scan()
            self.assertFalse(diag["issues"])
            self.assertEqual(set(infos), {"active", "new"})

    def test_collect_opt_in_facet_requeue_and_aggregate(self):
        self.index("parent")
        self.index("fork")
        self.index("cli", self.cli)
        parent, _ = self.export("parent", [user(0, "carried")])
        self.export("fork", [user(0, "carried"), user(1, "new request"), user(2, "follow up", END),
                             reply(3, "visible")], fork="parent")
        self.export("branch", [user(1, "side")], branch="parent")
        self.export("cli", [user(0, "execute"), reply(1, "internal", model="cli-model")],
                    host=self.cli, trajectory_source=17)
        home = self.base / "output"

        def run(script, *options):
            result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), "--home", str(home),
                                     *options], check=True, capture_output=True, text=True)
            return json.loads(result.stdout)

        def collect(enabled=True):
            options = ["--agy-dir", str(self.base)] if enabled else []
            return run("collect.py", "--claude-dir", str(self.base / "absent"),
                       "--codex-dir", str(self.base / "absent"), "--since", START,
                       "--as-of", END, "--max-facets", "10", *options)

        def aggregate():
            run("aggregate.py")
            return json.loads((home / "work/aggregated.json").read_text())

        summary = collect()
        self.assertEqual(summary["antigravity_scan"]["channels"], {"root": 2, "branch": 1, "cli": 1})
        self.assertEqual(summary["parsed_now"], 4)
        pending = home / "work/pending_facets.json"
        task, = json.loads(pending.read_text())
        self.assertEqual((task["session_id"], task["user_message_count"]), ("fork", 2))
        transcript = Path(task["transcript_path"]).read_text()
        self.assertNotIn("carried", transcript)
        self.assertIn("L2", transcript)
        template = (SCRIPTS.parent / "prompts/facet-extraction.md").read_text()
        source_field = next(line.strip().rstrip(",") for line in template.splitlines()
                            if line.strip().startswith('"_source_sha256":'))
        source = json.loads("{" + source_field.replace("{{source_sha256}}", json.dumps(task["source_sha256"])) + "}")
        facet = dict(agent=task["agent"], session_id="fork", **source,
                     _analysis_window=task["analysis_window"], _user_message_count=2,
                     _parser_schema_version=task["parser_schema_version"], goal_categories={},
                     underlying_goal="synthetic task", outcome="fully_achieved",
                     brief_summary="synthetic", user_satisfaction_counts={}, friction_counts={})
        Path(task["facet_path"]).write_text(json.dumps(facet))
        hit = collect()
        self.assertEqual((hit["from_cache"], hit["pending_facets"]), (4, 0))
        agg = aggregate()
        group = agg["by_agent"]["antigravity"]
        self.assertEqual(group["agy_response_models"], {"model-A": 1})
        self.assertEqual(group["agy_channels"], {"root": 2, "branch": 1})
        self.assertEqual(group["total_messages"], 4)
        self.assertEqual(group["sessions_with_facets"], 1)
        self.assertEqual(agg["internal_breakdown"]["agy_cli"], 1)
        self.assertEqual(agg["internal_model_effort"]["agy_response_models"], {"cli-model": 1})

        # Same child bytes and input count. Only the parent's export has changed.
        write(parent, [user(0, "carried"), reply(1, "added")])
        changed = collect()
        self.assertEqual((changed["parsed_now"], changed["from_cache"]), (2, 2))
        new_task, = json.loads(pending.read_text())
        self.assertEqual(new_task["user_message_count"], 2)
        self.assertNotEqual(new_task["source_sha256"], task["source_sha256"])
        self.assertEqual(aggregate()["stale_source_facets_ignored"], 1)
        self.assertIsNone(collect(False)["antigravity_scan"])
        empty = aggregate()
        self.assertNotIn("antigravity", empty["by_agent"])
        self.assertEqual(empty["out_of_collection_metas_ignored"], 4)


if __name__ == "__main__":
    unittest.main()
