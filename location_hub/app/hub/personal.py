"""Personalized Info, read-only.

The Personalized Info add-on keeps everyone's saved info in /homeassistant/ai_memory (people.yaml and
places.yaml). A guessed place such as "Work" or "Home" is looked up there: if that person has a place
linked as their work, home, school and so on, the guess shows that place's name instead of the bare word.
Nothing here writes to those files, and nothing breaks if they are missing.
"""
from __future__ import annotations

import logging
import os
import re

try:
    import yaml
except Exception:  # noqa: BLE001  (PyYAML missing: the lookup just finds nothing)
    yaml = None

from . import household

log = logging.getLogger("hub.personal")

DIR = os.environ.get("MT_PERSONAL_DIR", "/homeassistant/ai_memory")
PEOPLE = os.path.join(DIR, "people.yaml")
PLACES = os.path.join(DIR, "places.yaml")
_cache: dict = {}


def _slug(text) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")


def _read(path) -> dict:
    """The file as a dict, re-read only when it changed on disk."""
    if yaml is None:
        return {}
    try:
        m = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _cache.get(path)
    if hit and hit[0] == m:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except Exception as e:  # noqa: BLE001
        log.warning("Could not read %s: %s", path, e)
        data = {}
    data = data if isinstance(data, dict) else {}
    _cache[path] = (m, data)
    return data


def person_for(entity, label=None):
    """The Personalized Info person for a Location Hub device: by their linked Home Assistant entity,
    or by matching the key or name with the device's entity name or label."""
    entity = str(entity or "").strip().lower()
    names = {_slug(entity.split(".", 1)[-1]), _slug(label)} - {""}
    people = _read(PEOPLE)
    for group in ("household", "friends"):
        for key, p in (people.get(group) or {}).items():
            if isinstance(p, dict) and entity and entity in {str((p.get("links") or {}).get(r) or "").lower()
                                                            for r in ("person", "phone", "location")}:
                return p
    for group in ("household", "friends"):
        for key, p in (people.get(group) or {}).items():
            if isinstance(p, dict) and ({_slug(key), _slug(p.get("name"))} & names):
                return p
    return None


def places_for(entity, label=None) -> list:
    """The places linked to this person, as [{label, name, zone, address}]."""
    p = person_for(entity, label)
    links = p.get("places") if isinstance(p, dict) and isinstance(p.get("places"), dict) else {}
    places = _read(PLACES)
    out = []
    for lbl, key in links.items():
        pl = places.get(key)
        if isinstance(pl, dict):
            out.append({"label": str(lbl), "key": str(key), "name": str(pl.get("name") or key),
                        "zone": str(pl.get("zone") or ""), "address": str(pl.get("address") or "")})
    return out


def resolve(entity, label, text, member=False):
    """What to show for a guessed place `text`, or None to keep the text as typed. `text` may be the word
    for the place ("work"), the place's own name, or its key."""
    want = _slug(text)
    if not want:
        return None
    mine = places_for(entity, label)
    hit = next((x for x in mine if _slug(x["label"]) == want), None) \
        or next((x for x in mine if want in (_slug(x["name"]), _slug(x["key"]))), None)
    if not hit:
        return None
    if hit["zone"]:
        return household.place_label(hit["zone"].lower(), hit["name"], member) or hit["name"]
    return hit["name"]
