# Open WebUI Portal for Home Assistant

**Describe a display. AI makes it and puts it on a screen in your home, with live values from Home Assistant.**

> Design a storybook cottage for the hall tablet. Match the sky to the weather, light up the windows when the lights are on, and show who's home and the family calendar.

![A drawn cottage at rainy dusk with lit windows, an unlocked front door warning, the forecast, who is home and the family calendar](docs/images/storybook-dusk.png)

This is not a set of ready-made dashboards. The page above is an example of what [a prompt](docs/use-cases.md#a-storybook-home-view) can give, and every result is different. Ask for something else and you get something else:

| "Draw our house. Light up a window when the light in that room is on." | "Put the shopping list on the kitchen tablet." | "Make a packing list for a beach weekend." |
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
| **Your AI** | Makes the display. Use an app such as Claude, ChatGPT, Gemini or [Open WebUI](https://github.com/open-webui/open-webui). Home Assistant's own assistant [works too](#advanced-use-home-assistants-assistant). |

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

- **[Make any display from a prompt](docs/use-cases.md),** and change it the same way.
- **Show it on a screen,** or on [a card in Home Assistant](#show-a-dashboard-on-a-card).
- **Tick off to-do and shopping lists** on the screen.
- **See [voice timers](docs/screens.md#voice-timers)** count down in the room where you set them.
- **Send [messages](docs/use-cases.md#a-message-over-the-screen) and [announcements](docs/screens.md#announcements)** to a screen.
- **See who is at the door:** [live cameras](docs/automations.md#cameras-and-doorbells), as a pop-up when someone rings or in a page of your own.
- **[Automate it](docs/automations.md),** such as another display at bedtime.

## Set up

Three steps: [install the app](#1-install-the-app), [set up a screen](#2-set-up-a-screen), and [connect your AI](#3-connect-your-ai).

You need Home Assistant 2026.12 or later. Claude, ChatGPT and Gemini also need to reach it from the internet, at an `https://` address: see [remote access](https://www.home-assistant.io/docs/configuration/remote/).

### Let an AI walk you through it

If you run Home Assistant OS, paste this into Claude, ChatGPT, Open WebUI or another AI app that can open links:

```text
Walk me through setting up Open WebUI Portal on Home Assistant OS, one step at a time.
Read and follow https://raw.githubusercontent.com/zmnatz/ha-owui-portal/main/docs/agent-setup.md
```

If it can't open links, paste the text of [the guide](docs/agent-setup.md) instead.

### 1. Install the app

For Home Assistant OS. If you run Home Assistant another way, or already have Portal, [use the integration only](#install-the-integration-only).

**First the app,** which runs Portal:

[![Add the app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app)

1. Select the button. By hand, add the repository `https://github.com/zmnatz/ha-owui-portal#app`, including `#app`, in the app store.
2. Install **Open WebUI Portal** and start it. The first install can take a few minutes.
3. Home Assistant shows a notification that asks for the integration.

<a id="add-it-from-the-marketplace"></a>

**Then the integration,** from the Marketplace. You need a GitHub account.

1. Select the button:

   [![Open this repository in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration)

   If it doesn't open the repository, add it by hand:
   1. Go to **Settings** > **Marketplace** and select **Add from link** in the upper-right corner.
   2. Under **GitHub link**, enter `https://github.com/zmnatz/ha-owui-portal`, then select **Add**. If it asks for a **Type**, choose the integration type and select **Add** again.
   3. Open **Open WebUI Portal** in the list.
2. The first time, Home Assistant asks you to accept a warning about community content, and to connect GitHub. Select **Continue**, open the GitHub link, and enter the code it shows.
3. Select **Install**, check the version, and select **Install** again.
4. Restart Home Assistant if it asks. The request is in **Settings** > **System** > **Repairs**.
5. Home Assistant finds the app. Select **Submit** to connect to it. It needs no address or key.

   If that page doesn't open, go to **Settings** > **Devices & services** > **Add integration** > **Open WebUI Portal**.

If an earlier version of the app installed the integration for you, install it from the Marketplace once, over the one you have. Your screens and dashboards stay. Updates then come from the Marketplace.

<a id="add-screens"></a>

### 2. Set up a screen

On the screen, open your Home Assistant address followed by `/portal`, such as `https://home.example.com/portal`. It shows a code. Within about 15 seconds the screen is discovered in **Settings** > **Devices & services**. Select **Add**, check that the code is the same, and choose a name and area.

This needs Portal's admin key, which the app sets up for you. To change the key later, [set your own in the app](docs/screens.md#open-portals-admin-page). Without the app, open the integration's three-dot menu > **Reconfigure**.

This address works for any Portal that the integration is connected to. The screen needs no Home Assistant login, so it only opens on your home network. If Home Assistant is behind a reverse proxy, it must be [set up to see the real addresses](https://www.home-assistant.io/integrations/http/#reverse-proxies). A screen that was added at Portal's own address has to be added again. Portal's trusted mode is not available there.

**Direct Portal access (port 8000).** By default, the app also exposes Portal's native port (8000) on your network. This allows other apps and agents to connect directly to Portal using an API key, without going through Home Assistant. You can disable this in the app's **Configuration** tab by turning off **Expose Portal port**. See [Direct Portal access](docs/screens.md#direct-portal-access-port-8000).

One browser can also be [several screens](docs/screens.md#several-screens-in-one-browser).

<a id="mcp"></a>

### 3. Connect your AI

Connect the AI app you already use to Home Assistant, over MCP:

**[Claude](docs/ai-apps.md#add-it-to-claude) · [ChatGPT](docs/ai-apps.md#add-it-to-chatgpt) · [Gemini](docs/ai-apps.md#add-it-to-gemini) · [Open WebUI](docs/ai-apps.md#add-it-to-open-webui-with-oauth) · [other AI apps](docs/ai-apps.md#other-ai-apps)**

Then choose what it may show, in **Settings** > **Voice assistants** > **Expose**, under **Assist**. You don't need a voice assistant for this. Home Assistant exposes lights and door sensors by itself, for example, but not locks or the weather.

**Try it** in your AI app:

> Use Portal to make a live Home Assistant dashboard with the weather and the garage door, and put it on the kitchen tablet.

These apps are separate products, so **you don't connect Claude to Open WebUI.** Each connects to Home Assistant, which can have two MCP servers. An app can use either or both:

| MCP server | What the app can do |
| --- | --- |
| **Portal**, from this integration | Make displays and put them on screens, with live values from Home Assistant |
| **[Home Assistant](https://www.home-assistant.io/integrations/mcp_server/)**, its own, which you turn on first | Control your home, such as turning on lights |

## Ask for

The [use cases](docs/use-cases.md) have prompts for making dashboards. Once you have one:

| Say | What happens |
| --- | --- |
| "Add the garage to Morning" | Changes it on every screen that shows it |
| "Show Morning in the hall" | Shows a saved dashboard, by screen or area |
| "Clear the kitchen tablet" | Clears it, and keeps the dashboard |

You can also [pick one from a list](docs/screens.md#pick-what-a-screen-shows) on the screen's device.

## Show a dashboard on a card

The **Portal** card shows a dashboard inside Home Assistant, on any device, also away from home. You don't need a screen for it. With [Home Assistant's assistant](#advanced-use-home-assistants-assistant), you can also describe a new one in the card's editor.

On your Home Assistant dashboard, select **Edit** > **Add card**, and search for **Portal** under **By card**. Everyone who opens the card sees everything on it. See [dashboards on a card](docs/cards.md).

![Two Portal dashboards on cards in Home Assistant](docs/images/card.png)

<a id="4-let-your-assistant-use-it"></a>

## Advanced: use Home Assistant's assistant

Skip this if you use an AI app. Assist, the assistant in Home Assistant, can make displays too, also by voice. It needs a conversation agent that uses an LLM, such as Google Gemini. The built-in agent can't do it.

In **Settings** > **Voice assistants**:

1. Open your assistant and set **Conversation agent** to one that uses an LLM. Turn on **Prefer handling commands locally** to keep simple commands fast.
2. Open that agent's settings and check that **Device control** is on. The tools appear there.
3. In Assist chat, try "Show the garage door on the kitchen tablet." If it answers "I am not aware of any area called kitchen tablet", it still uses the built-in agent.

It can show what you [expose](#3-connect-your-ai), and may also be able to control it, including locks. It works from Home Assistant 2026.11.

## Install the integration only

Only if you don't use the app. You need a running [Portal](https://github.com/open-webui/portal) server that Home Assistant can reach.

[Add the integration from the Marketplace](#add-it-from-the-marketplace), up to step 4. Then:

### Create a Portal key

Choose one:

- **Portal's admin key.** New screens are discovered in Home Assistant, and you add them there. It can manage all of Portal.
- **A limited key.** In Portal's Admin (`/admin`) > **API Keys**, create a key named `Home Assistant` and select the devices it may use. Portal calls screens devices. You then approve new screens in Portal, and add them to the key.

### Set up the integration

[![Add the integration to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=openwebui_portal)

Or go to **Settings** > **Devices & services** > **Add integration** > **Open WebUI Portal**.

Enter Portal's address and the key. Each screen becomes a device in Home Assistant. Give it an area, so that "show it here" works from a voice satellite in the same room. Then continue from [step 2](#2-set-up-a-screen).

### Without the Marketplace

Copy `custom_components/openwebui_portal` to `/config/custom_components/` and restart Home Assistant. Then [create a Portal key](#create-a-portal-key). To update, replace the folder and restart.

### Update or remove

- **Update:** updates of the app and of the integration appear in **Settings** > **Updates**. Install both. After one of the integration, Home Assistant asks for a restart.
- **Remove:** open the repository in the Marketplace, then select the three-dot menu > **Uninstall**. Uninstall the app on its own page.

## Limits

- The only thing a person at a screen can do is [tick off to-do items](docs/use-cases.md#the-shopping-list). Nothing else can be tapped to control your home.
- Screens have no Home Assistant login, so anyone who can touch one can tick and untick the lists on it. Ticking needs Portal 0.5.0 or later, with approval of new screens. Without these, lists are view only.
- Portal can list a tablet as connected for a while after it drops off the network, and so can its connection sensor. When an assistant shows something, the integration checks that the screen responds, and [every two minutes](docs/screens.md#notice-a-frozen-screen) besides.
- Tested with Portal 0.8.0, which the app includes, and 0.4.3. On 0.4.3, calendars only show their current or next event.
- Portal can also have devices without a screen, such as buttons, and show screens as pictures on devices without a browser. The integration leaves the first out. The app can draw the second, but [a device cannot load the pictures through Home Assistant yet](https://github.com/zmnatz/ha-owui-portal/issues/81).
- With a limited key, calendar events and ticking need one that can write to all stores.
- AI can only show what it can see: the entities exposed to Assist.
- Screens are shared. When another AI app puts up a page, the integration leaves it alone.

## More

- [Setup guide for AI agents](docs/agent-setup.md): for an AI that walks you through setup
- [Use cases](docs/use-cases.md): prompts to copy
- [Screens](docs/screens.md): announcements, timers, frozen screens and Portal's Admin page
- [Dashboards on a card](docs/cards.md)
- [Connect Claude, ChatGPT, Gemini or Open WebUI](docs/ai-apps.md)
- [Automations, cameras and your own pages](docs/automations.md)
- [How values reach a screen](docs/how-it-works.md)
- [Develop, test and release](docs/development.md)
- [Changelog](CHANGELOG.md)
