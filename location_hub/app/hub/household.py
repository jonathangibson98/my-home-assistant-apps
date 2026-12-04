"""Who is household and who is a guest.

Household members see their house called "Home"; everyone else sees it called "Our House" (both
words can be changed). Until somebody is marked as household, nothing changes anywhere.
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


def clean(c) -> dict:
    c = c if isinstance(c, dict) else {}
    members = c.get("members") if isinstance(c.get("members"), list) else []
    entity = str(c.get("guest_entity") or "").strip().lower()
    return {"guest_entity": entity if re.fullmatch(r"input_text\.[a-z0-9_]+", entity) else "",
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
