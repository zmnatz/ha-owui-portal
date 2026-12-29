"""Find the viewer and the entities a person means."""

from __future__ import annotations

from difflib import get_close_matches

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent

from .api import Viewer
from .coordinator import PortalCoordinator


@callback
def viewer_place(coordinator: PortalCoordinator, viewer: Viewer) -> tuple[str, str | None]:
    """Return a viewer's name in Home Assistant, and its area ID."""
    device = coordinator.device(viewer.id)
    if not device:
        return viewer.name, None
    return device.name_by_user or viewer.name, device.area_id


@callback
def area_name(hass: HomeAssistant, area_id: str | None) -> str | None:
    """Return the name of an area."""
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


@callback
def find_viewer(
    hass: HomeAssistant,
    coordinator: PortalCoordinator,
    name: str | None,
    from_device: str | None = None,
) -> Viewer:
    """Find a viewer by name or area, or the one nearest to who is asking."""
    viewers = list(coordinator.data.values())
    places = {viewer.id: viewer_place(coordinator, viewer) for viewer in viewers}

    if name:
        wanted = name.strip().casefold()
        for labels in (
            lambda v: (places[v.id][0], v.name, v.id),
            lambda v: (area_name(hass, places[v.id][1]),),
        ):
            matches = [
                viewer
                for viewer in viewers
                if wanted in [label.casefold() for label in labels(viewer) if label]
            ]
            if len(matches) == 1:
                return matches[0]
    else:
        device = dr.async_get(hass).async_get(from_device) if from_device else None
        if device and device.area_id:
            matches = [v for v in viewers if places[v.id][1] == device.area_id]
            if len(matches) == 1:
                return matches[0]
        if len(viewers) == 1:
            return viewers[0]

    names = ", ".join(sorted(place[0] for place in places.values())) or "none"
    raise ServiceValidationError(
        (f"No single screen matches '{name}'." if name else "Which screen?") + f" Screens: {names}"
    )


def _domains(word: str) -> set[str]:
    """Return the domains a word such as "lights" stands for."""
    word = word.casefold().removesuffix("s")
    return {"sensor", "binary_sensor"} if word == "sensor" else {word}


@callback
def _match(
    hass: HomeAssistant, name: str, assistant: str | None, domains: set[str] | None = None
) -> list[State]:
    """Return every entity with this name or ID, within what the assistant may see."""
    result = intent.async_match_targets(
        hass,
        intent.MatchTargetsConstraints(
            name=name, domains=domains, assistant=assistant, allow_duplicate_names=True
        ),
    )
    return result.states if result.is_match else []


@callback
def _candidates(hass: HomeAssistant, name: str, assistant: str | None) -> list[State]:
    """Return the entities a name can mean. One is a match."""
    # Phones type a curly apostrophe into names, and models a straight one.
    spellings = dict.fromkeys((name, name.replace("\u2019", "'"), name.replace("'", "\u2019")))
    for spelling in spellings:
        if states := _match(hass, spelling, assistant):
            # A fan, its light and its switch can share the name "Family Room Fan".
            named = set().union(*map(_domains, name.split()))
            return [s for s in states if s.domain in named] or states
    # "Front Door Light" can be a light named "Front Door".
    for spelling in spellings:
        rest, _, last = spelling.rpartition(" ")
        if rest and (states := _match(hass, rest, assistant, _domains(last))):
            return states
    return []


@callback
def _similar(hass: HomeAssistant, name: str, assistant: str | None) -> list[State]:
    """Return the entities with the closest names, within what the assistant may see."""
    states: dict[str, State] = {}
    for state in hass.states.async_all():
        if assistant is None or async_should_expose(hass, assistant, state.entity_id):
            states.setdefault(state.name.casefold(), state)
    return [states[close] for close in get_close_matches(name.casefold(), states)]


@callback
def find_entities(hass: HomeAssistant, names: list[str], assistant: str | None) -> dict[str, str]:
    """Map entity names or IDs to entity IDs, within what the assistant may see."""
    found: dict[str, str] = {}
    problems: list[str] = []
    for name in names:
        name = name.strip()
        states = _candidates(hass, name, assistant)
        if len(states) == 1:
            found[name] = states[0].entity_id
            continue
        options = states or _similar(hass, name, assistant)
        listed = ", ".join(f"{state.entity_id} ({state.name})" for state in options)
        if states:
            problems.append(f"'{name}' can be any of: {listed}.")
        else:
            problems.append(f"'{name}' was not found." + (f" Similar: {listed}." if listed else ""))
    if problems:
        raise ServiceValidationError(
            f"No single {'exposed ' if assistant else ''}entity matches. {' '.join(problems)} "
            "Nothing was changed. Try again with entity IDs for these."
        )
    return found


@callback
def exposed_entities(
    hass: HomeAssistant, assistant: str, search: str | None, domain: str | None
) -> list[dict[str, str | None]]:
    """Return the entities that an assistant may see, by name."""
    result = []
    wanted = (search or "").casefold()
    for state in hass.states.async_all(domain.strip().lower() if domain else None):
        if not async_should_expose(hass, assistant, state.entity_id):
            continue
        entry = er.async_get(hass).async_get(state.entity_id)
        area_id = entry.area_id if entry else None
        if entry and not area_id and entry.device_id:
            device = dr.async_get(hass).async_get(entry.device_id)
            area_id = device.area_id if device else None
        area = area_name(hass, area_id)
        if any(wanted in text.casefold() for text in (state.name, state.entity_id, area or "")):
            result.append(
                {"id": state.entity_id, "name": state.name, "area": area, "state": state.state}
            )
    return sorted(result, key=lambda item: item["name"].casefold())
