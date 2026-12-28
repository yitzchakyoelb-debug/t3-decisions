"""Finds what waits for the owner in message text. Plain rules, no model calls."""
import re

HEAD = re.compile(r"^(?:#+\s*)?\**\s*מחכה לך\s*:?\s*\**\s*:?\s*(אין)?\s*\.?\s*$")
ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s*\**\[(החלטה|לבדוק|דחוף|אפשר לחכות)\]\**\s*(.+)$")
KINDS = {"החלטה": ("decision", "normal"), "לבדוק": ("action", "normal"),
         "דחוף": ("decision", "urgent"), "אפשר לחכות": ("decision", "later")}


def plain(s):
    s = re.sub(r"[\u200e\u200f\u2066-\u2069]", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    return re.sub(r"\*\*|`", "", s).strip()


def block(text):
    """Items of the closing block, [] for an explicit 'none', None when there is no block.
    The block must end the message, so a quoted example in the middle is not taken for a real one."""
    lines = [l for l in re.sub(r"[\u200e\u200f]", "", text or "").rstrip().splitlines() if l.strip()]
    found = []
    for line in reversed(lines):
        m = ITEM.match(line)
        if m:
            q, _, rec = m[2].partition("|")
            kind, when = KINDS[m[1]]
            found.append({"kind": kind, "when": when, "question": plain(q),
                          "recommendation": plain(re.sub(r"^\s*המלצה\s*:\s*", "", rec))})
            continue
        h = HEAD.match(line.strip())
        if h and h[1]:
            return [] if not found else None
        return found[::-1] if h and found else None
    return None


NOTHING = re.compile(r"אין (?:לך )?(?:כרגע )?(?:עכשיו )?(?:מה|צורך) (?:לאשר|להחליט|לעשות)|לא נדרש ממך|אין החלטות")
ASK = re.compile(r"(?:מחכ(?:ה|ים|ות)|ממתינ(?:ה|ים|ות)|ממתין) (?:עדיין )?(?:ל(?:תשובה|אישור|החלטה)(?: שלך|ך)|לתשובתך|לאישורך|להחלטתך|לך\b)"
                 r"|לאישורך|(?:מה )?(?:נדרש|צריך) ממך|מאשרת?\s*\?|מקובל\s*\?|(?:ההחלטה|השאלה)(?: \S+)?(?: שלך)?\s*:|(?:כתוב|כתבי|תכתוב) לי")


def guess(text):
    """One line that looks like a question to the owner, or None. Used only for messages with no block."""
    tail = re.sub(r"```.*?```", "", text or "", flags=re.S)[-1800:]
    if NOTHING.search(tail):
        return None
    lines = [plain(re.sub(r"^\s*(?:[-*#>]+|\d+\.)\s*", "", l)) for l in tail.splitlines()]
    lines = [l for l in lines if l and not l.startswith("|")]
    asks = [i for i, l in enumerate(lines) if ASK.search(l)]
    questions = [l for l in lines if re.search(r"\?\s*$", l) or "? " in l]
    if asks:
        i = asks[-1]
        near = next((l for l in lines[i:i + 4] if "?" in l), None)
        pick = near or (lines[i + 1] if lines[i].endswith(":") and i + 1 < len(lines) else lines[i])
    elif questions and questions[-1] in lines[-3:]:
        pick = questions[-1]
    else:
        return None
    return pick if len(pick) <= 220 else pick[:217].rsplit(" ", 1)[0] + "…"
