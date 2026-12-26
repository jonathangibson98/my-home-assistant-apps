"""Calendar Plus: adds extra info (like the age someone is turning) to Home Assistant calendar events.

It reads events from the calendars you enable, works out the extras, and publishes one sensor per calendar
through the Home Assistant API. The sensors are written again every few minutes, so they come back by
themselves after Home Assistant restarts.
"""
import asyncio
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

log = logging.getLogger("calendar_plus")
logging.basicConfig(level=logging.INFO, format="%(message)s")

TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
HA = os.environ.get("CP_HA", "http://supervisor/core/api")
AUTH = {"Authorization": f"Bearer {TOKEN}"}
WS = os.environ.get("CP_WS", "ws://supervisor/core/websocket")
DATA = os.environ.get("CP_DATA", "/data")
STORE = os.environ.get("CP_STORE", os.path.join(DATA, "calendar_plus.json"))
LOADED = os.environ.get("CP_LOADED", "/homeassistant/.calendar_plus_loaded")
RULES = os.environ.get("CP_RULES", "/homeassistant/calendar_plus_rules.json")
SRC_INT = os.environ.get("CP_INT_SRC", os.path.join(os.path.dirname(os.path.abspath(__file__)), "integration", "live_calendar"))
DST_INT = os.environ.get("CP_INT_DST", "/homeassistant/custom_components/live_calendar")
DOMAIN = "live_calendar"

try:
    with open(os.path.join(DATA, "options.json")) as f:
        OPTS = json.load(f)
except Exception:  # noqa: BLE001
    OPTS = {}
LOOKAHEAD = int(OPTS.get("lookahead_days") or 365)
UPCOMING = int(OPTS.get("upcoming_count") or 10)
EVERY = max(1, int(OPTS.get("refresh_minutes") or 5)) * 60
COMBINED_DAYS = int(OPTS.get("combined_days") or 30)
SUP = os.environ.get("CP_SUP", "http://supervisor")
BACKUP_DIR = os.environ.get("CP_BACKUPS", "/homeassistant/calendar_plus_backups")
BACKUP_KEEP = max(1, int(OPTS.get("backup_keep") or 10))
BACKUP_PREFIX = "calendar_plus_backup"

KINDS = {"birthday": "Birthday (how old they are turning)", "anniversary": "Anniversary (how long, like 3 years 4 months)", "plain": "Just add days until and a sentence"}
state = {"tz": "UTC", "last": "", "errors": {}, "int_note": "", "flows": {}}
_lock = asyncio.Lock()


def load():
    try:
        with open(STORE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save(d):
    tmp = STORE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, STORE)


async def ha(method, path, body=None):
    async with ClientSession(timeout=ClientTimeout(total=30)) as s:
        async with s.request(method, HA + path, headers=AUTH, json=body) as r:
            try:
                data = await r.json(content_type=None)
            except Exception:  # noqa: BLE001
                data = None
            return r.status, data


def today():
    return dt.datetime.now(ZoneInfo(state["tz"])).date()


import sys  # noqa: E402

sys.path.insert(0, SRC_INT)
from plus import (  # noqa: E402
    clean, enrich as _enrich, key, label_of, parse_born, person_of,
)


def enrich(kind, people, ev, now):
    return _enrich(kind, people, ev, now, state["tz"])


