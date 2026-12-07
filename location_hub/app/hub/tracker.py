from datetime import datetime
import asyncio, hashlib, json, os, logging, aiohttp, re, uuid, time
from urllib.parse import quote
from aiohttp import web
from math import radians, sin, cos, sqrt, atan2

from . import guess, household, personal

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

# The Location Hub keeps its files in /data/hub, separate from any older
# /data/settings.json. (An old stand-alone Location Hub install is migrated by hub.migrate_legacy_data.)
DATA_DIR = os.environ.get("MT_HUB_DATA", "/data/hub")
os.makedirs(DATA_DIR, exist_ok=True)
CONFIG_PATH = os.environ.get("MT_OPTIONS", "/data/options.json")
DEVICES_PATH = os.path.join(DATA_DIR, "devices.json")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
TRACKERS_PATH = os.path.join(DATA_DIR, "trackers.json")
CARD_PATH = os.path.join(DATA_DIR, "card.json")
# Home Assistant's www folder (served as /local/...). Needs the add-on's homeassistant_config mapping.
WWW_DIR = os.environ.get("MT_WWW", "/homeassistant/www")
PIC_SUBDIR = "location_hub"

def load_options():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except Exception:
        return {
            "sensor_name": "sensor.location_tracker",
            "log_level": "INFO",
            "log_location_updates": True
        }

def load_devices():
    if os.path.exists(DEVICES_PATH):
        try:
            with open(DEVICES_PATH, "r") as f:
                return json.load(f)
        except Exception:
            pass
    # No devices until you add them in the UI
    return []

def save_devices(entities):
    with open(DEVICES_PATH, "w") as f:
        json.dump(entities, f, indent=2)

opts = load_options()

# Logging is configured once, by main.py, from the add-on's log_level option.

TOKEN = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("MT_TOKEN", "")
H = {"Authorization": f"Bearer {TOKEN}"}
HA_BASE = os.environ.get("MT_HA_BASE", "http://supervisor/core").rstrip("/")
SUPERVISOR = os.environ.get("MT_SUPERVISOR", "http://supervisor").rstrip("/")
API = HA_BASE + "/api"
WS = HA_BASE.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + "/websocket"

# ---------------- Sensor settings (name + permanent unique ID) ----------------
def slugify(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "location_tracker"

def option_name():
    """The sensor name typed in the add-on's Configuration tab, as a display name.

    Accepts a plain name ("Household Locations") or the old entity-id style
    ("sensor.location_tracker", shown as "Location Tracker").
    """
    raw = str(opts.get("sensor_name") or "").strip()
    if raw.lower().startswith("sensor."):
        raw = raw.split(".", 1)[1].replace("_", " ").title()
    return raw

def load_settings():
    data = {}
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r") as f:
                data = json.load(f)
        except Exception:
            data = {}
    changed = False
    want = option_name()
    if not data.get("uid"):
        # Generated once and never changes, so renaming never creates a duplicate sensor
        data["uid"] = (opts.get("unique_id") or "").strip() or "location_tracker_" + uuid.uuid4().hex[:8]
        changed = True
    if not data.get("name"):
        data["name"] = want or "Location Tracker"
        data["option_name"] = want
        changed = True
    elif want and data.get("option_name") != want:
        # The Configuration tab value is new or changed. On the very first start after updating
        # from an older version there is nothing to compare with, so just remember it and keep
        # whatever name is already set. After that, a changed option renames the sensor.
        if "option_name" in data and data["name"] != want:
            logging.info(f"Sensor name changed in Configuration: {data['name']!r} -> {want!r}")
            data["name"] = want
        data["option_name"] = want
        changed = True
    if not data.get("entity_id"):
        # Fixed when the sensor is first created. Renaming later only changes the display name.
        data["entity_id"] = "sensor." + slugify(data["name"])
        changed = True
    if changed:
        save_settings(data)
    return data

def save_settings(data):
    with open(SETTINGS_PATH, "w") as f:
        json.dump(data, f, indent=2)

SETTINGS = load_settings()

def entity_id():
    return SETTINGS["entity_id"]

ENTITY_RE = re.compile(r"^sensor\.[a-z0-9_]+$")
SYNC_ENTITY_ID = opts.get("sync_entity_id", True) is not False
_sync = {"next": 0.0, "warned": "", "error": ""}

cache = {}

# ---------------- Idle detection (what is at the spot a device has been sitting at) ----------------
def _opt_int(name, default, lo, hi):
    try:
        v = int(opts.get(name, default))
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))

IDLE_SECONDS = _opt_int("idle_minutes", 10, 0, 1440) * 60      # 0 turns the feature off
IDLE_RADIUS = _opt_int("idle_radius_m", 100, 25, 2000)          # staying inside this circle counts as "one spot"
IDLE_RETRY = 300                                                # seconds before retrying a failed lookup
idle = {}          # person label -> {"lat", "lon", "since", "next"}: where they have been sitting, since when
place_cache = {}   # (lat, lon) rounded -> what is there
_geo = {"last": 0.0, "lock": asyncio.Lock()}
POI_KEYS = ("amenity", "shop", "tourism", "leisure", "office", "healthcare", "craft", "historic", "man_made")

# ---------------- Entity ID (renamed through Home Assistant's entity registry) ----------------
async def _ws_call(ws, mid, payload):
    await ws.send_json({"id": mid, **payload})
    while True:
        msg = await ws.receive_json()
        if msg.get("id") == mid and msg.get("type") == "result":
            return msg

async def registry_sync(s, want=None):
    """Make Home Assistant's entity ID for the location sensor match `want`.

    Returns (ok, message). Also adopts the real entity ID when it was changed in Home Assistant itself,
    so the dashboard card and alerts keep pointing at the right sensor. Needs MQTT mode: the sensor
    must exist in the entity registry (the REST fallback sensor has no registry entry).
    """
    if mq is None or not mq_ready:
        return False, "MQTT is not connected yet"
    async with s.ws_connect(WS, max_msg_size=0) as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": TOKEN})
        if (await ws.receive_json()).get("type") != "auth_ok":
            return False, "Home Assistant refused the connection"
        r = await _ws_call(ws, 1, {"type": "config/entity_registry/list"})
        if not r.get("success"):
            return False, "Home Assistant would not list entities: " + ((r.get("error") or {}).get("message") or "no reason given")
        entries = r.get("result") or []
        mine = next((e for e in entries if e.get("unique_id") == UID and e.get("platform") == "mqtt"), None)
        if not mine:
            return False, "The sensor is not in Home Assistant's entity registry yet"
        current = mine["entity_id"]
        if current != entity_id():
            logging.info(f"Entity ID is {current} in Home Assistant, using that")
            SETTINGS["entity_id"] = current
            save_settings(SETTINGS)
        if not want or want == current:
            return True, ""
        r = await _ws_call(ws, 2, {"type": "config/entity_registry/update",
                                   "entity_id": current, "new_entity_id": want})
        if not r.get("success"):
            return False, (r.get("error") or {}).get("message") or "Home Assistant refused the rename"
    old = entity_id()
    SETTINGS["entity_id"] = want
    save_settings(SETTINGS)
    logging.info(f"Entity ID renamed: {old} -> {want}. Update dashboards and automations that used {old}.")
    mq_publish_discovery()
    return True, ""

async def registry_sync_safe(s, want=None):
    """registry_sync that never raises and remembers the last problem so the page can show it."""
    try:
        ok, msg = await registry_sync(s, want)
    except Exception as e:  # noqa: BLE001
        ok, msg = False, f"{type(e).__name__}: {e}"
    _sync["error"] = "" if ok else msg
    return ok, msg

async def maybe_sync_entity(s):
    """After a name change (Configuration tab or the page) rename the entity ID to match, once."""
    if not SYNC_ENTITY_ID or SETTINGS.get("entity_synced_name") == SETTINGS["name"] or time.time() < _sync["next"]:
        return
    want = "sensor." + slugify(SETTINGS["name"])
    ok, msg = await registry_sync_safe(s, want)
    if ok:
        SETTINGS["entity_synced_name"] = SETTINGS["name"]
        save_settings(SETTINGS)
        return
    _sync["next"] = time.time() + (60 if "not in" in msg or "not connected" in msg else 900)
    if msg != _sync["warned"]:
        _sync["warned"] = msg
        logging.warning(f"Could not rename the entity ID to {want}: {msg}. "
                        "If it says the ID is already used, delete the old unavailable entity in Settings > Entities.")

