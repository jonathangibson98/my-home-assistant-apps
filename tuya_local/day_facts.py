"""Daily Facts: notable birthdays and notable deaths on today's date, made with Home Assistant's AI Task.

Settings and the last result live in one JSON file. Results go to Home Assistant as two MQTT sensors
(state = how many, attribute = the list) and, if you give a topic, to that MQTT topic as well, so a file_reader or
a dashboard card can show them. A person who died today (this year, on today's date) is marked.
"""
import datetime as dt
import json
import os
import threading
import time

DEFAULTS = {
    "enabled": False, "every_hours": 12, "count": 20, "interests": "", "interests_entity": "", "leave_out": "",
    "birthdays_topic": "", "deaths_topic": "",
}
CANDLE = "\U0001F56F\uFE0F"


def clean(items, kind, today):
    """Keep only real-looking entries on today's month and day, flag a death that happened today, sort, shorten each to what a card needs."""
    out = []
    seen = set()
    for p in items if isinstance(items, list) else []:
        if not isinstance(p, dict):
            continue
        try:
            month, day, year = int(p.get("month") or 0), int(p.get("day") or 0), int(p.get("year") or 0)
        except (TypeError, ValueError):
            continue
        name = str(p.get("name") or "").strip()
        if not name or (month, day) != (today.month, today.day) or year < 1900 or year > today.year:
            continue  # a wrong date is worse than a shorter list
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        known = str(p.get("known_for") or "").strip()
        item = {"name": name, "month": month, "day": day, "year": year, "known_for": known,
                "relevant": p.get("relevant") in (True, "true", "True", "yes", 1),
                "reason": str(p.get("reason") or "").strip()}
        if kind == "deaths":
            item["died_today"] = year == today.year
        text = "%s, %d, %s" % (name, year, known) if known else "%s, %d" % (name, year)
        item["display"] = (CANDLE + " Died today: " + text) if item.get("died_today") else text
        out.append(item)
    out.sort(key=lambda i: (not i.get("died_today", False), -i["year"]))
    return out


def prompt(kind, today, count, interests, leave_out):
    on = today.strftime("%B ") + str(today.day)
    if kind == "birthdays":
        task = ("List notable real people (celebrities, historical figures, athletes, musicians, actors, or public figures) born 1900 or later "
                "on today's date in history.")
        field = "year = whole number (birth year as an integer, 1900 or later)"
        rule = "Every person MUST have been born on today's month and day."
    else:
        task = ("List notable real people (celebrities, historical figures, athletes, musicians, actors, or public figures) who DIED on today's "
                "date in history, died 1900 or later. If someone notable died today, this very year (%d), include them first with year %d, but "
                "only if you are certain. Never guess a recent death." % (today.year, today.year))
        field = "year = whole number (the year they died, 1900 or later)"
        rule = "Every person MUST have died on today's month and day."
    extra = ""
    if interests:
        extra += "\nINTERESTS (prioritize people connected to these):\n" + interests + "\n"
    if leave_out:
        extra += "\nNever mention or pick people because of: " + leave_out + "\n"
    return (
        "Today's date is %s, %d.\n%s\nYOUR TASK: %s Use real, verifiable dates only. Do not invent people.\n\n"
        "Every item must be real public knowledge that can be verified. If you are not sure about an item, leave it out. Never invent anything: "
        "no made up names, dates or numbers.\n\nDATE RULE (most important, outranks everything):\n%s A person with any other date is WRONG, even if "
        "they match the interests perfectly. Double check each person's month and day before adding them. A shorter list is better than an "
        "uncertain entry.\n\nPRIORITY RULE: among people who pass the DATE RULE, first include any genuinely connected to the interests "
        "(mark \"relevant\": true with a short \"reason\"), then fill the rest, marked \"relevant\": false with \"reason\": \"\". If nobody "
        "matches, that is fine. Do NOT invent a connection or a person.\n\nOnly include people from 1900 or later. Spread people across decades "
        "where you know reliable examples. Pick a mix of well known and lesser known names. Keep the language clean, no profanity.\n\n"
        "List %d items.\nReturn ONLY valid JSON in exactly this structure, with no markdown code fences, no preamble, no explanation:\n"
        "{\"people\": [{\"name\": \"Full Name\", \"month\": 0, \"day\": 0, \"year\": 0, \"known_for\": \"brief description, 3-8 words\", "
        "\"relevant\": false, \"reason\": \"\"}]}\nFields: name = text; month = whole number (matching today's month); day = whole number "
        "(matching today's day); %s; known_for = text, 3-8 words; relevant = true or false; reason = text, empty string if not relevant. "
        "Numbers must be plain JSON numbers, not text." % (on, today.year, extra, task, rule, count, field))