async def events_of(entity):
    now = today()
    a = now.isoformat() + "T00:00:00"
    b = (now + dt.timedelta(days=LOOKAHEAD)).isoformat() + "T23:59:59"
    tz = ZoneInfo(state["tz"])
    # UTC with a Z: no "+" in the address, so nothing can turn it into a space on the way (that gave a 400)
    utc = dt.timezone.utc
    a = dt.datetime.fromisoformat(a).replace(tzinfo=tz).astimezone(utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = dt.datetime.fromisoformat(b).replace(tzinfo=tz).astimezone(utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    st, d = await ha("GET", f"/calendars/{entity}?start={a}&end={b}")
    if st != 200 or not isinstance(d, list):
        raise RuntimeError(f"Home Assistant answered {st} for {entity}")
    return [clean(e) for e in d]


def people_map(cfg):
    return {key(p.get("name", "")): p for p in cfg.get("people", []) if p.get("name")}


async def build(entity, cfg):
    kind = cfg.get("kind") or "plain"
    people = people_map(cfg)
    now = today()
    out = []
    for ev in await events_of(entity):
        r = enrich(kind, people, ev, now)
        if r:
            out.append(r)
    out.sort(key=lambda x: (x["date"], x.get("time", "")))
    return out


def slug_of(entity):
    return entity.split(".", 1)[1]


def sensor_id(entity):
    return "sensor.calendar_plus_" + slug_of(entity)


DEVICE = {"identifiers": ["calendar_plus"], "name": "Calendar Plus", "manufacturer": "Calendar Plus", "model": "Home Assistant add-on"}
MQ = {"client": None, "ready": False, "note": "", "announced": set(), "wanted": set(), "resend": True}
COMBINED = "all_events"


async def mqtt_start():
    """Connect to the Home Assistant MQTT broker (if there is one) so the sensors can live under one device."""
    try:
        import paho.mqtt.client as paho
    except ImportError:
        MQ["note"] = "The MQTT part isn't installed, so the sensors are plain sensors with no device."
        return
    try:
        async with ClientSession(timeout=ClientTimeout(total=10)) as sess:
            async with sess.get(SUP + "/services/mqtt", headers=AUTH) as r:
                if r.status != 200:
                    MQ["note"] = "MQTT isn't set up in Home Assistant, so the sensors are plain sensors with no device. Install the Mosquitto broker add-on and the MQTT integration to get the Calendar Plus device."
                    return
                d = (await r.json()).get("data") or {}
    except Exception as e:  # noqa: BLE001
        MQ["note"] = f"Couldn't ask Home Assistant about MQTT ({e}), so the sensors are plain sensors with no device."
        return
    if not d.get("host"):
        MQ["note"] = "MQTT isn't set up in Home Assistant, so the sensors are plain sensors with no device."
        return
    c = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="calendar_plus")
    if d.get("username"):
        c.username_pw_set(d["username"], d.get("password"))
    if d.get("ssl"):
        c.tls_set()

    def on_connect(client, userdata, flags, rc, props=None):
        MQ["ready"] = not getattr(rc, "is_failure", rc != 0)
        MQ["resend"] = True
        client.subscribe("homeassistant/status")

    def on_disconnect(*a):
        MQ["ready"] = False

    def on_message(client, userdata, msg):
        if msg.payload == b"online":  # Home Assistant restarted: say what we have again
            MQ["resend"] = True

    c.on_connect, c.on_disconnect, c.on_message = on_connect, on_disconnect, on_message
    c.connect_async(d["host"], int(d.get("port") or 1883))
    c.loop_start()
    MQ["client"] = c
    MQ["announced"] = set(load().get("mqtt_sensors") or [])
    MQ["note"] = "The sensors are under the Calendar Plus device (through MQTT)."
    log.info("MQTT: connecting to %s", d["host"])


def mq_topic(slug, kind):
    return {"config": f"homeassistant/sensor/calendar_plus/{slug}/config", "state": f"calendar_plus/{slug}/state", "attr": f"calendar_plus/{slug}/attributes"}[kind]


def mq_remove(slug):
    c = MQ["client"]
    if c:
        for k in ("config", "state", "attr"):
            c.publish(mq_topic(slug, k), "", qos=1, retain=True)
    MQ["announced"].discard(slug)


async def put_sensor(slug, name, text, attrs, icon="mdi:calendar-star"):
    """Write one sensor: through MQTT when it's there (so it lands on the Calendar Plus device), otherwise as a plain sensor."""
    sid = "sensor.calendar_plus_" + slug
    MQ["wanted"].add(slug)
    c = MQ["client"]
    if c:
        if slug not in MQ["announced"] or MQ["resend"]:
            if slug not in MQ["announced"]:
                await ha("DELETE", "/states/" + sid)  # the old plain sensor with the same name
            cfgp = {"name": name, "unique_id": "calendar_plus_" + slug, "default_entity_id": sid, "icon": icon, "device": DEVICE,
                    "state_topic": mq_topic(slug, "state"), "json_attributes_topic": mq_topic(slug, "attr")}
            c.publish(mq_topic(slug, "config"), json.dumps(cfgp), qos=1, retain=True)
            MQ["announced"].add(slug)
        c.publish(mq_topic(slug, "state"), str(text)[:250], qos=1, retain=True)
        c.publish(mq_topic(slug, "attr"), json.dumps(attrs, default=str), qos=1, retain=True)
        return
    st, _ = await ha("POST", "/states/" + sid, {"state": str(text)[:250], "attributes": dict(attrs, friendly_name=f"{name} Plus", icon=icon)})
    if st not in (200, 201):
        raise RuntimeError(f"Could not write {sid} (status {st})")


async def drop_sensor(entity):
    """Take a calendar's sensor away (it's inside the calendar now, or the calendar was turned off)."""
    await ha("DELETE", "/states/" + sensor_id(entity))
    slug = slug_of(entity)
    if MQ["client"] and slug in MQ["announced"]:
        mq_remove(slug)


def show_of(c):
    """Where a calendar shows up: its own sensor, the All events sensor, or both (the default)."""
    return c.get("show") if c.get("show") in ("own", "combined", "both") else "both"


async def publish(entity, cfg, friendly):
    evs = await build(entity, cfg)
    if show_of(cfg) == "combined":
        return evs  # only in All events: no sensor of its own
    upcoming = [e for e in evs if e["days_until"] >= 0]
    todays = [e for e in upcoming if e["days_until"] == 0]
    nxt = upcoming[0] if upcoming else None
    attrs = {"calendar": entity, "kind": cfg.get("kind") or "plain",
             "today_count": len(todays), "today_text": ", ".join(e["text"] for e in todays),
             "upcoming": upcoming[:UPCOMING], "missing_years": sorted({e["person"] for e in upcoming if e.get("needs_year")})}
    if nxt:
        for k in ("message", "person", "date", "days_until", "all_day", "weekday", "text", "turning_age", "current_age", "years", "born", "note", "time", "location"):
            if k in nxt:
                attrs["next_" + k if k in ("date", "time") else k] = nxt[k]
    await put_sensor(slug_of(entity), friendly, nxt["text"] if nxt else "No events", attrs)
    return evs


def combined_item(e, entity, name):
    lab = label_of(e)
    out = {"summary": e["message"] + (f" ({lab})" if lab else ""), "start": e["start"], "end": e["end"], "all_day": e["all_day"],
           "date": e["date"], "days_until": e["days_until"], "weekday": e["weekday"], "text": e["text"],
           "calendar": entity, "calendar_name": name}
    for k in ("time", "location", "person", "turning_age", "current_age", "years", "months", "duration", "note"):
        if e.get(k) not in (None, ""):
            out[k] = e[k]
    if e.get("description"):
        out["description"] = e["description"][:200]
    return out


async def publish_combined(cfg, names, got, live_keys):
    """One sensor with the upcoming events of every calendar you turned on: your extras where you set them, plain calendar data for the rest."""
    mirrors = mirrors_of(cfg)
    items, skipped = [], []
    for key_, c in (cfg.get("calendars") or {}).items():
        if not c.get("enabled") or show_of(c) == "own":
            continue
        m = mirrors.get(key_)
        read, vis, name = (m.get("backing") or m.get("entity"), m.get("entity"), m.get("name") or m.get("entity")) if m else (key_, key_, names.get(key_, key_))
        evs = got.get(key_)
        if evs is None:
            try:
                evs = await build(read, c)
            except Exception as e:  # noqa: BLE001
                log.warning("combined: %s: %s", read, e)
                skipped.append(name)
                continue
        items += [combined_item(e, vis, name) for e in evs if 0 <= e["days_until"] <= COMBINED_DAYS]
    items.sort(key=lambda x: (x["date"], x.get("time", ""), x["summary"]))
    attrs = {"events": items, "count": len(items), "days": COMBINED_DAYS, "skipped": skipped}
    while len(json.dumps(attrs, default=str)) > 15000 and attrs["events"]:
        attrs["events"] = attrs["events"][:-1]
        attrs["count"] = len(attrs["events"])
        attrs["truncated"] = True
    todays = [i for i in items if i["days_until"] == 0]
    attrs["today_count"] = len(todays)
    attrs["today_text"] = ", ".join(i["text"] for i in todays)
    if items:
        attrs["next_summary"], attrs["next_date"] = items[0]["summary"], items[0]["date"]
    await put_sensor(COMBINED, "All events", items[0]["text"] if items else "No events", attrs, "mdi:calendar-multiple")


async def live_entities():
    """Calendar entities that belong to the bundled Live Calendar integration (links and mirrors)."""
    try:
        regs = [r for r in await ws_call({"type": "config/entity_registry/list"}) or [] if str(r.get("entity_id", "")).startswith("calendar.")]
        state["platforms"] = {r["entity_id"]: r.get("platform") for r in regs}
        return sorted(r["entity_id"] for r in regs if r.get("platform") == DOMAIN)
    except Exception:  # noqa: BLE001
        return state.get("all_live", [])


def mirrors_of(cfg):
    """{source calendar: {"entry_id", "entity"}} for calendars that have a Calendar Plus copy."""
    out = {}
    for src, c in (cfg.get("calendars") or {}).items():
        m = c.get("mirror")
        if isinstance(m, dict):
            m["entry_id"] = eid_of(m.get("entry_id"))
            m["backing_entry"] = eid_of(m.get("backing_entry"))
            out[src] = m
    return out


async def repair_mirrors(cfg):
    """Older copies saved their entity id wrongly; find it again from Home Assistant."""
    need = [m for m in mirrors_of(cfg).values() if m.get("entry_id") and not m.get("entity")]
    if not need:
        return
    try:
        for r in await ws_call({"type": "config/entity_registry/list"}) or []:
            for m in need:
                if r.get("config_entry_id") == m["entry_id"] and str(r.get("entity_id", "")).startswith("calendar."):
                    m["entity"] = r["entity_id"]
        save(cfg)
    except Exception:  # noqa: BLE001
        log.exception("could not repair the copy")


async def served(cfg):
    """Calendars whose extras live inside a calendar entity. Returns (served sources, every live_calendar entity, mirror entities)."""
    every = await live_entities()
    await repair_mirrors(cfg)
    mm = mirrors_of(cfg)
    mirror_ents = {m.get("entity") for m in mm.values()}
    state["all_live"] = every
    state["hidden"] = sorted(e for e in mirror_ents | {m.get("backing") for m in mm.values()} if e)
    # Linked calendars put their extras on a sensor unless you picked "inside the calendar" for them.
    cals = cfg.get("calendars") or {}
    inside = [e for e in every if e not in mirror_ents and (cals.get(e) or {}).get("mode") == "inside"]
    return inside + list(mm), every, mirror_ents


def write_rules(cfg, live):
    """The settings the Live Calendar integration reads so it can add the extras to its own events."""
    cals = {(c.get("mirror") or {}).get("backing") or e: {"kind": c.get("kind") or "plain", "people": c.get("people") or []}
            for e, c in (cfg.get("calendars") or {}).items() if c.get("enabled") and e in live}
    data = json.dumps({"tz": state["tz"], "lookahead": LOOKAHEAD, "upcoming": UPCOMING, "calendars": cals}, indent=1, sort_keys=True)
    try:
        with open(RULES) as f:
            if f.read() == data:
                return False
    except OSError:
        pass
    tmp = RULES + ".tmp"
    with open(tmp, "w") as f:
        f.write(data)
    os.replace(tmp, RULES)
    return True


async def refresh_all():
    async with _lock:
        cfg = load()
        live, every, _ = await served(cfg)
        state["live"] = live
        try:
            changed = write_rules(cfg, live)
        except OSError as e:
            log.warning("Couldn't write the rules file: %s", e)
            changed = False
        if changed and every:
            await ha("POST", "/services/homeassistant/update_entity", {"entity_id": every})
        st, states = await ha("GET", "/states")
        names = {s["entity_id"]: (s.get("attributes") or {}).get("friendly_name") or s["entity_id"] for s in states or [] if s["entity_id"].startswith("calendar.")}
        errs = {}
        got = {}
        MQ["wanted"] = set()
        for ent, c in (cfg.get("calendars") or {}).items():
            if ent in live:
                await drop_sensor(ent)  # the calendar itself has the info now
                continue
            if not c.get("enabled"):
                continue
            if show_of(c) == "combined":
                await drop_sensor(ent)  # only in All events, so no sensor of its own
                try:
                    got[ent] = await build(ent, c)
                except Exception as e:  # noqa: BLE001
                    log.warning("%s: %s", ent, e)
                    errs[ent] = str(e)
                continue
            MQ["wanted"].add(slug_of(ent))  # keep its sensor even if reading it failed this time
            try:
                got[ent] = await publish(ent, c, names.get(ent, ent))
            except Exception as e:  # noqa: BLE001
                log.warning("%s: %s", ent, e)
                errs[ent] = str(e)
        try:
            await publish_combined(cfg, names, got, live)
        except Exception as e:  # noqa: BLE001
            log.warning("combined sensor: %s", e)
        if MQ["client"]:
            for slug in set(MQ["announced"]) - MQ["wanted"]:
                mq_remove(slug)
            MQ["resend"] = False
            if sorted(cfg.get("mqtt_sensors") or []) != sorted(MQ["announced"]):
                cfg["mqtt_sensors"] = sorted(MQ["announced"])
                save(cfg)
        state["errors"] = errs
        state["last"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


async def loop():
    while True:
        try:
            await refresh_all()
        except Exception:  # noqa: BLE001
            log.exception("refresh failed")
        try:
            auto_backup()
        except Exception:  # noqa: BLE001
            log.exception("backup failed")
        await asyncio.sleep(EVERY)



# ---------- the bundled Live Calendar integration ----------
def tree_hash(path):
    h = hashlib.sha256()
    for root, dirs, files in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            if f.startswith("."):
                continue
            p = os.path.join(root, f)
            h.update(os.path.relpath(p, path).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


def install_integration():
    """Put the bundled Live Calendar integration into /config/custom_components (only ours, never a copy from HACS)."""
    if not os.path.isdir(SRC_INT):
        state["int_note"] = "The bundled integration is missing from this add-on build."
        return False
    marker = os.path.join(DST_INT, ".calendar_plus")
    want = tree_hash(SRC_INT)
    try:
        if os.path.isdir(DST_INT) and not os.path.exists(marker):
            state["int_note"] = "foreign"  # installed another way (HACS or by hand); left alone
            return False
        if os.path.exists(marker) and open(marker).read().strip() == want:
            return False
        if os.path.isdir(DST_INT):
            shutil.rmtree(DST_INT)
        os.makedirs(os.path.dirname(DST_INT), exist_ok=True)
        shutil.copytree(SRC_INT, DST_INT, ignore=shutil.ignore_patterns("__pycache__"))
        with open(marker, "w") as f:
            f.write(want)
        log.info("Installed the Live Calendar integration. Home Assistant needs a restart to load it.")
        return True
    except OSError as e:
        state["int_note"] = f"Couldn't write to the Home Assistant config folder: {e}"
        log.warning(state["int_note"])
        return False


async def ws_call(msg):
    async with ClientSession(timeout=ClientTimeout(total=20)) as s:
        async with s.ws_connect(WS) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            if (await ws.receive_json()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant auth failed")
            msg["id"] = 1
            await ws.send_json(msg)
            while True:
                m = await ws.receive()
                if m.type != WSMsgType.TEXT:
                    raise RuntimeError("Websocket closed early")
                d = json.loads(m.data)
                if d.get("id") == 1:
                    return d.get("result") if d.get("success") else None


async def ws_try(msg):
    """Like ws_call but says whether it worked. Home Assistant answers a good calendar/event/create or delete with an
    empty result (null), so "no result" does not mean it failed. Returns (ok, error text)."""
    async with ClientSession(timeout=ClientTimeout(total=20)) as s:
        async with s.ws_connect(WS) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            if (await ws.receive_json()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant auth failed")
            msg["id"] = 1
            await ws.send_json(msg)
            while True:
                m = await ws.receive()
                if m.type != WSMsgType.TEXT:
                    raise RuntimeError("Websocket closed early")
                d = json.loads(m.data)
                if d.get("id") == 1:
                    return bool(d.get("success")), str((d.get("error") or {}).get("message") or "")


async def start_flow(handler):
    st, d = await ha("POST", "/config/config_entries/flow", {"handler": handler, "show_advanced_options": False})
    return st, d


async def integration_ready():
    st, d = await start_flow(DOMAIN)
    if st == 200 and isinstance(d, dict) and d.get("flow_id"):
        await ha("DELETE", "/config/config_entries/flow/" + d["flow_id"])
        return True
    return False


def err_text(d):
    if isinstance(d, dict):
        e = d.get("errors") or {}
        if isinstance(e, dict) and e:
            m = {"cannot_connect": "Couldn't reach that address.", "invalid_auth": "The username or password was refused.", "invalid_calendar": "That address doesn't hold a calendar.", "no_calendars": "No calendars found on that server.", "unknown": "Something unexpected went wrong. Check the Log tab."}
            why = str((d.get("description_placeholders") or {}).get("error") or "").strip()
            return m.get(e.get("base"), str(e)) + (" Reason: " + why if why else "")
        if d.get("reason") == "already_configured":
            return "That calendar is already linked."
        if d.get("message"):
            return str(d["message"])
    return "Home Assistant didn't accept that."


async def finish_link(entry_id, kind, enable):
    """After a calendar is linked: find its entity and turn Calendar Plus on for it."""
    ent = None
    try:
        reg = await ws_call({"type": "config/entity_registry/list"}) or []
        for r in reg:
            if r.get("config_entry_id") == entry_id and r["entity_id"].startswith("calendar."):
                ent = r["entity_id"]
                break
    except Exception:  # noqa: BLE001
        log.exception("could not look up the new calendar entity")
    if ent and enable:
        cfg = load()
        c = cfg.setdefault("calendars", {}).setdefault(ent, {"enabled": False, "kind": "plain", "people": []})
        c["enabled"] = True
        c["linked"] = entry_id
        if kind in KINDS:
            c["kind"] = kind
        save(cfg)
        try:
            await refresh_all()
        except Exception:  # noqa: BLE001
            log.exception("refresh after linking failed")
    return ent


async def post_link(request):
    b = await request.json()
    source = "caldav" if b.get("source") == "caldav" else "ics"
    url = str(b.get("url") or "").strip()
    if not url:
        return web.json_response({"ok": False, "error": "Paste the calendar link first."})
    name = str(b.get("name") or "").strip() or "My calendar"
    st, d = await start_flow(DOMAIN)
    if st != 200 or not isinstance(d, dict) or not d.get("flow_id"):
        return web.json_response({"ok": False, "error": "Home Assistant hasn't loaded the integration yet. Restart Home Assistant first."})
    fid = d["flow_id"]
    st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"next_step_id": source})
    user, pw = str(b.get("username") or "").strip(), str(b.get("password") or "")
    data = {"url": url, "verify_ssl": bool(b.get("verify_ssl", True))}
    if source == "ics":
        data["name"] = name
    if user:
        data["username"] = user
    if pw:
        data["password"] = pw
    st, d = await ha("POST", "/config/config_entries/flow/" + fid, data)
    if not isinstance(d, dict):
        return web.json_response({"ok": False, "error": err_text(d)})
    if d.get("type") == "form" and d.get("step_id") == "pick":
        sel = (((d.get("data_schema") or [{}])[0]).get("selector") or {}).get("select") or {}
        opts = [{"value": o.get("value"), "label": o.get("label")} if isinstance(o, dict) else {"value": o, "label": o} for o in sel.get("options") or []]
        state["flows"][fid] = {"kind": b.get("kind") or "plain"}
        return web.json_response({"ok": True, "pick": opts, "flow_id": fid})
    if d.get("type") == "create_entry":
        ent = await finish_link(eid_of(d.get("result")), b.get("kind") or "plain", True)
        return web.json_response({"ok": True, "entity": ent, "title": d.get("title")})
    if d.get("type") == "form":
        await ha("DELETE", "/config/config_entries/flow/" + fid)
    return web.json_response({"ok": False, "error": err_text(d)})


async def post_link_pick(request):
    b = await request.json()
    fid = str(b.get("flow_id") or "")
    info = state["flows"].pop(fid, None)
    if info is None:
        return web.json_response({"ok": False, "error": "That step expired. Start again."})
    st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"calendar": b.get("calendar")})
    if isinstance(d, dict) and d.get("type") == "create_entry":
        ent = await finish_link(eid_of(d.get("result")), info["kind"], True)
        return web.json_response({"ok": True, "entity": ent, "title": d.get("title")})
    return web.json_response({"ok": False, "error": err_text(d)})


async def get_links(request):
    ready = await integration_ready()
    entries = []
    if ready or state["int_note"] == "foreign":
        st, d = await ha("GET", "/config/config_entries/entry?domain=" + DOMAIN)
        ents = {}
        try:
            for r in await ws_call({"type": "config/entity_registry/list"}) or []:
                if r.get("platform") == DOMAIN:
                    ents[r.get("config_entry_id")] = r["entity_id"]
        except Exception:  # noqa: BLE001
            pass
        mirror_ids = {m.get("entry_id") for m in mirrors_of(load()).values()}
        for e in d if isinstance(d, list) else []:
            if e["entry_id"] in mirror_ids:
                continue
            entries.append({"entry_id": e["entry_id"], "title": e.get("title"), "state": e.get("state"), "entity": ents.get(e["entry_id"], "")})
    stale = False
    try:  # the add-on put newer files on disk than the ones Home Assistant has loaded
        want = open(os.path.join(DST_INT, ".calendar_plus")).read().strip()
        try:
            loaded = open(LOADED).read().strip()
        except OSError:
            loaded = ""
        stale = bool(want) and loaded != want
    except OSError:
        pass
    return web.json_response({"ready": ready, "note": state["int_note"], "needs_restart": (state.get("needs_restart", False) and not ready) or (ready and stale), "update": bool(ready and stale), "entries": entries})


async def post_link_remove(request):
    b = await request.json()
    eid = str(b.get("entry_id") or "")
    st, d = await ha("DELETE", "/config/config_entries/entry/" + eid)
    if st != 200:
        return web.json_response({"ok": False, "error": err_text(d)})
    cfg = load()
    for ent in [k for k, v in (cfg.get("calendars") or {}).items() if v.get("linked") == eid]:
        await drop_sensor(ent)
    return web.json_response({"ok": True})


async def get_link_options(request):
    """Push URL and check interval live in the integration's own options flow; read them and close it again."""
    eid = request.query.get("entry_id", "")
    st, d = await ha("POST", "/config/config_entries/options/flow", {"handler": eid})
    if not isinstance(d, dict) or not d.get("flow_id"):
        return web.json_response({"ok": False, "error": "Couldn't read the settings."})
    await ha("DELETE", "/config/config_entries/options/flow/" + d["flow_id"])
    sch = {x.get("name"): x for x in d.get("data_schema") or []}
    return web.json_response({"ok": True, "push_url": (d.get("description_placeholders") or {}).get("webhook_url", ""),
                              "interval": (sch.get("scan_interval") or {}).get("default")})


async def post_link_interval(request):
    b = await request.json()
    eid = str(b.get("entry_id") or "")
    try:
        sec = int(b.get("seconds"))
    except (TypeError, ValueError):
        return web.json_response({"ok": False, "error": "Type a number of seconds."})
    if not 10 <= sec <= 3600:
        return web.json_response({"ok": False, "error": "Pick between 10 and 3600 seconds."})
    st, d = await ha("POST", "/config/config_entries/options/flow", {"handler": eid})
    if not isinstance(d, dict) or not d.get("flow_id"):
        return web.json_response({"ok": False, "error": "Couldn't open the settings."})
    st, d = await ha("POST", "/config/config_entries/options/flow/" + d["flow_id"], {"scan_interval": sec})
    return web.json_response({"ok": isinstance(d, dict) and d.get("type") == "create_entry", "error": err_text(d)})


async def post_rename(request):
    """Rename a calendar Calendar Plus made (a link or a copy): new title, then reload so the name shows everywhere."""
    b = await request.json()
    eid, name = str(b.get("entry_id") or ""), str(b.get("name") or "").strip()
    if not eid or not name:
        return web.json_response({"ok": False, "error": "Type a name."})
    r = await ws_call({"type": "config_entries/update", "entry_id": eid, "title": name})
    if r is None:
        return web.json_response({"ok": False, "error": "Home Assistant didn't accept the new name."})
    await ha("POST", "/config/config_entries/entry/" + eid + "/reload")
    cfg = load()
    for c in (cfg.get("calendars") or {}).values():
        if isinstance(c.get("mirror"), dict) and c["mirror"].get("entry_id") == eid:
            c["mirror"]["name"] = name
            save(cfg)
    return web.json_response({"ok": True, "name": name})


def eid_of(r):
    """Home Assistant gives the new config entry back either as its id or as a dict describing it."""
    return (r.get("entry_id") if isinstance(r, dict) else r) or None


def slug(t):
    return re.sub(r"[^a-z0-9]+", "_", str(t).lower()).strip("_")


async def ws_many(msgs):
    """Send many websocket commands over one connection. Returns how many succeeded."""
    ok = 0
    async with ClientSession(timeout=ClientTimeout(total=300)) as s:
        async with s.ws_connect(WS) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            if (await ws.receive_json()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant auth failed")
            for i, msg in enumerate(msgs, 1):
                await ws.send_json(dict(msg, id=i))
                while True:
                    m = await ws.receive()
                    if m.type != WSMsgType.TEXT:
                        raise RuntimeError("Websocket closed early")
                    d = json.loads(m.data)
                    if d.get("id") == i:
                        ok += 1 if d.get("success") else 0
                        break
    return ok


async def make_local_calendar(name):
    """Create a brand new Local Calendar (Home Assistant's own) and return (entry_id, error)."""
    st, d = await start_flow("local_calendar")
    for _ in range(5):
        if not isinstance(d, dict) or not d.get("flow_id") and d.get("type") != "create_entry":
            return None, "Home Assistant wouldn't start a new Local Calendar. Is the Local Calendar integration installed?"
        if d.get("type") == "create_entry":
            return eid_of(d.get("result")), ""
        fid = d["flow_id"]
        if d.get("type") == "menu":
            opts = d.get("menu_options") or []
            opts = list(opts.keys()) if isinstance(opts, dict) else opts
            pick = next((o for o in opts if "import" not in o), opts[0] if opts else "")
            st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"next_step_id": pick})
        elif d.get("type") == "form" and "calendar_name" in {x.get("name") for x in d.get("data_schema") or []}:
            st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"calendar_name": name})
        else:
            await ha("DELETE", "/config/config_entries/flow/" + fid)
            return None, "The Local Calendar setup asked something I don't know how to answer."
    return None, "The Local Calendar setup didn't finish."