# ---------------- Sensors -> device_tracker converters ----------------
def save_trackers(rows):
    with open(TRACKERS_PATH, "w") as f:
        json.dump(rows, f, indent=2)

def load_trackers():
    rows = []
    if os.path.exists(TRACKERS_PATH):
        try:
            with open(TRACKERS_PATH, "r") as f:
                rows = json.load(f)
        except Exception:
            rows = []
    changed = False
    for r in rows:
        if not r.get("id"):
            r["id"] = uuid.uuid4().hex[:8]
            changed = True
        if not r.get("tracker_id"):
            r["tracker_id"] = "device_tracker." + slugify(r.get("label", "tracker"))
            changed = True
    if changed:
        save_trackers(rows)
    return rows

CONV = load_trackers()
conv_last = {}  # row id -> {"state": "home" | "not_home", "attrs": {...}}

# ---------------- MQTT discovery (gives the sensor a real unique ID) ----------------
UID = SETTINGS["uid"]
BASE_TOPIC = f"locationtracker/{UID}"
STATE_T = f"{BASE_TOPIC}/state"
ATTR_T = f"{BASE_TOPIC}/attributes"
AVAIL_T = f"{BASE_TOPIC}/availability"
CONFIG_T = f"homeassistant/sensor/{UID}/config"

mq = None
mq_ready = False
MQ_HOOKS = []  # other hub parts (arrivals) add a function here; it runs each time MQTT connects
mq_warned = False
mq_last_try = 0
last = {"count": 0, "attrs": {}}

def discovery_payload():
    return {
        "name": SETTINGS["name"],
        "unique_id": UID,
        "default_entity_id": entity_id(),
        "state_topic": STATE_T,
        "json_attributes_topic": ATTR_T,
        "availability_topic": AVAIL_T,
        "icon": "mdi:map-marker-multiple",
    }

def mq_publish_discovery():
    mq.publish(CONFIG_T, json.dumps(discovery_payload()), qos=1, retain=True)
    mq.publish(AVAIL_T, "online", qos=1, retain=True)

def mq_publish_state():
    mq.publish(STATE_T, str(last["count"]), qos=1, retain=True)
    mq.publish(ATTR_T, json.dumps(last["attrs"]), qos=1, retain=True)

# ---- device_tracker entities over MQTT ----
def conv_topics(row):
    base = f"{BASE_TOPIC}/tracker/{row['id']}"
    return f"{base}/state", f"{base}/attributes", f"homeassistant/device_tracker/{UID}/{row['id']}/config"

def conv_discovery(row):
    st, at, _ = conv_topics(row)
    return {
        "name": row["label"],
        "unique_id": f"{UID}_trk_{row['id']}",
        "default_entity_id": row["tracker_id"],
        "state_topic": st,
        "json_attributes_topic": at,
        "availability_topic": AVAIL_T,
        "payload_home": "home",
        "payload_not_home": "not_home",
        "source_type": "gps",
        "icon": "mdi:account",
    }

def conv_publish_row(row):
    st, at, cfg = conv_topics(row)
    mq.publish(cfg, json.dumps(conv_discovery(row)), qos=1, retain=True)
    lastrow = conv_last.get(row["id"])
    if lastrow:
        mq.publish(at, json.dumps(lastrow["attrs"]), qos=1, retain=True)
        mq.publish(st, lastrow["state"], qos=1, retain=True)

def conv_publish_all():
    for row in list(CONV):
        conv_publish_row(row)

def on_mq_connect(client, userdata, flags, reason_code, properties=None):
    global mq_ready
    mq_ready = True
    logging.info("Connected to MQTT broker, publishing discovery")
    mq_publish_discovery()
    mq_publish_state()
    conv_publish_all()
    for hook in list(MQ_HOOKS):
        try:
            hook()
        except Exception:
            logging.exception("MQTT connect hook failed")

def on_mq_disconnect(client, userdata, *args, **kwargs):
    global mq_ready
    mq_ready = False
    logging.warning("Disconnected from MQTT broker")

async def setup_mqtt(s):
    global mq, mq_warned, mq_last_try
    if time.time() - mq_last_try < 60:
        return
    mq_last_try = time.time()

    if mqtt is None:
        if not mq_warned:
            logging.warning("paho-mqtt not installed, falling back to REST sensor (no unique ID)")
            mq_warned = True
        return
    try:
        manual_host = (opts.get("mqtt_host") or "").strip()
        if manual_host:
            # External broker (another Pi, another subnet, etc.)
            creds = {
                "host": manual_host,
                "port": opts.get("mqtt_port") or 1883,
                "username": (opts.get("mqtt_username") or "").strip() or None,
                "password": opts.get("mqtt_password") or None,
                "ssl": False,
            }
            logging.info(f"Using external MQTT broker at {manual_host}")
        else:
            # Mosquitto add-on on this same HA machine
            async with s.get(SUPERVISOR + "/services/mqtt", headers=H,
                             timeout=aiohttp.ClientTimeout(total=5)) as r:
                if r.status != 200:
                    raise RuntimeError(f"Supervisor returned {r.status}")
                creds = (await r.json()).get("data") or {}
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if creds.get("username"):
            client.username_pw_set(creds.get("username"), creds.get("password"))
        if creds.get("ssl"):
            client.tls_set()
        client.will_set(AVAIL_T, "offline", qos=1, retain=True)
        client.on_connect = on_mq_connect
        client.on_disconnect = on_mq_disconnect
        client.connect_async(creds["host"], int(creds.get("port", 1883)), 60)
        client.loop_start()
        mq = client
        logging.info("MQTT client started")
    except Exception as e:
        if not mq_warned:
            logging.warning(f"MQTT not available ({e}), falling back to REST sensor (no unique ID)")
            mq_warned = True

async def publish(s, count, attrs):
    global last
    last = {"count": count, "attrs": attrs}
    if mq is None:
        await setup_mqtt(s)
    if mq is not None:
        if mq_ready:
            mq_publish_state()
        return  # on_connect publishes everything once the broker is up
    # REST fallback: works, but HA can't give this sensor a unique ID
    rest_attrs = dict(attrs)
    rest_attrs["friendly_name"] = SETTINGS["name"]
    await s.post(f"{API}/states/{entity_id()}", headers=H,
                 json={"state": count, "attributes": rest_attrs})

def refresh_entities_map():
    # Labels, entity IDs, and home-state overrides are all forced to lowercase.
    # Spaces in labels become underscores ("Sam Phone" -> "sam_phone").
    entities = load_devices()
    return {
        e["label"].strip().lower().replace(" ", "_"): (
            e["entity_id"].strip().lower(),
            (e.get("home_state") or "").strip().lower(),
        )
        for e in entities
    }

ENT = refresh_entities_map()

def dist(a, b, c, d):
    p, q = radians(c - a), radians(d - b)
    x = sin(p/2)**2 + cos(radians(a))*cos(radians(c))*sin(q/2)**2
    return 6371000 * 2 * atan2(sqrt(x), sqrt(1 - x))

async def state(s, eid):
    async with s.get(f"{API}/states/{eid}", headers=H) as r:
        return await r.json() if r.status == 200 else None

async def city_state(s, lat, lon):
    key = (round(lat, 3), round(lon, 3))
    if key in cache:
        return cache[key]
    out = "unknown location"
    try:
        async with s.get("https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "json", "zoom": 14},
            headers={"User-Agent": "HA-LocationTracker"},
            timeout=aiohttp.ClientTimeout(total=5)) as r:
            a = (await r.json()).get("address", {})
        city = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet")
        st = a.get("state")
        out = f"{city}, {st}" if city and st else (st or out)
    except Exception as e:
        logging.error(f"Nominatim failed: {e}")
    cache[key] = out
    return out

