"""Bluetooth LED lights for the Local Hub: ELK-BLEDOM, LEDBLE, MELK and look-alike strips.

The add-on talks to the strip itself (BlueZ through bleak) and publishes it to Home Assistant as a light with MQTT
discovery, so the elkbledom integration is not needed. The command bytes are the ones the elkbledom and
elkbledom-fastlink integrations use (MIT licensed). Lights you add are saved in ble_lights.json."""
import asyncio
import json
import os
import re
import threading
import time

import tuya_model as M

SERVICE = "0000fff0-0000-1000-8000-00805f9b34fb"
WRITE = "0000fff3-0000-1000-8000-00805f9b34fb"
NAMES = ("ELK-BLEDOM", "ELK-BLEDDM", "ELK-BLE", "LEDBLE", "MELK", "ELK-BULB", "ELK-LAMPL")
IDLE_SECONDS = 300      # with "stay connected" off: let go of the strip after this long, so the phone app can use it again
KEEP_EVERY = 20         # with "stay connected" on (the default): look every this many seconds and reconnect if the strip dropped us
HEARD = ("Cannot hear the strip. The Bluetooth signal may be too weak (move the Home Assistant box or the strip closer, "
         "or use a USB Bluetooth adapter on an extension cable), or it is off, or still connected to the phone app.")
ATTEMPTS = 3
ADDRESS_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
DIM_MODES = ("color", "strip")

# Effect numbers the controller understands
EFFECTS = {"Jump: red, green, blue": 0x87, "Jump: all colors": 0x88, "Fade: red, green, blue": 0x89, "Fade: all colors": 0x8A}
for _i, _c in enumerate(("red", "green", "blue", "yellow", "cyan", "magenta", "white")):
    EFFECTS["Fade: " + _c] = 0x8B + _i
EFFECTS.update({"Fade: red and green": 0x92, "Fade: red and blue": 0x93, "Fade: green and blue": 0x94, "Blink: all colors": 0x95})
for _i, _c in enumerate(("red", "green", "blue", "yellow", "cyan", "magenta", "white")):
    EFFECTS["Blink: " + _c] = 0x96 + _i
STATIC = "Static"
# The effects shown in Home Assistant's dropdown unless you pick your own for a strip (all of them still work)
DEFAULT_EFFECTS = ["Fade: all colors", "Fade: red, green, blue", "Jump: all colors", "Jump: red, green, blue", "Blink: all colors", "Blink: white"]


# ---------- the bytes sent to the strip ----------
def c_power(on):
    return [0x7E, 0x00, 0x04, 0xF0, 0x00, 0x01, 0xFF, 0x00, 0xEF] if on else [0x7E, 0x00, 0x04, 0x00, 0x00, 0x00, 0xFF, 0x00, 0xEF]


def c_color(r, g, b):
    return [0x7E, 0x00, 0x05, 0x03, r, g, b, 0x00, 0xEF]


def c_brightness(percent):
    return [0x7E, 0x04, 0x01, percent, 0xFF, 0x00, 0xFF, 0x00, 0xEF]


def c_effect(number):
    return [0x7E, 0x00, 0x03, number, 0x03, 0x00, 0x00, 0x00, 0xEF]


def c_speed(speed):
    return [0x7E, 0x00, 0x02, speed, 0x03, 0x00, 0x00, 0x00, 0xEF]


def clamp(v, lo, hi):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except (TypeError, ValueError):
        return lo


def norm_address(text):
    t = re.sub(r"[^0-9A-Fa-f]", "", str(text or "")).upper()
    if len(t) != 12:
        return ""
    return ":".join(t[i:i + 2] for i in range(0, 12, 2))


def light_id(address):
    return "ble_" + address.replace(":", "").lower()


def is_strip(name, uuids=()):
    n = str(name or "").upper()
    return any(n.startswith(x) for x in NAMES) or SERVICE in [str(u).lower() for u in uuids or []]


# ---------- the real Bluetooth (bleak). Tests swap this for a fake ----------
class Link:
    def __init__(self, client):
        self.client = client

    @property
    def is_connected(self):
        return bool(self.client.is_connected)

    async def write(self, data):
        await self.client.write_gatt_char(WRITE, bytearray(data), response=False)

    async def close(self):
        try:
            await self.client.disconnect()
        except Exception:  # noqa: BLE001
            pass


