<div dir="rtl">

# ההוראות לסוכנים

הכלי קורא בלוק קבוע בסוף ההודעה. מעתיקים את הטקסט לקובץ ההוראות הגלובלי: `~/.claude/CLAUDE.md` ל־Claude, ‏`~/.codex/AGENTS.md` ל־Codex.

</div>

## עברית, ל־Claude

```markdown
## סימון החלטות שמחכות למשתמש

כלי מקומי קורא את סוף ההודעה ומציג למשתמש מה מחכה לו. כשצריך ממנו תשובה, אישור או פעולה, ההודעה הסופית **מסתיימת** בבלוק הזה, בלי שום טקסט אחריו:

**מחכה לך**
- [החלטה] שאלה אחת שמובנת בלי לקרוא את השיחה, עם שם המוצר או הלקוח? | המלצה: כן, כי...
- [לבדוק] פעולה שרק המשתמש יכול לעשות

כללים:

- תגיות: `[החלטה]`, `[לבדוק]`, `[דחוף]` (מועד קרוב, נזק פעיל או סוד חשוף), `[אפשר לחכות]`. שורה לכל תשובה נפרדת, עד 25 מילים.
- הבלוק מחליף את הקודם: בכל בלוק חוזרים על מה שעדיין פתוח. אחרי כל תשובה של המשתמש, מה שעוד לא נענה נכתב שוב.
- אם מה שחיכה כבר לא נחוץ: `**מחכה לך:** אין`. אם לא חיכה כלום, לא כותבים כלום.
- רק השיחה שאחראית על העבודה מסמנת. שיחה שמעבירה דיווח מפנה אליה ולא מעתיקה. תת־סוכנים לא מסמנים.
- לא מסמנים דיווחים, סיכונים או אישורים שיידרשו רק בהמשך.

## סגירת שיחות שפתחת

שיחה נפרדת שפתחת ב־T3 (`t3_thread_launch`, `create_threads`) נשארת בתפריט של המשתמש עד שסוגרים אותה. כשהעבודה שנתת לה הסתיימה, קרא את סוף השיחה, ודא שהתוצאה התקבלה, ובצע `t3_thread_organize` עם `action: "settle"`. לפני שאתה מדווח על סיום העבודה שלך, עבור כך על כל השיחות שפתחת.

לא סוגרים שיחה אם:

- יש בה שאלה או פעולה שמחכה למשתמש. `**מחכה לך:** אין` לבדו לא מוכיח שהעבודה הסתיימה.
- עבודה בה רצה, ממתינה בתור, נכשלה או נעצרה באמצע.
- נשארו בה בדיקה עתידית, מעקב או המתנה לגורם אחר.
- היא נעוצה, המשתמש כתב בה, או שהוא ביקש אותה לשימושו.
- לא אתה פתחת אותה, או שלא ברור אם העבודה הסתיימה.

רק `settle`: לא `archive` ולא מחיקה. שיחה שנסגרה חוזרת לבד כשמגיעה אליה הודעה.
```

## English, for Codex

```markdown
## Marking decisions that wait for the user

A local tool reads the end of each message and shows the user what waits for them. When you need an answer, an approval or an action from the user, **end** the final message with this block, exactly in this Hebrew form, with no text after it:

**מחכה לך**
- [החלטה] One question, clear without reading the thread, naming the product or customer? | המלצה: כן, כי...
- [לבדוק] An action only the user can do

Rules:

- Write the items in Hebrew. Tags: `[החלטה]` (decision), `[לבדוק]` (check or do), `[דחוף]` (near deadline, active harm or exposed secret), `[אפשר לחכות]` (can wait). One line per separate answer, up to 25 words.
- The block replaces the previous one: repeat whatever is still open in every block. After each user reply, write again what was not answered.
- If what was waiting is no longer needed: `**מחכה לך:** אין`. If nothing was waiting, write nothing.
- Only the thread that owns the work marks it. A thread that relays a report links to it and does not copy. Subagents do not mark.
- Do not mark reports, risks, or approvals that will only be needed later.

## Closing threads you opened

A separate T3 thread that you opened (`t3_thread_launch`, `create_threads`) stays in the user's menu until someone closes it. When the work you gave it is finished, read the end of the thread, make sure its result was received, and call `t3_thread_organize` with `action: "settle"`. Before you report your own work as done, go through every thread you opened this way.

Do not settle a thread if:

- A question or action in it waits for the user. `**מחכה לך:** אין` alone does not prove that the work is finished.
- Work in it is running, queued, failed, or stopped partway.
- A future check, a follow-up, or a wait for someone else remains in it.
- It is pinned, the user wrote in it, or the user asked for it for their own use.
- You did not open it, or it is unclear whether the work is finished.

Only `settle`: never `archive` or delete. A settled thread comes back by itself when a message reaches it.
```
