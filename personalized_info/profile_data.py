"""What you can set on a person, and what is worked out from it. Standard library only.

SECTIONS is the single description of the form: the web page is built from it (served at /api/schema), saved data
is cleaned against it, and the sensor / AI text is made from it. Add a field here and it shows up everywhere.

Field types: text, long, date, time, number, select, tags (a list of words), url, check,
and items (a list of rows, each with its own `fields`).
Nothing here asks for passwords, card numbers or government ID numbers, on purpose.
"""
import re
from datetime import date, datetime, timedelta

TEXT_MAX, LONG_MAX, TAG_MAX, TAGS_MAX, ROWS_MAX = 300, 4000, 80, 80, 60

BLOOD = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def legacy_keys(f):
    v = f.get("legacy")
    return [v] if isinstance(v, str) else list(v or [])


def F(key, label, typ="text", hint="", **kw):
    # legacy="field" (or a list of names): the value lives in the person's own fields (people.yaml) under the first of
    # those names they already have, otherwise under the first name. It is not copied into the profile data.
    return {"key": key, "label": label, "type": typ, "hint": hint, **kw}


ENT = "Linked Home Assistant entity (optional)"

SECTIONS = [
    {"key": "about", "title": "About", "icon": "🙂", "sensor": True, "ai": True,
     "hint": "The basics. Birthday gives age, zodiac sign and a countdown to the next one.",
     "fields": [
         F("first_name", "First name"), F("last_name", "Last name"), F("nickname", "Nickname", legacy=["nickname", "nicknames", "nick"]),
         F("pronouns", "Pronouns", legacy="pronouns"), F("birthday", "Birthday", "text", "2000-01-15, or 01-15 without the year", legacy=["birthday", "dob", "date_of_birth", "birth_date", "birthdate"]),
         F("birthplace", "Born in"),
         F("lives_in", "Lives in", "text", "town or city", legacy=["home_location", "home_town", "lives_in", "hometown"]),
         F("breed", "Breed (for pets)", "text", legacy="breed"), F("sex", "Sex (for pets)", "text", legacy=["sex", "gender"]),
         F("traits", "Personality traits", "tags", legacy="traits"),
         F("relationship", "Who they are to you", "text", "partner, son, best friend, coworker...", legacy=["relationship", "role", "relation"]),
         F("languages", "Languages", "tags"),          F("bio", "A few lines about them", "long")]},
    {"key": "work", "title": "Work, school & routine", "icon": "💼", "sensor": True, "ai": True,
     "hint": "Their job, school and usual day. For their hours and schedule, link the Work Hours sensor under Home Assistant. Link an entity to a time (an alarm, a helper) and the AI sees its live value.",
     "fields": [
         F("employer", "Employer", group="Work & school"), F("job_title", "Job or occupation", legacy=["occupation", "job", "job_title", "works_as"]), F("work_address", "Work address"),
         F("work_phone", "Work phone"), F("boss", "Boss or supervisor"), F("coworkers", "Coworkers", "tags"),
         F("school", "School"), F("studying", "Grade or what they study"),
         F("work_notes", "Work notes", "long", "shifts, pay day, uniform..."),
         F("wake_time", "Usually wakes up", "text", "for example 5:00 AM", legacy=["usual_wake_time", "wake_time"], ent=True, group="Daily routine"),
         F("bedtime", "Usually goes to bed", "text", "for example 10:30 PM", legacy=["usual_bedtime", "bedtime"], ent=True),
         F("transportation", "How they get around", "text", legacy="transportation", ent=True),
         F("leave_time", "Usually leaves home", "time", ent=True), F("home_time", "Usually gets home", "time", ent=True),
         F("work_days", "Work days", "tags", "Monday, Tuesday..."), F("workout_days", "Workout days", "tags"),
         F("routine_notes", "Anything else about their routine", "long")]},
    {"key": "likes", "title": "Likes, sizes & gifts", "icon": "❤️", "sensor": True, "ai": True,
     "hint": "Great for gift ideas, what to cook, what to put on, and what size to buy.",
     "fields": [
         F("favorite_foods", "Favorite foods", "tags", group="Likes"), F("favorite_drinks", "Favorite drinks", "tags"),
         F("coffee_order", "Coffee or drink order"), F("snacks", "Snacks", "tags"),
         F("dislikes", "Dislikes", "tags"), F("diet", "Diet or food rules", "tags"),
         F("favorite_restaurants", "Favorite restaurants", "tags"), F("favorite_stores", "Favorite stores", "tags"),
         F("music", "Music and artists", "tags", ent=True), F("movies", "Movies", "tags"), F("shows", "Shows", "tags"),
         F("games", "Games", "tags", legacy="games"), F("hobbies", "Hobbies", "tags", legacy="hobbies"), F("psn_id", "PSN ID", "text", legacy="psn_id"), F("sports_teams", "Sports teams", "tags", legacy=["favorite_teams", "sports", "sports_teams", "teams"]),
         F("favorite_colors", "Favorite colors", "tags"), F("scents", "Scents", "tags"),
         F("shirt", "Shirt size", group="Sizes & gifts"), F("pants", "Pants size"), F("shoes", "Shoe size"), F("ring", "Ring size"),
         F("hat", "Hat size"), F("gift_ideas", "Gift ideas", "tags"),
         F("wishlist", "Wish list", "items", fields=[F("item", "Item"), F("link", "Link", "url"), F("got_it", "Got it", "check")])]},
    {"key": "vehicles", "title": "Vehicles", "icon": "🚗", "sensor": True, "ai": True,
     "hint": "The main vehicle and any others. Due dates show up as countdowns. Link an entity (a car sensor or tracker) and the AI sees its live state.",
     "fields": [
         F("main_nickname", "Nickname", tl="Main vehicle nickname", group="Main vehicle"), F("main_year", "Year", tl="Main vehicle year"), F("main_make", "Make", tl="Main vehicle make"), F("main_model", "Model", tl="Main vehicle model"),
         F("main_color", "Color", tl="Main vehicle color"), F("main_plate", "Plate", tl="Main vehicle plate"),
         F("main_registration_due", "Registration due", "date", tl="Main vehicle registration due"), F("main_insurance_due", "Insurance due", "date", tl="Main vehicle insurance due"),
         F("main_service_due", "Next service", "date", tl="Main vehicle next service"),
         F("main_vehicle", "Main vehicle", "text", "kept in sync from the year, make and model below", legacy=["car", "vehicle", "truck"], ent=True, hide=True),
         F("cars", "More vehicles", "items", "with due dates", tl="More vehicles", group="More vehicles", fields=[
             F("nickname", "Nickname"), F("year", "Year"), F("make", "Make"), F("model", "Model"), F("color", "Color"),
             F("plate", "Plate"), F("registration_due", "Registration due", "date"), F("insurance_due", "Insurance due", "date"),
             F("service_due", "Next service", "date"), F("entity", ENT, "entity")])]},
    {"key": "dates", "title": "Dates, family & pets", "icon": "📅", "sensor": True, "ai": True,
     "hint": "Anniversaries, a started-the-job date, a memorial; relatives and pets with details. Tick Every year for dates that repeat. Who is dating or friends with whom is linked in the Relationships card. A linked entity can supply a date (a date helper) or a pet's live state.",
     "fields": [
         F("important", "Important dates", "items", "", group="Important dates", fields=[F("label", "What"), F("date", "Date", "date"), F("yearly", "Every year", "check"), F("entity", ENT, "entity")]),
         F("people", "People and pets, with details", "items", group="Family, friends & pets", fields=[
             F("name", "Name"), F("relation", "Relation (mom, dog, best friend...)"), F("birthday", "Birthday", "date"), F("notes", "Notes"), F("entity", ENT, "entity")])]},
    {"key": "private", "title": "Private: contact, health & memberships", "icon": "🔒", "sensor": False, "ai": False,
     "hint": "Off by default for the sensor and the AI. Anything you turn on goes into a Home Assistant sensor, so think about who can see it. Never put passwords here.",
     "fields": [
         F("phone", "Phone", group="Contact"), F("phone2", "Other phone"), F("email", "Email"), F("address", "Home address"),
         F("social", "Social media handles", "tags"),
         F("emergency", "Emergency contacts", "items", fields=[F("name", "Name"), F("relation", "Relation"), F("phone", "Phone")]),
         F("blood_type", "Blood type", "select", options=BLOOD, group="Health"), F("height", "Height"), F("weight", "Weight", ent=True),
         F("allergies", "Allergies", "tags"), F("conditions", "Conditions", "tags"),
         F("medications", "Medications", "items", fields=[F("name", "Name"), F("dose", "Dose"), F("when", "When"), F("entity", ENT, "entity")]),
         F("doctor", "Doctor"), F("doctor_phone", "Doctor phone"), F("dentist", "Dentist"), F("pharmacy", "Pharmacy"),
         F("insurance", "Insurance provider"), F("next_checkup", "Next checkup", "date", ent=True),
         F("health_notes", "Health notes", "long"),
         F("subs", "Memberships and subscriptions", "items", "renewal dates become countdowns", group="Memberships & subscriptions", fields=[
             F("name", "Name"), F("cost", "Cost"), F("renews", "Renews on", "date"), F("notes", "Notes"), F("entity", ENT, "entity")])]},
    {"key": "notes", "title": "Notes & custom fields", "icon": "📝", "sensor": True, "ai": True,
     "hint": "Anything that does not fit above. A custom field can be linked to an entity too.",
     "fields": [
         F("notes", "Notes", "long"), F("old_notes", "Notes from your own fields", "long", legacy="notes"),
         F("remember", "Things to remember", "long"),
         F("custom", "Your own fields", "items", fields=[F("label", "Label"), F("value", "Value"), F("entity", ENT, "entity")])]},
]

