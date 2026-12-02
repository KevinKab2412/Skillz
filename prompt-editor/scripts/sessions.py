#!/usr/bin/env python3
"""Read-only search across the agent session transcripts stored on this machine.

Usage:
  sessions.py search <term> [<term> ...]   Sessions that mention any term, best match first
  sessions.py show <session>               What was said in one session
  sessions.py recent                       Recently active sessions, newest first

Stores read: Claude Code (~/.claude/projects), Codex (~/.codex/sessions), Pi
(~/.pi/agent/sessions) and Cursor (~/.cursor/projects/*/agent-transcripts).

Only what the user and the agent said is read. Tool output is added with --tools;
subagent and automated-review transcripts with --subagents. Injected instructions
(system reminders, AGENTS.md, environment context) are always left out, and so is a
Codex copy of a session whose original is still on disk in another store.

<session> is a session id, its first characters, or a transcript path.
Set AGENT_SESSIONS_HOME to read the stores under a different home directory.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# A line is decoded only when it looks like a conversation record or carries session metadata.
# Tool output makes up most of a large transcript, and this keeps it from being parsed.
CONVERSATION = re.compile(rb'"(?:type|role)"\s*:\s*"(?:user|assistant|message)"')
METADATA = re.compile(rb'"type"\s*:\s*"(?:custom-title|summary|session|session_info|session_meta)"')
TOOL_OUTPUT = re.compile(rb'"(?:tool_result|toolResult|function_call_output|custom_tool_call_output)"')

# Text a harness adds to a turn. None of it was typed by the user.
INJECTED = re.compile(
    r"<(system-reminder|environment_context|codex_internal_context|in-app-browser-context|skill"
    r"|manually_attached_skills|local-command-stdout|local-command-caveat|command-message"
    r"|task-notification|user_instructions|INSTRUCTIONS)\b[^>]*>.*?</\1>",
    re.S,
)
WRAPPER_TAGS = re.compile(r"</?(?:user_query|command-name|command-args)>")
SKIM_LINES = 400  # how far `recent` reads into a transcript looking for the first prompt


@dataclass
class Source:
    store: str
    path: Path
    subagent: bool = False


@dataclass
class Turn:
    role: str  # user, assistant or tool
    text: str
    when: str = ""


@dataclass
class Session:
    store: str
    path: Path
    subagent: bool = False
    id: str = ""
    title: str = ""
    cwd: str = ""
    copy_of: str = ""  # the original transcript, when this one is an import of it
    turns: list[Turn] = field(default_factory=list)


def home() -> Path:
    return Path(os.environ.get("AGENT_SESSIONS_HOME") or Path.home())


# --- where each store keeps its transcripts -------------------------------------------------

def claude_files(root: Path):
    projects = root / ".claude/projects"
    for path in projects.glob("*/*.jsonl"):
        yield Source("claude", path)
    for path in projects.glob("*/*/subagents/*.jsonl"):
        yield Source("claude", path, subagent=True)


def codex_files(root: Path):
    # A Codex subagent is an ordinary rollout file; its first record says so.
    for path in (root / ".codex/sessions").rglob("rollout-*.jsonl"):
        yield Source("codex", path)


def pi_files(root: Path):
    for path in (root / ".pi/agent/sessions").rglob("*.jsonl"):
        yield Source("pi", path)


def cursor_files(root: Path):
    projects = root / ".cursor/projects"
    for path in projects.glob("*/agent-transcripts/*/*.jsonl"):
        yield Source("cursor", path)
    for path in projects.glob("*/agent-transcripts/*/subagents/*.jsonl"):
        yield Source("cursor", path, subagent=True)


FILES = {"claude": claude_files, "codex": codex_files, "pi": pi_files, "cursor": cursor_files}


@functools.lru_cache(maxsize=None)
def codex_titles() -> dict:
    """Thread names by session id. A renamed thread has several rows; the last one wins."""
    titles = {}
    try:
        lines = (home() / ".codex/session_index.jsonl").read_text().splitlines()
    except OSError:
        return titles
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("id") and row.get("thread_name"):
            titles[row["id"]] = row["thread_name"]
    return titles


@functools.lru_cache(maxsize=None)
def codex_imports() -> dict:
    """Codex thread id -> the transcript it was imported from (a Claude Code or Cursor session)."""
    try:
        data = json.loads((home() / ".codex/external_agent_session_imports.json").read_text())
    except (OSError, ValueError):
        return {}
    records = data.get("records") if isinstance(data, dict) else None
    return {
        r["imported_thread_id"]: r["source_path"]
        for r in records or []
        if isinstance(r, dict) and r.get("imported_thread_id") and r.get("source_path")
    }


# --- turning one record into a turn -----------------------------------------------------------

def clean(text: str) -> str:
    text = WRAPPER_TAGS.sub(" ", INJECTED.sub("", text)).strip()
    return "" if text.startswith("# AGENTS.md instructions") else text


def block_text(content, tools: bool) -> str:
    """Join the text of a message's content, which is a string or a list of typed blocks."""
    if isinstance(content, str):
        return clean(content)
    parts = []
    for block in content or []:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind in ("text", "input_text", "output_text"):
            parts.append(block.get("text") or "")
        elif tools and kind == "tool_result":
            parts.append(block_text(block.get("content"), tools))
    return clean("\n".join(parts))


