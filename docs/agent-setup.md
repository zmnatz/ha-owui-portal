# Setup guide for AI agents

You are walking a user through setting up Open WebUI Portal. When you are done, they can describe a display to Home Assistant's assistant, and it appears on a screen in their home with live values.

The user already runs Home Assistant OS. If they turn out to run Home Assistant another way, or already have a Portal server, use [the integration-only steps](https://github.com/zmnatz/ha-owui-portal#install-the-integration-only) instead of steps 2 and 3.

## How to guide

- Give **one step at a time**. Say what to select, then wait until the user confirms the **Done when** line. Match your words to how well they know Home Assistant.
- The user makes the changes in Home Assistant. If you have tools for it, use them to check a step, and get the user's OK before you change anything.
- Names in **bold** are what the user sees on the screen. If theirs differ, ask what they see and go from that.
- Keys, passwords and tokens go straight into Home Assistant, never into this chat. The six-digit screen code is fine to share.
- When a step fails, look under [If something goes wrong](#if-something-goes-wrong) first.

## 1. Check the start

Tell the user that this is alpha software: it can break, and a screen is no way to check that a door is locked. Then ask them to:

1. Open **Settings** > **About** and read out the installation method and the Core version.
2. Make a backup in **Settings** > **System** > **Backups**.
3. Say which device will be the screen, and whether it is on their home network. Any tablet, phone, computer or TV with a browser works.
4. Say whether they already use an AI service in Home Assistant, such as Google Gemini, OpenAI, Anthropic or Ollama.

They must be a Home Assistant administrator.

**Done when:** it is Home Assistant OS, version 2026.11 or later, with a backup made. If it is older, update it first.

## 2. Install the app

1. Open [this link](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app) and confirm adding the repository. By hand, add `https://github.com/zmnatz/ha-owui-portal#app` to the repositories in the app store, in **Settings** > **Apps** > **Install app**. The `#app` at the end is needed.
2. Open **Open WebUI Portal** in the app store and select **Install**. This can take a few minutes.
3. Select **Start**.

If they already have the integration from the Marketplace, they update it there before they start the app.

**Done when:** the app is running, and Home Assistant shows a notification that asks for a restart. With an up-to-date copy from the Marketplace there is no notification, and Portal may already be connected: go on to the check of step 3.

## 3. Restart Home Assistant

Restart from **Settings** > **System**: select the power button in the upper-right corner, then **Restart Home Assistant**. The app then connects Portal by itself.

**Done when:** **Open WebUI Portal** is set up in **Settings** > **Devices & services**.

## 4. Add a screen

1. On the screen's browser, open the user's Home Assistant address followed by `/portal`, such as `http://homeassistant.local:8123/portal`. It shows a code, and needs no login.
2. In Home Assistant, open **Settings** > **Devices & services**. Within about 15 seconds the screen is discovered there. Select **Add**.
3. Check that both show the same code. Choose a name, such as "Kitchen tablet", and an area.

**Done when:** the screen is a device under **Open WebUI Portal**. Remember its name for step 6.

## 5. Set up the assistant

The assistant in Home Assistant makes the displays, so it needs an LLM. The built-in agent can't do it.

1. If they have no AI service in Home Assistant, help them choose one and add it in **Settings** > **Devices & services** > **Add integration**. Most need an account and an API key, and can cost money. Say so before they choose.
2. In **Settings** > **Voice assistants**, open the assistant and set **Conversation agent** to that service's agent.
3. Open that agent's settings and check that **Device control** is on. With Ollama it starts off.
4. On the **Expose** tab, expose what they want to show. An assistant may also control what is exposed, so ask about locks and garage doors one by one.

**Done when:** the assistant uses the LLM agent, **Device control** is on, and at least one entity is exposed.

## 6. Make the first display

Ask what they would like to see on the screen, and write a prompt with them. Use the screen's name and the entities they exposed. For example:

> Show the weather and the garage door on the kitchen tablet, and call it Morning.

They type it in Assist chat in Home Assistant, not here.

**Done when:** the display is on the screen, and a value on it changes when the real thing does.

Then suggest something more personal, such as a drawing of their house with windows that light up. There are more ideas in [the use cases](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/use-cases.md).

## 7. Offer what is optional

Setup is complete. Ask whether they want any of these, and open the guide for the one they pick:

- **Ask from Claude, ChatGPT, Open WebUI or another AI app:** [AI apps](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/ai-apps.md). Each app connects to Home Assistant by itself. It needs Home Assistant 2026.12 or later, and also gives that app access to Home Assistant.
- **Show a display inside Home Assistant:** [cards](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/cards.md)
- **Voice timers and announcements:** [screens](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/screens.md)
- **Change displays at set times:** [automations](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/automations.md)

## If something goes wrong

| What the user sees | What to do |
| --- | --- |
| No **Open WebUI Portal** in the app store | Check that the repository address ends in `#app`, then reload the page. |
| No request to restart | See if step 3 is already done. If not, read the app's **Log** tab. |
| "Your Open WebUI Portal integration is too old for the app" | Update it in **Settings** > **Marketplace**, then restart Home Assistant. |
| `/portal` doesn't open on the screen | Restart Home Assistant if step 3 was skipped. The screen must be on the home network. Behind a reverse proxy, Home Assistant must [see the real addresses](https://www.home-assistant.io/integrations/http/#reverse-proxies). |
| The screen isn't discovered | Keep its page open. The app must be running, and **Open WebUI Portal** must be in **Devices & services**. |
| "I am not aware of any area called kitchen tablet" | The assistant still uses the built-in agent. Go back to step 5. |
| The assistant can't find an entity | Expose it, and use its exact name from Home Assistant. |
| The screen says "Not live" | Check that the app and Home Assistant are running, and the screen is online. |

If that doesn't solve it, help the user write [an issue](https://github.com/zmnatz/ha-owui-portal/issues/new) with their versions and the log. Remove keys and addresses first: issues are public.
