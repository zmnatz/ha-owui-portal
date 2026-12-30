# Open WebUI Portal for Home Assistant

> [!WARNING]
> # Alpha software
> **Expect bugs and breaking changes.** This integration is new and has been tried in very few homes. [Portal](https://github.com/open-webui/portal) itself is also alpha, so an update to either one can break your dashboards.
>
> - Back up Home Assistant before you install or update.
> - Don't rely on a screen for safety or security, such as whether a door is locked. Check the device itself.
> - Anyone who can see a screen can see what is on it.
> - This is a community project. Home Assistant and Open WebUI don't review or support it.

A Home Assistant custom integration that puts live dashboards on [Portal](https://github.com/open-webui/portal) screens. Ask for them through any voice satellite or Assist chat:

> Show the front lock, the garage and the weather on the kitchen tablet.

![A dashboard with six live tiles](screenshot.png)

**[See what you can do with it](docs/use-cases.md):** prompts to copy, with screenshots, and how values reach a screen.

- **Each paired viewer is a device,** with a connection sensor, [one that tells when it is frozen](#notice-a-frozen-screen), the dashboard it shows, a list to pick another from, a button to clear it, a notify entity for messages and [a speaker for announcements](#announcements).
- **Values stay live without AI.** Changes arrive within about two seconds. A page that stops getting updates says "Not live" after about three minutes.
- **Each dashboard is a device too,** so you can [delete it](#delete-a-dashboard) like any other. Home Assistant calls it a Portal there and on cards, because it has dashboards of its own.
- **Dashboards also fit on a card** in Home Assistant itself, [on any device](#show-a-dashboard-on-a-card).
- **Weather shows the days ahead,** with the high and low of each, if your weather integration has a forecast.
- **Calendars show their events,** as an agenda or in a design of your own. This needs Portal 0.5.0.
- **To-do and shopping lists can be ticked off** on the screen, and stay in step with Home Assistant.
- **Voice timers count down** on the screen in the same room as the voice satellite. This needs Home Assistant 2026.12.
- **Cameras play live,** in [a pop-up when someone rings](#cameras-and-doorbells) or in a page of your own.
- **An assistant can only show what it can see:** the entities exposed to Assist.
- **Screens are shared.** Before each update the integration checks that its own page is still showing. When another agent has put up a page, it stops.

## Install

There are two ways:

- **[With the app](#install-everything-with-the-app)**, if you don't have Portal yet and run Home Assistant OS. It installs Portal and this integration, and connects them without an API key.
- **The integration only**, below, if Portal already runs somewhere.

### Install everything with the app

[![Add the app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app)

1. Select the button. By hand, add the repository `https://github.com/zmnatz/ha-owui-portal#app`, including `#app`, in the app store.
2. Install **Open WebUI Portal** and start it. The first install can take a few minutes.
3. Restart Home Assistant when it asks.
4. Portal is now connected. It needs no address or key.

   If you already have the integration from the Marketplace, update it there first. The app leaves that copy alone, and needs version 0.2.0 or later.
5. [Add your screens](#add-screens), then continue from [step 4](#4-let-your-assistant-use-it).
6. To use Portal from Open WebUI or another AI app too, [add it over MCP with OAuth](#add-it-to-open-webui-with-oauth).

#### Open Portal's Admin page

You don't need it for daily use. It manages Portal itself, such as its screens and API keys. You must be a Home Assistant administrator, on your home network. Open it in any of these ways:

- **Open Web UI** on the app's page. It also has links to open Admin in a new tab, and to use the browser as a screen.
- Your Home Assistant address followed by `/portal/admin`, such as `https://home.example.com/portal/admin`.
- **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure** (the gear) > **Open Portal's Admin page**, if you use the app.

Your Home Assistant login lets you in. If the browser doesn't have one, for example because you did not select **Keep me logged in**, the page has a button to sign in. That adds a login to your Home Assistant profile, where you can also end it. Once that login ends, or is no longer an administrator's, Admin closes too.

Portal also wants its admin key. Home Assistant adds the one it has, so you don't type it. If you gave the integration a [limited key](#2-create-a-portal-key), Admin asks you for the admin key. It also asks after **Sign out** there: reload the page to get back in without it. That button does not sign you out of Home Assistant.

To choose your own key, set **Admin key** in the app's **Configuration** tab. If you don't see it, turn on the switch for unused optional options. Save and restart the app. Home Assistant learns the new key by itself, and your screens stay approved. **Configure** shows the key, for other apps that need it.

The key manages all of Portal, so don't share it. If your Home Assistant address starts with `http://`, logins and keys are sent without encryption, so only use it on a network you trust.

### Install the integration only

You need:

- Home Assistant 2026.11 or later.
- A running [Portal](https://github.com/open-webui/portal) server that Home Assistant can reach, with at least one paired viewer.
- A conversation agent that uses an LLM, such as Google Gemini. Home Assistant's built-in agent can't use these tools.

### 1. Add it from the Marketplace

You must be a Home Assistant administrator, with a GitHub account.

1. Select the button:

   [![Open this repository in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration)

   If it doesn't open the repository, add it by hand:
   1. Go to **Settings** > **Marketplace** and select **Add from link** in the upper-right corner.
   2. Under **GitHub link**, enter `https://github.com/zmnatz/ha-owui-portal`, then select **Add**. If it asks for a **Type**, choose the integration type and select **Add** again.
   3. Open **Open WebUI Portal** in the list.
2. The first time, Home Assistant asks you to accept a warning about community content, and to connect GitHub. Select **Continue**, open the GitHub link, and enter the code it shows.
3. Select **Install**, check the version, and select **Install** again.
4. Restart Home Assistant if it asks. The request is in **Settings** > **System** > **Repairs**.

### 2. Create a Portal key

Choose one:

- **Portal's admin key.** New screens are discovered in Home Assistant, and you add them there. It can manage all of Portal.
- **A limited key.** In Portal's Admin (`/admin`) > **API Keys**, create a key named `Home Assistant` and select the viewers it may use. You then approve new screens in Portal, and add them to the key.

### 3. Set up the integration

[![Add the integration to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=openwebui_portal)

Or go to **Settings** > **Devices & services** > **Add integration** > **Open WebUI Portal**.

Enter Portal's address and the key. Each viewer becomes a device. Give it an area, so that "show it here" works from a satellite in the same room.

### 4. Let your assistant use it

In **Settings** > **Voice assistants**:

1. Open your assistant and set **Conversation agent** to one that uses an LLM. Turn on **Prefer handling commands locally** to keep simple commands fast.
2. Open that agent's settings and check that **Device control** is on. The tools appear there.
3. On the **Expose** tab, expose the entities you want to show. An assistant may also be able to control what you expose, including locks.

### 5. Try it

In Assist chat, before you try it by voice: "Show the garage door on the kitchen tablet."

If it answers "I am not aware of any area called kitchen tablet", the assistant is still using the built-in agent. Go back to step 4.

### Without the Marketplace

Copy `custom_components/openwebui_portal` to `/config/custom_components/` and restart Home Assistant. Then continue from step 2. To update, replace the folder, then restart as [below](#update-or-remove).

### Update or remove

- **Update:** updates appear in **Settings** > **Updates**. Once the new version is installed, Home Assistant offers a restart there too, within a minute.
- **Remove:** open the repository in the Marketplace, then select the three-dot menu > **Uninstall**.

### Add screens

On the screen, open your Home Assistant address followed by `/portal`, such as `https://home.example.com/portal`. It shows a code. Within about 15 seconds the screen is discovered in **Settings** > **Devices & services**. Select **Add**, check that the code is the same, and choose a name and area.

This needs Portal's admin key, which the app sets up for you. To change the key later, [set your own in the app](#open-portals-admin-page). Without the app, open the integration's three-dot menu > **Reconfigure**.

This address works for any Portal that the integration is connected to. The screen needs no Home Assistant login, so it only opens on your home network. If Home Assistant is behind a reverse proxy, it must be [set up to see the real addresses](https://www.home-assistant.io/integrations/http/#reverse-proxies). For several screens in one browser, such as frames side by side on a Home Assistant dashboard, add a name of your choice to each address: `/portal?screen=left`, `/portal?screen=right`. Use lowercase letters and digits. Each is added as a screen of its own.

Trusted mode is not available there, and [Admin](#open-portals-admin-page) has its own address. A screen that was added at Portal's own address has to be added again.

## Ask for

The [use cases](docs/use-cases.md) have prompts for making dashboards, designing pages and showing messages. Once you have a dashboard:

| Say | What happens |
| --- | --- |
| "Add the garage to Morning" | Changes it on every screen that shows it |
| "Show Morning in the hall" | Shows a saved dashboard, by screen or area |
| "Clear the kitchen tablet" | Clears it, and keeps the dashboard |

## Pick what a screen shows

Each screen's device has a **Show** list. Use it on a Home Assistant dashboard, in a scene, or with `select.select_option`. It has:

- the dashboards you made through Home Assistant, which stay live;
- the pages that Portal saved, for this screen and your others, such as those that another AI app made. They are shown as they were saved. With the same title, the screen's own page and then the newest one is listed. A page without a title is left out.

## Show a dashboard on a card

The **Portal** card shows one of the dashboards you made here, live, inside a Home Assistant dashboard. It looks the same on a wall tablet, a laptop and in the phone app, also away from home. When an assistant or an automation changes the dashboard, every card and every screen that shows it follows.

![Two Portal dashboards on cards in Home Assistant](docs/images/card.png)

1. On your Home Assistant dashboard, select **Edit** > **Add card**, and search for **Portal** under **By card**. If it isn't there, reload the page.
2. Pick a Portal that you already made, or [describe a new one](#describe-a-dashboard-in-the-cards-editor).
3. Save.

> [!IMPORTANT]
> **Everyone who can sign in to Home Assistant and opens the card sees everything on it,** including entities that they can't see otherwise.

Good to know:

- **It needs Portal's admin key.** The card's editor says so when Home Assistant has a [limited key](#2-create-a-portal-key).
- **An administrator has to open a new card once.** The preview in the editor counts. After that it works for everybody.
- **Change it like any other.** "Add the garage to Morning" changes the cards too. To put a dashboard that is on a card on a screen as well, name the screen.
- It has no screen to add. Behind the scenes, Home Assistant makes a viewer in Portal for each dashboard that a card uses. In Portal's Admin, and to AI apps that you connected [over MCP](#mcp), it is called "Card: Morning". If another app shows something else on it, the dashboard is back within about a minute.
- That viewer is deleted along with the dashboard, and after 30 days in which no card showed it. An administrator then has to open the card once more.
- Pages can't be tapped or scrolled, so to-do lists on a card are view only. Pages that other AI apps made can't be picked, because they have no live values.
- Each card keeps a connection open. At an address that starts with `http://`, browsers allow about six at a time, so use at most four of these cards on one view.

### Describe a dashboard in the card's editor

You don't need a screen for this. In the card's editor, write what you want to see, pick an assistant and select **Create**. It can take a minute or more. You get a live preview, as large as the card.

![A described dashboard in the card's editor, with its preview](docs/images/describe.png)

To change one that you already have, pick it and select **Edit this Portal**. Write what should be different, look at the preview, and select **Save changes**. With another name it is saved as a new one.

Descriptions to start from:

- "The weather, the garage and the family calendar, like a train station board"
- "Are all doors locked? Large and green if they are, and red with the names of the open ones if not"
- "The temperature in every room as a simple floor plan, in soft colors"

Then:

- **Change it:** write what should be different, such as "Make the clock bigger".
- **Use this:** saves it under the name you see, and puts it on the card. From then on it is a dashboard like any other, also for other cards and screens. If the name is taken, it asks before it replaces that dashboard.
- **Discard:** leaves nothing behind. Closing the editor does the same within a minute.

The assistant must use AI and have **Assist** selected under **Control Home Assistant** in its settings, as in [step 4](#4-let-your-assistant-use-it). The editor says what to change if it can't do this.

- **AI is only used while you describe.** Opening the dashboard later costs nothing.
- **Your text and the names and states of the entities exposed to Assist go to the assistant.** The editor says when that is, or may be, a cloud service.
- **It can only read from your home and make this dashboard.** Home Assistant can't make sure of that for assistants from custom integrations. With those the editor warns you, because your text could also make them do something else, such as unlock a door.

### Delete a dashboard

- **As a device:** go to **Settings** > **Devices & services** > **Open WebUI Portal**, open the dashboard's device, and select **Delete** in its menu.
- **In the card's editor:** pick it and select **Delete this Portal**.

Both delete it for good, and clear the screens and cards that show it. This needs a connection to Portal.

## Automations

`openwebui_portal.make_dashboard`, `show_dashboard` and `delete_dashboard` do the same from automations, and `show_camera` [shows a camera for a while](#cameras-and-doorbells). They can use any entity, exposed or not.

```yaml
action: openwebui_portal.show_dashboard
data:
  name: Morning
  device_id: <the viewer's device>
```

With `html`, `make_dashboard` shows your own page. `<span data-entity="lock.front"></span>` becomes that entity's live state, and `data-attribute` picks an attribute.

For a calendar in `entities`, the page gets its events in a script:

```html
<script>
ha.onUpdate(states => {
  for (const event of states['calendar.family']?.events ?? []) console.log(event.start, event.summary);
});
</script>
```

They have `start`, `end`, `summary` and `location`, and run from this month to the end of the month after next. An all-day event has dates without a time, and ends on the day after its last. See [how they reach the screen](docs/use-cases.md#calendar-events).

For a weather entity, the page gets the forecast the same way:

```html
<script>
ha.onUpdate(states => {
  for (const day of states['weather.home']?.forecast?.daily ?? []) console.log(day.datetime, day.condition, day.temperature, day.templow);
});
</script>
```

`daily` has up to eight days from today. `temperature` is the high and `templow` the low. If the entity has an hourly forecast, `hourly` has the next 24 hours. Both can also have `precipitation_probability`, `precipitation`, `wind_speed` and `humidity`. Everything but `datetime` can be missing. See [how it reaches the screen](docs/use-cases.md#weather-forecasts).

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

### Cameras and doorbells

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
- **It comes from Home Assistant or the camera, not from Portal.** Portal stores no pictures or video. It only gets addresses, which stop working after ten minutes at most. Anyone who can use Portal's API for that screen can read them.
- **Open the screen at [your Home Assistant address](#add-screens).** At Portal's own address, the screen must also be able to reach the address set in **Settings** > **System** > **Network**. A page at `https://` can't load video from `http://`.
- **Video needs more of a tablet and your network than a page does,** so only show it when there is something to see.

## Notice a frozen screen

A tablet's browser can hang while Portal still lists it as connected. So every two minutes the integration sends each connected screen something invisible that it must answer. After two misses in a row, its **Frozen** sensor turns on. It is unknown while the screen is not connected.

What gets a screen going again depends on the tablet. If Home Assistant can restart its browser or kiosk app, let an automation do that:

```yaml
alias: Restart a frozen kitchen tablet
triggers:
  - trigger: state
    entity_id: binary_sensor.kitchen_tablet_frozen
    to: "on"
actions:
  - action: button.press
    target:
      entity_id: button.kitchen_tablet_restart_browser
```

## Announcements

Each screen has a **Speaker**, a media player for short sounds. Use it with any text-to-speech engine:

```yaml
action: tts.speak
target:
  entity_id: tts.home_assistant_cloud
data:
  media_player_entity_id: media_player.kitchen_tablet_speaker
  message: Dinner is ready
```

- **Browsers block sound at first.** The action then fails and says so. Tap the screen once after the page loads, or allow autoplay in the browser. Kiosk browsers often have a setting for it.
- It plays speech, files from **Media** and web addresses, up to 1 MB, which is about a minute. It is not for music: there is no pause or volume. Use the tablet's own volume.
- The dashboard stays up while it plays.

## Voice timers

On Home Assistant 2026.12 or later, a timer that you set on a voice satellite counts down on the screen in the same area. It appears over the bottom corner of the dashboard, shows several timers together, says "Done" for 20 seconds when one finishes, and then goes away.

- **Both need an area.** Give the satellite's device and the screen the same area. Without that, nothing is shown. An area set on the timer list itself counts instead of the device's.
- **A screen that shows another app's page is left alone.** Timers only go over dashboards from Home Assistant, and over empty screens.
- **It is on by default,** because it only appears in the room where someone set a timer, leaves the dashboard up and removes itself. To turn it off, open **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure** > **Voice timers**.
- **The screen counts by itself,** so its clock must be right.
- It also works with a [limited key](#2-create-a-portal-key), on the screens that the key may use.

## MCP

[Open WebUI](#add-it-to-open-webui-with-oauth), [Claude](#add-it-to-claude), [ChatGPT](#add-it-to-chatgpt), [Gemini](#add-it-to-gemini) and [other AI apps](#other-ai-apps) can use Portal through Home Assistant, over MCP. You sign in with OAuth, so there is no key or token to copy.

You need:

- Home Assistant 2026.12 or later, and an administrator's login for it;
- the integration connected to Portal, which the app does for you.

### Add it to Open WebUI with OAuth

These steps are for Open WebUI 0.14.3. You also need:

- to be an Open WebUI administrator;
- Open WebUI at a public HTTPS address, set as its `WEBUI_URL`. If it only has a local or `http://` address, [use a token](#use-a-token-instead).

1. In Home Assistant, go to **Settings** > **System** > **Network** and note your Home Assistant address. Use this exact address in step 3.
2. In Open WebUI, go to **Admin Panel** > **Settings** > **Integrations**. Under **Tools**, add a connection to **Connectors** and choose **MCP**.
3. Fill in:

   | Field | Value |
   | --- | --- |
   | Name | `Portal` |
   | URL | Your Home Assistant address followed by `/api/openwebui_portal/mcp`, such as `https://home.example.com/api/openwebui_portal/mcp` |
   | Auth | **OAuth 2.1 (CIMD)** |

4. Select **Register Client**. The badge changes from **Not Registered** to **Registered**.
5. Save the connection, then save the page.
6. In a chat, open the tools menu below the message box and select **Portal**. Sign in to Home Assistant when it asks.
7. Turn on **Portal** in the same menu, and ask what is on your screens.

At first only Open WebUI administrators can use the connection. Each person signs in for themselves, and must be a Home Assistant administrator.

If **Register Client** says that the server doesn't accept Client ID Metadata Documents, the address in **URL** is not the one from step 1, or Home Assistant is older than 2026.12.

### Before you add it to Claude, ChatGPT or Gemini

> [!NOTE]
> Claude has been tried with Portal, and works. **ChatGPT and Gemini are untested:** the maintainer has no subscription for either, so their steps come from each app's own documentation, checked in December 2026. If one doesn't work, please [open an issue](https://github.com/zmnatz/ha-owui-portal/issues/new).

These apps connect from the internet, not from your home network. You need:

- Home Assistant 2026.12 or later. Older versions lack parts of the sign-in that these apps look for.
- [Remote access](https://www.home-assistant.io/docs/configuration/remote/) to Home Assistant, at an `https://` address with a domain name. Claude also needs the standard port, 443. Screens still only open on your home network.
- An administrator's login for Home Assistant. Another login can sign in, but every request is then refused.

**This gives the app access to Home Assistant itself,** not only to Portal: it signs in as you. Only connect apps you trust.

To get the server URL, go to **Settings** > **Devices & services** > **Open WebUI Portal** in Home Assistant and select **Configure** (the gear). It shows the URL to copy and an **Add to Claude** link. If your external address doesn't suit an app, it says why.

By hand, the server URL is your external Home Assistant address followed by `/api/openwebui_portal/mcp`, such as `https://home.example.com/api/openwebui_portal/mcp`.

### Add it to Claude

The Free plan allows one custom connector. On Team and Enterprise, an owner must add it for the organization, so step 1 is different.

1. In Home Assistant, open **Configure** as above and select **Add to Claude**. Claude opens with the name and URL filled in.

   **On Team and Enterprise,** an owner copies the server URL and adds it in [Organization settings > Connectors](https://claude.ai/admin-settings/connectors) instead. Members then start at step 3, from [their connectors](https://claude.ai/customize/connectors/yours).

   By hand, go to [Claude's connectors](https://claude.ai/customize/connectors), select **Add** > **Add custom connector**, and enter the server URL.
2. Check that the URL is yours, and select **Continue** if it is shown. Keep the sign-in settings that Claude detects. If it asks for an OAuth client, choose Claude's own (CIMD), not automatic registration.
3. Select **Add** if you are adding it, then **Connect**, and sign in to Home Assistant.
4. In a chat, select **+** > **Connectors** and turn on **Portal**.

**Check it:** ask "Which screens does Portal have?" Claude should use a Portal tool and name your screens.

To make the link yourself, replace `home.example.com` in this one:

```
https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Portal&connectorUrl=https%3A%2F%2Fhome.example.com%2Fapi%2Fopenwebui_portal%2Fmcp
```

See also [Claude's documentation](https://claude.com/docs/connectors/custom/remote-mcp).

### Add it to ChatGPT

**Untested.** If it doesn't work, please [open an issue](https://github.com/zmnatz/ha-owui-portal/issues/new).

Use ChatGPT on the web. Its documentation names no plans, but a workspace can restrict custom servers.

1. Go to [chatgpt.com/plugins](https://chatgpt.com/plugins), select the plus button, then **Add custom MCP server**.
2. Enter the name `Portal`. Under **Connection**, enter the server URL in **Server URL**.
3. For authentication, choose **OAuth**. If it asks how to register, choose client ID metadata documents (CIMD).
4. Read the warning, select **I understand and want to continue**, then **Create as a plugin**.
5. Install the plugin, and sign in to Home Assistant when it asks.

**Check it:** in a new chat, type `@`, select **Portal**, and ask which screens it has. ChatGPT should use a Portal tool and name your screens. It asks before it changes something.

See also [ChatGPT's documentation](https://developers.openai.com/api/docs/guides/developer-mode).

### Add it to Gemini

**Untested, and it may not work.** If it doesn't, please [open an issue](https://github.com/zmnatz/ha-owui-portal/issues/new). Google's documentation [says that it needs dynamic client registration](https://developers.google.com/connected-apps/mcp/oauth), which Home Assistant doesn't have, even for servers with client ID metadata documents, which it does have. [Another page](https://developers.google.com/connected-apps/gpc/perform-the-steps) says that Google checks for those documents first.

You must be 18 or over and in the US, use Gemini in English with a personal Google Account, and have **History** on. You add the app on the web. After that it is in the mobile app too.

1. Go to [gemini.google.com](https://gemini.google.com) and select **Settings** > **Connected Apps**. If it isn't there, look under **Personal Intelligence**.
2. Under **Custom apps**, enter the server URL. If you already have a custom app, select **Add a custom app** first.
3. Select **Next**, follow the instructions, and sign in to Home Assistant.

If Gemini asks for credentials under **Advanced features**, stop there. Home Assistant has no client ID or secret to give you.

**Check it:** in a chat, type `@`, select the app you added, and ask which screens Portal has. Gemini should name your screens. It asks before it changes something.

See also [Gemini's documentation](https://support.google.com/gemini/answer/17209137?hl=en).

### If an app can't connect

| What happens | Why |
| --- | --- |
| The app can't reach the server | It must be reachable from the internet. A `.local` name, a local IP address or a VPN address doesn't work. A firewall or a login page in front of Home Assistant can also block the app. |
| Registration fails | Home Assistant is older than 2026.12, the URL isn't Home Assistant's own external address, or the app only supports dynamic client registration. |
| You can sign in, but no tools appear | The login isn't an administrator's, or the integration isn't connected to Portal. |

### Other AI apps

- **Address:** your Home Assistant address, followed by `/api/openwebui_portal/mcp`
- **Type:** Streamable HTTP
- **Sign-in:** OAuth. The app must support OAuth with client ID metadata documents. Home Assistant has no dynamic client registration.

### Use a token instead

If the app can't sign in with OAuth, create a long-lived access token in your Home Assistant profile > **Security**, and give it to the app as the bearer token. In Open WebUI, set **Auth** to **Bearer**, paste the token, and skip **Register Client** and signing in. Everyone you give the connection to then uses your token, and controls all of Portal through it, so choose them with care.

### Good to know

- It offers everything the integration's own Portal key allows. Either way of signing in also gives access to Home Assistant itself, so only connect apps you trust.
- An app that runs in the cloud can only connect if your Home Assistant is reachable from the internet.
- **Apps can make dashboards with live values too.** Next to Portal's own tools, this address has tools to list the entities that you exposed to Assist, and to make a dashboard with them. It is saved in Home Assistant like any other. A page that the app sends with Portal's own `set_portal` tool gets no live values.
- This lets the app read the states of all entities that you exposed to Assist.
- This is not an ingress address. Ingress only accepts a browser session from Home Assistant's own pages, which MCP apps don't have.

## Limits

- The only thing a person at a screen can do is [tick off to-do items](docs/use-cases.md#the-shopping-list). Nothing else can be tapped to control your home.
- Screens have no Home Assistant login, so anyone who can touch one can tick and untick the lists on it. Ticking needs Portal 0.5.0 or later, with approval of new screens. Without these, lists are view only.
- Portal can list a tablet as connected for a while after it drops off the network, and so can its connection sensor. When an assistant shows something, the integration checks that the screen responds, and [every two minutes](#notice-a-frozen-screen) besides.
- Tested with Portal 0.5.2, which the app includes, and 0.4.3. On 0.4.3, calendars only show their current or next event.
- With a limited key, calendar events and ticking need one that can write to all stores.
- Portal is an alpha project, so an update there can break this.

## Test

`./test.sh` runs the tests against a real Portal server, which it starts with `uvx`. Set `PORTAL_COMMAND='uvx oportal@0.4.3'` to use another version. The test harness trails Home Assistant by a release or two.

`tests/screenshots.py` takes the screenshots of the use cases again. The top of the file says how.

## Test develop in Home Assistant

Every push to `develop` builds the app with that integration, on the generated [`app-develop`](https://github.com/zmnatz/ha-owui-portal/tree/app-develop) branch. Home Assistant sees it as a separate app, with its own key, screens and saved pages. Only run one of the two: they use the same port and the same integration folder.

1. Back up Home Assistant. If the integration came from the Marketplace or HACS, remove it there, or the app leaves that copy alone.
2. If you have the released app, stop it and turn off **Start on boot**.
3. Delete the **Open WebUI Portal** entry in **Settings** > **Devices & services**.
4. Add the app repository:

   [![Add the develop app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app-develop)

   By hand, add `https://github.com/zmnatz/ha-owui-portal#app-develop`, including `#app-develop`, in the app store.
5. Install **Open WebUI Portal (develop)**, start it, and restart Home Assistant when it asks.

New builds show up as updates, such as `0.2.3.57`. To get one at once, select **Check for updates** in the app store. To go back, stop the develop app and turn off its **Start on boot**, delete the entry again, start the released app and restart Home Assistant. If Portal is then offered under **Discovered**, select **Add**.

## Contribute and release

The repository follows gitflow. Branch from `develop`, and open pull requests into it, for the integration and the app alike. `main` is the latest release. See [branching and labels](docs/agents/branching.md). A change that users notice gets a line in the [changelog](CHANGELOG.md), which also becomes the release notes.

Dependabot watches the Portal version in `requirements-portal.txt`. A new one becomes an issue labelled `ready-for-agent`.

To release, run **Actions** > **release** > **Run workflow**. It opens a pull request from `release/<version>` into `main`. Merging it, with a merge commit, tags the version, publishes the GitHub release and merges `main` back into `develop`. This needs the `RELEASE_TOKEN` [secret](https://github.com/zmnatz/github-workflows#the-token).

The app is in [`portal/`](portal) and has the same version. Releasing updates the [`app`](https://github.com/zmnatz/ha-owui-portal/tree/app) branch, which Home Assistant installs it from. To test the app, run `python3 tests/app/test.py`, which needs Docker.

