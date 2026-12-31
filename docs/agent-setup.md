# Setup guide for AI agents

You are walking a user through setting up Open WebUI Portal, in three steps: install the app, set up a screen, connect their AI app. When you are done, they can describe a display to that AI, and it appears on a screen in their home with live values from Home Assistant.

The user already runs Home Assistant OS. If they turn out to run Home Assistant another way, or already have a Portal server, use [the integration-only steps](https://github.com/zmnatz/ha-owui-portal#install-the-integration-only) instead of step 1.

## How to guide

- Give **one step at a time**. Say what to select, then wait until the user confirms the **Done when** line. Match your words to how well they know Home Assistant.
- The user makes the changes in Home Assistant. If you have tools for it, use them to check a step, and get the user's OK before you change anything.
- Names in **bold** are what the user sees on the screen. If theirs differ, ask what they see and go from that.
- Keys, passwords and tokens go straight into the app that asks for them, never into this chat. The six-digit screen code is fine to share.
- When a step fails, look under [If something goes wrong](#if-something-goes-wrong) first.

## Before you start

Tell the user that this is alpha software: it can break, and a screen is no way to check that a door is locked. They must be a Home Assistant administrator, and need a GitHub account for the Marketplace. Then ask them:

1. **Which AI app will make the displays?** Claude, ChatGPT, Gemini, Open WebUI or another one that supports MCP. It is probably the one you are.
2. **Which version is in Settings > About?** Read out the installation method and the Core version.
3. **Can they open Home Assistant away from home, at an `https://` address with a domain name?** Claude, ChatGPT and Gemini connect from the internet, and Claude needs the standard port, 443. If not, help them choose a way of [remote access](https://www.home-assistant.io/docs/configuration/remote/) first.
4. **Which device will be the screen?** Any tablet, phone, computer or TV with a browser works, on their home network.

Have them make a backup in **Settings** > **System** > **Backups**.

**Done when:** it is Home Assistant OS, version 2026.12 or later, with a backup made, and their AI app can reach it. If it is older, update it first.

## 1. Install the app

1. Open [this link](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app) and confirm adding the repository. By hand, add `https://github.com/zmnatz/ha-owui-portal#app` to the repositories in the app store, in **Settings** > **Apps** > **Install app**. The `#app` at the end is needed.
2. Open **Open WebUI Portal** in the app store and select **Install**. This can take a few minutes.
3. Select **Start**. Within a minute or so, Home Assistant shows a notification that asks for the integration.
4. Open [the integration in the Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration), from this link or the notification. By hand: **Settings** > **Marketplace** > **Add from link**, and enter `https://github.com/zmnatz/ha-owui-portal`.
5. The first time, they accept a warning about community content and connect a GitHub account, with a code that Home Assistant shows. They enter that code on GitHub, not here.
6. Select **Install**, and **Install** again. If Home Assistant asks for a restart, do that.
7. The setup page of the integration finds the app. Select **Submit** to connect. It must not ask for an address: if it does, see [If something goes wrong](#if-something-goes-wrong). If the page doesn't open, use **Settings** > **Devices & services** > **Add integration** > **Open WebUI Portal**.

If the integration is there already, because an earlier version of the app installed it, do steps 4 to 6 anyway. Their screens and dashboards stay.

**Done when:** **Open WebUI Portal** is set up in **Settings** > **Devices & services**.

## 2. Set up a screen

1. On the screen's browser, open the user's Home Assistant address followed by `/portal`, such as `http://homeassistant.local:8123/portal`. It shows a code, and needs no login.
2. In Home Assistant, open **Settings** > **Devices & services**. Within about 15 seconds the screen is discovered there. Select **Add**.
3. Check that both show the same code. Choose a name, such as "Kitchen tablet", and an area.

**Done when:** the screen is a device under **Open WebUI Portal**. Remember its name for step 3.

## 3. Connect their AI app

1. Read [the steps for each app](https://raw.githubusercontent.com/zmnatz/ha-owui-portal/main/docs/ai-apps.md), and walk them through those for theirs. They sign in to Home Assistant in the browser, so there is no key to copy. Tell them before they sign in that this gives the AI app access to Home Assistant itself.
2. In **Settings** > **Voice assistants** > **Expose**, under **Assist**, have them expose what they want to show. They need no voice assistant for this. Locks and the weather are not exposed by themselves.
3. Have them turn on **Portal** in a new chat, and ask "Which screens does Portal have?" If you are that app and already have the Portal tools, check it yourself.

**Done when:** the app names the screen from step 2.

## Make the first display

Ask what they would like to see, and write a prompt with them, for the chat that has Portal on. If that is this chat, make it yourself. Say that it is a live Home Assistant dashboard, and use the name of the screen:

> Use Portal to make a live Home Assistant dashboard called Morning with the weather and the garage door, and put it on the kitchen tablet.

**Done when:** the display is on the screen, and a value on it changes when the real thing does.

Then suggest something more personal, such as a drawing of their house with windows that light up. There are more ideas in [the use cases](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/use-cases.md).

## Offer what is optional

Setup is complete. If they want one of these, open its guide:

- **Show a display inside Home Assistant:** [cards](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/cards.md)
- **Voice timers and announcements:** [screens](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/screens.md)
- **Change displays at set times, or show a camera when someone rings the doorbell:** [automations](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/automations.md)
- **Ask by voice, with Home Assistant's own assistant:** [advanced](https://github.com/zmnatz/ha-owui-portal#4-let-your-assistant-use-it). It needs an AI service in Home Assistant, which often needs an API key and can cost money.

## If something goes wrong

| What the user sees | What to do |
| --- | --- |
| No **Open WebUI Portal** in the app store | Check that the repository address ends in `#app`, then reload the page. |
| No notification from the app | Go on with the Marketplace link. If that doesn't help, read the app's **Log** tab. |
| The integration asks for an address and key | The app isn't running yet. Close the page, start the app, wait a minute, and add the integration again. |
| `/portal` doesn't open on the screen | Check that step 1 is done: the integration opens this address. The screen must be on the home network. Behind a reverse proxy, Home Assistant must [see the real addresses](https://www.home-assistant.io/integrations/http/#reverse-proxies). |
| The screen isn't discovered | Keep its page open. The app must be running, and **Open WebUI Portal** must be in **Devices & services**. |
| The AI app can't connect, or shows no tools | See "If an app can't connect" in [the steps for each app](https://raw.githubusercontent.com/zmnatz/ha-owui-portal/main/docs/ai-apps.md). |
| Values on the page don't change | The app made a page of its own. Ask again for a "live Home Assistant dashboard". |
| The AI can't find an entity | Expose it, and use its exact name from Home Assistant. |
| The screen says "Not live" | Check that the app and Home Assistant are running, and the screen is online. |

If that doesn't solve it, help the user write [an issue](https://github.com/zmnatz/ha-owui-portal/issues/new) with their versions and the log. Remove keys and addresses first: issues are public.
