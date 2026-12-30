# How values reach a screen

The AI only makes the page. After that, the integration sends the values, and no AI is involved.

```mermaid
flowchart LR
  subgraph ha [Home Assistant]
    entities[Your entities]
    integration[Portal integration]
  end
  portal[Portal]
  subgraph screen [Screen]
    page[The page]
  end
  entities -- "a value changes" --> integration
  integration -- "the page, once" --> portal
  integration -- "values, after about 1 second<br>and every 60 seconds" --> portal
  integration -- "weather forecasts, with the values,<br>read every 15 minutes" --> portal
  integration -- "calendar events, in a store,<br>checked every 5 minutes" --> portal
  integration -- "to-do items, in a store,<br>when the list changes" --> portal
  portal --> page
  page -- "ticks, in another store" --> portal
  portal -- "ticks" --> integration
```

1. **The page is sent once.** A dashboard is saved in Home Assistant with a list of its entities, and its page goes to Portal. It is only sent again when you show or change the dashboard, or when it has to be renewed, such as after an update of the integration that changes how pages are made.
2. **The integration listens** for changes to the entities of the dashboards that are showing. It gathers changes for about a second.
3. **It checks that its own page is still on the screen,** then sends the current values of that dashboard to Portal, which passes them to the page. If something else is on the screen, it sends nothing, and leaves that screen alone until you show a dashboard on it again. On a [card in Home Assistant](cards.md), it puts the dashboard back instead.
4. **The page fills them in.** Elements with `data-entity` get the new value as text, or only as `data-state` for styling if they contain other elements, and pages with a script of their own get it through `ha.onUpdate`. The page is not made or loaded again.
5. **All values are also sent every 60 seconds,** changed or not. When a page has had values and then gets none for 200 seconds, it shows "Not live" with the time of the last update, at most about 10 seconds later. The bar goes away with the next update.

## Calendar events

The state of a calendar in Home Assistant only has one event. So the integration reads the events itself and keeps them in a Portal store for that dashboard, which its page can read. It looks for changes about every five minutes, and also when the calendar's current or next event changes. An event that you add can therefore take some minutes to appear.

## To-do lists

The items of a list reach the screen in the same store as calendar events, as soon as the list changes. A tick goes the other way, through a second store that the page can write to. The integration waits on that store, and calls `todo.update_item`.

Anyone who can touch a screen can write anything into that store, so the integration does not trust it. It only takes a new status, `completed` or `needs_action`, for an item that exists, on a list that the dashboard shows and the assistant that made it may see. Everything else is thrown away. A tick from while the integration was not running is thrown away too.

## Weather forecasts

The state of a weather entity only has the current conditions. So the integration reads the forecast itself, about every 15 minutes, and sends it along with the values. This also works on Portal 0.4.3 and with a limited key. If the entity has no daily forecast, the days are made from its forecast by day and night, or by hour. While the entity is unavailable, the last forecast stays, without the days that have passed.

Portal accepts 64 KiB of values for a screen. If a dashboard has more, the hourly forecasts are left out first, and then the daily ones.

## Cameras

Pictures and video don't go through Portal. The page gets the camera's addresses in Home Assistant along with the values, and the screen loads the video from there, or straight from the camera with WebRTC. Home Assistant only starts a stream when a page asks for it, which is when the video can be seen. The addresses change every five minutes.

[Devices without a browser](screens.md#devices-without-a-browser) are the exception. Portal draws their pages on its server, where a page can't reach your home network. So Home Assistant takes a picture and sends that to Portal along with the values, at most every 10 seconds, and Portal keeps the latest one with them.

## What a screen may show

- **A dashboard that an assistant made** only shows entities that are exposed to that assistant. If you stop exposing one, it shows as unavailable from the next time values are sent, which is within about a minute. The events of a calendar go at the next check for changes.
- **A dashboard that an automation made** with `make_dashboard` can show any entity.
- **Attributes that can hold credentials** are left out, such as access tokens. A camera is the exception: a page that may show it gets [addresses that work for ten minutes at most, or a picture](#cameras).