async def place_name(s, lat, lon):
    """What is at these coordinates: a business or place name, else a street address. None on failure.

    Uses OpenStreetMap Nominatim at building level. Results are cached, and requests are spaced a
    second apart as Nominatim's usage policy asks.
    """
    key = (round(lat, 4), round(lon, 4))
    if key in place_cache:
        return place_cache[key]
    out = None
    try:
        async with _geo["lock"]:
            wait = 1.1 - (time.time() - _geo["last"])
            if wait > 0:
                await asyncio.sleep(wait)
            _geo["last"] = time.time()
            async with s.get("https://nominatim.openstreetmap.org/reverse",
                params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 18, "addressdetails": 1},
                headers={"User-Agent": "HA-LocationTracker"},
                timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                j = await r.json()
        a = j.get("address") or {}
        name = ""
        if j.get("category") not in ("highway", "boundary", "place") or j.get("type") in ("house", "building"):
            name = (j.get("name") or "").strip()
        if not name:
            for k in POI_KEYS:
                if a.get(k):
                    name = str(a[k]).strip()
                    break
        if not name:
            road = a.get("road") or a.get("pedestrian") or a.get("footway") or a.get("path")
            if road:
                num = a.get("house_number")
                name = f"{num} {road}" if num else road
        out = name or None
    except Exception as e:  # noqa: BLE001
        logging.error(f"Place lookup failed: {e}")
    if out:
        if len(place_cache) > 500:
            place_cache.clear()
        place_cache[key] = out
    return out

def idle_track(label, lat, lon):
    """Note where `label` is. Returns the idle spot dict; its "since" restarts when they leave the circle."""
    now = time.time()
    spot = idle.get(label)
    if spot is None or dist(lat, lon, spot["lat"], spot["lon"]) > IDLE_RADIUS:
        spot = idle[label] = {"lat": lat, "lon": lon, "since": now, "next": 0.0}
    return spot

async def resolve(s, eid, home_state, label=None):
    d = await state(s, eid)
    if not d:
        return "unknown", False
    st, at = d["state"], d["attributes"]

    # Case-insensitive on both sides: Home / HOME / home all match
    if home_state and st.strip().lower() == home_state.lower():
        idle.pop(label, None)
        return "Home", True

    lat, lon = at.get("latitude"), at.get("longitude")
    if lat is not None and lon is not None:
        if not home_state:
            z = await state(s, "zone.home")
            if z:
                za = z["attributes"]
                if dist(lat, lon, za["latitude"], za["longitude"]) <= za.get("radius", 100):
                    idle.pop(label, None)
                    return "Home", True
        if st.lower() in ("home", "not_home"):
            if IDLE_SECONDS and label:
                spot = idle_track(label, lat, lon)
                now = time.time()
                if now - spot["since"] >= IDLE_SECONDS and now >= spot["next"]:
                    place = await place_name(s, spot["lat"], spot["lon"])
                    if place:
                        if spot.get("place") != place:
                            spot["place"] = place
                            logging.info(f"{label} has been at one spot for {int((now - spot['since']) / 60)} min: {place}")
                        return place, False
                    spot["next"] = now + IDLE_RETRY
                elif spot.get("place") and now - spot["since"] >= IDLE_SECONDS:
                    return spot["place"], False
            return await city_state(s, lat, lon), False
        idle.pop(label, None)
        return st, False

    idle.pop(label, None)
    if not home_state and st.lower() == "home":
        return "Home", True
    if st.lower() == "not_home":
        return "Away", False
    return st, False

_zone_cache = {"at": 0.0, "by_name": {}}

async def zone_id_for(s, text):
    """The zone entity whose name (or id) is `text`, or None. Zones are looked up at most every 30 s."""
    now = time.time()
    if now - _zone_cache["at"] > 30:
        by = {}
        try:
            async with s.get(f"{API}/states", headers=H) as r:
                for st in (await r.json() if r.status == 200 else []):
                    eid = st.get("entity_id", "")
                    if eid.startswith("zone."):
                        by[eid.split(".", 1)[1]] = eid
                        by[str((st.get("attributes") or {}).get("friendly_name") or "").strip().lower()] = eid
        except Exception as e:  # noqa: BLE001
            logging.error(f"Zone lookup failed: {e}")
        by.pop("", None)
        _zone_cache.update(at=now, by_name=by)
    t = str(text or "").strip().lower()
    return _zone_cache["by_name"].get(t) or _zone_cache["by_name"].get(re.sub(r"[^a-z0-9]+", "_", t).strip("_"))

async def add_guests(s, attrs):
    """Put the names typed in the guest text helper on the sensor, as being at the house.
    Returns how many more people that makes."""
    eid = household.load()["guest_entity"]
    if not eid:
        return 0
    d = await state(s, eid)
    added = 0
    for name in household.guest_names((d or {}).get("state")):
        if attrs.get(name) not in household.home_values():
            added += 1
            attrs[name] = household.label_for(household.is_member(None, name))
    return added

async def update(s):
    global ENT
    ENT = refresh_entities_map()
    attrs, count = {}, 0
    for label, (eid, home_state) in ENT.items():
        val, home = await resolve(s, eid, home_state, label)
        if home:
            val = household.label_for(household.is_member(eid, label))
        elif (g := guess.pick(eid, val, datetime.now())):
            # "work", "home", "school"... come from the person's places in Personalized Info when it has them
            val = personal.resolve(eid, label, g, household.is_member(eid, label)) or g
            logging.debug(f"{label}: guessed {g!r} from the time of day, shown as {val!r}")
        elif household.load()["places"] and isinstance(val, str):
            zid = await zone_id_for(s, val)
            if zid:
                val = household.place_label(zid, val, household.is_member(eid, label))
        attrs[label] = val
        count += home

    count += await add_guests(s, attrs)

    if opts.get("log_location_updates", True):
        logging.info(f"Updated {entity_id()} states: {attrs} (Home Count: {count})")
    else:
        logging.debug(f"Updated {entity_id()} state silently: {attrs}")

    await publish(s, count, attrs)

# ---------------- Sensors -> device_tracker conversion ----------------
async def convert_one(s, row):
    """Home = your house coordinates. Anything else = away (not_home).
    Returns None when the source is unavailable, so a restart never flips someone to away."""
    src = (row.get("entity_id") or "").strip().lower()
    d = await state(s, src)
    if not d:
        return None
    raw = str(d.get("state", "")).strip()
    if raw.lower() in ("", "unknown", "unavailable"):
        return None

    homes = [x.strip().lower() for x in (row.get("home_state") or "home").split(",") if x.strip()]
    homes += [x.lower() for x in household.home_values()]
    attrs = {"source_sensor": src, "reported_state": raw}

    if raw.lower() in homes:
        z = await state(s, "zone.home")
        if z:
            za = z["attributes"]
            attrs["latitude"] = za["latitude"]
            attrs["longitude"] = za["longitude"]
            attrs["gps_accuracy"] = 0
        return {"state": "home", "attrs": attrs}

    # Away: explicitly blank the coordinates so no old "home" position can linger on the map
    attrs["latitude"] = None
    attrs["longitude"] = None
    attrs["gps_accuracy"] = 0
    return {"state": "not_home", "attrs": attrs}

async def publish_tracker_rest(s, row, lastrow):
    attrs = dict(lastrow["attrs"])
    attrs["friendly_name"] = row["label"]
    attrs["source_type"] = "gps"
    await s.post(f"{API}/states/{row['tracker_id']}", headers=H,
                 json={"state": lastrow["state"], "attributes": attrs})

async def update_trackers(s):
    global CONV
    CONV = load_trackers()
    for row in CONV:
        try:
            res = await convert_one(s, row)
        except Exception as e:
            logging.error(f"Tracker '{row.get('label')}' failed: {e}")
            continue
        if res is None:
            continue
        conv_last[row["id"]] = res
        logging.info(f"{row['tracker_id']} -> {res['state']} (source: {row['entity_id']})")
        if mq is None:
            await publish_tracker_rest(s, row, res)
    if mq is not None and mq_ready:
        conv_publish_all()

async def remove_tracker(s, row):
    conv_last.pop(row["id"], None)
    st, at, cfg = conv_topics(row)
    if mq is not None:
        for t in (cfg, st, at):
            mq.publish(t, "", qos=1, retain=True)  # empty retained payload deletes the entity
    else:
        try:
            await s.delete(f"{API}/states/{row['tracker_id']}", headers=H)
        except Exception as e:
            logging.error(f"Could not remove {row['tracker_id']}: {e}")

