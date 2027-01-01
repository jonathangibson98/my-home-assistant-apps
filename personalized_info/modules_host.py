"""Hosts the Work Hours and Release Tracker modules inside Personalized Info.

Both used to be their own add-ons. Their code now lives under /modules and runs as small helper processes
(bound to 127.0.0.1 only). This file:

  * writes each module's options.json from this add-on's Configuration tab,
  * starts and restarts the helper processes,
  * serves their web pages inside this add-on's own page under /work/ and /releases/,
  * passes Home Assistant's "backup" message (hassio.addon_stdin) on to both.

The helper processes publish the same MQTT unique IDs, topics and device names as the old add-ons, so Home Assistant
keeps the same entities (same entity IDs, history and dashboards).
"""
import asyncio, json, os, threading

from aiohttp import ClientSession, ClientTimeout, web

SHARE_DIR = "/data/module_share"   # the modules hand their data to the info sensor here
HOP = {"host", "connection", "keep-alive", "transfer-encoding", "content-length", "accept-encoding", "upgrade",
       "proxy-authenticate", "proxy-authorization", "te", "trailers", "x-pi-remote"}

# Shared options (also used by this add-on itself) are copied into each module when they are filled in.
SHARED = ("wallpaper", "ai_task_entity", "mqtt_host", "mqtt_port", "mqtt_username", "mqtt_password")

MODULES = {
    "work": {
        "slug": "work_hours", "label": "Work Hours", "dir": "/modules/work_hours", "entry": "main.py",
        "port": 8101, "data": "/data/work_hours",
        "env": {"WH_DATA_DIR": "{data}", "WH_HOST": "127.0.0.1", "WH_PORT": "{port}", "ADDON_BACKUP_SKIP_OPTIONS": "1"},
        # the module's own options, with the defaults it always had; this add-on calls them work_hours_<name>
        "defaults": {"save_folder": "/homeassistant/work_hours", "keep_days": 365, "check_seconds": 30, "grace_minutes": 10,
                     "min_minutes": 5, "separate_sensors": False, "backup_path": "/share/addon_backups/work_hours",
                     "backup_every": "daily", "backup_keep": 10},
    },
    "releases": {
        "slug": "release_tracker", "label": "Release Tracker", "dir": "/modules/release_tracker", "entry": "server.py",
        "port": 8102, "data": "/data/release_tracker",
        "env": {"RT_DATA_DIR": "{data}", "RT_HOST": "127.0.0.1", "RT_PORT": "{port}"},
        "defaults": {},
    },
}

TASKS = []            # keeps the background tasks alive
CHILD = {}            # key -> running process
_session = None


def _log(msg):
    print("[modules] " + msg, flush=True)


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


# ---------- options ----------
def build_options(key, opt, module_defaults=None):
    """options.json for a module. Order: the module's own defaults, then the old add-on's options if they were
    imported earlier, then anything on this add-on's Configuration tab that differs from the default."""
    m = MODULES[key]
    out = dict(m["defaults"])
    out.update(_read(os.path.join(m["data"], "options_imported.json"), {}))
    for name, default in m["defaults"].items():
        mine = opt.get("work_hours_" + name) if key == "work" else None
        if mine is not None and mine != default and mine != "":
            out[name] = mine
    custom_broker = bool(str(opt.get("mqtt_host") or "").strip())
    for name in SHARED:
        v = opt.get(name)
        if name in ("mqtt_port", "mqtt_username", "mqtt_password") and not custom_broker:
            v = None  # only meaningful together with a broker typed on this add-on's Configuration tab
        if v not in (None, ""):
            out[name] = v
        else:
            out.setdefault(name, 1883 if name == "mqtt_port" else "")
    return out


def prepare(key, opt):
    m = MODULES[key]
    os.makedirs(m["data"], exist_ok=True)
    _write(os.path.join(m["data"], "options.json"), build_options(key, opt))
    os.environ["PI_SHARE_DIR"] = SHARE_DIR
    os.environ["PI_NO_ENTITIES"] = "1" if opt.get("compact_sensor") else ""


# ---------- helper processes ----------
def _env(key):
    m = MODULES[key]
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    for k, v in m["env"].items():
        env[k] = v.format(data=m["data"], port=m["port"])
    return env


async def _keep_running(key):
    m = MODULES[key]
    while True:
        try:
            proc = await asyncio.create_subprocess_exec(
                "python3", "-u", m["entry"], cwd=m["dir"], env=_env(key), stdin=asyncio.subprocess.PIPE)
        except Exception as e:  # noqa: BLE001
            _log("%s could not start: %s" % (m["label"], e))
            await asyncio.sleep(30)
            continue
        CHILD[key] = proc
        _log("%s started" % m["label"])
        code = await proc.wait()
        _log("%s stopped (exit %s), restarting in 5 seconds" % (m["label"], code))
        await asyncio.sleep(5)


def _stdin_relay(loop):
    """hassio.addon_stdin writes "backup" to this add-on's stdin: tell both modules."""
    try:
        fd = 0
        if os.isatty(fd):
            return
    except OSError:
        return

    def run():
        tail = b""
        while True:
            try:
                chunk = os.read(0, 4096)
            except OSError:
                return
            if not chunk:
                return
            tail = (tail + chunk)[-64:]
            if b"backup" in tail.lower():
                tail = b""
                _log("Backup asked for by Home Assistant: passing it to Work Hours and Release Tracker")
                loop.call_soon_threadsafe(_send_backup)
    threading.Thread(target=run, daemon=True).start()


def _send_backup():
    for p in CHILD.values():
        try:
            if p.stdin and not p.stdin.is_closing():
                p.stdin.write(b"backup\n")
        except Exception as e:  # noqa: BLE001
            _log("could not pass the backup message on: %s" % e)


async def start(opt):
    """Call once from the add-on's startup."""
    global _session
    _session = ClientSession(timeout=ClientTimeout(total=60))
    for key in MODULES:
        prepare(key, opt)
        TASKS.append(asyncio.create_task(_keep_running(key)))
    _stdin_relay(asyncio.get_running_loop())


# ---------- web: pages and API for the modules ----------
async def proxy(request):
    key = request.match_info["mod"]
    m = MODULES.get(key)
    if not m:
        raise web.HTTPNotFound()
    tail = request.match_info.get("tail", "")
    url = "http://127.0.0.1:%d/%s" % (m["port"], tail)
    if request.query_string:
        url += "?" + request.query_string
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    headers["X-PI-Remote"] = request.remote or ""
    try:
        body = await request.read()
        async with _session.request(request.method, url, data=body or None, headers=headers, allow_redirects=False) as r:
            data = await r.read()
            out = {k: v for k, v in r.headers.items()
                   if k.lower() in ("content-type", "content-disposition", "cache-control", "etag", "last-modified")}
            return web.Response(status=r.status, body=data, headers=out)
    except Exception:  # noqa: BLE001 - still starting, or restarting
        return web.Response(status=503, text="%s is starting. Give it a few seconds and refresh." % m["label"],
                            content_type="text/plain")


async def slash(request):
    raise web.HTTPFound(request.match_info["mod"] + "/")


def add_routes(app):
    app.router.add_route("GET", "/{mod:work|releases}", slash)
    app.router.add_route("*", "/{mod:work|releases}/{tail:.*}", proxy)