class BleakBackend:
    def problem(self):
        try:
            import bleak  # noqa: F401
        except Exception as e:  # noqa: BLE001
            return "The Bluetooth library is missing from this add-on build (%s). Update the add-on." % e
        if not os.path.exists("/run/dbus/system_bus_socket"):
            return ("This add-on cannot reach the host's Bluetooth. Update to the latest version, restart it, "
                    "and make sure Home Assistant has a working Bluetooth adapter (Settings > System > Hardware).")
        return ""

    async def scan(self, seconds):
        from bleak import BleakScanner
        found = await BleakScanner.discover(timeout=seconds, return_adv=True)
        out = []
        for addr, (dev, adv) in found.items():
            out.append({"address": str(addr).upper(), "name": adv.local_name or dev.name or "", "rssi": adv.rssi,
                        "uuids": [str(u).lower() for u in adv.service_uuids or []]})
        return out

    async def open(self, address, on_lost):
        from bleak import BleakClient, BleakScanner
        last = None
        for _ in range(3):   # a weak strip is missed now and then: look again before giving up
            dev = await BleakScanner.find_device_by_address(address, timeout=10.0)
            if dev is None:
                last = LookupError(HEARD)
                continue
            client = BleakClient(dev, disconnected_callback=lambda _c: on_lost(), timeout=20.0)
            try:
                await client.connect()
                return Link(client)
            except Exception as e:  # noqa: BLE001
                last = e
                await asyncio.sleep(1.0)
        raise last


