"""Run: python test_tool.py. Uses a throwaway database, no T3 and no model."""
import json, sqlite3, tempfile
from pathlib import Path
import server as S
d = Path(tempfile.mkdtemp()); S.STATE = d / "state.json"
w = sqlite3.connect(d / "t.sqlite")
w.executescript("""create table projection_projects(project_id,title);
create table orchestration_v2_projection_threads(thread_id,project_id,title,payload_json,deleted_at,archived_at);
create table orchestration_v2_projection_runs(run_id,thread_id,ordinal,status);
create table orchestration_v2_projection_runtime_requests(runtime_request_id,thread_id,kind,status,created_at,payload_json);
create table scheduled_tasks(thread_id,enabled,next_run_at);
create table orchestration_v2_projection_messages(thread_id,run_id,role,streaming,created_at,payload_json);""")
S.db = lambda: sqlite3.connect(d / "t.sqlite")
def no_model(*a): raise AssertionError("model called")
S.ask_model = no_model
w.execute("insert into orchestration_v2_projection_threads values('A','p','a','{}',null,null)")
n = [0]
def say(who, text, status="completed"):
    n[0] += 1; at = f"2026-12-25T01:{n[0]:02}:00.000Z"
    w.execute("insert into orchestration_v2_projection_runs values(?,?,?,?)", (f"r{n[0]}", "A", n[0], status))
    p = {"text": text, "createdBy": "user" if who == "owner" else "agent", "creationSource": "web"}
    w.execute("insert into orchestration_v2_projection_messages values('A',?,?,0,?,?)",
              (f"r{n[0]}", "assistant" if who == "agent" else "user", at, json.dumps(p))); w.commit()
qs = lambda: [(i["kind"], i["question"]) for i in S.view()["items"]]
def check(name, got, want): assert got == want, (name, got, want); print("ok:", name)

say("owner", "תתחיל")
say("agent", "מוכן.\n\n**מחכה לך**\n- [החלטה] להתקין? | המלצה: כן\n- [לבדוק] לפתוח את המסך")
check("block shown live", qs(), [("decision", "להתקין?"), ("action", "לפתוח את המסך")])
say("other", "דיווח משיחה אחרת"); say("agent", "קיבלתי דיווח.")
check("another agent's report does not drop it", len(qs()), 2)
say("owner", "/compact"); check("/compact is not an answer", len(qs()), 2)
say("agent", "נסגר.\n\n**מחכה לך:** אין"); check("explicit none clears", qs(), [])
say("agent", "**מחכה לך**\n- [החלטה] להתקין?")
i = S.view()["items"][0]["id"]
S.mark(i, "done"); check("done", qs(), []); S.mark(i, "undo"); check("undo", len(qs()), 1)
S.mark(i, "later"); check("later", qs(), []); S.mark(i, "undo")
say("owner", "כן", "running"); check("owner reply clears at once", qs(), [])
say("agent", "עובד על זה.", "running"); check("no guess while running", qs(), [])
say("agent", "הכול מוכן. להתקין עכשיו אצל כולם?"); check("no block: guessed", qs(), [("guess", "הכול מוכן. להתקין עכשיו אצל כולם?")])
S.save({"cursors": {}, "scanned_at": None, "items": [{"id": "x", "thread": "A", "at": "2026-12-25T01:00:30.000Z", "kind": "decision", "question": "ישן", "recommendation": "", "also_in": []}]})
check("old AI item kept as maybe answered", [i["when"] for i in S.view()["items"] if i["question"] == "ישן"], ["maybe_answered"])
say("agent", "**מחכה לך**\n- [דחוף] חדש?"); check("block replaces AI item and guess", qs(), [("decision", "חדש?")])
check("bad mark id refused", S.mark("../x", "done"), False)
# automatic check of questions in doubt, with a fake model
state = lambda **k: S.save({"cursors": {}, "scanned_at": None, "items": [{"id": "y", "thread": "A", "at": t0, "kind": "decision", "question": "לשדרג?", "recommendation": "", "when": "normal", "also_in": [], **k}]})
calls = []
def fake(first, second):
    def f(p, model, prompt):
        calls.append((model, prompt)); return second if prompt == "confirm_prompt.txt" else {"results": [{"id": "y", **first}]}
    S.ask_model = f; calls.clear()
YES, NO = {"settled": True, "still_waiting": False}, {"settled": False, "still_waiting": False}
when = lambda: [(i["when"], i["question"]) for i in S.view()["items"]]
gone = lambda: [(i["quote"], i["by"]) for i in S.view()["removed"]]
say("agent", "לשדרג?"); t0 = f"2026-12-25T01:{n[0]:02}:30.000Z"; state(); say("owner", "כן, תשדרג"); say("agent", "שודרג לגמרי עכשיו", "running")
fake({}, {}); S.check_answers(); check("active thread waits, no call", calls, [])
w.execute("update orchestration_v2_projection_runs set status='completed'"); w.commit()
fake({"verdict": "answered", "n": 1, "quote": "מאשר הכול"}, YES); S.check_answers(); check("invented quote never removes", (when(), gone()), ([("maybe_answered", "לשדרג?")], []))
S.check_answers(); check("same message is not checked twice", len(calls), 1)
state(); fake({"verdict": "answered", "n": 1, "quote": "כן, תשדרג"}, NO); S.check_answers(); check("second check can refuse", (when(), len(calls)), ([("maybe_answered", "לשדרג?")], 2))
state(); fake({"verdict": "open"}, YES); S.check_answers(); check("open goes back to decisions", when(), [("normal", "לשדרג?")])
state(); fake({"verdict": "answered", "n": 1, "quote": "כן, תשדרג"}, YES); S.check_answers(); check("both agree: removed, with the quote", (when(), gone()), ([], [("כן, תשדרג", "owner")]))
check("cheap model only", {m for m, _ in calls}, {"claude-haiku-5-5"})
S.mark("y", "restore"); check("owner can bring it back", (when(), gone()), ([("normal", "לשדרג?")], []))
say("owner", "עוד משהו"); say("agent", "בסדר"); calls.clear(); S.check_answers(); check("brought back stays", (when(), calls), ([("normal", "לשדרג?")], []))
def broken(*a): calls.append(1); raise RuntimeError("x")
state(); say("owner", "היי"); say("agent", "שלום"); S.ask_model = broken; calls.clear()
for _ in range(6):
    try: S.check_answers()
    except RuntimeError: pass