def claude_record(session: Session, record: dict, tools: bool):
    kind = record.get("type")
    if kind == "custom-title":
        session.title = record.get("customTitle") or session.title
    elif kind == "summary":
        session.title = session.title or record.get("summary") or ""
    if kind not in ("user", "assistant") or record.get("isMeta"):
        return None
    if record.get("isSidechain") and not session.subagent:
        return None
    session.cwd = session.cwd or record.get("cwd") or ""
    content = (record.get("message") or {}).get("content")
    only_tool_output = isinstance(content, list) and content and all(
        isinstance(block, dict) and block.get("type") == "tool_result" for block in content
    )
    return Turn("tool" if only_tool_output else kind, block_text(content, tools), record.get("timestamp") or "")


def codex_record(session: Session, record: dict, tools: bool):
    payload = record.get("payload") or {}
    if record.get("type") == "session_meta":
        session.id = payload.get("id") or session.id
        session.cwd = payload.get("cwd") or ""
        session.title = codex_titles().get(session.id, "")
        original = codex_imports().get(session.id, "")
        if original and Path(original).exists():
            session.copy_of = original  # the original is searched in its own store
        elif original:
            session.title = f"{session.title or 'untitled'} (imported; original gone)"
        session.subagent = isinstance(payload.get("source"), dict) or payload.get("thread_source") in (
            "subagent",
            "guardian_review",
        )
        return None
    if record.get("type") != "response_item":
        return None
    kind, when = payload.get("type"), record.get("timestamp") or ""
    if kind == "message" and payload.get("role") in ("user", "assistant"):
        text = block_text(payload.get("content"), tools)
        # A session imported from another agent replays that agent's tool calls as messages.
        imported_tool = text.startswith("[external_agent_tool_")
        return Turn("tool" if imported_tool else payload["role"], text, when)
    if tools and kind in ("function_call_output", "custom_tool_call_output"):
        output = payload.get("output")
        return Turn("tool", clean(output if isinstance(output, str) else json.dumps(output)), when)
    return None


def pi_record(session: Session, record: dict, tools: bool):
    kind = record.get("type")
    if kind == "session":
        session.id = record.get("id") or session.id
        session.cwd = record.get("cwd") or ""
    elif kind == "session_info":
        session.title = record.get("name") or session.title
    elif kind == "message":
        message = record.get("message") or {}
        role = message.get("role")
        if role in ("user", "assistant") or (tools and role == "toolResult"):
            text = block_text(message.get("content"), tools)
            return Turn("tool" if role == "toolResult" else role, text, record.get("timestamp") or "")
    return None


def cursor_record(session: Session, record: dict, tools: bool):
    if record.get("role") in ("user", "assistant"):
        return Turn(record["role"], block_text((record.get("message") or {}).get("content"), tools))
    return None


RECORDS = {"claude": claude_record, "codex": codex_record, "pi": pi_record, "cursor": cursor_record}


# --- reading a transcript ---------------------------------------------------------------------

def needle(term: str) -> bytes:
    """The longest run of a term that survives JSON encoding unchanged, used to skip lines cheaply."""
    runs = re.findall(r"[a-z0-9 _.:#@-]+", term.lower())
    return max(runs, key=len).encode() if runs else b""


def load(source: Source, needles=None, tools=False, subagents=False, skim=False, copies=False):
    """Read one transcript into a Session, or None when it is excluded.

    Excluded unless asked for: a subagent's transcript, and a copy of a session that is still
    on disk in another store.

    needles: decode only the conversation lines that mention one of these byte strings.
    skim:    stop decoding conversation lines once the first prompt is known (for `recent`).
    """
    session = Session(source.store, source.path, source.subagent, id=source.path.stem)
    if source.store == "cursor":
        session.cwd = source.path.relative_to(home() / ".cursor/projects").parts[0]
    read = RECORDS[source.store]
    try:
        handle = open(source.path, "rb")
    except OSError:
        return None
    with handle:
        for index, raw in enumerate(handle):
            wanted = index == 0 or (len(raw) < 4000 and METADATA.search(raw))
            if not wanted and not (skim and (session.turns or index > SKIM_LINES)):
                wanted = CONVERSATION.search(raw) or (tools and TOOL_OUTPUT.search(raw))
                if wanted and needles:
                    lowered = raw.lower()
                    wanted = any(n in lowered for n in needles)
            if not wanted:
                continue
            try:
                record = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            turn = read(session, record, tools)
            if (session.subagent and not subagents) or (session.copy_of and not copies):
                return None
            if turn and turn.text and (tools or turn.role != "tool"):
                session.turns.append(turn)
    return session


