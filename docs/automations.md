# Automations, cameras and your own pages

Automations can make, show and delete dashboards with `openwebui_portal.make_dashboard`, `show_dashboard` and `delete_dashboard`, and [show a camera for a while](#cameras-and-doorbells) with `show_camera`. `cast` puts one on a [Google Cast display](screens.md#google-cast-displays). They can use any entity, exposed to Assist or not.

```yaml
action: openwebui_portal.show_dashboard
data:
  name: Morning
  device_id: <the viewer's device>
```

## Your own page

With `html`, `make_dashboard` shows your own page. `<span data-entity="lock.front"></span>` becomes that entity's live state, and `data-attribute` picks an attribute.

For a calendar in `entities`, the page gets its events in a script:

```html
<script>
ha.onUpdate(states => {
  for (const event of states['calendar.family']?.events ?? []) console.log(event.start, event.summary);
});
</script>
```

They have `start`, `end`, `summary` and `location`, and run from this month to the end of the month after next. An all-day event has dates without a time, and ends on the day after its last. See [how they reach the screen](how-it-works.md#calendar-events).

For a weather entity, the page gets the forecast the same way:

```html
<script>
ha.onUpdate(states => {
  for (const day of states['weather.home']?.forecast?.daily ?? []) console.log(day.datetime, day.condition, day.temperature, day.templow);
});
</script>
```

`daily` has up to eight days from today. `temperature` is the high and `templow` the low. If the entity has an hourly forecast, `hourly` has the next 24 hours. Both can also have `precipitation_probability`, `precipitation`, `wind_speed` and `humidity`. Everything but `datetime` can be missing. See [how it reaches the screen](how-it-works.md#weather-forecasts).

For a to-do list, the page gets the items the same way, and can tick them:

```html
<ul id="list"></ul>
<script>
ha.onUpdate(states => {
  const item = states['todo.shopping_list'];
  list.replaceChildren(...(item?.items ?? []).map(({ uid, summary, status }) => {
    const line = document.createElement('li'), done = status === 'completed';
    line.textContent = (done ? '☑ ' : '☐ ') + summary;
    line.onclick = () => ha.tick('todo.shopping_list', uid, !done);
    return line;
  }));
});
</script>
```

Each item has `uid`, `summary`, `status` (`needs_action` or `completed`) and maybe `due`. `item.can_tick` says whether `ha.tick` does anything. A screen gets up to 100 items of a list, those still to do first. One that was ticked on a screen stays there for ten minutes, so that a slip can be undone.

## Cameras and doorbells

`openwebui_portal.show_camera` shows a camera's live video over whatever is on a screen, and takes it away after some seconds: 30 unless you say otherwise, and at most 300. What was on the screen is still there. For a doorbell:

```yaml
alias: Show who is at the door
triggers:
  - trigger: state
    entity_id: event.front_door_ding
    not_from: unavailable
    not_to: unavailable
actions:
  - action: openwebui_portal.show_camera
    data:
      entity_id: camera.front_door
      device_id:
        - <the kitchen tablet's device>
        - <the hall tablet's device>
      seconds: 45
```

It can't be tapped away. If a screen is not connected, the others still show the camera, and the action then fails and names that screen.

For a look of your own, put an empty element with `data-camera` in a page, and add the camera to `entities`. The video plays while the element can be seen, and stops when it, or what is around it, gets `display: none`:

```html
<div id="door" style="display: none; position: fixed; inset: 10vmin">
  <div data-camera="camera.front_door" style="width: 100%; height: 100%"></div>
</div>
<script>
let rang, hide;
ha.onUpdate(states => {
  const bell = states['event.front_door_ding'];
  if (!bell || bell.state === 'unavailable') return;
  if (rang !== undefined && bell.state !== rang) {
    door.style.display = 'block';
    clearTimeout(hide);
    hide = setTimeout(() => door.style.display = 'none', 30000);
  }
  rang = bell.state;
});
</script>
```

Good to know:

- **The video is the one that Home Assistant has for the camera:** WebRTC, HLS or, if the camera or the screen's browser has neither, a series of pictures. The camera's own settings, such as its orientation, apply here too. There is no sound.
- **It comes from Home Assistant or the camera, not from Portal.** Portal stores no pictures or video, except for [devices without a browser](screens.md#devices-without-a-browser), which get a picture. It only gets addresses, which stop working after ten minutes at most. Anyone who can use Portal's API for that screen can read them.
- **Open the screen at [your Home Assistant address](../README.md#2-set-up-a-screen).** At Portal's own address, the screen must also be able to reach the address set in **Settings** > **System** > **Network**. A page at `https://` can't load video from `http://`.
- **Video needs more of a tablet and your network than a page does,** so only show it when there is something to see.
