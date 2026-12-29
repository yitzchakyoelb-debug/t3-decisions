> One live list of the decisions that wait for you across all your [T3 Code](https://github.com/pingdotgg/t3code) threads. Windows only, Hebrew interface. Unofficial, not affiliated with T3 Code.

<div dir="rtl">

# מחכה לך

רשימה אחת של כל ההחלטות שמחכות לך בכל השיחות של [T3 Code](https://github.com/pingdotgg/t3code), עם תשובה בלחיצה וכפתור בסרגל של כל שיחה.

![המסך, עם נתונים לדוגמה](docs/screen.png)

## מה הוא עושה

- **מציג בזמן אמת** מה מחכה לך. הסוכן מסיים הודעה בבלוק "מחכה לך", והכלי קורא אותו ישר מהמחשב, בלי מודל ובלי טוקנים.
- **עונים מתוכו.** "כן", "לא" או תשובה אחרת פותחים את השיחה הנכונה כשהתשובה כבר כתובה. רק אתה לוחץ Enter.
- **"תזכיר לי"** פותח את השיחה עם בקשה להסבר קצר לפני שמחליטים.
- **בודק לבד אם כבר ענית.** ‏Haiku קורא רק שאלות שיש בהן ספק. הסרה דורשת ציטוט אמיתי מהשיחה ובדיקה שנייה, ואפשר להחזיר לרשימה.
- **מציע לסגור שיחות שהסתיימו.** פעם ביום, רק שיחות שסוכן פתח ושלא נעצת.

הכלי קורא את הנתונים של T3 ולא כותב אליהם. הוא זמין רק מהמחשב עצמו. לבדיקות ה־AI נשלחים ל־Claude קטעים מהשיחות הרלוונטיות, דרך ה־CLI שלך.

## התקנה

צריך Windows, ‏T3 Code, ‏Python 3.11 ומעלה, ו־`claude` מחובר בשביל בדיקות ה־AI.

</div>

```powershell
git clone https://github.com/yitzchakyoelb-debug/t3-decisions "$HOME\.t3\projects\decisions"
powershell -ExecutionPolicy Bypass -File "$HOME\.t3\projects\decisions\install.ps1"
```

<div dir="rtl">

ההתקנה מפעילה את הכלי דרך משימה מתוזמנת של Windows בשם `T3 Decisions`, יוצרת קיצור דרך בשולחן העבודה ומדפיסה את הפקודה לכפתור.

הכלי לא תלוי ב־T3: אם הוא נופל או נתקע, Windows מפעיל אותו שוב תוך כדקה. מה שקרה נרשם ב־`server.log`.

אחריה מוסיפים את [ההוראות לסוכנים](docs/agent-instructions.md). בלעדיהן הכלי רק מנחש מה מחכה לך.

## הכפתור בסרגל של T3

ב־T3 אין מערכת תוספים. הכפתור הוא Project script: לחיצה עליו מפעילה את הכלי אם הוא סגור, ופותחת את הרשימה ליד השיחה. מגדירים אותו פעם אחת כברירת מחדל, וגם פרויקטים חדשים מקבלים אותו לבד.

**הדרך הקצרה:** לשלוח את זה לסוכן באחת השיחות ב־T3, עם הפקודה שההתקנה הדפיסה:

</div>

```text
Add this button to "defaultProjectScripts" (a list) in ~/.t3/userdata/settings.json.
Back the file up first, keep everything else in it, and replace it in one step.
{ "id": "decisions", "name": "מחכה לך", "icon": "play", "runOnWorktreeCreate": false,
  "previewUrl": "http://127.0.0.1:47391/", "autoOpenPreview": true,
  "command": "<the command that install.ps1 printed>" }
A project with its own scripts ignores the default. For each of those, add the button with
t3_project_update. The scripts field replaces the whole list, so keep the existing scripts.
Then list the projects and confirm that all of them have the button and nothing else changed.
```

<div dir="rtl">

פרויקט שיש לו כפתורים משלו לא מקבל את ברירת המחדל. אם מוסיפים לפרויקט כפתור אחר, צריך להוסיף לו גם את הכפתור הזה.

**ידנית, לפרויקט אחד:** בפרטי השיחה בוחרים Add project script, וממלאים שם, פקודה, כתובת תצוגה `http://127.0.0.1:47391/` ופתיחה אוטומטית של התצוגה.

## הסרה

</div>

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Remove
```

<div dir="rtl">

את הכפתור מוחקים מ־`defaultProjectScripts` ומהגדרות הפרויקטים שהוסיפו אותו בנפרד.

## בדיקות

| פקודה | מה נבדק |
|---|---|
| `python test_tool.py` | כל הלוגיקה, בלי T3 ובלי מודל |
| `python check_live.py load` | הכלי שרץ עכשיו: העומס כש־60 לשוניות פתוחות |
| `python check_live.py task` | ש־Windows שומר עליו |
| `python test_ui_answers.py` | המסך והתשובות, בדפדפן אמיתי. דורש `playwright` |
| `python test_ui_finished.py` | ההצעות לסגירת שיחות |
| `python eval_check.py` | המודל האמיתי: האם כבר ענית |
| `python eval_tidy.py` | המודל האמיתי: האם השיחה הסתיימה |

אחרי כל שינוי בקובצי `*_prompt.txt` מריצים את שתי בדיקות המודל. נדרשות 0 הסרות שגויות.

## מגבלות

- תוסף עצמאי, לא מוצר רשמי של T3 Code.
- ל־Windows בלבד, והממשק בעברית.
- הכלי קורא את מסד הנתונים הפנימי של T3, ולכן עדכון של T3 יכול לשבור אותו.
- שיחות שנסגרו או הועברו לארכיון לא מופיעות ברשימה.
- הרשימה שלך נשמרת ב־`state.json` ולא עולה ל־git.

</div>

<div dir="rtl">

## רישיון

[MIT](LICENSE): מותר להשתמש, לשנות ולהפיץ, בלי אחריות.

</div>