async def safe_update(s):
    try:
        await update(s)
    except Exception as e:
        logging.error(f"Update failed: {e}")

async def safe_update_trackers(s):
    try:
        await update_trackers(s)
    except Exception as e:
        logging.error(f"Tracker update failed: {e}")

async def safe_update_all(s):
    await safe_update(s)
    await safe_update_trackers(s)
    await maybe_sync_entity(s)

async def idle_watch(s):
    """A phone that sits still sends no updates, so nothing would trigger the lookup. Check every 30 s
    for anyone who has just passed the idle time and refresh the sensor for them."""
    while True:
        await asyncio.sleep(30)
        if not IDLE_SECONDS:
            return
        now = time.time()
        for spot in list(idle.values()):
            if now - spot["since"] >= IDLE_SECONDS and now >= spot["next"] and not spot.get("place"):
                await safe_update(s)
                break

async def guess_watch(s):
    """A guessed place starts and stops on the clock, not on a location change, so check every minute."""
    last = guess.signature(datetime.now())
    while True:
        await asyncio.sleep(60)
        now = guess.signature(datetime.now())
        if now != last:
            last = now
            await safe_update(s)

async def backstop(s):
    while True:
        await asyncio.sleep(1800)
        await safe_update_all(s)

async def listen(s):
    async with s.ws_connect(WS) as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": TOKEN})
        await ws.receive_json()
        await ws.send_json({"id": 1, "type": "subscribe_events", "event_type": "state_changed"})
        await ws.send_json({"id": 2, "type": "subscribe_events", "event_type": "homeassistant_started"})
        await safe_update_all(s)

        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            d = msg.json()
            if d.get("type") != "event":
                continue
            ev = d["event"]
            if ev.get("event_type") == "homeassistant_started":
                await safe_update_all(s)
                continue
            eid = ev["data"].get("entity_id")
            watched = {e for e, _ in ENT.values()}
            sources = {(r.get("entity_id") or "").strip().lower() for r in CONV}
            if eid in watched or (eid and eid == household.load()["guest_entity"]):
                await safe_update(s)
            if eid in sources:
                await safe_update_trackers(s)

# ---------------- Dashboard card generator ----------------
CARD_SEED = {}  # e.g. {"alex": ("household", "person.alex")}
CARD_GROUPS = ("household", "friends", "hidden")
GUEST_BOX_NAME = "Who else is here"

def card_key(label):
    return label.strip().lower().replace(" ", "_")

def load_card():
    data = {}
    if os.path.exists(CARD_PATH):
        try:
            with open(CARD_PATH, "r") as f:
                data = json.load(f)
        except Exception:
            data = {}
    saved = data.get("rows", {})
    rows = []
    for d in load_devices():
        label = (d.get("label") or "").strip()
        if not label:
            continue
        key = card_key(label)
        r = saved.get(key)
        if r is None:
            grp, ent = CARD_SEED.get(key, ("friends", "person." + key))
            r = {"group": grp, "entity": ent, "picture": ""}
        grp = r.get("group", "friends")
        if grp != "hidden" and household.enabled():
            grp = "household" if household.is_member(d.get("entity_id"), label) else "friends"
        rows.append({
            "key": key,
            "label": label,
            "group": grp if grp in CARD_GROUPS else "friends",
            "entity": (r.get("entity") or "").strip(),
            "picture": (r.get("picture") or "").strip(),
        })
    try:
        cols = int(data.get("columns", 4))
    except Exception:
        cols = 4
    return {
        "household_title": data.get("household_title") or "Household Locations",
        "friends_title": data.get("friends_title") or "Friends Locations",
        "columns": max(1, min(8, cols)),
        "separator": bool(data.get("separator", True)),
        "rows": rows,
        "dash": clean_dash(data.get("dash")),
    }

DASH_DEFAULT = {"auto": False, "target": "", "path": [], "place": "inside"}
OLD_VIEW = "location-hub"       # 3.8.0 made a view and a dashboard with this path; they are cleaned up once
MARK = "location_hub_managed"   # set on the one card the add-on manages, so it is found again wherever you move it

def clean_path(p):
    """A place in the dashboard as [view, "cards", i, "cards", j ...]; numbers and the words cards or sections only."""
    if not isinstance(p, list) or len(p) > 14:
        return []
    out = []
    for k in p:
        if isinstance(k, bool) or not (isinstance(k, int) and k >= 0 or k in ("cards", "sections")):
            return []
        out.append(k)
    return out

def clean_dash(d):
    d = d if isinstance(d, dict) else {}
    out = dict(DASH_DEFAULT)
    out["auto"] = bool(d.get("auto", False))
    t = str(d.get("target") or "").strip()[:80]
    out["target"] = t if re.fullmatch(r"[a-z0-9_-]*", t) else ""
    out["path"] = clean_path(d.get("path"))
    out["place"] = "replace" if d.get("place") == "replace" else "inside"
    return out

def save_card(card):
    out = {
        "household_title": card.get("household_title", ""),
        "friends_title": card.get("friends_title", ""),
        "columns": card.get("columns", 4),
        "separator": bool(card.get("separator", True)),
        "rows": {r["key"]: {"group": r["group"], "entity": r["entity"], "picture": r["picture"]}
                 for r in card.get("rows", [])},
        "dash": clean_dash(card.get("dash")),
    }
    with open(CARD_PATH, "w") as f:
        json.dump(out, f, indent=2)

def _yq(s):
    # YAML single-quoted string: a single quote is written as two
    return "'" + str(s).replace("'", "''") + "'"

def home_test(sensor, key):
    """Template test: is this person at the house, whatever word is used for it."""
    values = household.home_values()
    if len(values) == 1:
        return "is_state_attr('" + sensor + "','" + key + "','" + values[0] + "')"
    return "state_attr('" + sensor + "','" + key + "') in [" + ",".join("'" + v + "'" for v in values) + "]"

def card_tile(row, sensor):
    key, ent = row["key"], row["entity"]
    toggle = ent.startswith("input_boolean.")
    sec = "{{ state_attr('" + sensor + "','" + key + "') }}"
    home_if = home_test(sensor, key)
    if row["picture"]:
        pic = _yq(row["picture"])
    elif ent.startswith("person."):
        pic = _yq("{{ state_attr('" + ent + "','entity_picture') }}")
    else:
        pic = "/local/person/" + key + ".png"
    lines = [
        "- type: custom:mushroom-template-card",
        "  primary: " + _yq(row["label"]),
        "  secondary: " + _yq(sec),
    ]
    if ent:
        lines.append("  entity: " + ent)
    lines += [
        "  picture: " + pic,
        "  badge_icon: >-",
        "    {{ 'mdi:home' if " + home_if + " else 'mdi:home-off' }}",
        "  badge_color: >-",
        "    {{ 'green' if " + home_if + " else 'red' }}",
    ]
    if toggle:
        lines += ["  tap_action:", "    action: toggle",
                  "  icon_tap_action:", "    action: toggle"]
    else:
        lines += ["  tap_action:", "    action: none",
                  "  hold_action:", "    action: none",
                  "  double_tap_action:", "    action: none"]
    return lines

def build_card_yaml(card=None):
    card = card or load_card()
    sensor = entity_id()

    def grid(title, rows):
        out = ["- type: grid", "  title: " + _yq(title), "  columns: " + str(card["columns"]),
               "  square: false", "  cards:"]
        for r in rows:
            out += ["    " + ln for ln in card_tile(r, sensor)]
        return out

    grids = []
    for grp, title in (("household", card["household_title"]), ("friends", card["friends_title"])):
        rows = [r for r in card["rows"] if r["group"] == grp]
        if rows:
            grids += ["      " + ln for ln in grid(title, rows)]
    if not grids:
        return "# No people in the card yet. Add devices above and save."

    out = ["type: vertical-stack", "cards:"]
    if card["separator"]:
        out += ["  - type: custom:bubble-card", "    card_type: separator",
                "    sub_button:", "      main: []", "      bottom: []"]
    out += ["  - type: vertical-stack", "    cards:"] + grids
    guests = household.load()["guest_entity"]
    if guests:
        out += ["  - type: entities", "    entities:", "      - entity: " + guests,
                "        name: " + _yq(GUEST_BOX_NAME)]
    return "\n".join(out) + "\n"