async def entity_of_entry(entry_id):
    for _ in range(10):
        try:
            for r in await ws_call({"type": "config/entity_registry/list"}) or []:
                if r.get("config_entry_id") == entry_id and str(r.get("entity_id", "")).startswith("calendar."):
                    return r["entity_id"]
        except Exception:  # noqa: BLE001
            log.exception("registry lookup failed")
        await asyncio.sleep(1)
    return None


def _day(v):
    return v.get("date") or v.get("dateTime") if isinstance(v, dict) else v


async def fill_calendar(src, src_platform, src_entry, new_entity, new_name):
    """Put every event of src into the new calendar. Local calendars are copied file-for-file (keeps repeats and
    ids); other calendars have their coming and recent events added one by one. Returns (how many, how)."""
    store = os.path.join(os.path.dirname(RULES), ".storage")
    if src_platform == "local_calendar":
        st, entries = await ha("GET", "/config/config_entries/entry")
        title = next((e.get("title") for e in entries or [] if e.get("entry_id") == src_entry), "") if isinstance(entries, list) else ""
        for cand in dict.fromkeys([slug(title), src.split(".", 1)[1]]):
            fn = os.path.join(store, f"local_calendar.{cand}.ics")
            if cand and os.path.exists(fn):
                dst = os.path.join(store, f"local_calendar.{slug(new_name)}.ics")
                try:
                    with open(fn, encoding="utf-8") as f:
                        text = f.read()
                    with open(dst, "w", encoding="utf-8") as f:
                        f.write(text)
                    return text.count("BEGIN:VEVENT"), "file"
                except OSError as e:
                    log.warning("file copy failed: %s", e)
    now = dt.datetime.now(dt.timezone.utc)
    st, d = await ha("GET", f"/calendars/{src}?start={(now - dt.timedelta(days=366)).strftime('%Y-%m-%dT%H:%M:%SZ')}&end={(now + dt.timedelta(days=1100)).strftime('%Y-%m-%dT%H:%M:%SZ')}")
    msgs, seen = [], set()
    for e in d if isinstance(d, list) else []:
        a, b = _day(e.get("start")), _day(e.get("end"))
        k = (e.get("summary"), a, b)
        if not a or not b or k in seen:
            continue
        seen.add(k)
        ev = {"summary": e.get("summary") or "Event", "dtstart": a, "dtend": b}
        for f in ("description", "location"):
            if e.get(f):
                ev[f] = e[f]
        msgs.append({"type": "calendar/event/create", "entity_id": new_entity, "event": ev})
    return (await ws_many(msgs[:2000])) if msgs else 0, "events"