# Sections that used to be separate. Saved data under the old name moves into the new one, nothing is lost.
MERGED = {"contact": "private", "health": "private", "subscriptions": "private", "routine": "work", "sizes": "likes", "family": "dates"}
# A flag (sensor / AI) saved for the old section carries over to the one it became part of.
FLAG_FROM = {"private": ["health"]}
SECTION = {s["key"]: s for s in SECTIONS}


def _s(v, n):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def _date(v):
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except (TypeError, ValueError):
        return ""


def _time(v):
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(v or "").strip())
    return "%02d:%s" % (int(m.group(1)), m.group(2)) if m else ""


ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
NO_VALUE = ("unknown", "unavailable", "")


def _entity(v):
    v = str(v or "").strip().lower()
    return v if ENTITY_ID.fullmatch(v) else ""


def migrate(raw):
    """Saved data under the names of sections that were merged moves into the section they became part of."""
    raw = raw if isinstance(raw, dict) else {}
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in raw.items() if k not in MERGED}
    for old, new in MERGED.items():
        if isinstance(raw.get(old), dict):
            if not isinstance(out.get(new), dict):
                out[new] = {}
            for k, v in raw[old].items():
                out[new].setdefault(k, v)
    return out


def live(eid, states):
    """(friendly name, 'state unit') of a linked entity, or None when there is nothing to say yet."""
    st = (states or {}).get(eid)
    if not st or st.get("state") in NO_VALUE:
        return None
    a = st.get("attributes") or {}
    unit = a.get("unit_of_measurement")
    val = ("%s %s" % (st["state"], unit)) if unit else str(st["state"])
    return str(a.get("friendly_name") or eid), val[:200]