# ---------------- Dashboard card, kept up to date in Home Assistant ----------------
# The same card as the YAML above, as data, put into a card you choose (a pop-up's stack, a grid, a view) and then
# found again by a marker, wherever you move it. Nothing else in the dashboard is touched.
card_sync = {"ok": None, "msg": "", "t": 0.0, "hash": "", "missing": [], "url": "", "changed": False}

def tile_object(row, sensor):
    key, ent = row["key"], row["entity"]
    toggle = ent.startswith("input_boolean.")
    home_if = home_test(sensor, key)
    if row["picture"]:
        pic = row["picture"]
    elif ent.startswith("person."):
        pic = "{{ state_attr('" + ent + "','entity_picture') }}"
    else:
        pic = "/local/person/" + key + ".png"
    t = {"type": "custom:mushroom-template-card", "primary": row["label"],
         "secondary": "{{ state_attr('" + sensor + "','" + key + "') }}"}
    if ent:
        t["entity"] = ent
    t["picture"] = pic
    t["badge_icon"] = "{{ 'mdi:home' if " + home_if + " else 'mdi:home-off' }}"
    t["badge_color"] = "{{ 'green' if " + home_if + " else 'red' }}"
    if toggle:
        t["tap_action"] = {"action": "toggle"}
        t["icon_tap_action"] = {"action": "toggle"}
    else:
        t["tap_action"] = {"action": "none"}
        t["hold_action"] = {"action": "none"}
        t["double_tap_action"] = {"action": "none"}
    return t

def card_object(card=None):
    """The dashboard card as data (None when nobody is on it). Matches build_card_yaml."""
    card = card or load_card()
    sensor = entity_id()
    grids = []
    for grp, title in (("household", card["household_title"]), ("friends", card["friends_title"])):
        rows = [r for r in card["rows"] if r["group"] == grp]
        if rows:
            grids.append({"type": "grid", "title": title, "columns": card["columns"], "square": False,
                          "cards": [tile_object(r, sensor) for r in rows]})
    if not grids:
        return None
    cards = []
    if card["separator"]:
        cards.append({"type": "custom:bubble-card", "card_type": "separator", "sub_button": {"main": [], "bottom": []}})
    cards.append({"type": "vertical-stack", "cards": grids})
    guests = household.load()["guest_entity"]
    if guests:
        cards.append({"type": "entities", "entities": [{"entity": guests, "name": GUEST_BOX_NAME}]})
    return {"type": "vertical-stack", "cards": cards}

async def with_ws(s, fn):
    """Run fn(call) on one authenticated Home Assistant websocket. call(payload) returns the result or raises."""
    async with s.ws_connect(WS, max_msg_size=0, timeout=20) as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": TOKEN})
        if (await ws.receive_json()).get("type") != "auth_ok":
            raise RuntimeError("Home Assistant refused the connection")
        n = [0]
        async def call(payload):
            n[0] += 1
            r = await _ws_call(ws, n[0], payload)
            if not r.get("success"):
                e = r.get("error") or {}
                raise RuntimeError(f"{e.get('code') or 'error'}: {e.get('message') or 'Home Assistant said no'}")
            return r.get("result")
        return await fn(call)

def card_sync_public():
    return {k: card_sync[k] for k in ("ok", "msg", "t", "missing", "url", "changed")}

def _kids(node):
    """The lists of cards, sections or views directly inside a dashboard node."""
    for k in ("views", "sections", "cards"):
        if isinstance(node, dict) and isinstance(node.get(k), list):
            yield node[k]

def find_managed(cfg):
    """(list, index) of the card this add-on manages, wherever it sits in the dashboard."""
    stack = [cfg]
    while stack:
        node = stack.pop()
        for lst in _kids(node):
            for i, c in enumerate(lst):
                if isinstance(c, dict):
                    if c.get(MARK):
                        return lst, i
                    stack.append(c)
    return None

def looks_like_ours(node, sensor):
    """A copy of this card pasted in by hand: exactly the shape we generate, showing our sensor, nothing else."""
    def stack(n):
        return isinstance(n, dict) and n.get("type") == "vertical-stack" and isinstance(n.get("cards"), list) \
            and set(n) <= {"type", "cards"}
    def tile(c):
        return isinstance(c, dict) and c.get("type") == "custom:mushroom-template-card" \
            and "state_attr('" + sensor + "'," in str(c.get("secondary"))
    def grid(g):
        return isinstance(g, dict) and g.get("type") == "grid" and bool(g.get("cards")) and all(map(tile, g["cards"]))
    if not stack(node):
        return False
    cards = list(node["cards"])
    if cards and isinstance(cards[0], dict) and cards[0].get("card_type") == "separator":
        cards = cards[1:]
    guests = household.load()["guest_entity"]
    if guests and len(cards) == 2 and isinstance(cards[1], dict) and cards[1].get("type") == "entities":
        rows = cards[1].get("entities") or []
        if [r.get("entity") if isinstance(r, dict) else r for r in rows] == [guests]:
            cards = cards[:1]
    return len(cards) == 1 and stack(cards[0]) and bool(cards[0]["cards"]) and all(map(grid, cards[0]["cards"]))

def update_copies(node, obj, sensor):
    """Bring every copy of the card under this node up to date. Returns (copies found, copies changed)."""
    found = changed = 0
    if isinstance(node, list):
        slots = list(enumerate(node))
    elif isinstance(node, dict):
        slots = [(k, node[k]) for k in ("views", "sections", "cards", "card") if k in node]
    else:
        return 0, 0
    for key, child in slots:
        if isinstance(child, dict) and (child.get(MARK) or looks_like_ours(child, sensor)):
            found += 1
            if child != obj:
                node[key] = json.loads(json.dumps(obj))
                changed += 1
        else:
            f, c = update_copies(child, obj, sensor)
            found, changed = found + f, changed + c
    return found, changed

def resolve_path(cfg, path):
    o = cfg.get("views")
    for k in path:
        try:
            o = o[k]
        except (KeyError, IndexError, TypeError):
            return None
    return o

def card_targets(cfg):
    """Every place a card could go: views, sections, and every card, with a readable name. 'inside' = it can hold cards."""
    out = []

    def label_of(c):
        t = str(c.get("type") or "?")
        if t == "custom:bubble-card":
            return "Bubble " + str(c.get("card_type") or "card") + (" " + c["hash"] if c.get("hash") else "") + (" · " + str(c["name"]) if c.get("name") else "")
        title = c.get("title") or c.get("name") or c.get("entity") or ""
        return t.replace("custom:", "") + (" · " + str(title) if title else "")

    def visit(cards, path, depth):
        for i, c in enumerate(cards or []):
            if not isinstance(c, dict):
                continue
            pth = path + [i]
            kids = c.get("cards") if isinstance(c.get("cards"), list) else None
            pop = next((k for k in (kids or []) if isinstance(k, dict) and k.get("type") == "custom:bubble-card"
                        and k.get("card_type") == "pop-up"), None)
            lab = ("Pop-up " + str(pop.get("hash") or "") + " (the stack it is in)") if pop else label_of(c)
            out.append({"path": pth, "label": " " * depth + lab, "inside": kids is not None, "ours": bool(c.get(MARK)), "popup": bool(pop)})
            if kids is not None:
                visit(kids, pth + ["cards"], depth + 1)

    for vi, v in enumerate(cfg.get("views") or []):
        if not isinstance(v, dict):
            continue
        title = v.get("title") or v.get("path") or str(vi + 1)
        if isinstance(v.get("sections"), list):
            for si, sec in enumerate(v["sections"]):
                out.append({"path": [vi, "sections", si], "label": f"View {title}, section {si + 1}", "inside": True, "ours": False})
                visit((sec or {}).get("cards"), [vi, "sections", si, "cards"], 1)
        else:
            out.append({"path": [vi], "label": f"View {title}", "inside": True, "ours": False})
            visit(v.get("cards"), [vi, "cards"], 1)
    return out