async def count_events(entity):
    now = dt.datetime.now(dt.timezone.utc)
    st, d = await ha("GET", f"/calendars/{entity}?start={(now - dt.timedelta(days=366)).strftime('%Y-%m-%dT%H:%M:%SZ')}&end={(now + dt.timedelta(days=1100)).strftime('%Y-%m-%dT%H:%M:%SZ')}")
    return len(d) if isinstance(d, list) else 0


async def clean_orphans(name, cfg):
    """A copy that failed halfway in an older version can leave its two entries behind. Remove the ones with this
    copy's names that no saved copy points at, so a retry starts clean."""
    st, entries = await ha("GET", "/config/config_entries/entry")
    if not isinstance(entries, list):
        return
    known = {m.get("entry_id") for m in mirrors_of(cfg).values()} | {m.get("backing_entry") for m in mirrors_of(cfg).values()}
    plus = [e for e in entries if e.get("domain") == DOMAIN and e.get("title") == name and e.get("entry_id") not in known]
    local = [e for e in entries if e.get("domain") == "local_calendar" and e.get("title") == name + " (events)" and e.get("entry_id") not in known]
    if plus and local:  # both halves of a failed copy, so it is certainly ours
        for e in plus + local:
            log.info("removing leftover %s", e.get("title"))
            await ha("DELETE", "/config/config_entries/entry/" + e["entry_id"])


