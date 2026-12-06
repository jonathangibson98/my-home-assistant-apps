"""Guessed locations.

Some people have no location to read (no phone sharing, or a sensor that only says "away"). For
them you can say where they usually are at a given time ("Work, weekdays 8:00 to 17:00") and the
Location sensor shows that place whenever they are away at that time. A real place, such as one of
your zones, still wins unless you turn "Only when there is no location" off.
"""
from __future__ import annotations

import json
import logging
import os
import re

log = logging.getLogger("hub.guess")

DATA_DIR = os.environ.get("MT_HUB_DATA", "/data/hub")
PATH = os.path.join(DATA_DIR, "guess.json")
NO_LOCATION = {"", "away", "not_home", "unknown", "unavailable", "none"}
_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")


def _minutes(text):
    m = _TIME.fullmatch(str(text or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _hhmm(mins):
    return f"{mins // 60:02d}:{mins % 60:02d}"


def clean(c) -> dict:
    rules = []
    for r in (c.get("rules") if isinstance(c, dict) and isinstance(c.get("rules"), list) else [])[:60]:
        if not isinstance(r, dict):
            continue
        person = str(r.get("person") or "").strip().lower()
        place = re.sub(r"[\"{}\\]", "", str(r.get("place") or "")).strip()[:40]
        a, b = _minutes(r.get("from")), _minutes(r.get("to"))
        days = sorted({int(d) for d in (r.get("days") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
        if not person or not place or a is None or b is None:
            continue
        rules.append({"person": person, "place": place, "from": _hhmm(a), "to": _hhmm(b),
                      "days": days or list(range(7)), "only_unknown": r.get("only_unknown", True) is not False})
    return {"rules": rules}


def load() -> dict:
    try:
        with open(PATH, encoding="utf-8") as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return {"rules": []}


def save(c) -> dict:
    c = clean(c)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=2, ensure_ascii=False)
    return c


def applies(rule, now) -> bool:
    """Is `now` (a datetime) inside the rule's days and time window? A window that runs past midnight
    belongs to the day it started on."""
    a, b, t = _minutes(rule["from"]), _minutes(rule["to"]), now.hour * 60 + now.minute
    day = now.weekday()
    if a == b:
        return day in rule["days"]
    if a < b:
        return day in rule["days"] and a <= t < b
    if t >= a:
        return day in rule["days"]
    return t < b and (day - 1) % 7 in rule["days"]


def pick(person, current, now, rules=None):
    """The guessed place for this person right now, or None. `current` is what the sensor would show."""
    for r in (load()["rules"] if rules is None else rules):
        if r["person"] != str(person or "").strip().lower() or not applies(r, now):
            continue
        if r["only_unknown"] and str(current or "").strip().lower() not in NO_LOCATION:
            continue
        return r["place"]
    return None


def signature(now, rules=None):
    """Which rules are in effect now. When it changes, the sensor needs refreshing."""
    return tuple((r["person"], r["place"]) for r in (load()["rules"] if rules is None else rules) if applies(r, now))
