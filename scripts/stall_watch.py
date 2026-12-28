#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Wake the main session when an agent it waits for makes no headway: far slower than its peers, or its runs keep dying.

Hook mode (~/.claude/settings.json Stop, `asyncRewake`): starts when the main session ends its turn with agents or a
Workflow still running, reads their transcripts from disk every POLL_S seconds, and exits 2 with a `stall-watch:` message
(which wakes an idle session) when one of two things is true. Otherwise it ends silently once nothing is running.
  slow   running longer than SLOW_MIN_S and SLOW_RATIO x the median of the agents launched around the same time that have
         finished (at least MIN_PEERS of them)
  dead   DEAD_RUNS gate.py／mutate.py runs in a row that ended without a result (INCOMPLETE, SLOT-TIMEOUT, BUILD-FAIL,
         NO-TESTS, a mutation run that is mostly INVALID), DEAD_SPAN_S or more apart
One watcher per session; each agent is reported once per reason.

  python3 stall_watch.py --replay --days 21     # what it would have said, on the transcripts of the last N days
  python3 stall_watch.py --report --days 14     # what it did say

WHY not a timed patrol that asks "is it alive": 12-28, 21 days replayed — every agent that failed was already reported by
the harness, and the lane that cost 80 minutes was busy all along (longest silence 4 min), rerunning a suite that died of
the same heap limit. Headway is what was missing, not activity. A model turn every 10 minutes would have been 670 turns.
WHY silence is not a sign here: long quiet stretches were a whole machine asleep or offline, or an agent waiting for its own
long run. The harness has its own 10-minute stall timeout for subagents (CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS).
INVARIANT: hook and --replay go through the same judge(); a threshold changed here is measured with --replay first.
INVARIANT: fail-open. Any error ends the hook with exit 0: a watcher that breaks must not wake the session with noise.
INVARIANT: the message starts with `stall-watch:`; --report greps transcripts for that prefix.
"""
import argparse
import calendar
import collections
import fcntl
import glob
import json
import os
import pathlib
import re
import statistics
import sys
import time

STATE_DIR = os.path.expanduser("~/.claude/stall-watch-state")
STATE_MAX_AGE_S = 3 * 86400
PREFIX = "stall-watch:"
POLL_S = 20
# INVARIANT: below the `timeout` of the hook entry in settings.json (14400), which kills the process without a word.
MAX_LIFE_S = 14100
LOOKBACK_S = 4 * 3600
# WHY 60 min and 2.5: swept on 12-07～12-28 (12-28); 30 min gave 64 alerts in 21 days, mostly slices of uneven size, this gives 20.
SLOW_MIN_S = 60 * 60
SLOW_RATIO = 2.5
MIN_PEERS = 2
WAVE_S = 10 * 60
DEAD_RUNS = 2
DEAD_SPAN_S = 4 * 60
HANDBACK = ("SubagentHandback", "StructuredOutput")
DEAD = ("INCOMPLETE", "SLOT-TIMEOUT", "BUILD-FAIL", "NO-TESTS", "INVALID")
GATE = re.compile(r"^GATE (\S+) (GREEN|RED-KNOWN|RED|INCOMPLETE|SLOT-TIMEOUT|BUILD-FAIL|NO-TESTS)\b.*?(?:out=(\S+))?$", re.M)
MUTATE = re.compile(r"^MUTATE KILLED=(\d+) SURVIVED=(\d+) INVALID=(\d+)\b.*?(?:out=(\S+))?$", re.M)
NOTE = re.compile(r"<task-notification>.*?</task-notification>", re.S)
OVER = re.compile(r"<task-id>([^<]+)</task-id>.*?<status>(?:completed|failed|killed|stopped)</status>", re.S)
# INVARIANT: the harness's wording for an agent that stopped only to wait for its own background run. It says `completed`
# there too; taken for the end, the agent's time and its dead runs would start over at every wait.
WAITING = "is waiting on its own background work"

Alert = collections.namedtuple("Alert", "key reason run text")


def epoch(s):
    """UTC seconds of a transcript timestamp, None when it is not one."""
    try:
        return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return None


def texts(content):
    """Every string inside a message content."""
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for x in content:
            yield from texts(x)
    elif isinstance(content, dict):
        yield from texts(content.get("text") or content.get("content"))


def verdicts(text):
    """[(whole line, verdict, out path)] of the gate.py／mutate.py report lines in a text."""
    out = [(m[0], m[2], m[3] or "") for m in GATE.finditer(text)]
    for m in MUTATE.finditer(text):
        k, s, i = int(m[1]), int(m[2]), int(m[3])
        out.append((m[0], "INVALID" if 2 * i > k + s + i else "OK", m[4] or ""))
    return out


class Run:
    """One stretch of work of an agent: from its first reply to its hand-back. A message sent later starts another one."""

    def __init__(self, agent, start):
        self.agent, self.start, self.last, self.end, self.results = agent, start, start, None, []

    def live(self, now):
        return self.start <= now and (self.end is None or self.end > now)


class Agent:
    def __init__(self, path):
        self.path, self.offset, self.runs, self.pending, self.seen = path, 0, [], set(), set()
        self.id = os.path.basename(path)[len("agent-"):-len(".jsonl")]
        wf = re.search(r"/workflows/(wf_[^/]+)/", path)
        self.workflow = wf[1] if wf else None
        meta = {}
        try:
            with open(path[:-len(".jsonl")] + ".meta.json", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        self.kind, self.label = meta.get("agentType") or "?", meta.get("description") or self.id

    def read(self):
        self.offset = read_new(self.path, self.offset, self.feed)

    def feed(self, e):
        t = epoch(e.get("timestamp"))
        if t is None or e.get("type") not in ("user", "assistant"):
            return
        content = (e.get("message") or {}).get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        run = self.runs[-1] if self.runs else None
        if e["type"] == "assistant":
            if run is None or run.end is not None:
                run = Run(self, t)
                self.runs.append(run)
                self.seen = set()
            run.last = t
            self.pending |= {b.get("id") for b in blocks if b.get("type") == "tool_use" and b.get("name") in HANDBACK}
            if e.get("isApiErrorMessage"):
                run.end = t
        elif run is not None and run.end is None:
            run.last = t
            for text in texts(content):
                for line, verdict, out in verdicts(text):
                    if line not in self.seen:
                        self.seen.add(line)
                        run.results.append((t, verdict, out))
                if text.startswith("[Request interrupted by user"):
                    run.end = t
            if any(b.get("type") == "tool_result" and b.get("tool_use_id") in self.pending for b in blocks):
                run.end = t


def read_new(path, offset, feed):
    """Feed the complete lines after offset; returns the new offset."""
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    end = data.rfind(b"\n") + 1
    for line in data[:end].splitlines():
        try:
            feed(json.loads(line))
        except (ValueError, AttributeError, TypeError):
            pass
    return offset + end


class Session:
    """The agents of one main session, read from disk."""

    def __init__(self, transcript):
        self.transcript, self.offset, self.agents = transcript, 0, {}
        self.workflows = {}  # task id -> run id
        self.stopped = {}  # agent id or workflow run id -> when the harness said it stopped
        self.waiting = set()  # ids of the agents whose latest notice is WAITING

    def feed(self, e):
        r = e.get("toolUseResult")
        if isinstance(r, dict) and r.get("taskId") and r.get("runId"):
            self.workflows[r["taskId"]] = r["runId"]
        note = e.get("content") if e.get("type") == "queue-operation" else (e.get("message") or {}).get("content") if e.get("type") == "user" else None
        t = epoch(e.get("timestamp"))
        if t is None:
            return
        for text in texts(note):
            for block in NOTE.findall(text) if "<task-notification>" in text else ():
                m = OVER.search(block)
                if m and WAITING in block:
                    self.waiting.add(m[1])
                elif m:
                    self.waiting.discard(m[1])
                    self.stopped[self.workflows.get(m[1], m[1])] = t

    def read(self, since=0.0):
        self.offset = read_new(self.transcript, self.offset, self.feed)
        root = glob.escape(self.transcript[:-len(".jsonl")])
        for path in glob.glob(os.path.join(root, "subagents", "**", "agent-*.jsonl"), recursive=True):
            if path not in self.agents and os.path.getmtime(path) >= since:
                self.agents[path] = Agent(path)
        for a in self.agents.values():
            a.read()
            stop = max(self.stopped.get(a.id, 0), self.stopped.get(a.workflow, 0))
            for run in a.runs:
                if run.end is None and stop >= run.last:
                    run.end = stop

    def keep_only(self, tasks, now):
        """Close every run the harness no longer lists: a session that was reopened has transcripts nobody writes to.

        INVARIANT: an agent waiting for its own background run stays, listed or not. `background_tasks` leaves it out until it
        goes on (probed 12-28 on 2.1.358), and that is how the test lane spends most of its time."""
        ids = {t.get("id") for t in tasks if t.get("status") == "running"} | self.waiting
        live = ids | {self.workflows[i] for i in ids if i in self.workflows}
        unknown = any(t.get("type") == "workflow" and t.get("id") not in self.workflows for t in tasks)
        for a in self.agents.values():
            if a.id not in live and a.workflow not in live and not (a.workflow and unknown):
                self.stopped[a.id] = now
                for run in a.runs:
                    run.end = run.end or now

    def runs(self):
        return [r for a in self.agents.values() for r in a.runs]


def slow_limit(run, runs, now):
    """Seconds after which this run counts as slow, None while too few of its wave have finished."""
    peers = [r.end - r.start for r in runs if r.agent is not run.agent and r.end is not None and r.end <= now
             and abs(r.start - run.start) <= WAVE_S]
    if len(peers) < MIN_PEERS:
        return None
    return max(SLOW_MIN_S, SLOW_RATIO * statistics.median(peers))


def dead_streak(run, now):
    """The runs without a result that this run's latest result ends in."""
    streak = []
    for r in run.results:
        if r[0] <= now:
            streak = streak + [r] if r[1] in DEAD else []
    return streak


