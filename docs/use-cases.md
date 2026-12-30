# What you can do with it

Prompts to copy, what each one gives you, and [how the values on a screen stay up to date](#how-values-reach-a-screen).

Change the names in the prompts to those of your own screens and devices. The homes, people and events in the screenshots are made up.

**Where you type matters:**

| You type in | You get |
| --- | --- |
| Home Assistant's assistant, by voice or in Assist chat | A dashboard with live values: [the examples below](#ask-home-assistants-assistant) |
| Claude, ChatGPT, Open WebUI or another app that is [connected over MCP](../README.md#mcp) | Either: [a dashboard with live values](#with-live-values), or a page that stays as the app made it |

## Ask Home Assistant's assistant

Type these in Assist chat, or say them to a voice satellite. [Set up your assistant](../README.md#4-let-your-assistant-use-it) first: it must use an LLM, and you must expose the entities that you want to show.

An assistant can word things its own way, so your result can differ from the screenshot. If it picks the wrong device, use the exact name from Home Assistant.

### A dashboard for the morning

> Make a dashboard called Morning on the kitchen tablet with the weather, my commute, the front door and the garage door. Add the note "Trash goes out today".

![Dashboard called Morning in the morning, with the note "Trash goes out today" and four tiles: partly cloudy and 54°F with the forecast for five days, a commute of 24 minutes, front door locked and garage door closed](images/morning.png)

**Needs:** a weather entity, and a sensor with your travel time, such as one from the [Waze Travel Time](https://www.home-assistant.io/integrations/waze_travel_time/) integration.

The weather tile shows the current conditions, and the next few days if the entity has a forecast. The note is fixed text, and stays until you change the dashboard.

### The family calendar

> Put the family calendar on the kitchen tablet, and call it Family calendar.

![Agenda of a calendar called Family. Today: swimming lesson at 4:00 PM and dinner with Robin at 6:30 PM. Tomorrow: library books due, and dentist for Alex at 9:15 AM](images/family-calendar.png)

**Needs:** a calendar in Home Assistant, and Portal 0.5.0 or later that asks for approval of new screens. With a limited Portal key, the key must be able to write to all stores. Without these, only the current or next event is shown.

It lists what is coming up, for as many days as fit.

### The shopping list

> Put the shopping list on the kitchen tablet, and call it Shopping.

![Dashboard called Shopping with a checklist: milk, bread and coffee still to buy, and eggs ticked off](images/shopping-list.png)

**Needs:** a to-do list in Home Assistant. To tick from the screen, Portal 0.5.0 or later that asks for approval of new screens, and with a limited Portal key, one that can write to all stores. Without these the list is view only, and shows up to 30 items.

Tap an item to tick it off, and tap it again to bring it back. Nothing can be added, renamed or deleted from a screen. Anyone who can touch the screen can do this, without signing in. On a [card](../README.md#show-a-dashboard-on-a-card) the list is view only.

### The doors and locks, by the front door

> Show the locks of the front door and the back door, the garage door, the patio door, the hall window and the porch light on the hall tablet. Call it Doors.

![Dashboard called Doors with six tiles. The back door is unlocked and its tile is orange. The front door is locked, and the garage door, patio door and hall window are closed, in green. The porch light is on](images/doors.png)

**Needs:** locks, garage door or door covers, or sensors for doors and windows.

Their tiles are green when closed or locked, and orange when open or unlocked. Other covers, such as blinds and gates, have no color. Don't rely on a screen for security: check the door itself.

### A page that looks like your house

> Design a page called House for the kitchen tablet. Draw our house in the evening, with a red roof and a window each for the living room, the kitchen and the bedroom. Light up a window when the light in that room is on. Make the front door green when it is locked and red when it is not, and write its state on it.

![Drawing of a house at night with a red roof. The windows of the living room and the kitchen are lit, the bedroom window is dark, and the green front door says "Locked"](images/house.png)

**Needs:** a lock on the front door, and a light in each room. The assistant writes the page itself, so this takes longer and is better typed than spoken. The screenshot is one possible result: every try looks different, and it depends on the model.

Describe what should change, and when, as above. To adjust it, ask for the change: "Make the windows on House bigger."

### A storybook home view

> Design a hand-painted storybook cottage dashboard called Storybook Home for the hall tablet. Match the sky, clouds, rain, and moon to the sun and weather. Light up the windows and porch lantern when those lights are on, open the garage when it's open, add chimney smoke when the heat is on, and show a doorstep cat that curls up asleep when the kids are asleep. Add plaques for the front lock, front door, and garage, plus cards along the bottom for who's home, the family calendar, and house notes.

A custom page can draw its own scene and update everything in place as Home Assistant changes — day, rainy dusk, and bedtime on the same page:

![Storybook cottage dashboard in sunny afternoon daylight, showing an open garage with a car inside, locked front door, Robin away, and upcoming calendar events](images/storybook-day.png)

![Storybook cottage dashboard at rainy dusk, showing falling rain, glowing windows, chimney smoke, an unlocked front door warning, and a reminder to take an umbrella](images/storybook-dusk.png)

![Storybook cottage dashboard on a clear starry night, showing fireflies, the cat asleep on the doorstep, lit windows, and a note that the kids are asleep](images/storybook-night.png)

**Needs:** the entities you want reflected in the scene exposed to Assist (such as `sun.sun`, weather, locks, doors, garage cover, lights, climate, people, and a calendar). Pages this detailed are best typed in Assist chat or built from Claude or Open WebUI [connected over MCP](../README.md#mcp) using the live dashboard tools.

### A message over the screen

> Put "Dinner is ready" on the kitchen tablet.

![Banner that says "Dinner is ready" over the top of the family calendar](images/message.png)

**Needs:** a screen that is on. If it doesn't respond, the assistant tells you so.

The message goes away after 15 seconds, and what was there is still there. For another time, say so: "for two minutes".

### Another dashboard at bedtime

First make the dashboard:

> Make a dashboard called Night on the bedroom tablet with the front door, the garage door and the living room light.

Then let an automation show it. The assistant's Portal tools can't make automations, so add it yourself in **Settings** > **Automations & scenes**. In a new automation, open the three-dot menu > **Edit in YAML**, and paste:

```yaml
alias: Night dashboard at bedtime
triggers:
  - trigger: time
    at: "21:30:00"
actions:
  - action: openwebui_portal.show_dashboard
    data:
      name: Night
      device_id: <the bedroom tablet's device>
```

For the device, go back to the visual editor and pick the screen there.

![Dashboard called Night after 9 PM, with three tiles: front door locked, garage door closed and living room light on](images/bedtime.png)

**Needs:** a dashboard with this name. Make a second automation that shows Morning again when you get up.

## A kitchen timer

> Set a pasta timer for 9 minutes.

Say it to the voice satellite in the kitchen. The countdown appears on the kitchen's screen, over what is there.

![Dashboard with a timer called Pasta counting down in the bottom corner](images/timer.png)

**Needs:** Home Assistant 2026.12 or later, a voice satellite, and a screen in [the same area](../README.md#voice-timers).

## The doorbell camera when someone rings

Ask Home Assistant's assistant for a page that does it:

> Add a pop-up to House with the live video of the front door camera. Show it for 30 seconds when someone presses the front doorbell.

**Needs:** the camera and the doorbell's button or event entity, both exposed to Assist, and a page that the assistant designed, such as [House](#a-page-that-looks-like-your-house).

The video only plays while the pop-up is there. To show the camera over anything that is on a screen, also a page from another app, use [an automation](../README.md#cameras-and-doorbells) instead.

## Ask another AI app

Type this one in Claude, ChatGPT, Open WebUI or another app, not in Home Assistant:

> Make a packing list for a beach weekend, and put it on the kitchen tablet with Portal.

![Page called Beach weekend with three lists: things to wear, for the beach and to bring](images/packing-list.png)

**Needs:** the app [connected to Portal over MCP](../README.md#mcp).

This suits things that don't change by themselves, such as a recipe, a plan or a list.

The page takes the place of a dashboard that was on the screen. To get the dashboard back, ask Home Assistant's assistant: "Show Morning on the kitchen tablet."

### With live values

> Use Portal to make a live Home Assistant dashboard called Doors with my locks and the garage door, and put it on the kitchen tablet.

**Needs:** the app connected at your Home Assistant address, not at Portal's own, and the entities exposed to Assist.

The app finds your entities and makes the page once. After that, Home Assistant keeps the values up to date, as for a dashboard from its own assistant. If you had connected the app before this was added, it may have to reload its list of tools.

Say that it is for Home Assistant, as above. Otherwise the app can use Portal's own tool, which writes values into the page as they are at that moment. If a page says that a door is locked, check that it is one of these: ask Home Assistant's assistant which dashboards it has.

## How values reach a screen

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
3. **It checks that its own page is still on the screen,** then sends the current values of that dashboard to Portal, which passes them to the page. If something else is on the screen, it sends nothing, and leaves that screen alone until you show a dashboard on it again. On a [card in Home Assistant](../README.md#show-a-dashboard-on-a-card), it puts the dashboard back instead.
4. **The page fills them in.** Elements with `data-entity` get the new value as text, or only as `data-state` for styling if they contain other elements, and pages with a script of their own get it through `ha.onUpdate`. The page is not made or loaded again.
5. **All values are also sent every 60 seconds,** changed or not. When a page has had values and then gets none for 200 seconds, it shows "Not live" with the time of the last update, at most about 10 seconds later. The bar goes away with the next update.

### Calendar events

The state of a calendar in Home Assistant only has one event. So the integration reads the events itself and keeps them in a Portal store for that dashboard, which its page can read. It looks for changes about every five minutes, and also when the calendar's current or next event changes. An event that you add can therefore take some minutes to appear.

### To-do lists

The items of a list reach the screen in the same store as calendar events, as soon as the list changes. A tick goes the other way, through a second store that the page can write to. The integration waits on that store, and calls `todo.update_item`.

Anyone who can touch a screen can write anything into that store, so the integration does not trust it. It only takes a new status, `completed` or `needs_action`, for an item that exists, on a list that the dashboard shows and the assistant that made it may see. Everything else is thrown away. A tick from while the integration was not running is thrown away too.

### Weather forecasts

The state of a weather entity only has the current conditions. So the integration reads the forecast itself, about every 15 minutes, and sends it along with the values. This also works on Portal 0.4.3 and with a limited key. If the entity has no daily forecast, the days are made from its forecast by day and night, or by hour. While the entity is unavailable, the last forecast stays, without the days that have passed.

Portal accepts 64 KiB of values for a screen. If a dashboard has more, the hourly forecasts are left out first, and then the daily ones.

### Cameras

Pictures and video don't go through Portal. The page gets the camera's addresses in Home Assistant along with the values, and the screen loads the video from there, or straight from the camera with WebRTC. Home Assistant only starts a stream when a page asks for it, which is when the video can be seen. The addresses change every five minutes.

### What a screen may show

- **A dashboard that an assistant made** only shows entities that are exposed to that assistant. If you stop exposing one, it shows as unavailable from the next time values are sent, which is within about a minute. The events of a calendar go at the next check for changes.
- **A dashboard that an automation made** with `make_dashboard` can show any entity.
- **Attributes that can hold credentials** are left out, such as access tokens. A camera is the exception: a page that may show it gets [addresses that work for ten minutes at most](#cameras).