def sources(args, everything=False):
    """Transcripts to read, newest first, with a count per store for the coverage line."""
    cutoff = 0 if everything else time.time() - args.days * 86400
    stores = list(FILES) if everything or not args.store else args.store
    excluded = [] if everything else args.exclude or []
    found, coverage = [], {}
    for store in stores:
        coverage[store] = 0
        for source in FILES[store](home()):
            if source.subagent and not (everything or args.subagents):
                continue
            if any(ref in source.path.name for ref in excluded):
                continue
            try:
                modified = source.path.stat().st_mtime
            except OSError:
                continue
            if modified >= cutoff:
                found.append((modified, source))
                coverage[store] += 1
    found.sort(key=lambda item: item[0], reverse=True)
    return found, coverage


def in_folder(session: Session, wanted: str | None) -> bool:
    return not wanted or wanted.lower() in f"{session.cwd} {session.path}".lower()


# --- output -----------------------------------------------------------------------------------

def local(stamp) -> str:
    """A transcript timestamp (UTC ISO text, or a file's modified time) as local date and time."""
    if isinstance(stamp, (int, float)):
        return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M")
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, AttributeError):
        return (stamp or "")[:16]


def clip(text: str, chars: int) -> str:
    """Cut the middle out of a long turn: the ask sits at the start and the conclusion at the end."""
    if not chars or len(text) <= chars:
        return text
    head = chars * 3 // 5
    return f"{text[:head]}\n…[{len(text) - chars} characters cut; --chars 0 for all]…\n{text[head - chars:]}"


def one_line(text: str) -> str:
    return " ".join(text.split())


