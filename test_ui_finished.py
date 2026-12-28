"""Run: python test_ui_finished.py [screenshot.png]. Finished threads, in real Edge with made-up data. Needs: pip install playwright."""
import sys,threading,json
import server as S
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
sys.stdout.reconfigure(encoding="utf-8")
T=lambda i:{"id":i,"title":"שיחה "+i,"project":"אתר"}
fin=[{"thread":T(x),"at":"2026-12-26T06:00:00.000Z","quote":"העבודה הסתיימה","why":"הותקן"} for x in("A","B")]
S.view=lambda:{"items":[],"removed":[],"finished":fin,"scanned_at":None,"busy":False,"error":None}
sent=[];kept=[]
S.open_thread=lambda t,a="":(sent.append((t,a)),True)[1]
S.keep_open=lambda t:(kept.append(t),fin.__delitem__(slice(1,2)),True)[2]
S.PORT=47398;srv=ThreadingHTTPServer(("127.0.0.1",47398),S.Handler);threading.Thread(target=srv.serve_forever,daemon=True).start()
def ck(n,g,w):print("ok" if g==w else "FAIL",n,"" if g==w else(g,w))
with sync_playwright() as p:
    b=p.chromium.launch(channel="msedge",headless=True);pg=b.new_page(viewport={"width":480,"height":500},color_scheme="dark");errs=[];pg.on("pageerror",lambda e:errs.append(str(e)));pg.goto("http://127.0.0.1:47398/");pg.wait_for_selector("li")
    li=lambda x:pg.locator("#s-finished li",has_text="שיחה "+x);btn=lambda x,t:li(x).get_by_role("button",name=t,exact=True)
    ck("two rows",pg.locator("#s-finished li").count(),2)
    btn("A","סגור").click();pg.wait_for_timeout(300)
    ck("close opens the same thread with the request",(sent[0][0],"settle" in sent[0][1],"אל תסגור" in sent[0][1]),("A",True,True));ck("tells to press Enter",li("A").locator(".done").count(),1)
    pg.screenshot(path=(sys.argv[1] if len(sys.argv)>1 else None))
    btn("A","פתח").click();pg.wait_for_timeout(200);ck("open has no text",sent[-1],("A",""))
    btn("B","השאר פתוחה").click();pg.wait_for_timeout(400);ck("keep",(kept,pg.locator("#s-finished li").count()),(["B"],1))
    ck("title does not count them",pg.locator("#h").inner_text(),"אין החלטות פתוחות")
    pg.set_viewport_size({"width":360,"height":600});ck("no sideways scroll",pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),True);ck("no page errors",errs,[]);b.close()
