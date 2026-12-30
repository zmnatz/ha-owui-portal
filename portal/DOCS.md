# Open WebUI Portal

Describe a display to your assistant, and it appears on a tablet or another screen, with live values from Home Assistant. This app runs [Portal](https://github.com/open-webui/portal), the server that shows the displays. It also installs the integration that connects Portal to Home Assistant.

**Alpha software.** Back up Home Assistant before you install or update.

## Set up

1. Start the app. It installs the integration and asks you to restart Home Assistant.
2. Restart Home Assistant. Portal is then connected, without an address or API key.
3. On each screen, open your Home Assistant address followed by `/portal`, such as `https://home.example.com/portal`. The screen shows a code. This only works on your home network.
4. Within about 15 seconds the screen is discovered in **Settings** > **Devices & services**. Select **Add**, compare the code, and choose a name and area.

If you have the integration from the Marketplace, update it there first. The app needs version 0.2.0 or later, and tells you if yours is older.

Then [let your assistant use it](https://github.com/zmnatz/ha-owui-portal#4-let-your-assistant-use-it), and ask for something: see [prompts to copy](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/use-cases.md).

If you already connected the integration to another Portal server, the app leaves that alone. Delete the integration's entry first to use the app instead. Screens and saved pages do not move over.

## Options

- **Install the integration:** adds the integration and keeps it up to date. If you have it from the Marketplace, the app does not touch it.
- **Admin key:** manages all of Portal. Home Assistant uses it for you, also on Portal's Admin page. Without one, the app makes a key, which you find in **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure**. Or set your own here. Home Assistant learns the new key by itself.
- **Trusted proxies:** if screens open Portal through a reverse proxy with HTTPS, enter the proxy's address. Otherwise pairing is blocked.

## Add it to Open WebUI (MCP with OAuth)

**Optional.** Open WebUI, the chat app, is a separate product. You don't need it to use Portal. To use Claude, ChatGPT or another app instead, see [the guide](https://github.com/zmnatz/ha-owui-portal#mcp): each connects to Home Assistant by itself, not through Open WebUI.

You sign in with OAuth, so there is no key or token to copy. You need:

- Home Assistant 2026.12 or later, and an administrator's login for it;
- Open WebUI 0.14.3, where you are an administrator;
- Open WebUI at a public HTTPS address, set as its `WEBUI_URL`.

First [set up](#set-up) the app. Then:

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

If your Open WebUI has no public HTTPS address, [use a token](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/ai-apps.md#use-a-token-instead).

## Good to know

- **Open Web UI** opens Admin at your Home Assistant address, followed by `/portal/admin`. It only opens on your home network, for a Home Assistant administrator who is signed in. You don't need the admin key. It also links to the viewer, to use that browser as a screen.
- Anyone on your network can open Portal and ask to be added, but sees nothing until you approve the code.
- The app can write to your Home Assistant configuration, to install the integration, and can send it a notification. Portal itself runs as a separate user without that access.
- AppArmor limits what the app can do. In your configuration it can only touch the integration's folder, and Portal can only write its own data.
- Screens and saved pages are part of the app's backup. So is the key.
- Uninstalling the app leaves the integration. Delete its entry in **Devices & services**, then the folder `custom_components/openwebui_portal`.