async def sync_card(s, force=False):
    card = load_card()
    d = card["dash"]
    if not d["auto"]:
        return card_sync_public()
    obj = card_object(card)
    if obj is None:
        card_sync.update(ok=False, msg="Nobody is on the card yet, so there is nothing to put on a dashboard.", t=time.time(), changed=False)
        return card_sync_public()
    obj[MARK] = True
    h = hashlib.sha1(json.dumps([obj, d, entity_id()], sort_keys=True).encode()).hexdigest()
    if not force and h == card_sync["hash"] and time.time() - card_sync["t"] < 1800:
        return card_sync_public()
    out = {}

    async def read(call, url):
        msg = {"type": "lovelace/config", "force": True}
        if url:
            msg["url_path"] = url
        try:
            return dict(await call(msg) or {})
        except RuntimeError as e:
            if "config_not_found" in str(e):   # an automatic dashboard: saving would replace everything it shows
                raise RuntimeError("That dashboard is still automatic. Open it, tap the pencil, then the three dots and Take control, then try again.")
            raise

    async def write(call, url, cfg):
        msg = {"type": "lovelace/config/save", "config": cfg}
        if url:
            msg["url_path"] = url
        await call(msg)

    async def place(call, url):
        """No copy on the chosen dashboard yet: put one where the user picked."""
        now = await read(call, url)
        if d["place"] == "replace":
            parent = resolve_path(now, d["path"][:-1]) if len(d["path"]) > 1 else now.get("views")
            idx = d["path"][-1]
            if not isinstance(parent, list) or not isinstance(idx, int) or idx >= len(parent):
                raise RuntimeError("The card you picked is not there any more. Pick it again.")
            parent[idx] = obj
        else:
            box = resolve_path(now, d["path"])
            if not isinstance(box, dict):
                raise RuntimeError("The place you picked is not there any more. Pick it again.")
            box.setdefault("cards", [])
            if not isinstance(box["cards"], list):
                raise RuntimeError("That place cannot hold cards. Pick a stack, a pop-up or a view.")
            box["cards"].append(obj)
        await write(call, url, now)

    async def work(call):
        url = d["target"] or None
        boards = await call({"type": "lovelace/dashboards/list"}) or []
        urls = [None] + [b["url_path"] for b in boards
                         if b.get("mode") == "storage" and b.get("url_path") and b["url_path"] != OLD_VIEW]
        total, on_target, failed = 0, 0, []
        out["changed"] = False
        for u in urls:
            try:
                cfg = await read(call, u)
            except RuntimeError:
                continue   # automatic dashboards cannot be edited, and hold no card of ours
            found, changed = update_copies(cfg, obj, entity_id())
            total += found
            if u == url:
                on_target = found
            if changed:
                try:
                    await write(call, u, cfg)
                    out["changed"] = True
                except RuntimeError as e:
                    failed.append(f"{u or 'Overview'}: {e}")
        if not on_target:
            if d["path"]:
                await place(call, url)
                out["changed"] = True
            elif not total:
                raise RuntimeError("No copy of the card was found. Pick where the card should go first.")
        if failed:
            raise RuntimeError("Could not update " + "; ".join(failed))
        out["url"] = "/" + (url or "lovelace")
        try:
            res = await call({"type": "lovelace/resources"}) or []
        except RuntimeError:
            res = []
        names = " ".join(str(r.get("url") or "") for r in res).lower()
        out["missing"] = [n for n, need in (("Mushroom", "mushroom"), ("Bubble Card", "bubble-card"))
                          if (need != "bubble-card" or card["separator"]) and need not in names]
        if not card_sync.get("cleaned"):
            await clean_old_view(call, url)
            card_sync["cleaned"] = True

    try:
        await with_ws(s, work)
        card_sync.update(ok=True, msg="", t=time.time(), hash=h, **out)
        if out.get("changed"):
            logging.info("Dashboard card updated in Home Assistant (%s)", out.get("url"))
    except Exception as e:  # noqa: BLE001
        card_sync.update(ok=False, msg=str(e) or type(e).__name__, t=time.time(), changed=False)
        logging.warning("Could not update the dashboard card: %s", card_sync["msg"])
    return card_sync_public()

async def clean_old_view(call, url):
    """3.8.0 made a whole dashboard (or one view) for the card. Remove what it made, once, now that the card lives in a card."""
    try:
        boards = await call({"type": "lovelace/dashboards/list"}) or []
        mine = next((b for b in boards if b.get("url_path") == OLD_VIEW), None)
        if mine and (url or "") != OLD_VIEW:
            cfg = dict(await call({"type": "lovelace/config", "force": True, "url_path": OLD_VIEW}) or {})
            views = cfg.get("views") or []
            if all(v.get("path") == OLD_VIEW for v in views):   # nothing of yours in it
                await call({"type": "lovelace/dashboards/delete", "dashboard_id": mine["id"]})
                logging.info("Removed the old Location Hub dashboard made by 3.8.0")
        cfg = dict(await call({"type": "lovelace/config", "force": True, **({"url_path": url} if url else {})}) or {})
        views = cfg.get("views") or []
        keep = [v for v in views if not (v.get("path") == OLD_VIEW and not find_managed({"views": [v]}))]
        if len(keep) != len(views):
            cfg["views"] = keep
            await call({"type": "lovelace/config/save", "config": cfg, **({"url_path": url} if url else {})})
            logging.info("Removed the old Location Hub view made by 3.8.0")
    except RuntimeError:
        pass   # nothing to clean, or it is not ours to touch

async def sync_card_safe(s, force=False):
    try:
        return await asyncio.wait_for(sync_card(s, force), 25)
    except Exception as e:  # noqa: BLE001
        card_sync.update(ok=False, msg=str(e) or type(e).__name__, t=time.time())
        return card_sync_public()

async def card_sync_loop(s):
    await asyncio.sleep(20)   # let Home Assistant finish starting
    while True:
        await sync_card_safe(s)
        await asyncio.sleep(120)

async def handle_card_sync(request):
    return web.json_response(await sync_card_safe(request.app["session"], force=True))

async def handle_card_dashboards(request):
    """Dashboards a card can go into (storage mode only: that is all Home Assistant lets an add-on edit)."""
    async def work(call):
        return await call({"type": "lovelace/dashboards/list"}) or []
    try:
        boards = await with_ws(request.app["session"], work)
    except Exception as e:  # noqa: BLE001
        return web.json_response({"error": str(e)}, status=502)
    out = [{"url": "", "title": "Overview (default)"}]
    for b in boards:
        if b.get("mode") == "storage" and b.get("url_path") and b.get("url_path") != OLD_VIEW:
            out.append({"url": b["url_path"], "title": b.get("title") or b["url_path"]})
    return web.json_response(out)

async def handle_card_targets(request):
    """Where in the chosen dashboard the card can go."""
    url = request.query.get("dashboard", "").strip()
    if not re.fullmatch(r"[a-z0-9_-]*", url):
        return web.json_response({"error": "bad dashboard"}, status=400)
    async def work(call):
        msg = {"type": "lovelace/config", "force": True}
        if url:
            msg["url_path"] = url
        return await call(msg)
    try:
        cfg = await with_ws(request.app["session"], work)
    except Exception as e:  # noqa: BLE001
        text = str(e)
        if "config_not_found" in text:
            text = "That dashboard is still automatic. Open it, tap the pencil, then the three dots and Take control, then try again."
        return web.json_response({"error": text}, status=502)
    return web.json_response(card_targets(dict(cfg or {})))

# ---------------- Clickable switches ----------------
TOGGLE_DOMAINS = ("input_boolean", "switch")

def switch_list():
    """Entities the Switches section may show and toggle: dashboard card people whose tap
    entity is an input_boolean/switch, plus device tracker rows with Toggle ticked."""
    items, seen = [], set()

    def add(label, eid):
        eid = (eid or "").strip().lower()
        if eid.split(".")[0] not in TOGGLE_DOMAINS or eid in seen:
            return
        seen.add(eid)
        items.append({"label": label, "entity_id": eid})

    for r in load_card()["rows"]:
        if r["group"] != "hidden":
            add(r["label"], r["entity"])
    for r in load_trackers():
        if r.get("toggle"):
            add(r.get("label", ""), r.get("entity_id"))
    return items

async def handle_get_switches(request):
    s = request.app["session"]
    out = []
    for it in switch_list():
        d = await state(s, it["entity_id"])
        out.append({**it, "state": d["state"] if d else "unavailable"})
    return web.json_response(out)

