# What you can do with it

Describe what you want to see, and AI makes it. These are prompts to copy, not a list of templates: change them, or ask for something else.

Use the names of your own screens and devices. The screenshots are examples, with made-up homes, people and events. AI words and draws things its own way, so your result will differ.

**Where to ask:** in the AI app that you [connected](../README.md#3-connect-your-ai), such as Claude. Turn on Portal in the chat, and start with "Use Portal to make a live Home Assistant dashboard". Otherwise the app can write the values into the page as they are at that moment, and a door that says "locked" stays that way. [Home Assistant's assistant](../README.md#advanced-use-home-assistants-assistant) takes the prompts as they are, also by voice.

Expose the entities that you want to show. If AI picks the wrong device, use the exact name from Home Assistant.

## Displays with live values

AI makes the page once. After that, Home Assistant [keeps the values up to date](how-it-works.md).

### A page that looks like your house

> Design a page called House for the kitchen tablet. Draw our house in the evening, with a red roof and a window each for the living room, the kitchen and the bedroom. Light up a window when the light in that room is on. Make the front door green when it is locked and red when it is not, and write its state on it.

![Drawing of a house at night with a red roof. The windows of the living room and the kitchen are lit, the bedroom window is dark, and the green front door says "Locked"](images/house.png)

**Needs:** a lock on the front door, and a light in each room. AI writes the page itself, so this takes longer. Every try looks different, and it depends on the model.

To adjust it, ask for the change: "Make the windows on House bigger."

### A storybook home view

> Design a hand-painted storybook cottage dashboard called Storybook Home for the hall tablet. Match the sky, clouds, rain, and moon to the sun and weather. Light up the windows and porch lantern when those lights are on, open the garage when it's open, add chimney smoke when the heat is on, and show a doorstep cat that curls up asleep when the kids are asleep. Add plaques for the front lock, front door, and garage, plus cards along the bottom for who's home, the family calendar, and house notes.

One page, which changes with your home: by day, at rainy dusk and at bedtime.

![Storybook cottage dashboard in sunny afternoon daylight, showing an open garage with a car inside, locked front door, Robin away, and upcoming calendar events](images/storybook-day.png)

![Storybook cottage dashboard at rainy dusk, showing falling rain, glowing windows, chimney smoke, an unlocked front door warning, and a reminder to take an umbrella](images/storybook-dusk.png)

![Storybook cottage dashboard on a clear starry night, showing fireflies, the cat asleep on the doorstep, lit windows, and a note that the kids are asleep](images/storybook-night.png)

**Needs:** the entities in the scene, exposed to Assist, such as `sun.sun`, the weather, locks, lights, people and a calendar.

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

Tap an item to tick it off, and tap it again to bring it back. Nothing can be added, renamed or deleted from a screen. Anyone who can touch the screen can do this, without signing in. On a [card](cards.md) the list is view only.

### The doors and locks, by the front door

> Show the locks of the front door and the back door, the garage door, the patio door, the hall window and the porch light on the hall tablet. Call it Doors.

![Dashboard called Doors with six tiles. The back door is unlocked and its tile is orange. The front door is locked, and the garage door, patio door and hall window are closed, in green. The porch light is on](images/doors.png)

**Needs:** locks, garage door or door covers, or sensors for doors and windows.

Their tiles are green when closed or locked, and orange when open or unlocked. Other covers, such as blinds and gates, have no color. Don't rely on a screen for security: check the door itself.

### A message over the screen

> Put "Dinner is ready" on the kitchen tablet.

![Banner that says "Dinner is ready" over the top of the family calendar](images/message.png)

**Needs:** a screen that is on.

The message goes away after some seconds, and what was there is still there. To choose how long, say so: "for two minutes".

### The doorbell camera when someone rings

First make a page, such as [House](#a-page-that-looks-like-your-house). Then:

> Add a pop-up to House with the live video of the front door camera. Show it for 30 seconds when someone presses the front doorbell.

**Needs:** the camera and the doorbell's button or event entity, both exposed to Assist, and a page that AI designed.

The video only plays while the pop-up is there. To show the camera over anything that is on a screen, also a page from another app, use [an automation](automations.md#cameras-and-doorbells) instead.

### Another dashboard at bedtime

First make the dashboard:

> Make a dashboard called Night on the bedroom tablet with the front door, the garage door and the living room light.

Then let an automation show it. Portal's tools can't make automations, so add it yourself in **Settings** > **Automations & scenes**. In a new automation, open the three-dot menu > **Edit in YAML**, and paste:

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

**Needs:** Home Assistant 2026.12 or later, a voice satellite, and a screen in [the same area](screens.md#voice-timers).

## Pages without values from your home

> Make a packing list for a beach weekend, and put it on the kitchen tablet with Portal.

![Page called Beach weekend with three lists: things to wear, for the beach and to bring](images/packing-list.png)

This suits things that don't change by themselves, such as a recipe, a plan or a list.

The page takes the place of a dashboard that was on the screen. To get the dashboard back, ask: "Show the Home Assistant dashboard Morning on the kitchen tablet."