async def post_mirror(request):
    """Make a Calendar Plus copy of a calendar that can't be changed from outside. The events are copied into a new
    calendar of its own, so the original can be hidden or deleted without emptying the copy."""
    b = await request.json()
    src = str(b.get("entity") or "")
    cfg = load()
    c = (cfg.get("calendars") or {}).get(src) or {}
    if not src.startswith("calendar.") or c.get("mirror"):
        return web.json_response({"ok": False, "error": "That calendar already has a copy." if c.get("mirror") else "Pick a calendar."})
    st, d = await ha("GET", "/states/" + src)
    name = str(b.get("name") or "").strip() or ((d or {}).get("attributes") or {}).get("friendly_name", src) + " Plus"
    # 1. is the new calendar part loaded in Home Assistant?
    st, d = await start_flow(DOMAIN)
    if st != 200 or not isinstance(d, dict) or not d.get("flow_id"):
        return web.json_response({"ok": False, "error": "Home Assistant hasn't loaded the calendar part yet. Restart Home Assistant first."})
    fid = d["flow_id"]
    st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"next_step_id": "mirror"})
    await ha("DELETE", "/config/config_entries/flow/" + fid)
    if not isinstance(d, dict) or d.get("step_id") != "mirror":
        return web.json_response({"ok": False, "error": "Home Assistant is still running the old calendar part. Restart Home Assistant once (use the Restart box at the top), then try again."})
    created = []  # config entries made so far, removed again if anything goes wrong
    try:
        await clean_orphans(name, cfg)
        return await copy_into_own_calendar(src, name, created)
    except Exception as e:  # noqa: BLE001
        log.exception("making the copy failed")
        for eid in reversed(created):
            await ha("DELETE", "/config/config_entries/entry/" + str(eid))
        return web.json_response({"ok": False, "error": "Something went wrong while making the copy, so I undid it (" + str(e)[:120] + "). Check the add-on Log tab."})


async def post_create(request):
    """Make a brand new, empty calendar: a Local Calendar to hold the events (hidden) and a Calendar Plus calendar on top."""
    b = await request.json()
    name = str(b.get("name") or "").strip()
    if not name:
        return web.json_response({"ok": False, "error": "Type a name for the calendar."})
    st, d = await start_flow(DOMAIN)
    if st != 200 or not isinstance(d, dict) or not d.get("flow_id"):
        return web.json_response({"ok": False, "error": "Home Assistant hasn't loaded the calendar part yet. Restart Home Assistant first."})
    fid = d["flow_id"]
    st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"next_step_id": "mirror"})
    await ha("DELETE", "/config/config_entries/flow/" + fid)
    if not isinstance(d, dict) or d.get("step_id") != "mirror":
        return web.json_response({"ok": False, "error": "Home Assistant is still running the old calendar part. Restart Home Assistant once (use the Restart box at the top), then try again."})
    created = []
    try:
        cfg = load()
        await clean_orphans(name, cfg)
        local_name = name + " (events)"
        local_entry, err = await make_local_calendar(local_name)
        if not local_entry:
            return web.json_response({"ok": False, "error": err})
        created.append(local_entry)
        local_ent = await entity_of_entry(local_entry)
        if not local_ent:
            raise RuntimeError("couldn't find the new calendar")
        st, d = await start_flow(DOMAIN)
        fid = d["flow_id"]
        await ha("POST", "/config/config_entries/flow/" + fid, {"next_step_id": "mirror"})
        st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"name": name, "mirror_entity": local_ent})
        if not isinstance(d, dict) or d.get("type") != "create_entry":
            if isinstance(d, dict) and d.get("type") == "form":
                await ha("DELETE", "/config/config_entries/flow/" + fid)
            raise RuntimeError(err_text(d) or "Home Assistant wouldn't make the Plus calendar")
        entry_id = eid_of(d.get("result"))
        created.append(entry_id)
        ent = await entity_of_entry(entry_id)
        cfg = load()
        cals = cfg.setdefault("calendars", {})
        key, n = "calendar.new_" + (slug(name) or "calendar"), 1
        while key in cals:
            n += 1
            key = f"calendar.new_{slug(name) or 'calendar'}_{n}"
        cals[key] = {"enabled": True, "kind": "plain", "people": [],
                     "mirror": {"entry_id": entry_id, "entity": ent, "name": name, "backing": local_ent, "backing_entry": local_entry, "fresh": True}}
        save(cfg)
        await ws_call({"type": "config/entity_registry/update", "entity_id": local_ent, "hidden_by": "user"})
        try:
            await refresh_all()
        except Exception:  # noqa: BLE001
            log.exception("refresh after creating failed")
        return web.json_response({"ok": True, "entity": ent, "key": key, "title": name})
    except Exception as e:  # noqa: BLE001
        log.exception("creating the calendar failed")
        for eid in reversed(created):
            await ha("DELETE", "/config/config_entries/entry/" + str(eid))
        return web.json_response({"ok": False, "error": "Something went wrong while making the calendar, so I undid it (" + str(e)[:120] + "). Check the add-on Log tab."})