def link_part(eid, states):
    """'sensor.x = 5 kg' (or just the id when there is no live value) for the sensor and the AI text."""
    lv = live(eid, states)
    return "%s = %s" % (eid, lv[1]) if lv else eid


def _live_date(eid, states):
    st = (states or {}).get(eid)
    return _d(st.get("state")) if st and st.get("state") not in NO_VALUE else None


def clean_value(f, v):
    t = f["type"]
    if t == "entity":
        return _entity(v)
    if t in ("text", "url"):
        return _s(v, TEXT_MAX)
    if t == "long":
        return str(v or "").replace("\r", "").strip()[:LONG_MAX]
    if t == "date":
        return _date(v)
    if t == "time":
        return _time(v)
    if t == "number":
        try:
            n = float(v)
            return int(n) if n == int(n) else round(n, 3)
        except (TypeError, ValueError):
            return ""
    if t == "select":
        return v if v in f.get("options", []) else ""
    if t == "check":
        return bool(v)
    if t == "tags":
        raw = v if isinstance(v, list) else re.split(r"[,\n]", str(v or ""))
        out = []
        for x in raw:
            x = _s(x, TAG_MAX)
            if x and x.lower() not in [o.lower() for o in out]:
                out.append(x)
        return out[:TAGS_MAX]
    if t == "items":
        rows = []
        for r in (v if isinstance(v, list) else [])[:ROWS_MAX]:
            if not isinstance(r, dict):
                continue
            row = {sf["key"]: clean_value(sf, r.get(sf["key"])) for sf in f["fields"]}
            if any(x not in ("", False, [], None) for x in row.values()):
                rows.append(row)
        return rows
    return ""


def empty(v):
    return v in ("", None, [], {}, False)


