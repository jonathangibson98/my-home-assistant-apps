"""mitmproxy script used by the Cloud Intelligence tab. Reads only responses that contain an accessToken and
appends the plug's device name, access key, access token and product key to a short-lived file in /tmp that the
add-on's page reads. Nothing is written to /data."""
import json
import os

OUT = os.environ.get("CI_KEYS_FILE", "/tmp/ci_keys.json")
STATS = os.environ.get("CI_STATS_FILE", "/tmp/ci_stats.json")


def _maybe_json(value):
    if isinstance(value, str) and "accessToken" in value:
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def find_keys(obj, context=None):
    obj = _maybe_json(obj)
    if isinstance(obj, dict):
        here = {**(context or {}), **{k: v for k, v in obj.items() if k in ("deviceName", "productKey") and isinstance(v, str)}}
        if isinstance(obj.get("accessKey"), str) and isinstance(obj.get("accessToken"), str):
            yield {"deviceName": here.get("deviceName", ""), "accessKey": obj["accessKey"],
                   "accessToken": obj["accessToken"], "productKey": here.get("productKey", "")}
        for value in obj.values():
            yield from find_keys(value, here)
    elif isinstance(obj, list):
        for value in obj:
            yield from find_keys(value, context)


class KeyCapture:
    """Also counts what the phone sends, so the page can say whether the phone reaches the proxy, whether it trusts the
    certificate, and which sites it talked to. Hosts only, never page contents."""
    def __init__(self):
        self.st = {"clients": 0, "requests": 0, "tls_failed": 0, "hosts": [], "codes": 0}

    def _save(self):
        try:
            with open(STATS, "w") as f:
                json.dump(self.st, f)
        except OSError:
            pass

    def client_connected(self, client):
        self.st["clients"] += 1
        self._save()

    def tls_failed_client(self, data):
        self.st["tls_failed"] += 1
        try:
            host = data.conn.sni or ""
        except Exception:
            host = ""
        if host and ("!" + host) not in self.st["hosts"] and len(self.st["hosts"]) < 40:
            self.st["hosts"].append("!" + host)  # a "!" means the phone refused the certificate for it
        self._save()

    def request(self, flow):
        self.st["requests"] += 1
        host = getattr(getattr(flow, "request", None), "pretty_host", "")
        if host and host not in self.st["hosts"] and len(self.st["hosts"]) < 40:
            self.st["hosts"].append(host)
        self._save()

    def response(self, flow):
        resp = getattr(flow, "response", None)
        if resp is None:
            return
        try:
            text = resp.get_text(strict=False)
        except Exception:
            return
        if not text or "accessToken" not in text:
            return
        try:
            data = json.loads(text)
        except ValueError:
            return
        try:
            with open(OUT) as f:
                found = json.load(f)
        except (OSError, ValueError):
            found = []
        for k in find_keys(data):
            self.st["codes"] += 1
            self._save()
            if not any(x["deviceName"] == k["deviceName"] and x["accessKey"] == k["accessKey"] and x["accessToken"] == k["accessToken"] for x in found):
                found.append(k)
        with open(OUT, "w") as f:
            json.dump(found, f)
        os.chmod(OUT, 0o600)


addons = [KeyCapture()]
