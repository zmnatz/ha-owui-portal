"""Stands in for `homeassistant.helpers.system_state`, new in Home Assistant 2026.11.

The test harness still pins 2026.10. Delete this once it has a newer version.
"""

from types import SimpleNamespace

from homeassistant.core import callback

_KEY = "system_state"


@callback
def async_get(hass):
    return SimpleNamespace(home_assistant_restart_sources=frozenset(hass.data.get(_KEY, ())))


@callback
def async_set_home_assistant_restart_required(hass, domain):
    hass.data.setdefault(_KEY, set()).add(domain)