def clean_data(raw):
    """{section: {field: value}} with only known sections and fields, and only values that are filled in."""
    out = {}
    raw = migrate(raw)
    for sec in SECTIONS:
        src = raw.get(sec["key"])
        if not isinstance(src, dict):
            continue
        vals = {}
        for f in sec["fields"]:
            ek = f["key"] + "__entity"
            if f.get("ent") and _entity(src.get(ek)):
                vals[ek] = _entity(src.get(ek))
            if f.get("legacy"):
                continue
            if f["key"] in src:
                v = clean_value(f, src[f["key"]])
                if not empty(v):
                    vals[f["key"]] = v
        if vals:
            out[sec["key"]] = vals
    return out


def clean_flags(raw):
    """Which sections go to the sensor and to the AI. Unset ones use the section's default."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for sec in SECTIONS:
        r = raw.get(sec["key"]) if isinstance(raw.get(sec["key"]), dict) else {}
        for old in FLAG_FROM.get(sec["key"], []):
            if not r and isinstance(raw.get(old), dict):
                r = raw[old]
        out[sec["key"]] = {"sensor": bool(r["sensor"]) if "sensor" in r else sec["sensor"],
                           "ai": bool(r["ai"]) if "ai" in r else sec["ai"]}
    return out


def clean_links(raw):
    out, seen = [], set()
    for it in (raw if isinstance(raw, list) else [])[:80]:
        eid = str((it.get("entity_id") if isinstance(it, dict) else it) or "").strip().lower()
        if re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", eid) and eid not in seen:
            seen.add(eid)
            out.append({"entity_id": eid, "label": _s(it.get("label"), 60) if isinstance(it, dict) else ""})
    return out


def clean_ids(raw):
    return sorted({str(x).strip().lower() for x in (raw if isinstance(raw, list) else [])
                   if re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", str(x).strip().lower())})[:400]


# ---------- worked out from what was set ----------
ZODIAC = [(1, 20, "Capricorn"), (2, 19, "Aquarius"), (3, 20, "Pisces"), (4, 20, "Aries"), (5, 21, "Taurus"),
          (6, 21, "Gemini"), (7, 23, "Cancer"), (8, 23, "Leo"), (9, 23, "Virgo"), (10, 23, "Libra"),
          (11, 22, "Scorpio"), (12, 22, "Sagittarius"), (12, 32, "Capricorn")]


def zodiac(d):
    for m, day, name in ZODIAC:
        if (d.month, d.day) < (m, day):
            return name
    return "Capricorn"


def _on_year(d, y):
    try:
        return d.replace(year=y)
    except ValueError:
        return d.replace(year=y, day=28)


def next_on(d, today, yearly=True):
    """The next date on or after today for a date that may repeat every year."""
    if not yearly:
        return d if d >= today else None
    n = _on_year(d, today.year)
    return n if n >= today else _on_year(d, today.year + 1)


def countdown(label, d, today, yearly=True, extra=None):
    n = next_on(d, today, yearly)
    if not n:
        return None
    out = {"label": label, "date": n.isoformat(), "days_until": (n - today).days}
    if yearly and d.year < today.year + 1:
        out["turning"] = n.year - d.year
    if extra:
        out.update(extra)
    return out


def worked_out(data, today, birthday=None, states=None):
    """Age, zodiac, birthday countdown and every upcoming date. `birthday` is a datetime.date (or None) from the
    person's own birthday field, which the rest of the add-on already uses. `states` lets a linked date helper
    supply a date that was left empty."""
    data = migrate(data)
    out = {}
    bd = birthday
    if bd:
        age = today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
        nb = countdown("Birthday", bd, today)
        out.update({"age": age, "zodiac": zodiac(bd), "next_birthday": nb["date"], "days_until_birthday": nb["days_until"],
                    "birthday_today": nb["days_until"] == 0, "turning": nb.get("turning")})
    events = []
    for r in data.get("dates", {}).get("important", []):
        d = _d(r.get("date")) or _live_date(r.get("entity"), states)
        if d:
            c = countdown(r.get("label") or "Date", d, today, bool(r.get("yearly")))
            if c:
                events.append(c)
    for r in data.get("dates", {}).get("people", []):
        d = _d(r.get("birthday")) or _live_date(r.get("entity"), states)
        if d:
            c = countdown("%s's birthday" % r.get("name", "Someone"), d, today)
            if c:
                events.append(c)
    v = data.get("vehicles", {})
    main = {"nickname": v.get("main_nickname"), "make": v.get("main_make"), "model": v.get("main_model")}
    cars = [dict(main, **{k: v.get("main_" + k) for k in ("registration_due", "insurance_due", "service_due")})] + list(v.get("cars", []))
    for r in cars:
        nm = r.get("nickname") or ("%s %s" % (r.get("make", ""), r.get("model", ""))).strip() or "Vehicle"
        for k, lab in (("registration_due", "registration due"), ("insurance_due", "insurance due"), ("service_due", "service due")):
            d = _d(r.get(k))
            if d:
                c = countdown("%s %s" % (nm, lab), d, today, False)
                if c:
                    events.append(c)
    priv = data.get("private", {})
    for r in priv.get("subs", []):
        d = _d(r.get("renews")) or _live_date(r.get("entity"), states)
        if d:
            c = countdown("%s renews" % (r.get("name") or "Subscription"), d, today, False)
            if c:
                events.append(c)
    d = _d(priv.get("next_checkup")) or _live_date(priv.get("next_checkup__entity"), states)
    if d:
        c = countdown("Checkup", d, today, False)
        if c:
            events.append(c)
    events.sort(key=lambda e: e["days_until"])
    out["upcoming_dates"] = events[:15]
    out["dates_next_30_days"] = [e for e in events if e["days_until"] <= 30][:15]
    return out


def _d(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def completeness(data, person=None):
    """Percent of the fields that have something in them. `person` is the person's own fields (for legacy ones)."""
    person = person if isinstance(person, dict) else {}
    total = sum(len(s["fields"]) for s in SECTIONS)
    filled = sum(1 for sec in migrate(data).values() if isinstance(sec, dict) for k in sec if not k.endswith("__entity"))
    filled += sum(1 for s in SECTIONS for f in s["fields"] if f.get("legacy") and any(not empty(person.get(k)) for k in legacy_keys(f)))
    return min(100, round(100 * filled / total)) if total else 0


