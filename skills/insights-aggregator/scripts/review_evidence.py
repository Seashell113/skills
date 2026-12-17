#!/usr/bin/env python3
"""Read selected visible messages from a frozen local review index. No network or model."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile


def index_valid(path, expected):
    if not expected:
        return False
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected
    except OSError:
        return False


def index_session(directory, session, meta):
    """No tools, hidden text, or attachments. Context outside the window is not indexed."""
    directory = Path(directory) / session.agent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as out:
        for n, event in enumerate(session.events):
            if event["kind"] not in ("user", "assistant_text"):
                continue
            row = {k: event[k] for k in ("file", "line", "step", "phase", "native_phase", "interaction", "turn_id", "native_id", "model")
                   if event.get(k) is not None}
            row.update(ts=event["ts"].astimezone(timezone.utc).isoformat(timespec="microseconds"),
                       role="user" if event["kind"] == "user" else "assistant",
                       index=n, text=event["text"])
            data = (json.dumps(row, ensure_ascii=False) + "\n").encode()
            digest.update(data)
            out.write(data)
    os.replace(out.name, directory / (session.session_id + ".jsonl"))
    meta["review_sha256"] = digest.hexdigest()


def review(home, sessions, terms, context, after=None, until=None):
    summary = json.loads((home / "work/collect-summary.json").read_text(encoding="utf8"))
    if not summary.get("review_index"):
        raise ValueError("collect with --review-index first")
    missing, results = set(sessions), []
    for agent, sid in summary["included_meta_keys"]:
        key = f"{agent}/{sid}"
        if sessions and key not in sessions:
            continue
        meta = json.loads((home / "cache/meta" / agent / (sid + ".json")).read_text(encoding="utf8"))
        if meta.get("is_internal") or not meta.get("has_window_activity"):
            continue
        missing.discard(key)
        raw = (home / "cache/review" / agent / (sid + ".jsonl")).read_bytes()
        if (meta.get("analysis_window") != summary["analysis_window"]
                or meta.get("agent") != agent or meta.get("session_id") != sid
                or hashlib.sha256(raw).hexdigest() != summary["review_index"].get(key)):
            raise ValueError("review index changed, rerun collect: " + key)
        rows = [json.loads(row) for row in raw.splitlines()]
        rows = [r for r in rows if (not after or r["ts"] > after) and (not until or r["ts"] <= until)]
        hits = {i for i, r in enumerate(rows)
                if not terms or any(t.casefold() in r["text"].casefold() for t in terms)}
        selected = {j for i in hits for j in range(max(0, i-context), min(len(rows), i+context+1))}
        for i in sorted(selected):
            results.append(dict(session=key, match=i in hits, **rows[i]))
    if missing:
        raise ValueError("not in this non-internal collection: " + ", ".join(sorted(missing)))
    return sorted(results, key=lambda r: (r["ts"], r["session"], r["index"]))


def stamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("include a UTC offset")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, default=Path.home() / ".agent-insights")
    p.add_argument("--session", action="append", default=[], help="agent/session_id, repeatable")
    p.add_argument("--query", action="append", default=[], help="literal phrase, repeat for OR")
    p.add_argument("--context", type=int, default=2, help="adjacent visible messages on each side")
    p.add_argument("--after", type=stamp, help="exclusive ISO timestamp with offset")
    p.add_argument("--until", type=stamp, help="inclusive ISO timestamp with offset")
    p.add_argument("--locators-only", action="store_true")
    a = p.parse_args()
    if not (a.session or a.query) or any(not t.strip() for t in a.query) or a.context < 0:
        p.error("specify --session or a nonempty --query, and nonnegative context")
    if a.after and a.until and a.after >= a.until:
        p.error("--after must be earlier than --until")
    try:
        for row in review(a.home, a.session, a.query, a.context, a.after, a.until):
            if a.locators_only:
                del row["text"]
            print(json.dumps(row, ensure_ascii=False))
    except (ValueError, OSError) as error:
        p.error(str(error))


if __name__ == "__main__":
    main()