async def copy_into_own_calendar(src, name, created):
    # 2. a new calendar of its own to hold the events
    reg = {r.get("entity_id"): r for r in await ws_call({"type": "config/entity_registry/list"}) or []}
    srcreg = reg.get(src) or {}
    local_name = name + " (events)"
    local_entry, err = await make_local_calendar(local_name)
    if not local_entry:
        return web.json_response({"ok": False, "error": err})
    created.append(local_entry)
    local_ent = await entity_of_entry(local_entry)
    if not local_ent:
        raise RuntimeError("couldn't find the new calendar")
    # 3. copy the events in
    try:
        copied, how = await fill_calendar(src, srcreg.get("platform"), srcreg.get("config_entry_id"), local_ent, local_name)
        if how == "file":
            await ha("POST", "/config/config_entries/entry/" + str(local_entry) + "/reload")
            await asyncio.sleep(2)
    except Exception:  # noqa: BLE001
        log.exception("copying the events failed")
        copied, how = 0, "failed"
    want = await count_events(src)
    got = await count_events(local_ent)
    if want and not got:
        raise RuntimeError("the new calendar stayed empty")
    # 4. the Calendar Plus copy that reads from it
    st, d = await start_flow(DOMAIN)
    fid = d["flow_id"]
    await ha("POST", "/config/config_entries/flow/" + fid, {"next_step_id": "mirror"})
    st, d = await ha("POST", "/config/config_entries/flow/" + fid, {"name": name, "mirror_entity": local_ent})
    if not isinstance(d, dict) or d.get("type") != "create_entry":
        if isinstance(d, dict) and d.get("type") == "form":
            await ha("DELETE", "/config/config_entries/flow/" + fid)
        raise RuntimeError(err_text(d) or "Home Assistant wouldn't make the Plus calendar")
    entry_id = eid_of(d.get("result"))
    created.append(entry_id)
    ent = await entity_of_entry(entry_id)
    cfg = load()
    c = cfg.setdefault("calendars", {}).setdefault(src, {"enabled": True, "kind": "plain", "people": []})
    c["enabled"] = True
    c["mirror"] = {"entry_id": entry_id, "entity": ent, "name": name, "backing": local_ent, "backing_entry": local_entry}
    save(cfg)
    await drop_sensor(src)
    await ws_call({"type": "config/entity_registry/update", "entity_id": local_ent, "hidden_by": "user"})
    try:
        await refresh_all()
    except Exception:  # noqa: BLE001
        log.exception("refresh after mirroring failed")
    return web.json_response({"ok": True, "entity": ent, "title": name, "copied": copied, "how": how})


def _can_edit(entity):
    """Only calendars Calendar Plus made (the hidden copy behind a Plus calendar) or Home Assistant Local Calendars."""
    cfg = load()
    if entity in {m.get("backing") for m in mirrors_of(cfg).values()}:
        return True
    return state.get("platforms", {}).get(entity) == "local_calendar"


async def get_events(request):
    ent = request.query.get("entity", "")
    if not _can_edit(ent):
        return web.json_response({"ok": False, "error": "That calendar can't be edited here."})
    now = dt.datetime.now(dt.timezone.utc)
    f = "%Y-%m-%dT%H:%M:%SZ"
    st, d = await ha("GET", f"/calendars/{ent}?start={(now - dt.timedelta(days=30)).strftime(f)}&end={(now + dt.timedelta(days=400)).strftime(f)}")
    out, seen = [], set()
    for e in d if isinstance(d, list) else []:
        a = e.get("start") or {}
        row = {"summary": e.get("summary") or "(no title)", "date": a.get("date") or str(a.get("dateTime", ""))[:16].replace("T", " "),
               "allDay": "date" in a, "uid": e.get("uid"), "recurrence_id": e.get("recurrence_id"), "repeats": bool(e.get("rrule") or e.get("recurrence_id")),
               "description": e.get("description") or ""}
        k = row["uid"] or (row["summary"], row["date"])
        if k in seen:
            continue
        seen.add(k)
        out.append(row)
    out.sort(key=lambda r: r["date"])
    return web.json_response({"ok": True, "events": out})


async def post_event_add(request):
    b = await request.json()
    ent = str(b.get("entity") or "")
    if not _can_edit(ent):
        return web.json_response({"ok": False, "error": "That calendar can't be edited here."})
    title, day = str(b.get("summary") or "").strip(), str(b.get("date") or "")
    try:
        d0 = dt.date.fromisoformat(day)
    except ValueError:
        return web.json_response({"ok": False, "error": "Pick a date."})
    if not title:
        return web.json_response({"ok": False, "error": "Type a title."})
    ev = {"summary": title}
    if b.get("allDay", True):
        ev["dtstart"], ev["dtend"] = d0.isoformat(), (d0 + dt.timedelta(days=1)).isoformat()
    else:
        tz = ZoneInfo(state["tz"])
        try:
            t1 = dt.time.fromisoformat(str(b.get("start") or ""))
            t2 = dt.time.fromisoformat(str(b.get("end") or "")) if b.get("end") else (dt.datetime.combine(d0, t1) + dt.timedelta(hours=1)).time()
        except ValueError:
            return web.json_response({"ok": False, "error": "Pick a start time."})
        a = dt.datetime.combine(d0, t1, tz)
        z = dt.datetime.combine(d0, t2, tz)
        if z <= a:
            z = a + dt.timedelta(hours=1)
        ev["dtstart"], ev["dtend"] = a.isoformat(), z.isoformat()
    rule = {"year": "FREQ=YEARLY", "month": "FREQ=MONTHLY", "week": "FREQ=WEEKLY", "day": "FREQ=DAILY"}.get(b.get("repeat"))
    if rule:
        ev["rrule"] = rule
    if str(b.get("description") or "").strip():
        ev["description"] = str(b["description"]).strip()
    ok, why = await ws_try({"type": "calendar/event/create", "entity_id": ent, "event": ev})
    if not ok:
        return web.json_response({"ok": False, "error": "Home Assistant didn't accept that event" + (": " + why if why else ".")})
    await after_event_change()
    return web.json_response({"ok": True})


async def post_event_delete(request):
    b = await request.json()
    ent, uid = str(b.get("entity") or ""), str(b.get("uid") or "")
    if not _can_edit(ent) or not uid:
        return web.json_response({"ok": False, "error": "I can't delete that one (no id)."})
    ok, why = await ws_try({"type": "calendar/event/delete", "entity_id": ent, "uid": uid})
    if not ok:
        return web.json_response({"ok": False, "error": "Home Assistant didn't delete it" + (": " + why if why else ".")})
    await after_event_change()
    return web.json_response({"ok": True})


async def after_event_change():
    try:
        await ha("POST", "/services/homeassistant/update_entity", {"entity_id": state.get("all_live", [])})
    except Exception:  # noqa: BLE001
        log.exception("refresh after an event change failed")