async def handle_toggle(request):
    s = request.app["session"]
    data = await request.json()
    eid = (data.get("entity_id") or "").strip().lower()
    if eid not in {i["entity_id"] for i in switch_list()}:
        return web.json_response({"status": "not allowed"}, status=403)
    domain = eid.split(".")[0]
    async with s.post(f"{API}/services/{domain}/toggle", headers=H, json={"entity_id": eid}) as r:
        if r.status >= 400:
            logging.error(f"Toggle {eid} failed: HTTP {r.status}")
            return web.json_response({"status": "failed"}, status=502)
    logging.info(f"Toggled {eid} from Web UI")
    return web.json_response({"status": "ok"})

async def handle_get_devices(request):
    return web.json_response(load_devices())

async def handle_post_devices(request):
    global ENT
    data = await request.json()
    entities = data.get("entities", [])
    save_devices(entities)
    ENT = refresh_entities_map()
    logging.info("Updated device list via Web UI")
    await safe_update_all(request.app["session"])
    _spawn(sync_card_safe(request.app["session"]))   # a new or renamed person shows up on the dashboard card
    return web.json_response({"status": "ok"})

async def handle_get_household(request):
    return web.json_response(household.load())

async def handle_post_household(request):
    from . import travel  # imported late, like everywhere else: it reads its data files at import time
    household.save(await request.json())
    _zone_cache["at"] = 0.0
    logging.info("Updated household list via Web UI")
    await safe_update_all(request.app["session"])
    travel.refresh_names()
    _spawn(sync_card_safe(request.app["session"], force=True))
    return web.json_response({"status": "ok"})

async def handle_get_guess(request):
    return web.json_response(guess.load())

async def handle_get_guess_places(request):
    """For each device, the places Personalized Info has linked to that person (work, home, school...), so the
    Guessed places page can offer them."""
    out = {}
    for d in load_devices():
        eid = (d.get("entity_id") or "").strip().lower()
        if eid:
            out[eid] = personal.places_for(eid, d.get("label"))
    return web.json_response(out)

async def handle_post_guess(request):
    guess.save(await request.json())
    logging.info("Updated guessed locations via Web UI")
    await safe_update(request.app["session"])
    return web.json_response({"status": "ok"})

async def handle_get_zones(request):
    """Every zone, for the place names in the Household tab (the house itself is set above them)."""
    zones = []
    async with request.app["session"].get(f"{API}/states", headers=H) as r:
        for st in (await r.json() if r.status == 200 else []):
            eid = st.get("entity_id", "")
            if eid.startswith("zone.") and eid != "zone.home":
                zones.append({"id": eid, "name": (st.get("attributes") or {}).get("friendly_name") or eid})
    return web.json_response(sorted(zones, key=lambda z: z["name"].lower()))

async def handle_get_guests(request):
    eid = household.load()["guest_entity"]
    d = await state(request.app["session"], eid) if eid else None
    text = (d or {}).get("state", "")
    if text in ("unknown", "unavailable"):
        text = ""
    helpers = []
    async with request.app["session"].get(f"{API}/states", headers=H) as r:
        for st in (await r.json() if r.status == 200 else []):
            if st.get("entity_id", "").startswith("input_text."):
                helpers.append({"id": st["entity_id"],
                                "name": (st.get("attributes") or {}).get("friendly_name", st["entity_id"])})
    return web.json_response({"entity_id": eid, "text": text, "found": bool(d),
                              "helpers": sorted(helpers, key=lambda x: x["name"].lower())})

async def handle_post_guests(request):
    """Write the typed names into the text helper; the sensor then picks them up."""
    s = request.app["session"]
    eid = household.load()["guest_entity"]
    if not eid:
        return web.json_response({"error": "Pick a text helper first."}, status=400)
    text = str((await request.json()).get("text") or "").strip()
    async with s.post(f"{API}/services/input_text/set_value", headers=H,
                      json={"entity_id": eid, "value": text}) as r:
        if r.status >= 400:
            return web.json_response({"error": "Home Assistant refused that. The list may be longer than the helper allows."}, status=502)
    await safe_update(s)
    return web.json_response({"status": "ok"})

async def handle_get_trackers(request):
    return web.json_response(load_trackers())

async def handle_post_trackers(request):
    global CONV
    data = await request.json()
    incoming = data.get("trackers", [])
    old = {r["id"]: r for r in load_trackers()}
    old_tids = {r["tracker_id"] for r in old.values()}

    new, used = [], set()
    for r in incoming:
        label = (r.get("label") or "").strip()
        src = (r.get("entity_id") or "").strip()
        if not label or not src:
            continue
        rid = r.get("id") if r.get("id") in old else uuid.uuid4().hex[:8]
        if rid in old:
            tid = old[rid]["tracker_id"]  # fixed at creation, renaming never moves it
        else:
            base = "device_tracker." + slugify(label)
            tid, n = base, 2
            while tid in used or tid in old_tids:
                tid = f"{base}_{n}"
                n += 1
        used.add(tid)
        new.append({
            "id": rid,
            "label": label,
            "entity_id": src,
            "home_state": (r.get("home_state") or "").strip(),
            "toggle": bool(r.get("toggle")),
            "tracker_id": tid,
        })

    kept = {r["id"] for r in new}
    removed = [r for i, r in old.items() if i not in kept]
    save_trackers(new)
    CONV = new
    for r in removed:
        await remove_tracker(request.app["session"], r)
    logging.info(f"Updated sensor-to-tracker list via Web UI ({len(new)} active, {len(removed)} removed)")
    await safe_update_trackers(request.app["session"])
    return web.json_response({"status": "ok"})

async def handle_get_card(request):
    card = load_card()
    card["yaml"] = build_card_yaml(card)
    card["sync"] = card_sync_public()
    return web.json_response(card)

def clean_card(data):
    """The card settings from the web page, tidied up and ready to save."""
    rows = []
    for r in data.get("rows", []):
        key = (r.get("key") or "").strip()
        if not key:
            continue
        grp = r.get("group")
        rows.append({
            "key": key,
            "group": grp if grp in CARD_GROUPS else "friends",
            "entity": (r.get("entity") or "").strip(),
            "picture": (r.get("picture") or "").strip(),
        })
    try:
        cols = int(data.get("columns", 4))
    except Exception:
        cols = 4
    return {
        "household_title": (data.get("household_title") or "").strip(),
        "friends_title": (data.get("friends_title") or "").strip(),
        "columns": max(1, min(8, cols)),
        "separator": bool(data.get("separator", True)),
        "rows": rows,
        "dash": clean_dash(data.get("dash")),
    }

async def handle_post_card(request):
    save_card(clean_card(await request.json()))
    logging.info("Updated dashboard card settings via Web UI")
    sync = await sync_card_safe(request.app["session"], force=True)
    return web.json_response({"status": "ok", "sync": sync})

# ---------------- Card preview and picture picker ----------------
def merged_card(data):
    """The saved card with the page's unsaved edits laid over it, so the preview shows what you are doing."""
    base = load_card()
    edit = clean_card(data)
    by_key = {r["key"]: r for r in edit["rows"]}
    rows = []
    for r in base["rows"]:
        e = by_key.get(r["key"])
        rows.append(dict(r, **{k: e[k] for k in ("group", "entity", "picture")}) if e else r)
    return {
        "household_title": edit["household_title"] or base["household_title"],
        "friends_title": edit["friends_title"] or base["friends_title"],
        "columns": edit["columns"], "separator": edit["separator"], "rows": rows,
    }

async def handle_card_preview(request):
    """What the card would show right now: each tile's picture, place and home badge, plus the YAML."""
    s = request.app["session"]
    card = merged_card(await request.json())
    sensor = entity_id()
    attrs = {}
    try:
        st = await state(s, sensor)
        attrs = (st or {}).get("attributes") or {}
    except Exception:
        pass
    tiles = []
    for r in card["rows"]:
        pic, source = r["picture"], "chosen"
        if "{{" in pic:
            pic, source = "", "template"
        if not pic:
            ent = r["entity"]
            if ent.startswith("person."):
                try:
                    pic = ((await state(s, ent)) or {}).get("attributes", {}).get("entity_picture") or ""
                except Exception:
                    pic = ""
                source = "person" if pic else "none"
            else:
                pic, source = "/local/person/" + r["key"] + ".png", "default"
        loc = attrs.get(r["key"])
        tiles.append({"key": r["key"], "label": r["label"], "group": r["group"], "picture": pic, "source": source,
                      "secondary": "" if loc is None else str(loc), "home": loc in household.home_values(),
                      "toggle": r["entity"].startswith("input_boolean.")})
    return web.json_response({"tiles": tiles, "yaml": build_card_yaml(card), "sensor": sensor})

