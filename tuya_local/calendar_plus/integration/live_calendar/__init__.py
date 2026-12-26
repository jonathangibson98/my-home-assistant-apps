"""Live Calendar: a read-only calendar that syncs (almost) in real time."""

from __future__ import annotations

import logging
import os
import time

from aiohttp import web

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_SOURCE, CONF_WEBHOOK_ID, DOMAIN, SOURCE_MIRROR, WEBHOOK_MIN_GAP
from .coordinator import LiveCalendarCoordinator
from .util import build_source

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.CALENDAR]

type LiveCalendarConfigEntry = ConfigEntry[LiveCalendarCoordinator | None]


def _note_loaded(hass: HomeAssistant) -> None:
    """Tell the Calendar Plus add-on which version of this code Home Assistant actually loaded."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, ".calendar_plus"), encoding="utf-8") as fh:
            ver = fh.read().strip()
        with open(hass.config.path(".calendar_plus_loaded"), "w", encoding="utf-8") as fh:
            fh.write(ver)
    except OSError:
        pass  # not installed by Calendar Plus (HACS copy): nothing to report


async def async_setup_entry(hass: HomeAssistant, entry: LiveCalendarConfigEntry) -> bool:
    """Set up Live Calendar from a config entry."""
    await hass.async_add_executor_job(_note_loaded, hass)
    if entry.data.get(CONF_SOURCE) == SOURCE_MIRROR:  # a copy of another calendar: no downloads, no webhook
        entry.runtime_data = None
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        return True
    coordinator = LiveCalendarCoordinator(hass, entry, build_source(hass, dict(entry.data)))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    webhook_id: str = entry.data[CONF_WEBHOOK_ID]
    last_call = 0.0

    async def _handle_webhook(
        hass: HomeAssistant, _webhook_id: str, request: web.Request
    ) -> web.Response:
        """Refresh immediately when something pings the push URL."""
        nonlocal last_call
        now = time.monotonic()
        if now - last_call < WEBHOOK_MIN_GAP:
            return web.Response(status=429, text="Too many requests")
        last_call = now
        await coordinator.async_force_refresh()
        if coordinator.last_update_success:
            return web.Response(status=200, text="OK")
        return web.Response(status=502, text="Calendar refresh failed")

    webhook.async_register(
        hass,
        DOMAIN,
        f"Live Calendar: {entry.title}",
        webhook_id,
        _handle_webhook,
        allowed_methods=["GET", "POST", "PUT"],
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: LiveCalendarConfigEntry) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: LiveCalendarConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
