"""Run: python test_ui_answers.py [screenshot.png]. Answering, in real Edge with made-up data. Needs: pip install playwright."""
import sys,json,threading,os
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
import server as S
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
def it(id,t,q,r="",kind="decision",when="normal"): return {"id":id,"at":"2026-12-26T06:00:00.000Z","kind":kind,"question":q,"recommendation":r,"when":when,"note":"","thread":{"id":t,"title":"שיחה "+t,"project":"אתר"},"also_in":[]}
data=[it("a","A","להתקין היום את דפי העזרה?","כן, אם אתה ליד המחשב"),it("b","B","לחסום פורטים?","כן"),it("c","B","לשלוח פנייה לספק?","כן"),it("e","B","להסיר טווח?","לברר קודם עם הלקוח"),
 it("f","C","לפתוח את האתר החדש ולבדוק","",'action'),it("g","D","השיחה עצורה","",'blocked','urgent')]
S.view=lambda:{"removed":rem,"items":data,"scanned_at":None,"busy":False,"error":None}
rem=[{"id":"z","question":"לשדרג?","why":"","quote":"כן, תשדרג","by":"owner","closed_at":"2026-12-26T06:00:00.000Z","thread":{"id":"A","title":"שיחה A","project":""}}]; marks=[]; S.mark=lambda i,a:(marks.append((i,a)),rem.clear(),True)[2]
sent=[]; S.open_thread=lambda t,a="":(sent.append((t,a)),True)[1]
S.PORT=47399; srv=ThreadingHTTPServer(("127.0.0.1",47399),S.Handler); threading.Thread(target=srv.serve_forever,daemon=True).start()
def ck(n,g,w): print("ok" if g==w else "FAIL",n,"" if g==w else (g,w))
with sync_playwright() as p:
    b=p.chromium.launch(channel="msedge",headless=True); pg=b.new_page(viewport={"width":480,"height":820},color_scheme="dark"); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e))); pg.goto("http://127.0.0.1:47399/"); pg.wait_for_selector("li")
    row=lambda q:pg.locator("li",has_text=q)
    btn=lambda q,t:row(q).get_by_role("button",name=t,exact=True)
    btn("דפי העזרה","כן").click(); pg.wait_for_timeout(200)
    ck("single: one click opens",sent[-1:],[("A","לגבי: להתקין היום את דפי העזרה?\n\nהתשובה שלי: כן, לפי ההמלצה.")])
    ck("single: tells to press Enter",row("דפי העזרה").locator(".done").count(),1)
    btn("לחסום","כן").click(); btn("לשלוח","לא").click(); ck("many: not opened yet",len(sent),1)
    btn("להסיר","תשובה אחרת").click(); ta=row("להסיר").locator("textarea"); ck("focus in box",ta.evaluate("e=>e==document.activeElement"),True)
    pg.keyboard.type("קודם "); data[0]["question"]="להתקין היום את דפי העזרה? עודכן"; pg.wait_for_timeout(5600); pg.keyboard.type("תשאל את הלקוח")
    ck("live refresh keeps typing",ta.input_value(),"קודם תשאל את הלקוח"); ck("nothing sent alone",len(sent),1)
    pg.screenshot(path=(sys.argv[1] if len(sys.argv)>1 else None))
    pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
    ck("many: all three together",sent[-1],("B","התשובות שלי:\n\n1. לחסום פורטים?\nתשובה: כן, לפי ההמלצה.\n\n2. לשלוח פנייה לספק?\nתשובה: לא.\n\n3. להסיר טווח?\nתשובה: קודם תשאל את הלקוח"))
    n=len(sent); btn("לחסום","תזכיר לי").click(); pg.wait_for_timeout(200)
    ck("remind: right thread, one question, no answers",(len(sent)-n,sent[-1][0],"לחסום פורטים?" in sent[-1][1],"התשובה שלי" in sent[-1][1] or "לספק" in sent[-1][1],"לא אישור" in sent[-1][1]),(1,"B",True,False,True))
    ck("remind keeps chosen answers",btn("לחסום","כן").get_attribute("aria-pressed"),"true"); ck("blocked has no remind",row("עצורה").get_by_role("button",name="תזכיר לי").count(),0)
    pg.screenshot(path=(sys.argv[1] if len(sys.argv)>1 else None))
    ck("recommendation button",btn("להסיר","לפי ההמלצה").count(),1); ck("blocked has no answer",row("עצורה").locator(".a").count(),0)
    pg.locator("summary",has_text="לבדוק").click(); btn("האתר החדש","בוצע").click(); pg.wait_for_timeout(200); ck("action done",sent[-1][0],"C")
    row("דפי").locator(".go").click(); pg.wait_for_timeout(200); ck("title still opens without text",sent[-1],("A",""))
    sm=pg.locator("summary",has_text="הוסר אוטומטית"); ck("removed closed by default",pg.locator("#s-removed").get_attribute("open"),None); sm.click()
    ck("shows quote","ענית: \"כן, תשדרג\"" in pg.locator("#s-removed").inner_text(),True); pg.screenshot(path=(sys.argv[1] if len(sys.argv)>1 else None),full_page=True)
    pg.get_by_role("button",name="החזר לרשימה").click(); pg.wait_for_timeout(300); ck("restore",(marks,pg.locator("#s-removed").count()),([("z","restore")],0))
    for w in (360,1000):
        pg.set_viewport_size({"width":w,"height":800}); ck(f"no sideways scroll {w}",pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),True)
    ck("no page errors",errs,[]); b.close()
