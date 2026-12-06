"""Who is household and who is a guest.

Household members see their house called "Home"; everyone else sees it called "Our House" (both
words can be changed). Any other zone can be given its own optional names the same way (for example
"Work" for the household and "Jon's work" for everyone else). Until somebody is marked as household,
house names do not change anywhere.
"""
from __future__ import annotations

import json
import logging
import os
import re

log = logging.getLogger("hub.household")

DATA_DIR = os.environ.get("MT_HUB_DATA", "/data/hub")
PATH = os.path.join(DATA_DIR, "household.json")
DEVICES_PATH = os.path.join(DATA_DIR, "devices.json")
DEFAULT_HOME = "Home"
DEFAULT_GUEST = "Our House"


def _read(path, fallback):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return fallback


def _label(value, fallback):
    # Quotes and braces are dropped because these words are written into dashboard templates.
    text = re.sub(r"[\"'{}\\]", "", str(value or "")).strip()[:40]
    return text or fallback


def _place(value) -> str:
    # Place names are not written into dashboard templates, so an apostrophe (Jon's work) is fine.
    return re.sub(r"[\"{}\\]", "", str(value or "")).strip()[:40]


def clean(c) -> dict:
    c = c if isinstance(c, dict) else {}
    members = c.get("members") if isinstance(c.get("members"), list) else []
    entity = str(c.get("guest_entity") or "").strip().lower()
    places = {}
    raw = c.get("places") if isinstance(c.get("places"), dict) else {}
    for zone, v in raw.items():
        zone = str(zone).strip().lower()
        if not re.fullmatch(r"zone\.[a-z0-9_]+", zone) or zone == "zone.home" or not isinstance(v, dict):
            continue
        h, g = _place(v.get("household")), _place(v.get("guest"))
        if h or g:
            places[zone] = {"household": h, "guest": g}
    return {"places": places,
            "guest_entity": entity if re.fullmatch(r"input_text\.[a-z0-9_]+", entity) else "",
            "members": sorted({str(x).strip().lower() for x in members if str(x).strip()}),
            "home_label": _label(c.get("home_label"), DEFAULT_HOME),
            "guest_label": _label(c.get("guest_label"), DEFAULT_GUEST)}


def load() -> dict:
    return clean(_read(PATH, {}))


def save(c) -> dict:
    c = clean(c)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=2, ensure_ascii=False)
    return c


def enabled() -> bool:
    return bool(load()["members"])


def _slug(text) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")


def is_member(entity=None, name=None) -> bool:
    """Match on the entity, or on the person's name (Travel Times and alerts may use another entity)."""
    members = set(load()["members"])
    if str(entity or "").strip().lower() in members:
        return True
    want = _slug(name)
    if not want:
        return False
    names = {_slug(m.split(".", 1)[-1]) for m in members}
    rows = _read(DEVICES_PATH, [])
    for d in rows if isinstance(rows, list) else []:
        if str(d.get("entity_id") or "").strip().lower() in members:
            names.add(_slug(d.get("label")))
    return want in names


def label_for(everyone_is_member: bool) -> str:
    c = load()
    return c["home_label"] if everyone_is_member or not c["members"] else c["guest_label"]


def guest_names(text) -> list:
    """Names from a comma-separated list, as sensor attribute keys ("Mary Jane" -> "mary_jane")."""
    if str(text or "").strip().lower() in ("", "unknown", "unavailable"):
        return []
    names = (re.sub(r"[\"'{}\\]", "", n).strip().lower() for n in str(text).split(","))
    keys = ("_".join(n.split())[:40] for n in names)
    return [k for k in dict.fromkeys(keys) if k and k not in ("icon", "friendly_name")]


def home_values() -> list:
    """Every word that means "at the house"."""
    if not enabled():
        return [DEFAULT_HOME]
    c = load()
    return list(dict.fromkeys([c["home_label"], c["guest_label"]]))


def place_label(zone, default, is_member) -> str:
    """What a place is called for this person. The house follows the Home / Our House words; any other
    zone uses the names set for it, and keeps its own name where none is set."""
    if zone == "zone.home":
        return label_for(is_member) if enabled() else default
    c = load()
    p = c["places"].get(str(zone or "").lower())
    if not p:
        return default
    # Until somebody is marked Household, everyone counts as household.
    return (p["household"] if is_member or not c["members"] else p["guest"]) or default
