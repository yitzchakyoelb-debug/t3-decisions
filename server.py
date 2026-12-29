"""Shows what waits for the owner across T3 threads. Reads the T3 database, never writes to it."""
import hashlib, json, logging, os, re, shutil, sqlite3, subprocess, sys, threading, time, uuid
import winreg
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import urlopen

import markers

HERE = Path(__file__).resolve().parent
T3 = Path.home() / ".t3" / "userdata"
PORT = 47391
URL = f"http://127.0.0.1:{PORT}/"
MODEL = "claude-sonnet-5-6"
CHECK_MODEL = "claude-haiku-5-5"
CHECK_EVERY = 300      # seconds between looks for answered questions; no model call when nothing is in doubt
CHECK_TRIES = 3
TIDY_EVERY = 24        # hours between looks for finished threads that agents opened
TIDY_QUIET = 60        # minutes without a message before a thread can count as finished
SHARE = 3              # seconds one built list serves every open tab
FIRST_HUMAN = 3        # first scan starts at the 3rd latest owner message
ACTIVE = ("queued", "preparing", "starting", "running", "waiting")
STATE = HERE / "state.json"
WHEN = ("urgent", "normal", "later", "maybe_answered")
log = logging.getLogger("t3-decisions")
lock = threading.RLock()
view_lock = threading.Lock()
shared = {"key": None, "until": 0, "list": None}
saves = 0
wake = threading.Event()
status = {"busy": False, "error": None}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def load():
    if STATE.exists():
        return json.loads(STATE.read_text("utf-8"))
    return {"cursors": {}, "items": [], "scanned_at": None}


def save(s):
    global saves
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, STATE)
    saves += 1


def db():
    uri = (T3 / "statev2.sqlite").as_uri() + "?mode=ro"
    c = sqlite3.connect(uri, uri=True, timeout=5)
    c.execute("pragma query_only=1")
    return c


def open_threads(c):
    out = {}
    projects = dict(c.execute("select project_id, title from projection_projects"))
    rows = c.execute("""select thread_id, project_id, title, payload_json from orchestration_v2_projection_threads
        where deleted_at is null and archived_at is null""").fetchall()
    for tid, pid, title, raw in rows:
        p = json.loads(raw)
        if (p.get("lineage") or {}).get("parentThreadId") or p.get("settledAt") or p.get("settledOverride") == "settled":
            continue
        if (p.get("snoozedUntil") or "") > now():
            continue
        run = c.execute("""select status from orchestration_v2_projection_runs where thread_id=?
            order by ordinal desc limit 1""", (tid,)).fetchone()
        out[tid] = {"title": title, "project": projects.get(pid, ""), "active": bool(run and run[0] in ACTIVE),
                    "human_at": last_human(c, tid),
                    "mine": p.get("createdBy") != "agent", "pinned": bool(p.get("pinnedAt")), "run": run[0] if run else ""}
    return out


HUMAN = "role='user' and json_extract(payload_json,'$.createdBy')='user' and json_extract(payload_json,'$.creationSource')<>'server' and json_extract(payload_json,'$.text') not like '/compact%'"


def last_human(c, tid, nth=1):
    r = c.execute(f"""select created_at from orchestration_v2_projection_messages where thread_id=? and {HUMAN}
        order by created_at desc limit 1 offset ?""", (tid, nth - 1)).fetchone()
    return r[0] if r else None


def new_messages(c, tid, cursor):
    """Owner messages, plus the last agent message of every run, after the cursor."""
    since = cursor or last_human(c, tid, FIRST_HUMAN) or last_human(c, tid) or ""
    op = ">" if cursor else ">="
    rows = c.execute(f"""select created_at, role, run_id, json_extract(payload_json,'$.text'), ({HUMAN})
        from orchestration_v2_projection_messages where thread_id=? and created_at {op} ? and streaming=0
        order by created_at""", (tid, since)).fetchall()
    final = {r[2]: r[0] for r in rows if r[1] == "assistant"}
    msgs = [{"at": at, "from": "owner" if human else "agent", "text": (text or "")[-3000:]}
            for at, role, run, text, human in rows
            if human or (role == "assistant" and final[run] == at)]
    return msgs[-14:], (rows[-1][0] if rows else cursor)