# ---------- the lights ----------
class Lights:
    def __init__(self, path, publish, log, base="tuya_local", backend=None):
        self.path, self.publish, self.log, self.base = path, publish, log, base
        self.backend = backend or BleakBackend()
        self.lock = threading.RLock()
        self.loop = None
        self.live = {}      # light id -> {on, brightness, rgb, effect, state, error}
        self.links = {}     # light id -> Link
        self.locks = {}     # light id -> asyncio.Lock
        self.idle = {}      # light id -> timer handle
        self.keepers = {}   # light id -> the task that keeps the strip connected
        self.scan_info = {"running": False, "ts": 0, "found": [], "error": ""}
        self.problem = ""

    # ---- saved lights
    def load(self):
        try:
            with open(self.path) as f:
                return [x for x in json.load(f) if isinstance(x, dict) and x.get("id")]
        except (OSError, ValueError, TypeError):
            return []

    def write(self, items):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".new"
        with open(tmp, "w") as f:
            json.dump(items, f, indent=1)
        os.replace(tmp, self.path)

    def get(self, lid):
        return next((x for x in self.load() if x["id"] == lid), None)

    def update(self, lid, **kw):
        with self.lock:
            items = self.load()
            for x in items:
                if x["id"] == lid:
                    x.update(kw)
                    self.write(items)
                    return x
        return None

    def state_of(self, rec):
        s = self.live.setdefault(rec["id"], {"on": bool(rec.get("on")), "state": "idle", "error": ""})
        s["brightness"] = clamp(rec.get("brightness", 255), 1, 255)
        s.setdefault("rgb", [clamp(c, 0, 255) for c in (rec.get("rgb") or [255, 255, 255])][:3])
        s.setdefault("effect", rec.get("effect") or "")
        return s

    # ---- the Bluetooth thread
    def start(self):
        self.problem = self.backend.problem() if hasattr(self.backend, "problem") else ""
        if self.loop is not None:
            return
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True, name="ble").start()
        for rec in self.load():
            self.ensure_keeper(rec["id"])

    def run(self, coro, wait=0):
        """Run a coroutine on the Bluetooth thread. With wait, returns its result (or raises) after up to that many seconds."""
        if self.loop is None:
            self.start()
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return fut.result(wait) if wait else fut

    def lock_of(self, lid):
        if lid not in self.locks:
            self.locks[lid] = asyncio.Lock()
        return self.locks[lid]

    # ---- scanning
    def scan_start(self, seconds=8):
        if self.scan_info["running"]:
            return
        if self.problem:
            self.scan_info.update(running=False, error=self.problem, found=[])
            return
        self.scan_info.update(running=True, error="")
        self.run(self._scan(seconds))

    async def _scan(self, seconds):
        try:
            found = await self.backend.scan(seconds)
            have = {x["address"] for x in self.load()}
            rows = [{"address": f["address"], "name": f["name"], "rssi": f.get("rssi"), "likely": is_strip(f["name"], f.get("uuids")),
                     "added": f["address"] in have} for f in found]
            rows.sort(key=lambda x: (not x["likely"], -(x["rssi"] if isinstance(x["rssi"], (int, float)) else -999)))
            self.scan_info.update(found=rows, error="")
        except Exception as e:  # noqa: BLE001
            self.scan_info.update(found=[], error=self.explain(e))
        finally:
            self.scan_info.update(running=False, ts=time.time())

    @staticmethod
    def explain(e):
        t = str(e) or e.__class__.__name__
        if isinstance(e, LookupError):
            return t
        low = t.lower()
        if "not ready" in low or "powered" in low or "no bluetooth adapter" in low or "org.bluez" in low and "unknown" in low:
            return "The Bluetooth adapter is off or missing. Check Settings > System > Hardware, then try again. (%s)" % t
        if "inprogress" in low or "in progress" in low:
            return "Bluetooth is busy with another scan. Wait a few seconds and try again. (%s)" % t
        return t

    # ---- saved lights: add, rename, delete
    def add(self, address, name=""):
        """Returns an error text, or ''."""
        a = norm_address(address)
        if not ADDRESS_RE.match(a):
            return "A Bluetooth address looks like AA:BB:CC:DD:EE:FF (six pairs of letters and numbers)."
        lid = light_id(a)
        with self.lock:
            items = self.load()
            if any(x["id"] == lid for x in items):
                return "That strip is already added."
            found = next((f for f in self.scan_info.get("found", []) if f["address"] == a), {})
            model = found.get("name", "")
            items.append({"id": lid, "address": a, "name": (str(name).strip() or model or "LED strip")[:60], "model": model,
                          "dim": "color", "speed": 16, "rgb": [255, 255, 255], "brightness": 255, "on": False, "effect": ""})
            self.write(items)
        rec = self.get(lid)
        self.state_of(rec)
        self.publish_light(rec)
        self.ensure_keeper(lid)
        return ""

    def rename(self, lid, name):
        name = str(name or "").strip()[:60]
        if not name:
            return "Type a name."
        rec = self.update(lid, name=name)
        if not rec:
            return "That strip is not saved any more."
        self.publish_light(rec)
        return ""

    def shown_effects(self, rec):
        """What the dropdown offers: Static plus the effects picked for this strip (or the short default list)."""
        chosen = [e for e in EFFECTS if e in (rec.get("effects") or [])] or [e for e in DEFAULT_EFFECTS if e in EFFECTS]
        return [STATIC] + chosen

    def settings(self, lid, dim, speed, effects=None, keep=None):
        if dim not in DIM_MODES:
            return "Pick how to dim."
        kw = {"dim": dim, "speed": clamp(speed, 1, 31)}
        if effects is not None:
            kw["effects"] = [e for e in EFFECTS if e in (effects or [])]
        if keep is not None:
            kw["keep"] = bool(keep)
        rec = self.update(lid, **kw)
        if not rec:
            return "That strip is not saved any more."
        if keep is True:
            self.ensure_keeper(lid)
        elif keep is False and self.loop is not None:
            self.run(self._drop(lid))   # let go now so the phone app can use it
        if effects is not None:
            self.publish_light(rec)   # the dropdown in Home Assistant gets the new list
        return ""

    def delete(self, lid):
        with self.lock:
            items = self.load()
            rec = next((x for x in items if x["id"] == lid), None)
            if not rec:
                return
            self.write([x for x in items if x["id"] != lid])
        self.unpublish(rec)
        self.live.pop(lid, None)
        if self.loop is not None:
            self.run(self._drop(lid))

    # ---- sending to the strip
    async def _link(self, rec):
        lid = rec["id"]
        link = self.links.get(lid)
        if link is not None and link.is_connected:
            return link
        self.live.setdefault(lid, {})["state"] = "connecting"
        link = await self.backend.open(rec["address"], lambda: self._lost(lid))
        self.links[lid] = link
        return link

    def _lost(self, lid):
        self.links.pop(lid, None)

    async def _drop(self, lid):
        handle = self.idle.pop(lid, None)
        if handle:
            handle.cancel()
        link = self.links.pop(lid, None)
        if link is not None:
            await link.close()
        if lid in self.live:
            self.live[lid]["state"] = "idle"

    def ensure_keeper(self, lid):
        if self.loop is not None and not self.problem:
            self.run(self._start_keeper(lid))

    async def _start_keeper(self, lid):
        t = self.keepers.get(lid)
        if t is None or t.done():
            self.keepers[lid] = asyncio.ensure_future(self._keeper(lid))

    async def _keeper(self, lid):
        """Keeps one strip connected (unless "stay connected" is off for it), reconnecting after a drop and backing off while it can't be heard."""
        delay, said = 1, ""
        while True:
            await asyncio.sleep(delay)
            rec = self.get(lid)
            if not rec:
                return
            link = self.links.get(lid)
            if rec.get("keep", True) is False or (link is not None and link.is_connected):
                delay = KEEP_EVERY
                continue
            lock = self.lock_of(lid)
            if lock.locked():
                delay = 3
                continue
            async with lock:
                try:
                    await self._link(rec)
                    self.live.setdefault(lid, {}).update(state="connected", error="")
                    delay, said = KEEP_EVERY, ""
                except Exception as e:  # noqa: BLE001
                    why = self.explain(e)
                    self.live.setdefault(lid, {}).update(state="error", error=why)
                    if why != said:
                        self.log("Bluetooth strip", rec["name"], "can't connect:", why)
                        said = why
                    delay = min(max(delay * 2, KEEP_EVERY), 120)

    def _touch(self, lid):
        rec = self.get(lid)
        if rec is None or rec.get("keep", True) is not False:
            return   # staying connected: no idle timer
        handle = self.idle.pop(lid, None)
        if handle:
            handle.cancel()
        self.idle[lid] = self.loop.call_later(IDLE_SECONDS, lambda: asyncio.ensure_future(self._drop(lid)))

    async def _send(self, rec, packets):
        """Write one or more packets, reconnecting if the strip dropped us."""
        lid, last = rec["id"], None
        for attempt in range(ATTEMPTS):
            try:
                link = await self._link(rec)
                for p in packets:
                    await link.write(p)
                    await asyncio.sleep(0.05)
                self.live.setdefault(lid, {}).update(state="connected", error="")
                self._touch(lid)
                return
            except Exception as e:  # noqa: BLE001
                last = e
                link = self.links.pop(lid, None)
                if link is not None:
                    await link.close()
                if isinstance(e, LookupError):
                    break  # the strip is not in range; trying again straight away will not help
                await asyncio.sleep(0.4)
        why = self.explain(last)
        self.live.setdefault(lid, {}).update(state="error", error=why)
        self.log("Bluetooth strip", rec["name"], "not changed:", why)
        raise RuntimeError(why)

    @staticmethod
    def parse(payload):
        """What Home Assistant sent (its JSON light command), as plain values. Anything unusable is ignored."""
        p = payload if isinstance(payload, dict) else {}
        out = {}
        st = str(p.get("state", "")).upper()
        if st in ("ON", "OFF"):
            out["state"] = st
        if p.get("brightness") is not None:
            out["brightness"] = clamp(p["brightness"], 1, 255)
        c = p.get("color")
        if isinstance(c, dict) and all(k in c for k in ("r", "g", "b")):
            out["rgb"] = [clamp(c["r"], 0, 255), clamp(c["g"], 0, 255), clamp(c["b"], 0, 255)]
        if p.get("effect") is not None:
            out["effect"] = str(p["effect"])
        return out

    def colour_packets(self, rec, rgb, brightness):
        r, g, b = rgb
        if rec.get("dim") == "strip":
            return [c_brightness(round(brightness * 100 / 255)), c_color(r, g, b)]
        k = brightness / 255.0
        return [c_color(int(r * k), int(g * k), int(b * k))]

    async def _apply(self, rec, want):
        lid = rec["id"]
        async with self.lock_of(lid):
            rec = self.get(lid) or rec
            s = self.state_of(rec)
            was_on = bool(s.get("on"))
            if want.get("state") == "OFF":
                await self._send(rec, [c_power(False)])
                s["on"] = False
                self.update(lid, on=False)
                self.publish_state(rec)
                return
            rgb = want.get("rgb") or s["rgb"]
            bri = want.get("brightness") or s["brightness"]
            effect = want.get("effect")
            packets = []
            if not was_on:
                packets.append(c_power(True))
            if effect in EFFECTS:
                packets += [c_speed(clamp(rec.get("speed", 16), 1, 31)), c_effect(EFFECTS[effect])]
                s["effect"] = effect
            elif effect == STATIC or "rgb" in want or "brightness" in want or not s.get("effect"):
                packets += self.colour_packets(rec, rgb, bri)   # a colour or brightness change ends any running effect
                s["effect"] = ""
            elif not was_on:
                packets.append(c_effect(EFFECTS[s["effect"]]))  # switching on a strip that was showing an effect: resume it
            if packets:
                await self._send(rec, packets)
            s.update(on=True, rgb=list(rgb), brightness=bri)
            self.update(lid, on=True, rgb=list(rgb), brightness=bri, effect=s["effect"])
            self.publish_state(rec)

    def command(self, lid, payload, wait=25):
        """(ok, why). With wait=0 the command is sent in the background (MQTT)."""
        rec = self.get(lid)
        if not rec:
            return False, "unknown light"
        if self.problem:
            return False, self.problem
        want = self.parse(payload)
        if not want:
            return False, "nothing to do"
        try:
            if wait:
                self.run(self._apply(rec, want), wait + 20)
            else:
                fut = self.run(self._apply(rec, want))
                fut.add_done_callback(lambda f: f.exception() and self.log("Light", rec["name"], "not changed:", f.exception()))
            return True, ""
        except Exception as e:  # noqa: BLE001
            return False, self.explain(e)

    def command_topic(self, tid, payload):
        """A message on tuya_local/ble_xxx/light/set. Home Assistant sends JSON."""
        try:
            data = json.loads(payload)
        except ValueError:
            return False, "not JSON"
        return self.command(tid, data, wait=0)

    # ---- MQTT
    def config_topic(self, rec):
        return f"homeassistant/light/tuya_local_{rec['id']}/light/config"

    def publish_light(self, rec):
        lid, name = rec["id"], rec.get("name") or "LED strip"
        self.publish(self.config_topic(rec), json.dumps({
            "name": name, "unique_id": f"tuya_local_{lid}_light", "default_entity_id": f"light.{M.slug(name)}",
            "schema": "json", "command_topic": f"{self.base}/{lid}/light/set", "state_topic": f"{self.base}/{lid}/light/state",
            "brightness": True, "supported_color_modes": ["rgb"], "effect": True, "effect_list": self.shown_effects(rec),
            # always "online": a strip only connects when asked, and a greyed-out light could never be asked
            "availability": [{"topic": f"{self.base}/status"}, {"topic": f"{self.base}/{lid}/available"}], "availability_mode": "all",
            "device": {"identifiers": [f"tuya_local_{lid}"], "name": name, "manufacturer": "ELK-BLEDOM compatible",
                       "model": rec.get("model") or "Bluetooth LED strip"}}))
        self.publish(f"{self.base}/{lid}/available", "online")
        self.publish_state(rec)

    def publish_state(self, rec):
        s = self.state_of(rec)
        self.publish(f"{self.base}/{rec['id']}/light/state", json.dumps({
            "state": "ON" if s.get("on") else "OFF", "brightness": s["brightness"], "color_mode": "rgb",
            "color": {"r": s["rgb"][0], "g": s["rgb"][1], "b": s["rgb"][2]},
            "effect": s.get("effect") if s.get("effect") in self.shown_effects(rec) else STATIC}))

    def unpublish(self, rec):
        self.publish(self.config_topic(rec), "")
        self.publish(f"{self.base}/{rec['id']}/available", "")

    def republish_all(self):
        for rec in self.load():
            self.publish_light(rec)

    # ---- for the web page
    def view(self):
        out = []
        for rec in self.load():
            s = self.state_of(rec)
            out.append({"id": rec["id"], "address": rec["address"], "name": rec.get("name", ""), "model": rec.get("model", ""),
                        "dim": rec.get("dim", "color"), "speed": rec.get("speed", 16), "on": bool(s.get("on")),
                        "rgb": s["rgb"], "brightness": s["brightness"], "effect": s.get("effect") or STATIC,
                        "shown": self.shown_effects(rec)[1:], "default_effects": [e for e in DEFAULT_EFFECTS if e in EFFECTS],
                        "state": s.get("state", "idle"), "error": s.get("error", ""), "keep": rec.get("keep", True) is not False})
        out.sort(key=lambda x: x["name"].lower())
        have = {x["address"] for x in self.load()}
        scan = dict(self.scan_info, found=[dict(f, added=f["address"] in have) for f in self.scan_info.get("found", [])])
        return {"problem": self.problem, "lights": out, "effects": [STATIC] + list(EFFECTS), "scan": scan}
