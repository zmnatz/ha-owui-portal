# Automations and your own pages

Automations can make, show and delete dashboards with `openwebui_portal.make_dashboard`, `show_dashboard` and `delete_dashboard`. They can use any entity, exposed to Assist or not.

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
