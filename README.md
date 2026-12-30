# Open WebUI Portal for Home Assistant

**Describe a display. AI makes it and puts it on a screen in your home, with live values from Home Assistant.**

> Design a storybook cottage for the hall tablet. Match the sky to the weather, light up the windows when the lights are on, and show who's home and the family calendar.

![A drawn cottage at rainy dusk with lit windows, an unlocked front door warning, the forecast, who is home and the family calendar](docs/images/storybook-dusk.png)

This is not a set of ready-made dashboards. The page above is an example of what [a prompt](docs/use-cases.md#a-storybook-home-view) can give, and every result is different. Ask for something else and you get something else:

| "Draw our house. Light up a window when the light in that room is on." | "Put the shopping list on the kitchen tablet." | In Claude or another AI app: "Make a packing list for a beach weekend." |
| --- | --- | --- |
| ![Drawing of a house at night with two lit windows and a green, locked front door](docs/images/house.png) | ![Checklist with milk, bread and coffee, and eggs ticked off](docs/images/shopping-list.png) | ![Page with three lists: to wear, for the beach and to bring](docs/images/packing-list.png) |

**[More prompts to copy](docs/use-cases.md)**

> [!WARNING]
> **Alpha software. Expect bugs and breaking changes,** here and in Portal itself.
>
> - Back up Home Assistant before you install or update.
> - Don't rely on a screen for safety or security, such as whether a door is locked. Check the device itself.
> - Anyone who can see a screen can see what is on it.
> - This is a community project. Home Assistant and Open WebUI don't review or support it.

## What is what

| | What it is |
| --- | --- |
| **[Portal](https://github.com/open-webui/portal)** | A server that shows pages made by AI on any screen with a browser, such as an old tablet. It is made by Open WebUI. On its own it knows nothing about your home. |
| **This repository** | Connects Portal to Home Assistant. It has an **integration**, which gives AI the tools to make displays and keeps their values live, and an **app**, which runs Portal for you. |
| **Your AI** | Makes the display. Use the assistant in Home Assistant, or a separate app such as Claude, ChatGPT or [Open WebUI](https://github.com/open-webui/open-webui). |

You don't need Open WebUI, the chat app, to use Portal.

```mermaid
flowchart LR
  you[You] -- "a prompt" --> ai[Your AI]
  ai -- "makes the page, once" --> ha[Home Assistant<br>with this integration]
  ha -- "the page, then live values" --> portal[Portal]
  portal --> screens[Your screens]
```

AI only makes the page. After that, Home Assistant [keeps the values live](docs/how-it-works.md) without it, within about two seconds. A display made this way is saved under a name, and called a **dashboard** in this guide.

## What you can do

- **[Make any display from a prompt](docs/use-cases.md),** by voice or by typing, and change it the same way.
- **Show it on a screen,** or on [a card in Home Assistant](#show-a-dashboard-on-a-card).
- **Tick off to-do and shopping lists** on the screen.
- **See [voice timers](docs/screens.md#voice-timers)** count down in the room where you set them.
- **Send [messages](docs/use-cases.md#a-message-over-the-screen) and [announcements](docs/screens.md#announcements)** to a screen.
- **[Automate it](docs/automations.md),** such as another display at bedtime.

## Install

You need Home Assistant 2026.11 or later. To ask its own assistant, you also need a conversation agent that uses an LLM, such as Google Gemini. The built-in agent can't make displays.

- **[With the app](#install-everything-with-the-app)**, if you run Home Assistant OS and don't have Portal yet. It installs Portal and this integration, and connects them.
- **[The integration only](#install-the-integration-only)**, if Portal already runs somewhere.

### Let an AI walk you through it

If you run Home Assistant OS, paste this into Claude, ChatGPT, Open WebUI or another AI app that can open links:

```text
Walk me through setting up Open WebUI Portal on Home Assistant OS, one step at a time.
Read and follow https://raw.githubusercontent.com/zmnatz/ha-owui-portal/main/docs/agent-setup.md
```

If it can't open links, paste the text of [the guide](docs/agent-setup.md) instead.

### Install everything with the app

[![Add the app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app)

1. Select the button. By hand, add the repository `https://github.com/zmnatz/ha-owui-portal#app`, including `#app`, in the app store.
2. Install **Open WebUI Portal** and start it. The first install can take a few minutes.
3. Restart Home Assistant when it asks.
4. Portal is now connected, without an address or key.

   If you already have the integration from the Marketplace, update it there first. The app leaves that copy alone, and needs version 0.2.0 or later.
5. [Add your screens](#add-screens), then [let your assistant use it](#4-let-your-assistant-use-it).

### Install the integration only

You also need a running [Portal](https://github.com/open-webui/portal) server that Home Assistant can reach.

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

Enter Portal's address and the key. Each viewer, as Portal calls a paired screen, becomes a device. Give it an area, so that "show it here" works from a satellite in the same room. Then [add more screens](#add-screens), or continue.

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

This needs Portal's admin key, which the app sets up for you. To change the key later, [set your own in the app](docs/screens.md#open-portals-admin-page). Without the app, open the integration's three-dot menu > **Reconfigure**.

This address works for any Portal that the integration is connected to. The screen needs no Home Assistant login, so it only opens on your home network. If Home Assistant is behind a reverse proxy, it must be [set up to see the real addresses](https://www.home-assistant.io/integrations/http/#reverse-proxies). A screen that was added at Portal's own address has to be added again. Portal's trusted mode is not available there.

One browser can also be [several screens](docs/screens.md#several-screens-in-one-browser).

## Ask for

The [use cases](docs/use-cases.md) have prompts for making dashboards. Once you have one:

| Say | What happens |
| --- | --- |
| "Add the garage to Morning" | Changes it on every screen that shows it |
| "Show Morning in the hall" | Shows a saved dashboard, by screen or area |
| "Clear the kitchen tablet" | Clears it, and keeps the dashboard |

You can also [pick one from a list](docs/screens.md#pick-what-a-screen-shows) on the screen's device.

## Show a dashboard on a card

The **Portal** card shows a dashboard inside Home Assistant, on any device, also away from home. You can describe a new one in the card's editor, so you don't need a screen to start.

On your Home Assistant dashboard, select **Edit** > **Add card**, and search for **Portal** under **By card**. Everyone who opens the card sees everything on it. See [dashboards on a card](docs/cards.md).

![Two Portal dashboards on cards in Home Assistant](docs/images/card.png)

## MCP

**Optional.** Connect an AI app outside Home Assistant, to ask for displays from there.

Claude, ChatGPT, Gemini and Open WebUI are separate apps. **You don't connect Claude to Open WebUI.** Connect the app you use to Home Assistant, which can have two MCP servers. An app can use either or both:

| MCP server | What the app can do |
| --- | --- |
| **Portal**, from this integration | Make displays and put them on screens, with live values from Home Assistant |
| **[Home Assistant](https://www.home-assistant.io/integrations/mcp_server/)**, its own, which you turn on first | Control your home, such as turning on lights |

Steps for the Portal server, which needs Home Assistant 2026.12 or later: [Open WebUI](docs/ai-apps.md#add-it-to-open-webui-with-oauth) · [Claude](docs/ai-apps.md#add-it-to-claude) · [ChatGPT](docs/ai-apps.md#add-it-to-chatgpt) · [Gemini](docs/ai-apps.md#add-it-to-gemini) · [other AI apps](docs/ai-apps.md#other-ai-apps)

## Limits

- The only thing a person at a screen can do is [tick off to-do items](docs/use-cases.md#the-shopping-list). Nothing else can be tapped to control your home.
- Screens have no Home Assistant login, so anyone who can touch one can tick and untick the lists on it. Ticking needs Portal 0.5.0 or later, with approval of new screens. Without these, lists are view only.
- Portal can list a tablet as connected for a while after it drops off the network, and so can its connection sensor. When an assistant shows something, the integration checks that the screen responds, and [every two minutes](docs/screens.md#notice-a-frozen-screen) besides.
- Tested with Portal 0.5.2, which the app includes, and 0.4.3. On 0.4.3, calendars only show their current or next event.
- With a limited key, calendar events and ticking need one that can write to all stores.
- An assistant can only show what it can see: the entities exposed to Assist.
- Screens are shared. When another AI app puts up a page, the integration leaves it alone.

## More

- [Setup guide for AI agents](docs/agent-setup.md): for an AI that walks you through setup
- [Use cases](docs/use-cases.md): prompts to copy
- [Screens](docs/screens.md): announcements, timers, frozen screens and Portal's Admin page
- [Dashboards on a card](docs/cards.md)
- [Claude, Open WebUI and other AI apps](docs/ai-apps.md)
- [Automations and your own pages](docs/automations.md)
- [How values reach a screen](docs/how-it-works.md)
- [Develop, test and release](docs/development.md)
- [Changelog](CHANGELOG.md)