check("model failure: kept, and gives up after 3", (when()[0][0], len(calls)), ("maybe_answered", 3))
S.ask_model = no_model
# finished threads, with a fake model
def thread(tid, end="הכול הותקן ונבדק. העבודה הסתיימה.", status="completed", at="2026-12-25T03:00:00.000Z", **p):
    w.execute("insert into orchestration_v2_projection_threads values(?,'p',?,?,null,null)", (tid, tid, json.dumps({"createdBy": "agent", **p})))
    w.execute("insert into orchestration_v2_projection_runs values(?,?,1,?)", ("r" + tid, tid, status))
    w.execute("insert into orchestration_v2_projection_messages values(?,?,'assistant',0,?,?)", (tid, "r" + tid, at, json.dumps({"text": end, "createdBy": "agent"}))); w.commit()
thread("done"); thread("done2"); thread("by-owner", createdBy="user"); thread("pinned", pinnedAt="2026-12-25"); thread("running", status="running"); thread("failed", status="failed")
thread("asks", "סיימתי.\n\n**מחכה לך**\n- [החלטה] להתקין?"); thread("fresh", at=S.now()); thread("settled", settledAt="2026-12-25"); thread("parent"); thread("kid", status="running", lineage={"parentThreadId": "parent"})
thread("planned"); w.execute("insert into scheduled_tasks values('planned',1,'2027-01-01')"); w.commit()
S.save({"cursors": {}, "scanned_at": None, "items": []}); asked = []
def model(first, second):
    def f(p, model, prompt): asked.append(p["title"]); return second if prompt == "tidy_confirm.txt" else first
    S.ask_model = f; asked.clear()
def again():
    s = S.load(); s["tidy_at"] = ""; S.save(s); asked.clear(); S.tidy()
fin = lambda: sorted(i["thread"]["id"] for i in S.view()["finished"])
FIN = {"left": [], "finished": True, "n": 1, "quote": "העבודה הסתיימה.", "why": "x"}; SAFE = {"still_open": "", "safe_to_hide": True}
model(FIN, SAFE); S.tidy(); check("only idle agent threads with nothing open are read", sorted(set(asked)), ["done", "done2"])
check("suggested", fin(), ["done", "done2"])
asked.clear(); S.tidy(); check("once a day", asked, []); again(); check("unchanged thread is not read again", asked, [])
check("keep", (S.keep_open("done2"), S.keep_open("nope"), fin()), (True, False, ["done"]))
def add(tid, at): w.execute("insert into orchestration_v2_projection_messages values(?,?,'user',0,?,?)", (tid, "r" + tid, at, json.dumps({"text": "עוד", "createdBy": "agent"}))); w.commit()
add("done", "2026-12-25T04:00:00.000Z"); check("new message cancels the suggestion at once", fin(), [])
for name, a, b in (("something left", {**FIN, "left": ["בדיקה מחר"]}, SAFE), ("invented quote", {**FIN, "quote": "הכול מושלם לגמרי"}, SAFE), ("second check refuses", FIN, {"still_open": "בדיקה מחר", "safe_to_hide": False})):
    s = S.load(); s["tidy"] = {}; S.save(s); model(a, b); again(); check(name + ": not suggested", fin(), [])
S.ask_model = no_model
check("work to come is refused without a model", [S.finished({"messages": [{"n": 1, "from": "agent", "text": x}]})[0] for x in ("הסתיים. הבדיקה תרוץ מחר.", "מוכן, ועוד לא הותקן.")], [False, False])
real, builds = S.view, []
S.view = lambda: (builds.append(1), real())[1]
for _ in range(20): S.shared_view()
check("many tabs share one list", len(builds), 1)
S.save(S.load()); S.shared_view(); check("a change shows at once", len(builds), 2)
S.shared["until"] = 0; S.shared_view(); check("the list is rebuilt when old", len(builds), 3)
S.view = real
from urllib.parse import urlsplit, parse_qs
runs, plain_links = [], []
S.T3 = d; (d / "environment-id").write_text("env1"); S.t3_exe = lambda: "T3.exe"
S.subprocess.Popen = lambda a, **k: runs.append(a); S.os.startfile = plain_links.append
answer = 'לגבי: "להתקין?" & 50% #1 +\n\nהתשובה שלי: כן\u200f'
check("answer opens the thread", S.open_thread("A", answer), True)
u = urlsplit(runs[0][1])
check("link goes to the right thread", (runs[0][0], u.scheme, u.netloc, u.path, u.fragment), ("T3.exe", "t3code", "threads", "/env1/A", ""))
check("text arrives whole, hidden marks removed", parse_qs(u.query), {"prompt": [answer[:-1]]})
S.open_thread("A", "א" * 4000); check("longest answer fits a Windows command", len(runs[1][1]) < 32000, True)
S.open_thread("A"); check("no answer: plain link", plain_links, ["t3code://threads/env1/A"])
check("unknown thread refused", (S.open_thread("nope", "כן"), len(runs)), (False, 2))
print("ALL PASS, no model call")