def snippet(text: str, terms: list[str], width: int) -> str:
    flat = one_line(text)
    positions = [p for p in (flat.lower().find(t) for t in terms) if p >= 0]
    start = max(0, min(positions, default=0) - width // 3)
    piece = flat[start:start + width]
    return ("…" if start else "") + piece + ("…" if start + width < len(flat) else "")


def headline(session: Session, modified: float) -> str:
    title = session.title or (one_line(session.turns[0].text)[:80] if session.turns else "") or "(untitled)"
    label = f"{session.store} subagent" if session.subagent else session.store
    return f"{label} · {local(modified)} · {title}"


def tilde(path: str) -> str:
    return path.replace(str(Path.home()), "~", 1) if path else "(unknown)"


def coverage_line(coverage: dict, days: int) -> str:
    counts = ", ".join(f"{store} {count}" for store, count in coverage.items())
    return f"searched transcripts changed in the last {days} days: {counts}"


# --- commands ---------------------------------------------------------------------------------

def cmd_search(args):
    terms = [t.lower() for t in args.terms]
    needles = [needle(t) for t in terms]
    if any(len(n) < 2 for n in needles):
        needles = None
    found, coverage = sources(args)
    results = []
    for modified, source in found:
        session = load(source, needles, args.tools, args.subagents)
        if session is None or not in_folder(session, args.cwd):
            continue
        hits = []
        for turn in session.turns:
            lowered = turn.text.lower()
            matched = [t for t in terms if t in lowered]
            if matched:
                hits.append((turn, matched))
        seen = {t for _, matched in hits for t in matched}
        if hits and (not args.all or len(seen) == len(terms)):
            results.append((len(seen), modified, session, hits, seen))
    results.sort(key=lambda r: (r[0], r[1]), reverse=True)

    print(f"{len(results)} sessions mention {' / '.join(terms)} ({coverage_line(coverage, args.days)})")
    printed = set()
    for rank, (_, modified, session, hits, seen) in enumerate(results[:args.limit], 1):
        print(f"\n[{rank}] {headline(session, modified)}")
        print(f"    id {session.id} · cwd {tilde(session.cwd)} · matched {', '.join(sorted(seen))} in {len(hits)} turns")
        best = sorted(hits, key=lambda h: (len(h[1]), h[0].role == "user", h[0].when), reverse=True)
        chosen = []
        for turn, matched in best:
            piece = snippet(turn.text, matched, args.width)
            if piece in printed:
                continue  # a forked or resumed session repeats its parent's turns
            printed.add(piece)
            chosen.append((turn, piece))
            if len(chosen) == args.snippets:
                break
        for turn, piece in sorted(chosen, key=lambda c: c[0].when):
            print(f"      {local(turn.when)[5:] or 'no time'} {turn.role}: {piece}")
        if not chosen:
            print("      (same turns as a session above; this one is a fork or an import of it)")
    if len(results) > args.limit:
        print(f"\n{len(results) - args.limit} more sessions not shown; raise --limit or narrow with --all, --cwd or --days.")


def resolve(ref: str) -> Source:
    path = Path(ref).expanduser()
    found, _ = sources(None, everything=True)
    if path.is_file():
        matches = [s for _, s in found if s.path.resolve() == path.resolve()]
        if not matches:
            sys.exit(f"{path} is not inside a known session store")
    else:
        matches = [s for _, s in found if ref in s.path.name]
        if not matches:
            sys.exit(f"No session matches {ref!r}; run `search` or `recent` to find its id")
    if len(matches) > 1:
        print(f"{len(matches)} transcripts match {ref!r}; showing the newest.", file=sys.stderr)
    return matches[0]


def cmd_show(args):
    source = resolve(args.session)
    session = load(source, None, args.tools, subagents=True, copies=True)
    if session is None:
        sys.exit(f"Could not read {source.path}")
    turns = session.turns
    total = len(turns)
    note = ""
    if args.grep:
        term = args.grep.lower()
        keep = set()
        for index, turn in enumerate(turns):
            if term in turn.text.lower():
                keep.update(range(max(0, index - args.context), min(total, index + args.context + 1)))
        turns = [turns[i] for i in sorted(keep)]
        note = f"{len(turns)} of {total} turns: those mentioning {args.grep!r} and {args.context} either side"
    elif args.last and total > args.last:
        turns = turns[-args.last:]
        note = f"last {args.last} of {total} turns; pass --last 0 for all, or --grep TERM"
    print(headline(session, source.path.stat().st_mtime))
    print(f"id {session.id} · cwd {tilde(session.cwd)} · {source.path}")
    if session.copy_of:
        print(f"imported copy of {session.copy_of}")
    if note:
        print(note)
    for turn in turns:
        print(f"\n[{local(turn.when) or 'no time'}] {turn.role}:\n{clip(turn.text, args.chars)}")


def cmd_recent(args):
    found, coverage = sources(args)
    shown = 0
    print(f"Newest first ({coverage_line(coverage, args.days)})")
    for modified, source in found:
        if shown == args.limit:
            break
        session = load(source, subagents=args.subagents, skim=True)
        if session is None or not in_folder(session, args.cwd):
            continue
        shown += 1
        print(f"\n{headline(session, modified)}")
        print(f"    id {session.id} · cwd {tilde(session.cwd)}")
        if session.title and session.turns:
            print(f"    first prompt: {one_line(session.turns[0].text)[:160]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def shared(command, days):
        command.add_argument("--days", type=int, default=days, help=f"only transcripts changed in the last N days (default {days})")
        command.add_argument("--store", action="append", choices=list(FILES), help="limit to a store; repeatable")
        command.add_argument("--cwd", help="only sessions whose working directory contains this text")
        command.add_argument("--subagents", action="store_true", help="include subagent and automated-review transcripts")
        command.add_argument("--exclude", action="append", metavar="ID", help="skip a session by id or its first characters; repeatable")
        command.add_argument("--limit", type=int, default=10, help="sessions to print (default 10)")

    search = sub.add_parser("search", help="sessions that mention any of the terms")
    search.add_argument("terms", nargs="+", help="words or quoted phrases; case is ignored")
    search.add_argument("--all", action="store_true", help="require every term to appear in the session")
    search.add_argument("--tools", action="store_true", help="also search tool output (logs, command results)")
    search.add_argument("--snippets", type=int, default=3, help="matching turns to print per session (default 3)")
    search.add_argument("--width", type=int, default=320, help="characters per snippet (default 320)")
    shared(search, days=30)
    search.set_defaults(fn=cmd_search)

    show = sub.add_parser("show", help="what was said in one session")
    show.add_argument("session", help="session id, its first characters, or a transcript path")
    show.add_argument("--grep", help="only turns that mention this text, with --context turns either side")
    show.add_argument("--context", type=int, default=2)
    show.add_argument("--last", type=int, default=40, help="turns to print from the end (default 40, 0 for all)")
    show.add_argument("--chars", type=int, default=2500, help="characters per turn, middle cut out (default 2500, 0 for all)")
    show.add_argument("--tools", action="store_true", help="include tool output")
    show.set_defaults(fn=cmd_show)

    recent = sub.add_parser("recent", help="recently active sessions, newest first")
    shared(recent, days=7)
    recent.set_defaults(fn=cmd_recent)

    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