IMG_MAGIC = ((b"\xff\xd8\xff", "jpg"), (b"\x89PNG\r\n\x1a\n", "png"), (b"GIF8", "gif"))

def sniff_image(data):
    """File extension from the first bytes, or "" when it is not a picture we accept."""
    for magic, ext in IMG_MAGIC:
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return ""

def list_www_images(limit=300):
    """Pictures in Home Assistant's www folder, newest first, as /local/ links."""
    out = []
    base = os.path.realpath(WWW_DIR)
    if not os.path.isdir(base):
        return out
    for root, dirs, files in os.walk(base):
        depth = os.path.relpath(root, base).count(os.sep) + (0 if root == base else 1)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("community", "hacsfiles", "node_modules") and depth < 3]
        for f in files:
            if not f.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                continue
            full = os.path.join(root, f)
            try:
                st = os.stat(full)
            except OSError:
                continue
            if st.st_size > 15 * 1024 * 1024:
                continue
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            out.append((st.st_mtime, {"name": rel, "url": "/local/" + quote(rel)}))
    out.sort(key=lambda x: -x[0])
    return [o[1] for o in out[:limit]]

async def handle_card_pictures(request):
    """Everything the picture picker can offer: Home Assistant people with a picture, and images in www."""
    s = request.app["session"]
    people = []
    try:
        async with s.get(f"{API}/states", headers=H) as r:
            allst = await r.json() if r.status == 200 else []
        for st in allst:
            eid = st.get("entity_id", "")
            pic = (st.get("attributes") or {}).get("entity_picture")
            if eid.startswith("person.") and pic:
                people.append({"id": eid, "name": st["attributes"].get("friendly_name", eid), "url": pic})
    except Exception:
        pass
    people.sort(key=lambda x: x["name"].lower())
    loop = asyncio.get_running_loop()
    images = await loop.run_in_executor(None, list_www_images)
    return web.json_response({"people": people, "images": images, "www_ok": os.path.isdir(WWW_DIR)})

async def handle_card_upload(request):
    """Save a picture picked on the phone into www/location_hub and hand back its /local/ link."""
    try:
        reader = await request.multipart()
        field = await reader.next()
        while field is not None and field.name != "file":
            field = await reader.next()
        if field is None:
            return web.json_response({"error": "No picture came with the request."}, status=400)
        data = bytearray()
        while True:
            chunk = await field.read_chunk(256 * 1024)
            if not chunk:
                break
            data += chunk
            if len(data) > 8 * 1024 * 1024:
                return web.json_response({"error": "That picture is over 8 MB. Pick a smaller one."}, status=413)
    except Exception as e:
        return web.json_response({"error": "Could not read the upload: " + str(e)}, status=400)
    data = bytes(data)
    ext = sniff_image(data)
    if not ext:
        return web.json_response({"error": "Only JPG, PNG, WebP or GIF pictures work. (An iPhone HEIC photo needs to be sent as JPEG.)"}, status=400)
    key = re.sub(r"[^a-z0-9_]", "", (request.query.get("key") or "").lower())[:40] or "person"
    name = f"{key}-{hashlib.sha1(data).hexdigest()[:8]}.{ext}"
    folder = os.path.join(WWW_DIR, PIC_SUBDIR)
    fresh_www = not os.path.isdir(WWW_DIR)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
    except OSError as e:
        return web.json_response({"error": "The add-on can't write to Home Assistant's www folder (" + str(e) + "). Update the add-on so it can see your config folder."}, status=500)
    logging.info("Saved card picture %s", name)
    return web.json_response({"url": "/local/" + PIC_SUBDIR + "/" + name, "restart_needed": fresh_www})

async def handle_get_settings(request):
    ha_id = ""
    if mq is not None and mq_ready:
        s = request.app["session"]
        if SYNC_ENTITY_ID and SETTINGS.get("entity_synced_name") != SETTINGS["name"]:
            _sync["next"] = 0
            await maybe_sync_entity(s)              # try the pending rename now; records the error if refused
        else:
            await registry_sync_safe(s, None)       # just check Home Assistant, and adopt its real ID
        ha_id = entity_id() if not _sync["error"] else ""
    return web.json_response({
        "name": SETTINGS["name"],
        "entity_id": entity_id(),
        "ha_entity_id_checked": bool(ha_id),
        "sync_error": _sync["error"],
        "unique_id": UID,
        "mode": "MQTT (has unique ID)" if mq is not None else "REST (no unique ID)",
    })

async def handle_post_settings(request):
    data = await request.json()
    s = request.app["session"]
    name = (data.get("name") or "").strip()
    if name and name != SETTINGS["name"]:
        SETTINGS["name"] = name
        SETTINGS.pop("entity_synced_name", None)   # let the entity ID follow the new name (if enabled)
        save_settings(SETTINGS)
        logging.info(f"Sensor renamed to: {name}")
        if mq is not None and mq_ready:
            mq_publish_discovery()  # same unique ID, so HA just updates the name
        _sync["next"] = 0
    new_id = (data.get("entity_id") or "").strip().lower()
    if new_id:
        if not ENTITY_RE.match(new_id):
            return web.json_response({"error": "Entity ID must look like sensor.household_locations"}, status=400)
        ok, msg = await registry_sync_safe(s, new_id)   # no-op when Home Assistant already has it
        if not ok:
            return web.json_response({"error": f"Could not change the entity ID: {msg}"}, status=400)
        SETTINGS["entity_synced_name"] = SETTINGS["name"]   # your chosen ID stays; no automatic change back
        save_settings(SETTINGS)
    else:
        await maybe_sync_entity(s)
    await safe_update(s)
    return web.json_response({"status": "ok"})

def add_routes(app):
    r = app.router
    r.add_get('/api/hub/devices', handle_get_devices)
    r.add_post('/api/hub/devices', handle_post_devices)
    r.add_get('/api/hub/household', handle_get_household)
    r.add_post('/api/hub/household', handle_post_household)
    r.add_get('/api/hub/zones', handle_get_zones)
    r.add_get('/api/hub/guess', handle_get_guess)
    r.add_get('/api/hub/guess_places', handle_get_guess_places)
    r.add_post('/api/hub/guess', handle_post_guess)
    r.add_get('/api/hub/guests', handle_get_guests)
    r.add_post('/api/hub/guests', handle_post_guests)
    r.add_get('/api/hub/trackers', handle_get_trackers)
    r.add_post('/api/hub/trackers', handle_post_trackers)
    r.add_get('/api/hub/card', handle_get_card)
    r.add_post('/api/hub/card', handle_post_card)
    r.add_post('/api/hub/card/preview', handle_card_preview)
    r.add_post('/api/hub/card/sync', handle_card_sync)
    r.add_get('/api/hub/card/dashboards', handle_card_dashboards)
    r.add_get('/api/hub/card/targets', handle_card_targets)
    r.add_get('/api/hub/card/pictures', handle_card_pictures)
    r.add_post('/api/hub/card/upload', handle_card_upload)
    r.add_get('/api/hub/switches', handle_get_switches)
    r.add_post('/api/hub/toggle', handle_toggle)
    r.add_get('/api/hub/settings', handle_get_settings)
    r.add_post('/api/hub/settings', handle_post_settings)

_BG_TASKS: set = set()  # keep references so background tasks are not garbage-collected mid-run


def _spawn(coro):
    task = asyncio.create_task(coro)
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)
    return task


async def run_background(s):
    _spawn(backstop(s))
    _spawn(idle_watch(s))
    _spawn(guess_watch(s))
    _spawn(card_sync_loop(s))
    while True:
        try:
            await listen(s)
        except Exception as e:
            logging.error(f"Websocket error: {e}")
        logging.info("Disconnected, retrying in 10s...")
        await asyncio.sleep(10)
