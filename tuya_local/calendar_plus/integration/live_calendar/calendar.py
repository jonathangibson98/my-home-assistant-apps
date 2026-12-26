"""Calendar platform for Live Calendar."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import logging
import os
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEntityFeature, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change, async_track_time_interval
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_MIRROR_ENTITY, CONF_SOURCE, DOMAIN, SOURCE_MIRROR
from .coordinator import LiveCalendarCoordinator
from .plus import clean, enrich, key, label_of, note_lines

_LOGGER = logging.getLogger(__name__)
RULES_FILE = "calendar_plus_rules.json"


class Rules:
    """Settings written by the Calendar Plus add-on (kind of calendar, birth years). Read again when the file changes."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._mtime: float | None = None
        self.data: dict[str, Any] = {}

    def _load(self) -> None:
        try:
            mtime = os.stat(self.path).st_mtime
        except OSError:
            self._mtime, self.data = None, {}
            return
        if mtime == self._mtime:
            return
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.data = data if isinstance(data, dict) else {}
        except (OSError, ValueError) as err:
            _LOGGER.warning("Could not read %s: %s", self.path, err)
            self.data = {}
        self._mtime = mtime

    async def async_refresh(self, hass: HomeAssistant) -> None:
        await hass.async_add_executor_job(self._load)

    def for_entity(self, entity_id: str | None) -> tuple[str, dict, str] | None:
        cal = (self.data.get("calendars") or {}).get(entity_id or "")
        if not cal:
            return None
        people = {}
        for p in cal.get("people") or []:
            if p.get("name"):
                people[key(p["name"])] = p
        return cal.get("kind") or "plain", people, self.data.get("tz") or "UTC"


def _as_dict(event: CalendarEvent) -> dict[str, Any]:
    def part(v: date | datetime) -> dict[str, str]:
        return {"dateTime": v.isoformat()} if isinstance(v, datetime) else {"date": v.isoformat()}

    return {
        "summary": event.summary,
        "description": event.description or "",
        "location": event.location or "",
        "start": part(event.start),
        "end": part(event.end),
    }


def plus_event(event: CalendarEvent, rule: tuple[str, dict, str] | None, today: date) -> tuple[CalendarEvent, dict | None]:
    """Add the extras to the event's title and description. Returns the event and the facts it worked out."""
    if not rule:
        return event, None
    kind, people, tz = rule
    try:
        facts = enrich(kind, people, _as_dict(event), today, tz)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Could not work out extras for %s", event.summary)
        return event, None
    if not facts:
        return event, None
    clean_ev = clean(_as_dict(event))
    label = label_of(facts)
    summary = f"{clean_ev['summary']} ({label})" if label else clean_ev["summary"]
    lines = note_lines(facts)
    description = "\n".join(lines + ([""] if lines and clean_ev["description"] else []) + ([clean_ev["description"]] if clean_ev["description"] else []))
    return (
        CalendarEvent(
            summary=summary,
            start=event.start,
            end=event.end,
            description=description or None,
            location=event.location,
            uid=event.uid,
            recurrence_id=event.recurrence_id,
            rrule=event.rrule,
        ),
        facts,
    )


def _rrule(event: Any) -> str | None:
    rrule = getattr(event, "rrule", None)
    if not rrule:
        return None
    try:
        return rrule.as_rrule_str()
    except AttributeError:
        return None


def to_calendar_event(event: Any) -> CalendarEvent:
    """Convert an ``ical`` event into a Home Assistant CalendarEvent."""
    start, end = event.start, event.end
    if isinstance(start, datetime):
        start = dt_util.as_local(start)
    if isinstance(end, datetime):
        end = dt_util.as_local(end)
    return CalendarEvent(
        summary=event.summary or "",
        start=start,
        end=end,
        description=getattr(event, "description", None),
        location=getattr(event, "location", None),
        uid=getattr(event, "uid", None),
        recurrence_id=getattr(event, "recurrence_id", None),
        rrule=_rrule(event),
    )


