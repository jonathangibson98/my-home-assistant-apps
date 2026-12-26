"""The wording and age maths for Calendar Plus.

Pure Python, no Home Assistant imports. It is used by the add-on (previews and sensors) and by the bundled
Live Calendar integration (so the extras show up in the calendar entity itself).
"""
import datetime as dt
import re
from zoneinfo import ZoneInfo

SUFFIX = re.compile(r"\s*(?:['’]s?\s+)?(?:\d{1,3}(?:st|nd|rd|th)\s+)?(?:birthday|bday|b-day|anniversary)\b.*$", re.I)
PREFIX = re.compile(r"^\s*(?:birthday|bday|anniversary)\s*[:\-–]\s*", re.I)
YEAR = re.compile(r"\b(19\d\d|20\d\d)\b")
AGE_IN_TEXT = re.compile(r"\b(?:turns?|turning|age)\s+(\d{1,3})\b|\b(\d{1,3})(?:st|nd|rd|th)\s+(?:birthday|bday)", re.I)


def person_of(message):
    """'Sam’s Birthday' -> 'Sam'."""
    m = PREFIX.sub("", str(message or ""))
    m = SUFFIX.sub("", m).strip(" -–:")
    return m or str(message or "").strip()


def key(name):
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower().replace("’", "'")).strip()


def parse_born(v):
    """'1995' or '1995-06-14' -> (year, month|None, day|None) or None."""
    v = str(v or "").strip()
    m = re.match(r"^(\d{4})(?:-(\d{1,2})-(\d{1,2}))?$", v)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)) if m.group(2) else None, int(m.group(3)) if m.group(3) else None


def when_words(days, date):
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days < 7:
        return "on " + date.strftime("%A")
    return "on " + date.strftime("%B ") + str(date.day)


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def duration_words(months):
    """38 -> '3 years 2 months', 12 -> '1 year', 5 -> '5 months'."""
    y, m = divmod(max(0, months), 12)
    parts = ([plural(y, "year")] if y else []) + ([plural(m, "month")] if m else [])
    return " ".join(parts) or "0 months"


def enrich(kind, people, ev, now, tz="UTC"):
    """One calendar event in, the same event with the extras out."""
    s = ev.get("start") or {}
    all_day = "date" in s
    raw = s.get("date") or s.get("dateTime") or ""
    try:
        if all_day:
            start = dt.date.fromisoformat(raw)
            start_dt = None
        else:
            start_dt = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=ZoneInfo(tz))
            start_dt = start_dt.astimezone(ZoneInfo(tz))
            start = start_dt.date()
    except Exception:  # noqa: BLE001
        return None
    e = ev.get("end") or {}
    msg = str(ev.get("summary") or "")
    desc = str(ev.get("description") or "")
    days = (start - now).days
    out = {"message": msg, "date": start.isoformat(), "all_day": all_day, "days_until": days,
           "start": raw, "end": e.get("date") or e.get("dateTime") or "", "weekday": start.strftime("%A"),
           "location": ev.get("location") or "", "description": desc}
    if start_dt:
        out["time"] = start_dt.strftime("%H:%M")
    when = when_words(days, start)
    if kind == "plain":
        out["text"] = f"{msg} {when}"
        return out
    name = person_of(msg)
    out["person"] = name
    p = people.get(key(name)) or {}
    if p.get("note"):
        out["note"] = p["note"]
    born = parse_born(p.get("born"))
    source = "list" if born else ""
    if not born:  # a year written in the event itself, like "Sam (1995)"
        for text in (msg, desc):
            m = YEAR.search(text)
            if m:
                born = (int(m.group(1)), None, None)
                source = "event"
                break
    if kind == "birthday":
        age = None
        if born:
            age = start.year - born[0]
        else:
            for text in (msg, desc):
                m = AGE_IN_TEXT.search(text)
                if m:
                    age = int(m.group(1) or m.group(2))
                    source = "event"
                    break
        if age is not None and age >= 0:
            out["turning_age"] = age
            out["current_age"] = age if days <= 0 else age - 1
            out["age_source"] = source
            if born and born[1] and born[2]:
                out["born"] = f"{born[0]:04d}-{born[1]:02d}-{born[2]:02d}"
            elif born:
                out["born"] = str(born[0])
            out["text"] = f"{name} turns {age} {when}" if days >= 0 else f"{name} turned {age}"
        else:
            out["text"] = f"{name}'s birthday {when}"
            out["needs_year"] = True
    else:
        if born:
            years = start.year - born[0]
            months = None
            if born[1]:  # a full start date: count the months too, like "3 years 4 months"
                def months_at(d):
                    return (d.year - born[0]) * 12 + (d.month - born[1]) - (1 if d.day < (born[2] or 1) else 0)
                at_event = months_at(start)   # on the anniversary itself this is always whole years
                so_far = months_at(now)       # how long it has been as of today: "3 years 4 months"
                if so_far < 0:
                    so_far = at_event
                years = at_event // 12
                months = so_far
                out["months"] = so_far
                out["duration"] = duration_words(so_far)
                out["event_duration"] = duration_words(at_event)
                out["born"] = f"{born[0]:04d}-{born[1]:02d}-{born[2] or 1:02d}"
            out["years"] = years
            if months is not None:
                if days > 0 and years > 0 and months > 0 and months != years * 12:
                    out["text"] = f"{name}: {out['duration']} so far ({plural(years, 'year')} {when})"
                elif months > 0 and (days <= 0 or months == years * 12):
                    out["text"] = f"{name}: {out['duration']} {when}"
                elif years > 0:
                    out["text"] = f"{name}: {plural(years, 'year')} {when}"
                else:
                    out["text"] = f"{name} {when}"
            else:
                out["text"] = f"{name}: {plural(years, 'year')} {when}" if years > 0 else f"{name} {when}"
        else:
            out["text"] = f"{name} {when}"
            out["needs_year"] = True
    return out




def label_of(r):
    """Short extra for the end of an event title, like 'turns 28' or '5 years'. Empty when there is nothing to add."""
    if r.get("turning_age") is not None:
        return f"turns {r['turning_age']}" if r["days_until"] >= 0 else f"turned {r['turning_age']}"
    if r.get("duration") and r.get("months"):
        return r["duration"]
    if r.get("years"):
        return plural(r["years"], "year")
    return ""


MARK = "✦ "
LABEL_RE = re.compile(r"\s*\((?:turns|turned) \d+\)$|\s*\((?:\d+ years?)?(?: ?\d+ months?)?\)$")


def clean(ev):
    """Take our own extras back off an event (so the add-on never reads its own wording as input)."""
    ev = dict(ev)
    ev["summary"] = LABEL_RE.sub("", str(ev.get("summary") or ""))
    ev["description"] = "\n".join(l for l in str(ev.get("description") or "").split("\n") if not l.startswith(MARK)).strip("\n")
    return ev


def note_lines(r):
    """Lines put in front of the event's description."""
    out = []
    if r.get("turning_age") is not None:
        out.append(f"Turning {r['turning_age']} (now {r['current_age']})" if r["days_until"] > 0 else f"Turns {r['turning_age']}" if r["days_until"] == 0 else f"Turned {r['turning_age']}")
    if r.get("duration") and r.get("months"):
        out.append(r["duration"])
    elif r.get("years"):
        out.append(f"{plural(r['years'], 'year')}")
    if r.get("note"):
        out.append(r["note"])
    return [MARK + l for l in out]
