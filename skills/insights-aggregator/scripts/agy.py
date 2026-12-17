"""Local Antigravity visible conversation exports. No reasoning or tool payloads in events."""
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile


@contextmanager
def _database(path):
    # A read-only connection to a live WAL may still write -shm. Replay the pair
    # in a private directory instead. Never open a missing source for creation.
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        def state():
            return [(s.st_ino, s.st_mtime_ns, s.st_size) for s in (path.stat(), wal.stat())]

        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(2):
                before = state()
                copy = Path(shutil.copyfile(path, Path(tmp) / path.name))
                shutil.copyfile(wal, Path(tmp) / wal.name)
                if state() == before:
                    break
            else:
                raise OSError("AGY database changed during snapshot")
            with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as db:
                yield db
    else:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            yield db


def _fields(blob):
    """Read one protobuf metadata level, without decoding any step payload."""
    pos = 0

    def number():
        nonlocal pos
        value = 0
        for shift in range(0, 70, 7):
            if pos >= len(blob):
                break
            byte = blob[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("bad varint")

    if not isinstance(blob, bytes):
        raise ValueError("bad metadata")
    fields = {}
    while pos < len(blob):
        key, wire = divmod(number(), 8)
        if not key or wire not in (0, 1, 2, 5):
            raise ValueError("unsupported metadata")
        if wire == 0:
            fields[key] = number()
            continue
        length = number() if wire == 2 else {1: 8, 5: 4}[wire]
        if length > len(blob) - pos:
            raise ValueError("truncated metadata")
        fields[key] = blob[pos:pos + length]
        pos += length
    return fields


def _index(root, issues):
    path = root / "conversation_summaries.db"
    if not path.is_file():
        issues.append(dict(host=root.name, reason="missing_index"))
        return {}, {}
    try:
        with _database(path) as db:
            summaries = {sid: (depth, parent, source) for sid, depth, parent, source in db.execute(
                "SELECT conversation_id, nesting_depth, parent_conversation_id, source "
                "FROM conversation_summaries")}
            branches = dict(db.execute("SELECT conversation_id, parent_id FROM conversation_parents"))
            if not all(isinstance(sid, str) and sid for sid in summaries.keys() | branches.keys()):
                raise ValueError("invalid conversation id")
            return summaries, branches
    except (OSError, sqlite3.Error, ValueError):
        issues.append(dict(host=root.name, reason="unreadable_index"))
        return {}, {}


def _metadata(path, sid):
    """Resolve child, fork and step provenance. A branch can store parent steps in SQLite only."""
    with _database(path) as db:
        tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "trajectory_metadata_blob" in tables:
            row = db.execute("SELECT data FROM trajectory_metadata_blob LIMIT 1").fetchone()
            fields = _fields(row[0]) if row else {}
            if fields.get(5) and fields[5] != sid.encode() and 8 in fields:
                return None
        source = None
        if "trajectory_meta" in tables:
            row = db.execute("SELECT source FROM trajectory_meta LIMIT 1").fetchone()
            source = row[0] if row else None

        parents = []
        for data, in db.execute("SELECT data FROM parent_references ORDER BY idx"):
            # Field 1 is a trajectory id. Only field 6 denotes a conversation.
            parent = _fields(data).get(6)
            if not isinstance(parent, bytes) or not parent:
                raise ValueError("unknown reference")
            if parent != sid.encode():
                parents.append(parent.decode("ascii"))

        owned, foreign, unmarked = [], [], []
        has_meta = any(r[1] == "metadata" for r in db.execute("PRAGMA table_info(steps)"))
        column = "metadata" if has_meta else "NULL"
        for step, raw in db.execute(
                f"SELECT idx, {column} FROM steps WHERE step_type IN (14,15) ORDER BY idx"):
            origin = _fields(_fields(raw).get(20, b"")).get(4) if raw else None
            if type(step) is not int or step < 0 or (origin and not isinstance(origin, bytes)):
                raise ValueError("invalid step identity")
            if not origin:
                unmarked.append(step)
            (foreign if origin and origin != sid.encode() else owned).append(step)
    return dict(trajectory_source=source, possible_automation=source == 19,
                fork_parent=parents[-1] if parents else None, db_steps=owned,
                foreign_steps=foreign, unmarked_steps=unmarked)


def _digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def agy_scan(base):
    """Read the two indexes under a Gemini home. Return cache identities, never event bodies."""
    main, cli = (Path(base).expanduser() / name for name in ("antigravity", "antigravity-cli"))
    issues = []
    summaries, branches = _index(main, issues)
    cli_summaries, cli_branches = _index(cli, issues)
    files = defaultdict(dict)
    for root in (main, cli):
        for path in (root / "brain").glob("*/.system_generated/logs/transcript_full.jsonl"):
            files[path.parents[2].name][root] = path
    diag = dict(exports=sum(map(len, files.values())), issues=issues, children_excluded=0,
                summary_mirrors=len(summaries.keys() & cli_summaries.keys()), duplicate_exports=0)
    indexed = summaries.keys() | branches.keys() | cli_summaries.keys() | cli_branches.keys()
    for sid in sorted(indexed - files.keys()):
        issues.append(dict(session_id=sid, reason="missing_export"))

    candidates = {}
    for sid, paths in sorted(files.items()):
        def skip(reason):
            issues.append(dict(session_id=sid, reason=reason))

        if sid not in indexed:
            skip("unknown_owner")
            continue
        if sid in branches or sid in cli_branches:
            parent = branches.get(sid) or cli_branches.get(sid)
            if (sid in summaries or sid in cli_summaries or parent not in indexed or sid == parent
                    or branches.get(sid, parent) != cli_branches.get(sid, parent)):
                skip("unknown_branch_parent")
                continue
            channel = "branch" if sid in branches else "cli"
        else:
            # The CLI index can also mirror desktop conversations, and vice versa.
            records = [table[sid] for table in (summaries, cli_summaries) if sid in table]
            if any(depth or par for depth, par, _ in records):
                diag["children_excluded"] += 1
                continue
            depth, _, source = records[0]
            if depth != 0 or not isinstance(source, str) or (source and not source.endswith("_CLI")):
                skip("unknown_source")
                continue
            if sid not in summaries and cli not in paths:
                skip("unknown_owner")
                continue
            channel = "cli" if source or main not in paths else "root"
            parent = None

        root = cli if channel == "cli" and cli in paths else main if main in paths else cli
        path = paths[root]
        database = root / "conversations" / f"{sid}.db"
        if not database.is_file():
            skip("missing_database")
            continue
        try:
            meta = _metadata(database, sid)
        except (sqlite3.Error, OSError, ValueError, TypeError):
            skip("unreadable_database")
            continue
        if meta is None:
            diag["children_excluded"] += 1
            continue
        if meta["trajectory_source"] not in (None, 1, 17, 19):
            skip("unknown_source")
            continue
        if meta["trajectory_source"] == 17:
            channel = "cli"
        if parent and meta["fork_parent"] not in (None, parent):
            skip("conflicting_parents")
            continue
        if not parent:
            parent = meta["fork_parent"]
        try:
            stat = path.stat()
            digest = _digest(path)
            if len(paths) > 1:
                if any(_digest(other) != digest for other in paths.values() if other != path):
                    skip("conflicting_exports")
                    continue
                diag["duplicate_exports"] += 1
        except OSError:
            skip("unreadable_export")
            continue
        if not stat.st_size:
            skip("empty_export")
            continue
        candidates[sid] = dict(agent="antigravity", session_id=sid, path=str(path),
                               size=stat.st_size, mtime_ns=stat.st_mtime_ns, mtime=stat.st_mtime,
                               channel=channel, parent_id=parent, transcript_sha256=digest, **meta)

    infos = []
    for info in candidates.values():
        # Compare against the immediate parent's *raw* revised transcript, even for a fork of a fork.
        if info["channel"] == "branch" and info["parent_id"] not in candidates:
            issues.append(dict(session_id=info["session_id"], reason="unknown_branch_parent"))
            continue
        if info["channel"] != "branch" and info["parent_id"]:
            parent = candidates.get(info["parent_id"])
            if parent is None:
                issues.append(dict(session_id=info["session_id"], reason="missing_fork_parent"))
                continue
            info["parent_source"] = {k: parent[k] for k in ("path", "transcript_sha256")}
        identity = json.dumps(info, sort_keys=True).encode()
        info["sha256"] = hashlib.sha256(identity).hexdigest()
        infos.append(info)
    diag["channels"] = dict(Counter(i["channel"] for i in infos))
    return infos, diag


def _visible(source):
    """Resolve revisions by physical order first; keep physical line locators through blank lines."""
    digest = hashlib.sha256()
    latest = {}
    audit = dict(superseded_user_lines=[], empty_user_lines=[], non_explicit_input_lines=[],
                 missing_request_lines=[], blank_response_lines=[], end_with_text=False)
    with open(source["path"], "rb") as handle:
        for line, data in enumerate(handle, 1):
            digest.update(data)
            if not data.strip():
                continue
            try:
                row = json.loads(data)
                step = row["step_index"]
                stamp = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
                if type(step) is not int or step < 0 or stamp.tzinfo is None or not isinstance(row["type"], str):
                    raise ValueError
                stamp = stamp.astimezone(timezone.utc)
            except (TypeError, KeyError, ValueError, AttributeError, OverflowError, RecursionError):
                raise ValueError(f"invalid AGY export at line {line}") from None
            old = latest.get(step)
            if old and old[1] == "USER_INPUT":
                audit["superseded_user_lines"].append(old[0])
            kind, text = row["type"], row.get("content") or ""
            if kind in ("USER_INPUT", "PLANNER_RESPONSE") and not isinstance(text, str):
                raise ValueError(f"invalid AGY text at line {line}")
            event = None
            completed = kind == "PLANNER_RESPONSE" and row.get("status") == "DONE"
            audit["end_with_text"] = completed and bool(text.strip())
            if kind == "USER_INPUT":
                if row.get("source") != "USER_EXPLICIT":
                    audit["non_explicit_input_lines"].append(line)
                else:
                    match = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", text, re.S)
                    if not match:
                        audit["missing_request_lines"].append(line)
                    elif not match[1].strip():
                        audit["empty_user_lines"].append(line)
                    else:
                        event = dict(kind="user", text=match[1].strip())
            elif audit["end_with_text"]:
                event = dict(kind="assistant_text", text=text)
            elif completed and text:
                audit["blank_response_lines"].append(line)
            if event:
                event.update(ts=stamp, step=step, line=line, has_tools=bool(row.get("tool_calls")),
                             model=row.get("model") if isinstance(row.get("model"), str) else None)
            latest[step] = (line, kind, event, stamp)
    if digest.hexdigest() != source["transcript_sha256"]:
        raise ValueError("AGY transcript changed after scan")
    if not latest:
        raise ValueError("empty AGY transcript")
    return latest, audit


def agy_parse(info, session_cls):
    """Parse the current export. Call collect.project_window only after resolving ownership."""
    latest, audit = _visible(info)
    channel = info["channel"]
    audit.update({k: info[k] for k in ("channel", "parent_id", "trajectory_source",
                                       "possible_automation", "path", "transcript_sha256")})
    audit["unrepresented_db_steps"] = sorted(set(info["db_steps"]) - latest.keys())
    audit["inherited_lines"] = []
    audit["origin_only_lines"] = []
    audit["inherited_input_timestamps"] = []

    def key(event):
        return event["ts"], event["kind"], event["text"]

    copies = Counter()
    if info.get("parent_source"):
        parent, _ = _visible(info["parent_source"])
        copies.update(key(event) for _, _, event, _ in parent.values() if event)
        audit["parent_source"] = info["parent_source"]
    foreign = set(info["foreign_steps"])
    native = set(info["db_steps"]) - set(info["unmarked_steps"])
    events = []
    for step, (_, _, event, _) in sorted(latest.items()):
        if not event:
            continue
        identity = key(event)
        # A fork may rewrite its conversation id inside a copied reply. Native
        # origin outranks text equality; use paired exact matches only as fallback.
        if step in foreign or (step not in native and copies[identity]):
            if copies[identity]:
                copies[identity] -= 1
            else:
                audit["origin_only_lines"].append(event["line"])
            audit["inherited_lines"].append(event["line"])
            if event["kind"] == "user":
                audit["inherited_input_timestamps"].append(event["ts"].isoformat())
        else:
            events.append(event)
    audit["inherited_inputs"] = len(audit["inherited_input_timestamps"])
    audit["no_explicit_inputs"] = not any(e["kind"] == "user" for e in events)
    stamps = [e["ts"] for e in events] or [entry[3] for entry in latest.values()]
    return session_cls("antigravity", info["session_id"], "", events, min(stamps), max(stamps),
                       source=channel, thread_source="exec" if channel == "cli" else "user",
                       source_audit=audit)