def judge(runs, now):
    alerts = []
    for run in runs:
        if not run.live(now):
            continue
        name, mins = f"{run.agent.label}（{run.agent.kind}）", int((now - run.start) / 60)
        streak = dead_streak(run, now)
        if len(streak) >= DEAD_RUNS and streak[-1][0] - streak[0][0] >= DEAD_SPAN_S:
            what = "、".join(f"{v} {os.path.basename(o)}".strip() for _, v, o in streak[-3:])
            alerts.append(Alert(f"{run.agent.id}:dead:{streak[0][0]}", "dead", run,
                                f"{name}連續 {len(streak)} 次沒跑成（{what}），從第一次到現在 {int((now - streak[0][0]) / 60)} 分"
                                + (f"；最近一次的輸出 {streak[-1][2]}" if streak[-1][2] else "")))
        limit = slow_limit(run, runs, now)
        if limit is not None and now - run.start > limit:
            alerts.append(Alert(f"{run.agent.id}:slow:{run.start}", "slow", run,
                                f"{name}跑了 {mins} 分，同時派出去的多半早就交件（門檻 {int(limit / 60)} 分）；紀錄 {run.agent.path}"))
    return alerts


def message(alerts):
    lines = "\n".join(f"- {a.text}" for a in alerts)
    return (f"{PREFIX} 有 agent 在跑、但看起來沒有進展：\n{lines}\n"
            "現在就去看它的輸出，不要只回「還在跑」：① 沒跑成的原因在環境（記憶體、Docker 槽、樹、埠號）就由你修，再告訴它或停掉重派；"
            "② 其他路已經到齊、只差它，就先往下做，它交件後再補；③ 看過確定只是量大，跟 owner 說一句它在做什麼、大概還要多久。"
            "同一件事不會再提醒第二次。")