def build_attrs(rule, next_ce, events, today, rules_data) -> dict[str, Any]:
    """The Calendar Plus facts for a calendar entity's attributes."""
    attrs: dict[str, Any] = {}
    if not rule:
        return attrs
    if next_ce:
        _, facts = plus_event(next_ce, rule, today)
        if facts:
            for k in ("person", "text", "turning_age", "current_age", "years", "months", "duration", "born", "note", "days_until", "needs_year"):
                if k in facts:
                    attrs[k] = facts[k]
    todays, upcoming, missing = [], [], set()
    limit = int(rules_data.get("upcoming") or 10)
    for ce in events:
        _, f = plus_event(ce, rule, today)
        if not f or f["days_until"] < 0:
            continue
        if f.get("needs_year") and f.get("person"):
            missing.add(f["person"])
        if f["days_until"] == 0:
            todays.append(f["text"])
        if len(upcoming) < limit:
            upcoming.append({k: f[k] for k in ("message", "person", "date", "days_until", "text", "turning_age", "years", "duration") if k in f})
    attrs.update(kind=rule[0], today_text=", ".join(todays), upcoming=upcoming, missing_years=sorted(missing))
    return attrs


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the calendar entity."""
    if entry.data.get(CONF_SOURCE) == SOURCE_MIRROR:
        async_add_entities([MirrorCalendarEntity(entry)])
        return
    async_add_entities([LiveCalendarEntity(entry.runtime_data, entry)])


class LiveCalendarEntity(CoordinatorEntity[LiveCalendarCoordinator], CalendarEntity):
    """A read-only calendar that updates as soon as the source changes."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: LiveCalendarCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._rules = Rules(coordinator.hass.config.path(RULES_FILE))
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            entry_type=DeviceEntryType.SERVICE,
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Live Calendar",
        )

    @property
    def _rule(self):
        return self._rules.for_entity(self.entity_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._rules.async_refresh(self.hass)
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Also runs when the add-on asks for an update after you change something there."""
        await self._rules.async_refresh(self.hass)
        await super().async_update()

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current or next event (computed live, never stale), with the Calendar Plus extras."""
        found = self.coordinator.next_event(dt_util.now())
        if not found:
            return None
        return plus_event(to_calendar_event(found), self._rule, dt_util.now().date())[0]

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return events in a date range."""
        await self._rules.async_refresh(hass)
        rule, today = self._rule, dt_util.now().date()
        return [
            plus_event(to_calendar_event(e), rule, today)[0]
            for e in self.coordinator.get_events(start_date, end_date)
        ]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """When the calendar last changed, plus the Calendar Plus facts about the current or next event."""
        last = self.coordinator.last_change
        attrs: dict[str, Any] = {"last_change": last.isoformat() if last else None}
        rule = self._rule
        if not rule:
            return attrs
        now = dt_util.now()
        found = self.coordinator.next_event(now)
        window = int(self._rules.data.get("lookahead") or 365)
        events = [to_calendar_event(e) for e in self.coordinator.get_events(now, now + timedelta(days=window))]
        attrs.update(build_attrs(rule, to_calendar_event(found) if found else None, events, now.date(), self._rules.data))
        return attrs


class MirrorCalendarEntity(CalendarEntity):
    """A copy of another calendar (one that can't be changed, like a local calendar) with the Calendar Plus extras added."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry) -> None:
        self._source_id: str = entry.data[CONF_MIRROR_ENTITY]
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            entry_type=DeviceEntryType.SERVICE,
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Calendar Plus",
        )
        self._rules: Rules | None = None
        self._next: CalendarEvent | None = None
        self._attrs: dict[str, Any] = {}
        self._ok = False

    def _source(self) -> CalendarEntity | None:
        try:
            from homeassistant.components.calendar import DATA_COMPONENT

            comp = self.hass.data.get(DATA_COMPONENT)
        except ImportError:
            comp = self.hass.data.get("calendar")
        return comp.get_entity(self._source_id) if comp else None

    @property
    def _rule(self):
        return self._rules.for_entity(self._source_id) if self._rules else None

    async def async_added_to_hass(self) -> None:
        self._rules = Rules(self.hass.config.path(RULES_FILE))
        await self._recompute()
        self.async_on_remove(async_track_state_change_event(self.hass, [self._source_id], self._source_changed))
        self.async_on_remove(async_track_time_change(self.hass, self._tick, hour=0, minute=0, second=10))
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, timedelta(minutes=15)))
        self.async_write_ha_state()

    @callback
    def _source_changed(self, _event: Event) -> None:
        self.hass.async_create_task(self._refresh_state())

    async def _tick(self, _now: datetime) -> None:
        await self._refresh_state()

    async def _refresh_state(self) -> None:
        await self._recompute()
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Runs when the add-on asks for an update after you change something there."""
        await self._recompute()

    async def _recompute(self) -> None:
        if self._rules:
            await self._rules.async_refresh(self.hass)
        src = self._source()
        self._ok = src is not None
        self._next, self._attrs = None, {}
        if src is None:
            return
        try:
            nxt = src.event
            self._next = nxt
            rule = self._rule
            if rule:
                now = dt_util.now()
                window = int(self._rules.data.get("lookahead") or 365)
                events = await src.async_get_events(self.hass, now, now + timedelta(days=window))
                self._attrs = build_attrs(rule, nxt, events, now.date(), self._rules.data)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Could not read %s", self._source_id)

    @property
    def available(self) -> bool:
        return self._ok

    @property
    def event(self) -> CalendarEvent | None:
        if not self._next:
            return None
        return plus_event(self._next, self._rule, dt_util.now().date())[0]

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        src = self._source()
        if src is None:
            return []
        if self._rules:
            await self._rules.async_refresh(hass)
        rule, today = self._rule, dt_util.now().date()
        return [plus_event(e, rule, today)[0] for e in await src.async_get_events(hass, start_date, end_date)]

    # Editing: events added, changed or deleted here go straight into the calendar this one reads from.
    @property
    def supported_features(self) -> int:
        src = self._source()
        return int(getattr(src, "supported_features", 0) or 0) & int(
            CalendarEntityFeature.CREATE_EVENT | CalendarEntityFeature.DELETE_EVENT | CalendarEntityFeature.UPDATE_EVENT
        ) if src is not None else 0

    @staticmethod
    def _untitle(ev: dict[str, Any]) -> dict[str, Any]:
        """Take the extras (the "(turns 28)" ending and the ✦ lines) back off an event before it is saved."""
        ev = dict(ev)
        c = clean(ev)
        if "summary" in ev:
            ev["summary"] = c["summary"]
        if "description" in ev:
            ev["description"] = c["description"] or None
        return ev

    def _writable(self) -> CalendarEntity:
        src = self._source()
        if src is None:
            raise HomeAssistantError("The calendar behind this copy is missing")
        return src

    async def async_create_event(self, **kwargs: Any) -> None:
        await self._writable().async_create_event(**self._untitle(kwargs))
        await self._refresh_state()

    async def async_delete_event(self, uid: str, recurrence_id: str | None = None, recurrence_range: str | None = None) -> None:
        await self._writable().async_delete_event(uid, recurrence_id=recurrence_id, recurrence_range=recurrence_range)
        await self._refresh_state()

    async def async_update_event(
        self, uid: str, event: dict[str, Any], recurrence_id: str | None = None, recurrence_range: str | None = None
    ) -> None:
        await self._writable().async_update_event(uid, self._untitle(event), recurrence_id=recurrence_id, recurrence_range=recurrence_range)
        await self._refresh_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"source_calendar": self._source_id, **self._attrs}