async def post_mirror_remove(request):
    b = await request.json()
    src = str(b.get("entity") or "")
    cfg = load()
    m = ((cfg.get("calendars") or {}).get(src) or {}).get("mirror")
    if not m:
        return web.json_response({"ok": False, "error": "There is no copy of that calendar."})
    st, d = await ha("DELETE", "/config/config_entries/entry/" + str(m.get("entry_id")))
    if st != 200:
        return web.json_response({"ok": False, "error": err_text(d)})
    cfg["calendars"][src].pop("mirror", None)
    if m.get("fresh"):
        cfg["calendars"].pop(src, None)
    save(cfg)
    if m.get("backing"):
        await ws_call({"type": "config/entity_registry/update", "entity_id": m["backing"], "hidden_by": None})
    await refresh_all()
    return web.json_response({"ok": True, "kept": m.get("backing")})


async def post_original(request):
    """After a copy is made: hide the original from Home Assistant's screens, or delete it."""
    b = await request.json()
    src, action = str(b.get("entity") or ""), b.get("action")
    if action == "hide":
        r = await ws_call({"type": "config/entity_registry/update", "entity_id": src, "hidden_by": "user"})
        return web.json_response({"ok": r is not None, "error": "" if r is not None else "Couldn't hide it. Hide it in Settings > Entities."})
    if action == "delete":
        entry_id = None
        for r in await ws_call({"type": "config/entity_registry/list"}) or []:
            if r.get("entity_id") == src:
                entry_id = r.get("config_entry_id")
        if not entry_id:
            return web.json_response({"ok": False, "error": "That calendar isn't set up through an integration, so it can't be deleted from here."})
        st, d = await ha("DELETE", "/config/config_entries/entry/" + entry_id)
        return web.json_response({"ok": st == 200, "error": err_text(d) if st != 200 else ""})
    return web.json_response({"ok": False, "error": "Unknown action."})


async def post_restart(request):
    st, d = await ha("POST", "/services/homeassistant/restart", {})
    return web.json_response({"ok": st in (200, 201)})

# ---------- web ----------
async def index(request):
    return web.FileResponse(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"))


async def get_state(request):
    cfg = load()
    st, states = await ha("GET", "/states")
    cals = [{"entity": s["entity_id"], "name": (s.get("attributes") or {}).get("friendly_name") or s["entity_id"],
             "message": (s.get("attributes") or {}).get("message") or ""} for s in states or [] if s["entity_id"].startswith("calendar.")]
    cals = [c for c in cals if c["entity"] not in state.get("hidden", [])]
    have = {c["entity"] for c in cals} | set(state.get("hidden", []))
    exists = {s["entity_id"] for s in states or []}
    for src, m in mirrors_of(cfg).items():  # the original was deleted: the copy keeps its own card
        # (but not if the copy itself is gone too, e.g. you deleted it in Home Assistant)
        if src not in have and m.get("entity") in exists:
            cals.append({"entity": src, "name": m.get("name") or m["entity"], "message": "", "gone": True, "fresh": bool(m.get("fresh"))})
    cals.sort(key=lambda c: c["name"].lower())
    saved = cfg.get("calendars") or {}
    for c in cals:
        c["cfg"] = saved.get(c["entity"]) or {"enabled": False, "kind": "plain", "people": []}
        c["sensor"] = sensor_id(c["entity"])
        c["live"] = c["entity"] in state.get("live", [])  # extras are inside the calendar itself
        c["linked"] = c["entity"] in state.get("all_live", [])  # a Live Calendar link (as opposed to a Home Assistant local calendar etc.)
        c["mode"] = "inside" if c["live"] else "sensor"
        c["show"] = show_of(c["cfg"])
        c["mirror"] = (mirrors_of(cfg).get(c["entity"]) or {}).get("entity")
        c["mirror_entry"] = (mirrors_of(cfg).get(c["entity"]) or {}).get("entry_id")
        c["mirror_name"] = (mirrors_of(cfg).get(c["entity"]) or {}).get("name", "")
        c["mirror_backing"] = (mirrors_of(cfg).get(c["entity"]) or {}).get("backing")
        # where events can be added and removed: a copy's own calendar, or a Local Calendar itself
        c["editable"] = c["mirror_backing"] or (c["entity"] if state.get("platforms", {}).get(c["entity"]) == "local_calendar" else None)
    return web.json_response({"calendars": cals, "kinds": KINDS, "last": state["last"], "errors": state["errors"], "tz": state["tz"], "mqtt": MQ["note"]})


async def post_calendar(request):
    b = await request.json()
    ent = str(b.get("entity") or "")
    if not ent.startswith("calendar."):
        return web.json_response({"ok": False, "error": "Pick a calendar."})
    cfg = load()
    c = cfg.setdefault("calendars", {}).setdefault(ent, {"enabled": False, "kind": "plain", "people": []})
    if "enabled" in b:
        c["enabled"] = bool(b["enabled"])
    if b.get("kind") in KINDS:
        c["kind"] = b["kind"]
    if b.get("mode") in ("sensor", "inside"):
        c["mode"] = b["mode"]
    if b.get("show") in ("own", "combined", "both"):
        c["show"] = b["show"]
    if isinstance(b.get("people"), list):
        seen, ppl = set(), []
        for p in b["people"]:
            n = str(p.get("name") or "").strip()
            if not n or key(n) in seen:
                continue
            born = str(p.get("born") or "").strip()
            if born and not parse_born(born):
                return web.json_response({"ok": False, "error": f"“{born}” isn't a year or date. Use 1995 or 1995-06-14."})
            seen.add(key(n))
            ppl.append({"name": n, "born": born, "note": str(p.get("note") or "").strip()})
        c["people"] = ppl
    save(cfg)
    err = None
    if c.get("enabled"):
        try:
            await refresh_all()
            err = state["errors"].get(ent)
        except Exception as e:  # noqa: BLE001
            err = str(e)
    else:
        await drop_sensor(ent)
        try:
            await refresh_all()  # rules, this calendar's sensor and the combined sensor
        except Exception:  # noqa: BLE001
            pass
    return web.json_response({"ok": not err, "error": err})


async def get_preview(request):
    ent = request.query.get("entity", "")
    c = (load().get("calendars") or {}).get(ent) or {"kind": request.query.get("kind", "plain"), "people": []}
    read = ent
    m = mirrors_of(load()).get(ent)
    if m:  # a copy keeps its events in its own calendar, so the original may be gone
        read = m.get("backing") or read
        if read == ent and m.get("entity"):
            st, _ = await ha("GET", "/states/" + ent)
            read = ent if st == 200 else m["entity"]
    try:
        evs = [e for e in await build(read, c) if e["days_until"] >= 0]
    except Exception as e:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(e)})
    names = []
    for e in evs:
        n = e.get("person")
        if n and n not in names:
            names.append(n)
    return web.json_response({"ok": True, "events": evs[:60], "names": names})


async def post_refresh(request):
    await refresh_all()
    return web.json_response({"ok": True, "last": state["last"], "errors": state["errors"]})


# ---------- backups: your settings (people, birthdays, kinds) and the events of your Local Calendars ----------
def ics_dir():
    return os.path.join(os.path.dirname(RULES), ".storage")


def backup_payload():
    cfg = load()
    cfg.pop("mqtt_sensors", None)  # rebuilt by itself
    ics = {}
    try:
        for fn in sorted(os.listdir(ics_dir())):
            if fn.startswith("local_calendar.") and fn.endswith(".ics"):
                with open(os.path.join(ics_dir(), fn), encoding="utf-8") as f:
                    ics[fn] = f.read()
    except OSError:
        pass
    return {"settings": cfg, "local_calendars": ics}


def backup_hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]


def backup_files():
    try:
        names = [n for n in os.listdir(BACKUP_DIR) if n.startswith(BACKUP_PREFIX) and n.endswith(".json")]
    except OSError:
        return []
    return sorted(names, reverse=True)  # the timestamp is in the name, newest first