class DayFacts:
    def __init__(self, path, publish, log, ask_json, entity_attrs=None, base="daily_facts", now=None, ai_entity=lambda: ""):
        self.path, self.publish, self.log, self.ask_json = path, publish, log, ask_json
        self.entity_attrs = entity_attrs or (lambda eid: None)
        self.base, self.now, self.ai_entity = base, now or dt.datetime.now, ai_entity
        self.lock = threading.Lock()
        self.run_lock = threading.Lock()
        self.d = {"settings": dict(DEFAULTS), "date": "", "ran": 0, "birthdays": [], "deaths": [], "error": ""}
        try:
            with open(path) as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                self.d.update({k: saved[k] for k in self.d if k in saved})
                self.d["settings"] = dict(DEFAULTS, **(saved.get("settings") or {}))
        except (OSError, ValueError):
            pass
        self.running = False

    # ---- storage
    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.d, f, indent=1)
        os.replace(tmp, self.path)

    def settings(self, new=None):
        with self.lock:
            s = self.d["settings"]
            if isinstance(new, dict):
                if "enabled" in new:
                    s["enabled"] = bool(new["enabled"])
                if "every_hours" in new:
                    s["every_hours"] = max(1, min(48, int(new["every_hours"] or 12)))
                if "count" in new:
                    s["count"] = max(3, min(40, int(new["count"] or 20)))
                for k in ("interests", "interests_entity", "leave_out", "birthdays_topic", "deaths_topic"):
                    if k in new:
                        s[k] = str(new[k] or "").strip()[:1500]
                for k in ("birthdays_topic", "deaths_topic"):
                    s[k] = s[k].strip("/ ")
                self.save()
            return dict(s)

    # ---- views
    def view(self):
        with self.lock:
            d = json.loads(json.dumps(self.d))
        s = d["settings"]
        nxt = 0
        if s["enabled"]:
            nxt = (d["ran"] or 0) + s["every_hours"] * 3600
        d.update(running=self.running, next=nxt, today=self.now().strftime("%Y-%m-%d"), ai=self.ai_entity() or "")
        return d

    # ---- making the lists
    def _interests(self, s):
        parts = []
        if s["interests"]:
            parts.append(s["interests"])
        if s["interests_entity"]:
            attrs = self.entity_attrs(s["interests_entity"])
            if attrs:
                parts.append(json.dumps(attrs, ensure_ascii=False, default=str)[:3000])
        return "\n".join(parts)

    def make(self):
        """Ask the AI for both lists and publish them. Raises nothing: problems are kept in d['error']."""
        if not self.run_lock.acquire(blocking=False):
            return False
        self.running = True
        try:
            today = self.now()
            with self.lock:
                s = dict(self.d["settings"])
            interests = self._interests(s)
            got, errs = {}, []
            for kind in ("birthdays", "deaths"):
                try:
                    r = self.ask_json(prompt(kind, today, s["count"], interests, s["leave_out"]), task="Daily Facts: notable " + kind)
                    items = r.get("people") if isinstance(r, dict) else r
                    if isinstance(r, dict) and not items:
                        items = r.get(kind)
                    got[kind] = clean(items, kind, today)[:s["count"]]
                    if not got[kind]:
                        errs.append("The AI gave no usable %s for today." % kind)
                except Exception as e:  # noqa: BLE001
                    errs.append("%s: %s" % (kind.capitalize(), e))
            with self.lock:
                for kind, items in got.items():
                    if items:  # keep yesterday's list rather than show an empty one
                        self.d[kind] = items
                if got.get("birthdays") or got.get("deaths"):
                    self.d["date"] = today.strftime("%Y-%m-%d")
                self.d["ran"] = time.time()
                self.d["error"] = " ".join(errs)
                self.save()
            self.publish_all()
            self.log("Daily Facts:", "%d birthdays, %d deaths" % (len(self.d["birthdays"]), len(self.d["deaths"])), self.d["error"])
            return True
        finally:
            self.running = False
            self.run_lock.release()

    # ---- Home Assistant
    def topic(self, kind, what):
        return "%s/%s/%s" % (self.base, kind, what)

    def publish_all(self):
        with self.lock:
            s, data = dict(self.d["settings"]), {k: list(self.d[k]) for k in ("birthdays", "deaths")}
        if not s["enabled"] and not data["birthdays"] and not data["deaths"]:
            return  # nothing made yet: don't add empty sensors
        device = {"identifiers": ["daily_facts"], "name": "Daily Facts", "manufacturer": "Local Hub"}
        names = {"birthdays": "Notable birthdays", "deaths": "Notable deaths"}
        for kind, items in data.items():
            cfg = {"name": names[kind], "unique_id": "daily_facts_" + kind, "object_id": "notable_" + kind, "state_topic": self.topic(kind, "state"),
                   "json_attributes_topic": self.topic(kind, "attrs"), "icon": "mdi:cake-variant" if kind == "birthdays" else "mdi:candle",
                   "device": device}
            self.publish("homeassistant/sensor/daily_facts_%s/config" % kind, json.dumps(cfg))
            self.publish(self.topic(kind, "state"), str(len(items)))
            attrs = {kind: items, "text": [i["display"] for i in items]}
            if kind == "deaths":
                attrs["died_today"] = [i["name"] for i in items if i.get("died_today")]
            self.publish(self.topic(kind, "attrs"), json.dumps(attrs, ensure_ascii=False))
            tp = s.get(kind + "_topic")
            if tp:
                self.publish(tp, json.dumps({kind: items}, ensure_ascii=False), True)

    def due(self):
        with self.lock:
            s, ran, date = self.d["settings"], self.d["ran"], self.d["date"]
        if not s["enabled"]:
            return False
        return date != self.now().strftime("%Y-%m-%d") and time.time() - ran > 600 or time.time() - ran >= s["every_hours"] * 3600

    def loop(self):
        time.sleep(20)
        while True:
            try:
                if self.due():
                    self.make()
            except Exception as e:  # noqa: BLE001
                self.log("Daily Facts loop:", e)
            time.sleep(60)

    def start(self):
        threading.Thread(target=self.loop, daemon=True, name="daily-facts").start()
        if self.d["birthdays"] or self.d["deaths"]:
            self.publish_all()