def owner_elsewhere(c, threads, scanned_at):
    since = scanned_at or (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%S")
    out = []
    for tid, t in threads.items():
        for at, text in c.execute(f"""select created_at, json_extract(payload_json,'$.text')
                from orchestration_v2_projection_messages where thread_id=? and created_at>? and {HUMAN}
                order by created_at desc limit 12""", (tid, since)):
            out.append({"at": at, "thread": t["title"], "text": (text or "")[:400]})
    return sorted(out, key=lambda m: m["at"])[-70:]


def ask_model(payload, model=MODEL, prompt="prompt.txt"):
    exe = shutil.which("claude")
    direct = Path(exe).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe" if exe else None
    if direct and direct.exists():     # skips cmd.exe quoting
        exe = str(direct)
    if not exe:
        raise RuntimeError("claude לא נמצא במחשב")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "T3"))}
    r = subprocess.run(
        [exe, "-p", "--model", model, "--effort", "low", "--tools", "", "--safe-mode", "--strict-mcp-config",
         "--no-session-persistence", "--output-format", "json", "--system-prompt-file", str(HERE / prompt)],
        input=json.dumps(payload, ensure_ascii=False), capture_output=True, encoding="utf-8", env=env,
        cwd=HERE, timeout=300, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError((r.stderr or r.stdout or "אין תשובה מ־Claude")[-300:])
    if res.get("is_error"):
        raise RuntimeError(str(res.get("result"))[:300])
    text = re.sub("[\u200e\u200f]", "", res["result"])   # invisible direction marks
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def scan():
    with lock:
        s = load()
    c = db()
    try:
        threads = open_threads(c)
        changed, cursors = [], {}
        keys = {tid: f"t{i}" for i, tid in enumerate(sorted(threads))}
        for tid, t in threads.items():
            if t["active"]:
                continue
            msgs, cur = new_messages(c, tid, s["cursors"].get(tid))
            if msgs and not live_items(c, tid, t["human_at"], "")[1]:     # a block already says it all
                changed.append({"key": keys[tid], "title": t["title"], "project": t["project"], "messages": msgs})
            if cur:
                cursors[tid] = cur
        elsewhere = owner_elsewhere(c, threads, s["scanned_at"]) if changed else []
    finally:
        c.close()
    if not changed:
        with lock:
            s = load()
            s["cursors"].update(cursors)
            s["scanned_at"] = now()
            save(s)
        return False
    live = [i for i in s["items"] if i["thread"] in threads]
    week = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
    full = {t["key"] for t in changed}
    short = lambda i: brief(i) if keys[i["thread"]] in full else {"id": i["id"], "question": i["question"][:90]}
    brief = lambda i: {"id": i["id"], "thread": keys[i["thread"]], "asked_at": i["at"], "question": i["question"], "when": i.get("when", "normal"), "note": i.get("note", "")}
    out = ask_model({
        "open_items": [short(i) for i in live if not i.get("closed")],
        "dismissed": [brief(i) for i in live if i.get("closed") and i["closed_at"] > week],
        "threads": changed, "owner_messages_elsewhere": elsewhere})
    by_key = {k: t for t, k in keys.items()}
    asked = {t["key"]: t["messages"][-1]["at"] for t in changed}
    with lock:
        s = load()     # the owner may have clicked meanwhile
        closing = {x.get("id"): x.get("why", "") for x in out.get("close", [])}
        for i in s["items"]:
            if i["id"] in closing and not i.get("closed"):
                i.update(closed="auto", closed_at=now(), why=closing[i["id"]])
        updates = {x.get("id"): x for x in out.get("update", []) if x.get("when") in WHEN}
        for i in s["items"]:
            if i["id"] in updates:
                i.update(when=updates[i["id"]]["when"], note=updates[i["id"]].get("note") or "")
        for a in out.get("add", []):
            tid = by_key.get(a.get("thread"))
            if not tid or not a.get("question"):
                continue
            s["items"].append({"id": uuid.uuid4().hex[:8], "thread": tid, "at": asked.get(a["thread"], now()),
                               "kind": "action" if a.get("kind") == "action" else "decision",
                               "question": a["question"], "recommendation": a.get("recommendation") or "",
                               "when": a["when"] if a.get("when") in WHEN else "normal", "note": a.get("note") or "",
                               "also_in": [by_key[k] for k in a.get("also_in") or [] if k in by_key and by_key[k] != tid]})
        s["cursors"].update(cursors)
        s["items"] = [i for i in s["items"] if not i.get("closed") or i["closed_at"] > week]
        s["marks"] = {k: m for k, m in s.get("marks", {}).items() if (m.get("closed_at") or m.get("until", "")) > week}
        s["scanned_at"] = now()
        save(s)
    return True


def exchanges(c, tid, since):
    """Every owner message after `since`, with the agent message it replied to and the one that followed."""
    rows = c.execute(f"""select created_at, role, run_id, json_extract(payload_json,'$.text'), ({HUMAN})
        from orchestration_v2_projection_messages where thread_id=? and streaming=0 order by created_at""", (tid,)).fetchall()
    final = {r[2]: r[0] for r in rows if r[1] == "assistant"}
    rows = [(at, human, text or "") for at, role, run, text, human in rows
            if human or (role == "assistant" and final[run] == at)]
    asked = next((t for at, human, t in reversed(rows) if not human and at <= since), "")
    out = []
    for k, (at, human, text) in enumerate(rows):
        if not human or at <= since:
            continue
        before = next((t for _, h, t in reversed(rows[:k]) if not h), "")
        after = next((t for _, h, t in rows[k + 1:] if not h), "")
        out.append({"n": len(out) + 1, "before": before[-2500:], "owner": text[:1500], "after": after[:1800]})
    return asked[-4000:], out[-20:]


def flat(t):
    return re.sub(r"[\s*`\u200b-\u200f\u202a-\u202e\u2060-\u206f]+", " ", t or "").strip()


def verdict(r, talks):
    """A removal counts only with a quote that really is in the thread. Anything else stays on the list."""
    v = r.get("verdict")
    if v == "open":
        return "open", ""
    quote, e = flat(r.get("quote")), next((x for x in talks if x["n"] == r.get("n")), None)
    if not quote or not e:
        return "unsure", ""
    if quote in flat(e["owner"]):
        return "answered", quote
    if v == "done" and len(quote) > 11 and (quote in flat(e["before"]) or quote in flat(e["after"])):
        return v, quote
    return "unsure", ""


def judge(items, asked, talks):
    """{id: (verdict, quote, why)}. A removal needs a second call that tried to prove it wrong and could not."""
    brief = [{k: i.get(k, "") for k in ("id", "kind", "question", "recommendation")} for i in items]
    out = ask_model({"items": brief, "asked_in": asked, "exchanges": talks}, CHECK_MODEL, "check_prompt.txt")
    res = {}
    for r in out.get("results", []):
        item = next((i for i in brief if isinstance(r, dict) and i["id"] == r.get("id")), None)
        if not item:
            continue
        v, quote = verdict(r, talks)
        if v in ("answered", "done"):
            e = next(x for x in talks if x["n"] == r["n"])
            before = e["before"] if e["n"] > 1 or e["before"] else asked
            c = ask_model({"question": item["question"], "kind": item["kind"], "claim": v, "quote": quote,
                           "before": before, "owner": e["owner"], "after": e["after"]}, CHECK_MODEL, "confirm_prompt.txt")
            if c.get("settled") is not True or c.get("still_waiting") is not False:
                v, quote = "unsure", ""
        res[item["id"]] = (v, quote, str(r.get("why") or "")[:120])
    return res


def check_answers():
    """Asks a cheap model about questions the owner may have answered, once per new owner message."""
    doubt = {i["id"] for i in view()["items"] if i["when"] == "maybe_answered"}
    if not doubt:
        return 0
    with lock:
        s = load()
    c = db()
    jobs = []
    try:
        threads = open_threads(c)
        by = {}
        for i in s["items"]:
            t = threads.get(i["thread"])
            if i["id"] not in doubt or not t or t["active"]:
                continue
            k = i.get("check") or {}
            if k.get("human_at") == t["human_at"] and (k.get("verdict") or k.get("tries", 0) >= CHECK_TRIES):
                continue
            by.setdefault((i["thread"], i["at"]), []).append(i)
        for (tid, at), items in by.items():
            asked, talks = exchanges(c, tid, at)
            jobs.append((threads[tid]["human_at"], items, asked, talks))
    finally:
        c.close()
    failed = None
    for human_at, items, asked, talks in jobs:
        got = {}
        if talks:
            try:
                got = judge(items, asked, talks)
            except Exception as e:
                failed = e
        with lock:
            s = load()         # the owner may have clicked meanwhile
            for i in s["items"]:
                if i["id"] not in {x["id"] for x in items} or i.get("closed"):
                    continue
                k = i.get("check") or {}
                if talks and i["id"] not in got:       # failed or skipped: try again later, a few times
                    i["check"] = {"human_at": human_at, "tries": (k.get("tries", 0) if k.get("human_at") == human_at else 0) + 1}
                    continue
                v, quote, why = got.get(i["id"], ("unsure", "", ""))
                i["check"] = {"human_at": human_at, "verdict": v, "why": why}
                if v in ("answered", "done"):
                    i.update(closed="auto", closed_at=now(), why=why, quote=quote, by="owner" if v == "answered" else "agent")
            save(s)
    if failed:
        raise failed
    return len(jobs)


def last_at(c, tid):
    return c.execute("select max(created_at) from orchestration_v2_projection_messages where thread_id=?", (tid,)).fetchone()[0] or ""


def closable(c, threads, s):
    """{thread: time of its last message}: threads an agent opened, with nothing running, planned or waiting.
    No model here. Threads the owner opened or pinned are never touched."""
    before = (datetime.now(timezone.utc) - timedelta(minutes=TIDY_QUIET)).strftime("%Y-%m-%dT%H:%M:%S")
    busy = {r[0] for r in c.execute("select thread_id from scheduled_tasks where enabled=1 and next_run_at is not null")}
    busy |= {i["thread"] for i in formal_requests(c, threads)}
    busy |= {i["thread"] for i in s["items"] if not i.get("closed")}
    for (parent,) in c.execute(f"""select json_extract(t.payload_json,'$.lineage.parentThreadId')
            from orchestration_v2_projection_threads t join orchestration_v2_projection_runs r on r.thread_id=t.thread_id
            where t.deleted_at is null and r.status in {ACTIVE}"""):
        busy.add(parent)
    out = {}
    for tid, t in threads.items():
        if t["mine"] or t["pinned"] or t["active"] or t["run"] != "completed" or tid in busy:
            continue
        at = last_at(c, tid)
        waiting = [i for i in live_items(c, tid, t["human_at"], "")[0] if not s.get("marks", {}).get(i["id"], {}).get("closed")]
        if at and at < before and not waiting:
            out[tid] = at
    return out


def story(c, tid, title):
    """The task and the latest messages: every owner or other-agent message, and the last agent message of each run."""
    rows = c.execute(f"""select created_at, role, run_id, json_extract(payload_json,'$.text'), ({HUMAN})
        from orchestration_v2_projection_messages where thread_id=? and streaming=0 order by created_at""", (tid,)).fetchall()
    final = {r[2]: r[0] for r in rows if r[1] == "assistant"}
    rows = [(at, "owner" if human else "agent" if role == "assistant" else "other", text or "")
            for at, role, run, text, human in rows if role != "assistant" or final[run] == at]
    msgs = [{"n": k + 1, "at": at[:16], "from": who, "text": text[-6000:] if who == "agent" else text[:1500]}
            for k, (at, who, text) in enumerate(rows[-16:])]
    return {"now": now()[:16], "title": title, "task": rows[0][2][:2500] if rows else "", "messages": msgs}


# Words about work that is still to come. A plain rule, because the model sometimes reads "will run tomorrow" as done.
AHEAD = re.compile(r"\b(?:ו|ש|כש)?(?:מחר|מחרתיים|אבדוק|אמשיך|אדווח|אעדכן|אשווה|אריץ|תרוץ|ירוץ|ירוצו|יותקן|תותקן|יותקנו|עוד לא|עדיין לא|טרם)\b")


def finished(data):
    """(True, quote, why) only when one call says finished with a real quote and a second one finds nothing open."""
    last = next((m["text"] for m in reversed(data["messages"]) if m["from"] == "agent"), "")
    ahead = AHEAD.search(last)
    if ahead:
        return False, "", f"בהודעה האחרונה כתוב: {ahead[0]}"
    r = ask_model(data, CHECK_MODEL, "tidy_prompt.txt")
    why, quote = str(r.get("why") or "")[:120], flat(r.get("quote"))
    m = next((x for x in data["messages"] if x["n"] == r.get("n") and x["from"] == "agent"), None)
    if r.get("finished") is not True or r.get("left") != [] or not m or len(quote) < 8 or quote not in flat(m["text"]):
        return False, "", why
    k = ask_model({**data, "quote": quote}, CHECK_MODEL, "tidy_confirm.txt")
    if k.get("safe_to_hide") is not True or k.get("still_open"):
        return False, "", str(k.get("still_open") or why)[:120]
    return True, quote, why


def tidy():
    """Once a day: which threads that agents opened are finished. Only suggests. A thread is read again only after a new message."""
    due = (datetime.now(timezone.utc) - timedelta(hours=TIDY_EVERY)).strftime("%Y-%m-%dT%H:%M:%S")
    with lock:
        s = load()
        if s.get("tidy_at", "") > due:
            return 0
        s["tidy_at"] = now()
        save(s)
    c = db()
    try:
        threads = open_threads(c)
        known = s.get("tidy", {})
        jobs = [(tid, at, story(c, tid, threads[tid]["title"])) for tid, at in closable(c, threads, s).items()
                if known.get(tid, {}).get("at") != at and not known.get(tid, {}).get("keep")]
    finally:
        c.close()
    failed = None
    for tid, at, data in jobs:
        try:
            ok, quote, why = finished(data)
        except Exception as e:         # looked at again the next day
            failed = e
            continue
        with lock:
            s = load()
            s.setdefault("tidy", {})[tid] = {"at": at, "finished": ok, "quote": quote, "why": why}
            save(s)
    with lock:
        s = load()
        s["tidy"] = {t: v for t, v in s.get("tidy", {}).items() if t in threads}
        save(s)
    if failed:
        raise failed
    return len(jobs)


def keep_open(tid):
    """The owner wants this thread in the menu: never suggest it again."""
    with lock:
        s = load()
        if tid not in s.get("tidy", {}):
            return False
        s["tidy"][tid]["keep"] = True
        save(s)
        return True


def worker():
    """A full AI scan runs only when the owner asks. The answer check runs by itself, only on questions in doubt.
    The look for finished threads runs once a day."""
    pause = 15             # the first look comes soon after start
    while True:
        asked = wake.wait(pause)
        pause = CHECK_EVERY
        wake.clear()
        status["busy"] = asked
        try:
            if asked:
                scan()
            check_answers()
            tidy()
            status["error"] = None
        except Exception as e:
            status["error"] = str(e)[:300] or type(e).__name__
            log.warning("check failed: %s", type(e).__name__)      # no thread text in the log
        status["busy"] = False


def formal_requests(c, threads):
    """Questions and permission prompts T3 itself knows are open. No model needed."""
    out = []
    for rid, tid, kind, at, raw in c.execute("""select runtime_request_id, thread_id, kind, created_at, payload_json
            from orchestration_v2_projection_runtime_requests where status='pending'"""):
        if tid not in threads:
            continue
        m = re.search(r'"question"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
        q = json.loads(f'"{m[1]}"') if m else ("השיחה עצורה ומחכה לתשובה שלך" if kind == "user_input" else "השיחה עצורה ומחכה לאישור הרשאה")
        out.append({"id": rid, "thread": tid, "at": at, "kind": "blocked", "question": q, "recommendation": "", "when": "urgent", "note": "", "also_in": []})
    return out


def live_items(c, tid, human_at, scanned_to):
    """What the thread itself says since the owner's last reply. Returns (items, has_block)."""
    rows = c.execute("""select m.created_at, json_extract(m.payload_json,'$.text'), r.status
        from orchestration_v2_projection_messages m left join orchestration_v2_projection_runs r on r.run_id=m.run_id
        where m.thread_id=? and m.role='assistant' and m.streaming=0 and m.created_at>?
        order by m.created_at desc limit 80""", (tid, human_at or "")).fetchall()
    make = lambda at, x: {"id": hashlib.sha1(f"{tid}|{human_at}|{x['question']}".encode()).hexdigest()[:12],
                          "thread": tid, "at": at, "note": "", "also_in": [], **x}
    for at, text, _ in rows:       # the newest block replaces older ones
        found = markers.block(text)
        if found is not None:
            return [make(at, x) for x in found], True
    if rows and rows[0][2] not in ACTIVE and rows[0][0] > scanned_to:
        q = markers.guess(rows[0][1])
        if q:
            return [make(rows[0][0], {"kind": "guess", "when": "normal", "question": q, "recommendation": ""})], False
    return [], False


def hidden(m):
    return bool(m.get("closed")) or m.get("until", "") > now()


def view():
    with lock:
        s = load()
    c = db()
    try:
        threads = open_threads(c)
        items = formal_requests(c, threads)
        live = {t: live_items(c, t, v["human_at"], s["cursors"].get(t, "")) for t, v in threads.items()}
        tidied = {t: v for t, v in s.get("tidy", {}).items() if v.get("finished") and not v.get("keep")}
        free = closable(c, threads, s) if tidied else {}
    finally:
        c.close()
    marks = s.get("marks", {})
    for found, _ in live.values():
        items += [i for i in found if not hidden(marks.get(i["id"], {}))]
    for i in s["items"]:           # from an AI scan
        t = threads.get(i["thread"])
        if not t or hidden(i) or live[i["thread"]][1]:
            continue               # the thread's own block is newer and more exact
        k = i.get("check") or {}
        if i.get("kept") or (k.get("verdict") == "open" and k.get("human_at") == t["human_at"]):
            i = {**i, "when": "normal" if i.get("when") == "maybe_answered" else i.get("when", "normal")}
        elif k.get("verdict") and k.get("human_at") == t["human_at"]:
            i = {**i, "when": "maybe_answered", "note": "נבדק, ולא ברור אם ענית" + (": " + k["why"] if k.get("why") else "")}
        elif i.get("when") == "maybe_answered" or ((t["human_at"] or "") > i["at"] and (t["human_at"] or "") > s["cursors"].get(i["thread"], "")):
            i = {**i, "when": "maybe_answered", "note": "ייבדק לבד כשהסוכן יסיים לעבוד"}
        items.append(i)
    name = lambda tid: {"id": tid, "title": threads[tid]["title"], "project": threads[tid]["project"]}
    items = [{**{k: i.get(k, "") for k in ("id", "at", "kind", "question", "recommendation", "when", "note")},
              "thread": name(i["thread"]), "also_in": [name(t) for t in i["also_in"] if t in threads]} for i in items]
    items.sort(key=lambda i: i["at"])
    removed = [{**{k: i.get(k, "") for k in ("id", "question", "why", "quote", "by", "closed_at")}, "thread": name(i["thread"])}
               for i in s["items"] if i.get("closed") == "auto" and i["thread"] in threads]
    removed.sort(key=lambda i: i["closed_at"], reverse=True)
    done = [{"thread": name(t), "at": v["at"], "quote": v["quote"], "why": v["why"]} for t, v in tidied.items() if free.get(t) == v["at"]]
    return {"items": items, "removed": removed, "finished": done, "scanned_at": s["scanned_at"], "busy": status["busy"], "error": status["error"]}


def shared_view():
    """One list for all open tabs. T3 keeps a tab in every thread, and each asks every few seconds.
    A click in the list or a finished check shows at once."""
    with view_lock:
        key = (saves, status["busy"], status["error"])
        if shared["key"] != key or time.monotonic() > shared["until"]:
            shared.update(list=view(), key=key, until=time.monotonic() + SHARE)
        return shared["list"]


def t3_exe():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\t3code\shell\open\command") as k:
        return re.match(r'"([^"]+)"', winreg.QueryValueEx(k, "")[0])[1]


def open_thread(tid, answer=""):
    """Opens the thread in T3. An answer goes into the message box; T3 never sends it, the owner presses Enter."""
    c = db()
    try:
        if not c.execute("select 1 from orchestration_v2_projection_threads where thread_id=?", (tid,)).fetchone():
            return False
    finally:
        c.close()
    env = (T3 / "environment-id").read_text("utf-8").strip()
    url = f"t3code://threads/{env}/{quote(tid, safe='')}"
    answer = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]", "", answer).strip()   # T3 warns about hidden marks
    if not answer:
        os.startfile(url)
    else:           # not startfile: Windows cuts a link at about 2,000 characters, and a Hebrew letter takes six
        subprocess.Popen([t3_exe(), f"{url}?prompt={quote(answer, safe='')}"], close_fds=True)
    return True


def mark(item_id, action):
    with lock:
        s = load()
        # AI items live in the state file; items read live from a thread only keep a mark there.
        m = next((i for i in s["items"] if i["id"] == item_id), None)
        if m is None:
            if not re.fullmatch(r"[0-9a-f]{12}", str(item_id)):
                return False
            m = s.setdefault("marks", {}).setdefault(item_id, {})
        if action == "done":
            m.update(closed="owner", closed_at=now())
        elif action == "later":
            m["until"] = (datetime.now().astimezone().replace(hour=8, minute=0, second=0, microsecond=0)
                          + timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        elif action == "restore":      # the owner says it is still open: never remove it by itself again
            for k in ("closed", "closed_at", "why", "quote", "by"):
                m.pop(k, None)
            m["kept"] = True
        elif action == "undo":
            for k in ("closed", "closed_at", "until"):
                m.pop(k, None)
        else:
            return False
        save(s)
        return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def local(self):   # blocks DNS rebinding
        return self.headers.get("Host") == f"127.0.0.1:{PORT}"

    def do_GET(self):
        if not self.local():
            return self.reply(403, {})
        if self.path == "/":
            return self.reply(200, (HERE / "index.html").read_bytes(), "text/html")
        if self.path == "/ping":
            return self.reply(200, {"app": "t3-decisions"})
        if self.path == "/api":
            try:
                return self.reply(200, shared_view())
            except sqlite3.Error as e:
                return self.reply(500, {"error": f"אי אפשר לקרוא את הנתונים של T3: {e}"})
        self.reply(404, {})

    def do_POST(self):
        # A custom header cannot be sent cross-site without a CORS preflight, which is never granted.
        if not self.local() or self.headers.get("X-Decisions") != "1":
            return self.reply(403, {})
        try:
            b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000)) or b"{}")
        except ValueError:
            return self.reply(400, {})
        if self.path == "/open":
            answer = b.get("answer") or ""
            if not isinstance(answer, str) or len(answer) > 4000:
                return self.reply(400, {"error": "התשובה ארוכה מדי. אפשר עד 4,000 תווים."})
            ok = open_thread(str(b.get("thread")), answer)
        elif self.path == "/mark":
            ok = mark(b.get("id"), b.get("action"))
        elif self.path == "/keep":
            ok = keep_open(str(b.get("thread")))
        elif self.path == "/refresh":
            ok = True
            wake.set()
        else:
            ok = False
        self.reply(200 if ok else 404, {"ok": ok})