def hook():
    data = json.load(sys.stdin)
    tasks = [t for t in data.get("background_tasks") or [] if t.get("status") == "running" and t.get("type") in ("subagent", "workflow")]
    if data.get("hook_event_name") != "Stop" or data.get("agent_id") or not os.path.isdir(data["transcript_path"][:-len(".jsonl")] + "/subagents"):
        return 0
    os.makedirs(STATE_DIR, exist_ok=True)
    for old in glob.glob(os.path.join(glob.escape(STATE_DIR), "*")):
        if time.time() - os.path.getmtime(old) > STATE_MAX_AGE_S:
            os.remove(old)
    base = os.path.join(STATE_DIR, re.sub(r"[^A-Za-z0-9_-]", "_", str(data.get("session_id") or ""))[-120:])
    with open(base + ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0  # the watcher of an earlier stop is still on it, and it finds new agents by itself
        return watch(data["transcript_path"], tasks, base + ".json")


def watch(transcript, tasks, told_path):
    """Poll until there is something to report (2) or nothing left to watch (0)."""
    try:
        with open(told_path, encoding="utf-8") as f:
            told = set(json.load(f))
    except (OSError, ValueError):
        told = set()
    begun = time.time()
    session = Session(transcript)
    session.read(begun - LOOKBACK_S)
    if not tasks and not session.waiting:
        return 0
    session.keep_only(tasks, begun)
    idle = 0
    while time.time() - begun < MAX_LIFE_S and os.getppid() != 1:
        now = time.time()
        session.read(begun - LOOKBACK_S)
        runs = session.runs()
        new = [a for a in judge(runs, now) if a.key not in told]
        if new:
            with open(told_path, "w", encoding="utf-8") as f:
                json.dump(sorted(told | {a.key for a in new}), f)
            print(message(new), file=sys.stderr)
            return 2
        # WHY three polls: an agent launched a moment ago has no reply in its transcript yet.
        idle = 0 if any(r.live(now) for r in runs) else idle + 1
        if idle >= 3:
            return 0
        time.sleep(POLL_S)
    return 0


def transcripts(days, project_dir=None):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _usage import project_dirs
    for d in ([project_dir] if project_dir else project_dirs(all_worktrees=True)):
        for path in glob.glob(os.path.join(glob.escape(str(d)), "*.jsonl")):
            if os.path.getmtime(path) >= time.time() - days * 86400:
                yield path


def replay_one(path):
    """[(when, reason, kind, label, minutes until that run ended)] for one main transcript."""
    if not os.path.isdir(path[:-len(".jsonl")] + "/subagents"):
        return []
    s = Session(path)
    s.read()
    runs = [r for r in s.runs()]
    for r in runs:
        r.end = r.end or r.last
    told, out = set(), []
    for run in sorted(runs, key=lambda r: r.start):
        near = [r for r in runs if abs(r.start - run.start) <= WAVE_S]
        for now in range(int(run.start), int(run.end), 60):
            for a in judge(near, now):
                if a.run is run and a.key not in told:
                    told.add(a.key)
                    out.append((now, a.reason, run.agent.kind, run.agent.label, (run.end - now) / 60))
    return out


def replay(days, project_dir=None):
    from multiprocessing import Pool
    with Pool(min(6, os.cpu_count() or 1)) as pool:
        hits = sorted(h for hs in pool.imap_unordered(replay_one, list(transcripts(days, project_dir)), chunksize=4) for h in hs)
    hits = [h for h in hits if h[0] >= time.time() - days * 86400]
    for now, reason, kind, label, left in hits:
        print(f"{time.strftime('%m-%d %H:%M', time.localtime(now))} {reason:4} {kind:18} {left:4.0f}m left  {label[:70]}")
    n = collections.Counter(h[1] for h in hits)
    print(f"last {days:g} days: {n['slow']} slow, {n['dead']} dead; {len(hits) / max(days, 1):.1f} a day")


def report(days, project_dir=None):
    n, sessions = 0, set()
    for path in transcripts(days, project_dir):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if PREFIX not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                # INVARIANT: the harness delivers it as a user message of plain text that opens with a notification; a tool
                # result quoting it is a list, and the queue-operation line before it is the same alert once more.
                said = (e.get("message") or {}).get("content") if e.get("type") == "user" else None
                if not isinstance(said, str) or not said.startswith("<task-notification>") or f'"Stop": {PREFIX}' not in said:
                    continue
                n += 1
                sessions.add(path)
                when = time.strftime("%m-%d %H:%M", time.localtime(epoch(e.get("timestamp")) or 0))
                for item in re.findall(r"^- (.+)$", said, re.M):
                    print(f"{when} {os.path.basename(path)[:8]} {item[:200]}")
    print(f"last {days:g} days: {n} alerts in {len(sessions)} sessions")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--days", type=float, default=14.0)
    ap.add_argument("--project-dir")
    a = ap.parse_args()
    if a.replay or a.report:
        (replay if a.replay else report)(a.days, a.project_dir)
        return 0
    try:
        return hook()
    except Exception:
        return 0


if __name__ == "__main__":
    sys.exit(main())
