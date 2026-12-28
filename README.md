# Open WebUI Portal for Home Assistant

> [!WARNING]
> # Alpha software
> **Expect bugs and breaking changes.** This integration is new and has been tried in very few homes. [Portal](https://github.com/open-webui/portal) itself is also alpha, so an update to either one can break your dashboards.
>
> - Back up Home Assistant before you install or update.
> - Don't rely on a screen for safety or security, such as whether a door is locked. Check the device itself.
> - Anyone who can see a screen can see what is on it.
> - This is a community project. Home Assistant and Open WebUI don't review or support it.

[![Open this repository in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration)

A Home Assistant custom integration that puts live dashboards on [Portal](https://github.com/open-webui/portal) screens. Ask for them through any voice satellite or Assist chat:

> Show the front lock, the garage and the weather on the kitchen tablet.

![A dashboard with six live tiles](screenshot.png)

- **Each paired viewer is a device,** with a connection sensor, the dashboard it shows, a button to clear it and a notify entity for messages.
- **Values stay live without AI.** Changes arrive within about two seconds. A page that stops getting updates says "Not live" after about three minutes.
- **An assistant can only show what it can see:** the entities exposed to Assist.
- **Screens are shared.** Before each update the integration checks that its own page is still showing. When another agent has put up a page, it stops.

## Install

You need:

- Home Assistant 2026.10 or later. The Marketplace is built in from 2026.11; on 2026.10, [use HACS](#home-assistant-202610-hacs).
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

In Portal's Admin (`/admin`) > **API Keys**, create a key named `Home Assistant` and select the viewers it may use.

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

### Home Assistant 2026.10 (HACS)

In HACS, open the three-dot menu > **Custom repositories**. Add `https://github.com/zmnatz/ha-owui-portal` with the integration type, download **Open WebUI Portal**, and restart Home Assistant. Then continue from step 2.

### Without the Marketplace

Copy `custom_components/openwebui_portal` to `/config/custom_components/` and restart Home Assistant. Then continue from step 2. To update, replace the folder and restart.

### Update or remove

- **Update:** updates appear in **Settings** > **Updates**. Restart Home Assistant afterwards.
- **Remove:** open the repository in the Marketplace, then select the three-dot menu > **Uninstall**.

### Which viewers it sees

A key for selected viewers sees only those, so add a newly paired viewer to the key in Admin. With the admin key new viewers appear on their own, but that key can manage all of Portal.

## Ask for

| Say | What happens |
| --- | --- |
| "Make a dashboard called Morning with the weather and my commute on the kitchen tablet" | Saves it and shows it, with a tile for each entity |
| "Add the garage to Morning" | Changes it on every screen that shows it |
| "Show Morning in the hall" | Shows a saved dashboard, by screen or area |
| "Design a page that looks like our house, with the lock and the lights" | The agent writes the page itself. Slower, so better typed than spoken |
| "Put 'dinner is ready' on the kitchen tablet" | A message over the screen for 15 seconds |
| "Clear the kitchen tablet" | Clears it, and keeps the dashboard |

## Automations

`openwebui_portal.make_dashboard`, `show_dashboard` and `delete_dashboard` do the same from automations. They can use any entity, exposed or not.

```yaml
action: openwebui_portal.show_dashboard
data:
  name: Morning
  device_id: <the viewer's device>
```

With `html`, `make_dashboard` shows your own page. `<span data-entity="lock.front"></span>` becomes that entity's live state, and `data-attribute` picks an attribute.

## Limits

- Pages only show things; nothing on them can be tapped yet.
- The weather tile shows current conditions, not the forecast.
- Portal can list a tablet as connected for a while after it drops off the network, and so can its connection sensor. When an assistant shows something, the integration checks that the screen responds.
- Portal is an alpha project, so an update there can break this.

## Test

`./test.sh` runs the tests against a real Portal server, which it starts with `uvx`. The test harness trails Home Assistant by a release or two.