def peek_backup(name):
    try:
        path = os.path.join(BACKUP_DIR, name)
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        data = d["data"]
        cals = (data.get("settings") or {}).get("calendars") or {}
        return {"file": name, "size": os.path.getsize(path), "created": d.get("created", ""), "hash": d.get("hash", ""),
                "calendars": sum(1 for c in cals.values() if c.get("enabled")),
                "people": sum(len(c.get("people") or []) for c in cals.values()),
                "local_calendars": len(data.get("local_calendars") or {})}
    except Exception:  # noqa: BLE001
        return None


def write_backup(tag=""):
    data = backup_payload()
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{BACKUP_PREFIX}{tag}_{stamp}.json"
    n = 1
    while os.path.exists(os.path.join(BACKUP_DIR, name)):
        name = f"{BACKUP_PREFIX}{tag}_{stamp}-{n}.json"
        n += 1
    path = os.path.join(BACKUP_DIR, name)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"kind": "calendar_plus_backup", "format": 1, "created": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   "hash": backup_hash(data), "data": data}, f, indent=1)
    os.replace(path + ".tmp", path)  # a half-written backup never shows up
    for old in backup_files()[BACKUP_KEEP:]:
        try:
            os.remove(os.path.join(BACKUP_DIR, old))
        except OSError:
            pass
    return name


def auto_backup():
    """Back up whenever something changed since the newest backup (checked every refresh)."""
    files = backup_files()
    newest = peek_backup(files[0]) if files else None
    if not (load().get("calendars")):
        return  # nothing to protect yet
    if newest and newest["hash"] == backup_hash(backup_payload()):
        return
    log.info("Backup saved: %s", write_backup())


def parse_backup(text):
    try:
        d = json.loads(text)
    except ValueError:
        raise ValueError("That file isn't valid JSON.")
    if not isinstance(d, dict) or d.get("kind") != "calendar_plus_backup" or not isinstance(d.get("data"), dict):
        raise ValueError("That isn't a Calendar Plus backup.")
    settings = d["data"].get("settings")
    if not isinstance(settings, dict) or not isinstance(settings.get("calendars", {}), dict):
        raise ValueError("The backup's settings are damaged.")
    for k, c in settings.get("calendars", {}).items():
        if not isinstance(c, dict) or not isinstance(c.get("people", []), list):
            raise ValueError("The backup has a damaged calendar (%s)." % str(k)[:60])
    ics = d["data"].get("local_calendars") or {}
    if not isinstance(ics, dict):
        raise ValueError("The backup's calendar events are damaged.")
    ics = {k: v for k, v in ics.items() if re.fullmatch(r"local_calendar\.[A-Za-z0-9_.\-]+\.ics", str(k)) and isinstance(v, str)}
    return settings, ics


async def get_backup(request):
    files = [p for p in (peek_backup(n) for n in backup_files()) if p]
    return web.json_response({"dir": BACKUP_DIR, "keep": BACKUP_KEEP, "files": files})


async def post_backup_save(request):
    try:
        name = await asyncio.get_running_loop().run_in_executor(None, write_backup)
    except OSError as e:
        return web.json_response({"ok": False, "error": "Couldn't write the backup (%s)." % e})
    return web.json_response({"ok": True, "file": name})


async def get_backup_download(request):
    name = request.query.get("file", "")
    if name != os.path.basename(name) or not name.startswith(BACKUP_PREFIX) or not name.endswith(".json") or not os.path.isfile(os.path.join(BACKUP_DIR, name)):
        return web.Response(status=404, text="Not found")
    return web.FileResponse(os.path.join(BACKUP_DIR, name), headers={"Content-Disposition": 'attachment; filename="%s"' % name})


async def post_backup_restore(request):
    b = await request.json()
    name = str(b.get("file") or "")
    try:
        if name:
            if name != os.path.basename(name) or not name.startswith(BACKUP_PREFIX) or not name.endswith(".json"):
                return web.json_response({"ok": False, "error": "Pick a backup from the list."})
            with open(os.path.join(BACKUP_DIR, name), encoding="utf-8") as f:
                text = f.read()
        else:
            text = str(b.get("text") or "")
        settings, ics = parse_backup(text)
    except (OSError, ValueError) as e:
        return web.json_response({"ok": False, "error": str(e)})
    try:
        safety = write_backup("_before-restore")  # so a restore can always be undone
    except OSError as e:
        return web.json_response({"ok": False, "error": "Couldn't save a copy of what you have now first, so nothing was changed (%s)." % e})
    async with _lock:
        keep = load().get("mqtt_sensors")
        if keep is not None:
            settings["mqtt_sensors"] = keep
        save(settings)
    restored, skipped = [], []
    for fn, text in ics.items():
        path = os.path.join(ics_dir(), fn)
        try:
            have = os.path.exists(path) and "BEGIN:VEVENT" in open(path, encoding="utf-8").read()
        except OSError:
            have = False
        if have:
            skipped.append(fn)  # never overwrite events that are there now
            continue
        try:
            os.makedirs(ics_dir(), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            restored.append(fn)
        except OSError as e:
            log.warning("couldn't restore %s: %s", fn, e)
    await refresh_all()
    return web.json_response({"ok": True, "safety": safety, "calendars": sum(1 for c in (settings.get("calendars") or {}).values() if c.get("enabled")),
                              "events_restored": restored, "events_kept": skipped})


def auto_import():
    """First start inside Local Hub: bring over what the separate Calendar Plus add-on had, from its newest backup."""
    if load().get("calendars") or os.path.exists(STORE):
        return
    for name in backup_files():
        if "_before-restore" in name:
            continue
        try:
            with open(os.path.join(BACKUP_DIR, name), encoding="utf-8") as f:
                settings, _ics = parse_backup(f.read())  # events of Local Calendars live in /config/.storage and are already there
        except (OSError, ValueError):
            continue
        settings.pop("mqtt_sensors", None)
        save(settings)
        log.info("Imported your Calendar Plus settings from %s", name)
        return


async def start(app):
    auto_import()
    state["needs_restart"] = install_integration()
    try:
        st, d = await ha("GET", "/config")
        if st == 200 and d.get("time_zone"):
            state["tz"] = d["time_zone"]
    except Exception:  # noqa: BLE001
        log.warning("could not read the Home Assistant time zone, using UTC")
    await mqtt_start()
    app["task"] = asyncio.create_task(loop())


def make_app():
    app = web.Application(client_max_size=1024 * 1024)
    app.router.add_get("/", index)
    app.router.add_get("/api/state", get_state)
    app.router.add_post("/api/calendar", post_calendar)
    app.router.add_get("/api/preview", get_preview)
    app.router.add_post("/api/refresh", post_refresh)
    app.router.add_get("/api/links", get_links)
    app.router.add_post("/api/link", post_link)
    app.router.add_post("/api/link/pick", post_link_pick)
    app.router.add_post("/api/link/remove", post_link_remove)
    app.router.add_get("/api/link/options", get_link_options)
    app.router.add_post("/api/link/interval", post_link_interval)
    app.router.add_get("/api/events", get_events)
    app.router.add_post("/api/events/add", post_event_add)
    app.router.add_post("/api/events/delete", post_event_delete)
    app.router.add_post("/api/rename", post_rename)
    app.router.add_post("/api/create", post_create)
    app.router.add_post("/api/mirror", post_mirror)
    app.router.add_post("/api/mirror/remove", post_mirror_remove)
    app.router.add_post("/api/original", post_original)
    app.router.add_post("/api/restart", post_restart)
    app.router.add_get("/api/backup", get_backup)
    app.router.add_post("/api/backup/save", post_backup_save)
    app.router.add_get("/api/backup/download", get_backup_download)
    app.router.add_post("/api/backup/restore", post_backup_restore)
    app.on_startup.append(start)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), host=os.environ.get("CP_HOST", "0.0.0.0"), port=int(os.environ.get("CP_PORT", "8099")), print=None)