# ---------- text for the sensor and the AI ----------
def _show(f, v, states=None):
    if f["type"] == "tags":
        return ", ".join(v)
    if f["type"] == "check":
        return "yes" if v else "no"
    if f["type"] == "items":
        rows = []
        for r in v:
            bits = []
            for sf in f["fields"]:
                x = r.get(sf["key"])
                if empty(x):
                    continue
                if sf["type"] == "entity":
                    bits.append("linked entity: " + link_part(x, states))
                else:
                    bits.append("%s: %s" % (sf["label"], ("yes" if x else "no") if sf["type"] == "check" else x))
            rows.append(", ".join(bits))
        return " | ".join(rows)
    return str(v)


def _tl(f):
    return f.get("tl") or f["label"]


def section_text(sec, vals, states=None):
    lines = []
    for f in sec["fields"]:
        v = vals.get(f["key"])
        e = vals.get(f["key"] + "__entity")
        if not empty(v):
            lines.append("%s: %s" % (_tl(f), _show(f, v, states)) + (" (linked entity: %s)" % link_part(e, states) if e else ""))
        elif e:
            lines.append("%s (linked entity): %s" % (_tl(f), link_part(e, states)))
    return lines


def profile_text(data, flags, target, states=None):
    """target is 'sensor' or 'ai': only sections switched on for it."""
    data = migrate(data)
    parts = []
    for sec in SECTIONS:
        if not flags.get(sec["key"], {}).get(target):
            continue
        lines = section_text(sec, data.get(sec["key"], {}), states)
        if lines:
            parts.append("%s\n  " % sec["title"].upper() + "\n  ".join(lines))
    return "\n".join(parts)


def sensor_profile(data, flags, states=None):
    """The `profile` attribute: sections switched on for the sensor, as {section: {field label: value}}."""
    data = migrate(data)
    out = {}
    for sec in SECTIONS:
        if not flags.get(sec["key"], {}).get("sensor"):
            continue
        vals = data.get(sec["key"], {})
        sub = {}
        for f in sec["fields"]:
            v = vals.get(f["key"])
            e = vals.get(f["key"] + "__entity")
            if not empty(v) and not f.get("legacy") and not f.get("hide"):
                sub[_tl(f)] = [x for x in _show(f, v, states).split(" | ")] if f["type"] == "items" else v
            if e:
                sub[_tl(f) + " (linked entity)"] = link_part(e, states)
        if sub:
            out[sec["title"]] = sub
    return out


def schema():
    return [{k: v for k, v in s.items()} for s in SECTIONS]