def show_window():
    edge = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe"
    if edge.exists():
        subprocess.Popen([str(edge), f"--app={URL}", "--window-size=480,820"])
    else:
        os.startfile(URL)


def stuck_check(every=20, tries=3):
    """Ends the process when the list stops answering. The Windows task then starts it again."""
    failed = 0
    while failed < tries:
        time.sleep(every)
        try:
            urlopen(URL + "api", timeout=15).read()
            failed = 0
        except HTTPError:      # an error answer is still an answer
            failed = 0
        except OSError as e:
            failed += 1
            log.warning("no answer from myself (%s of %s): %s", failed, tries, e)
    log.error("stuck, ending so that Windows starts me again")
    os._exit(1)


def running():
    try:
        return b"t3-decisions" in urlopen(URL + "ping", timeout=1).read()
    except OSError:
        return False


def main():
    window, watch = "--window" in sys.argv, "--watch" in sys.argv
    while True:
        if not running():
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
                break
            except OSError:    # another copy was faster, or is stuck and about to end
                pass
        if not watch:
            if window:
                show_window()
            return
        time.sleep(5)          # the Windows task waits here and takes over when the other copy stops
    out = RotatingFileHandler(HERE / "server.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    out.setFormatter(logging.Formatter("%(asctime)s [%(process)d] %(message)s"))
    log.addHandler(out)
    log.setLevel(logging.INFO)
    log.info("started%s, claude %s", " by the Windows task" if watch else "", "found" if shutil.which("claude") else "not found")
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=stuck_check, daemon=True).start()
    if window:
        show_window()
    try:
        srv.serve_forever()
    except BaseException:
        log.exception("stopped")
        raise


if __name__ == "__main__":
    ThreadingHTTPServer.allow_reuse_address = False
    main()
