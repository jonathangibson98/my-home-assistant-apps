"""Local control of Cloud Intelligence plugs: one thread per connected plug, published to Home Assistant over MQTT.

The plugs and their codes live in ci_plugs.json (the same file the capture saves to)."""
import json
import os
import queue
import threading
import time

import alcs
import tuya_model as M

DEFAULT_PRODUCT_KEY = "a1JG8An8ORa"
DEFAULT_INTERVAL = 10
CODES = ("deviceName", "accessKey", "accessToken", "productKey")


def topic_id(plug):
    return "ci_" + "".join(c for c in str(plug["id"]) if c.isalnum())


class Plugs:
    def __init__(self, path, publish, log, base="tuya_local"):
        self.path, self.publish, self.log, self.base = path, publish, log, base
        self.lock = threading.RLock()  # the capture, the web page and the plug threads all touch the file
        self.workers = {}
        self.info = {}  # plug id -> {state, error, on, ip}

    # ---- saved plugs
    def load(self):
        try:
            with open(self.path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def write(self, plugs, path=None):
        path = path or self.path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".new"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(plugs, f)
        os.replace(tmp, path)

    def get(self, pid):
        return next((p for p in self.load() if p["id"] == pid), None)

    def update(self, pid, **kw):
        with self.lock:
            saved = self.load()
            for p in saved:
                if p["id"] == pid:
                    p.update(kw)
                    self.write(saved)
                    return p
        return None

    def add(self, b):
        """Add a plug typed in by hand. Returns an error text, or ''."""
        new = {k: str(b.get(k) or "").strip() for k in CODES}
        new["deviceName"] = new["deviceName"].lower()
        if not (new["deviceName"] and new["accessKey"] and new["accessToken"]):
            return "Type the device name, access key and access token."
        with self.lock:
            saved = self.load()
            if any(p["id"].lower() == new["deviceName"] for p in saved):
                return "That plug is already saved."
            saved.append(dict(new, id=new["deviceName"], name=str(b.get("name") or "").strip()[:60],
                              ip=str(b.get("ip") or "").strip()))
            self.write(saved)
        return ""

    def delete(self, pid):
        with self.lock:
            saved = self.load()
            plug = next((p for p in saved if p["id"] == pid), None)
            self.write([p for p in saved if p["id"] != pid])
        if plug:
            self.unpublish(plug)
        self.wake(pid)

    # ---- connect / disconnect / control
    def connect(self, pid, on=True):
        plug = self.get(pid)
        if not plug:
            return "That plug is not saved any more."
        if on and not (plug.get("deviceName") and plug.get("accessKey") and plug.get("accessToken")):
            return "Some codes are missing. Capture this plug again."
        plug = self.update(pid, connected=on)
        if on:
            self.publish_discovery(plug)
            self.start(pid)
        else:
            self.unpublish(plug)
            self.wake(pid)
        return ""

    def start(self, pid):
        with self.lock:
            w = self.workers.get(pid)
            if w is None or not w.is_alive():
                w = self.workers[pid] = Worker(self, pid)
                w.start()
            else:
                w.q.put(None)

    def start_all(self):
        for p in self.load():
            if p.get("connected"):
                self.start(p["id"])

    def wake(self, pid):
        w = self.workers.get(pid)
        if w:
            w.q.put(None)

    def command(self, pid, on):
        w = self.workers.get(pid)
        if not w or not w.is_alive() or self.info.get(pid, {}).get("state") != "online":
            return False, "the plug is not connected"
        w.q.put(bool(on))
        return True, ""

    def command_topic(self, tid, payload):
        plug = next((p for p in self.load() if topic_id(p) == tid), None)
        if not plug or payload not in ("ON", "OFF"):
            return False, "unknown plug or value"
        return self.command(plug["id"], payload == "ON")

    # ---- MQTT
    def config_topic(self, plug):
        return f"homeassistant/switch/tuya_local_{topic_id(plug)}/power/config"

    def publish_discovery(self, plug):
        tid = topic_id(plug)
        name = plug.get("name") or plug.get("deviceName") or "Plug"
        self.publish(self.config_topic(plug), json.dumps({
            "name": name, "unique_id": f"tuya_local_{tid}_power", "default_entity_id": f"switch.{M.slug(name)}",
            "state_topic": f"{self.base}/{tid}/power/state", "command_topic": f"{self.base}/{tid}/power/set",
            "json_attributes_topic": f"{self.base}/{tid}/attributes", "payload_on": "ON", "payload_off": "OFF",
            "device_class": "outlet",
            "availability": [{"topic": f"{self.base}/status"}, {"topic": f"{self.base}/{tid}/available"}],
            "availability_mode": "all",
            "device": {"identifiers": [f"tuya_local_ci_{tid}"], "name": name, "manufacturer": "Cloud Intelligence",
                       "model": "Smart plug"}}))

    def publish_status(self, plug):
        tid, info = topic_id(plug), self.info.get(plug["id"], {})
        online = info.get("state") == "online"
        self.publish(f"{self.base}/{tid}/available", "online" if online else "offline")
        if online:
            self.publish(f"{self.base}/{tid}/power/state", "ON" if info.get("on") else "OFF")
            self.publish(f"{self.base}/{tid}/attributes", json.dumps({"ip_address": info.get("ip", "")}))

    def unpublish(self, plug):
        self.publish(self.config_topic(plug), "")
        self.publish(f"{self.base}/{topic_id(plug)}/available", "")

    def republish_all(self):
        for p in self.load():
            if p.get("connected"):
                self.publish_discovery(p)
                self.publish_status(p)

    # ---- for the web page
    def view(self):
        out = []
        for p in self.load():
            info = self.info.get(p["id"], {}) if p.get("connected") else {}
            out.append(dict(p, connected=bool(p.get("connected")), ip=p.get("ip", ""),
                            interval=p.get("interval", DEFAULT_INTERVAL),
                            state=info.get("state", "starting" if p.get("connected") else ""),
                            error=info.get("error", ""), on=info.get("on")))
        return out


class Worker(threading.Thread):
    """Polls one plug and sends it commands. A queued None means "look at your settings again"."""

    def __init__(self, plugs, pid):
        super().__init__(daemon=True, name=f"ci-{pid[:6]}")
        self.plugs, self.pid = plugs, pid
        self.q = queue.Queue()
        self.client, self.signature, self.misses = None, None, 0

    def close(self):
        if self.client:
            self.client.close()
        self.client = None

    def step(self, rec, command):
        sig = tuple(rec.get(k, "") for k in CODES + ("ip",))
        if sig != self.signature:  # new codes (re-captured) or a new address
            self.close()
            self.signature = sig
        host = self.client.host if self.client else rec.get("ip")
        if not host or (self.misses and self.misses % 3 == 0):
            found = alcs.discover().get(rec["deviceName"])
            if found and found != host:
                self.plugs.log(f"{rec.get('name') or rec['deviceName']}: found at {found}")
                self.close()
                host = found
        if not host:
            raise alcs.AlcsTimeout("not found")
        if self.client is None:
            self.client = alcs.AlcsPlug(host, rec.get("productKey") or DEFAULT_PRODUCT_KEY, rec["deviceName"],
                                        rec["accessKey"], rec["accessToken"])
        if command is None:
            on = self.client.get_power()
        else:
            self.client.set_power(command)
            on = command
        if host != rec.get("ip"):
            self.plugs.update(self.pid, ip=host)
            self.signature = tuple(rec.get(k, "") for k in CODES) + (host,)
        return on, host

    def run(self):
        command = None
        while True:
            rec = self.plugs.get(self.pid)
            if not rec or not rec.get("connected"):
                break
            before = self.plugs.info.get(self.pid, {}).get("state")
            try:
                on, host = self.step(rec, command)
                self.misses = 0
                info = {"state": "online", "error": "", "on": on, "ip": host}
            except alcs.AlcsAuthError:
                info = {"state": "error", "error": "The plug rejected the codes. Start a capture and open this plug again."}
            except alcs.AlcsTimeout:
                self.misses += 1
                info = {"state": "error", "error": "No answer. Check that it has power, or type its IP address."}
            except Exception as e:  # noqa: BLE001
                info = {"state": "error", "error": str(e) or type(e).__name__}
            if info["state"] != before:
                self.plugs.log(f"{rec.get('name') or rec['deviceName']}: {info['error'] or 'connected'}")
            # it may have been disconnected or deleted while we were talking to it
            rec = self.plugs.get(self.pid)
            if not rec or not rec.get("connected"):
                break
            self.plugs.info[self.pid] = info
            self.plugs.publish_status(rec)
            try:
                command = self.q.get(timeout=rec.get("interval") or DEFAULT_INTERVAL)
            except queue.Empty:
                command = None
        self.plugs.info.pop(self.pid, None)
        self.close()
