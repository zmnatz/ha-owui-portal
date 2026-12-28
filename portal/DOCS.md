# Open WebUI Portal

**Alpha software.** Back up Home Assistant before you install or update.

## Set up

1. Start the app. It installs the integration and asks you to restart Home Assistant.
2. Restart Home Assistant.
3. Go to **Settings** > **Devices & services**. **Portal app** is discovered. Select **Add**. You don't need an API key.
4. On each screen, open `http://homeassistant.local:8000`, or your Home Assistant's IP address with port 8000. The screen shows a code. Use `http://`, not `https://`.
5. Within about 15 seconds the screen is discovered in **Devices & services** too. Select **Add**, compare the code, and choose a name and area.

Then [let your assistant use it](https://github.com/zmnatz/ha-owui-portal#4-let-your-assistant-use-it).

If you already connected the integration to another Portal server, the app leaves that alone. Delete the integration's entry first to use the app instead. Screens and saved pages do not move over.

## Options

- **Install the integration:** adds the integration and keeps it up to date. If you have it from the Marketplace, the app does not touch it.
- **Admin key:** only needed to open Portal's own page at `/admin`. Set your own and sign in there with it. Home Assistant learns the new key by itself.
- **Trusted proxies:** if screens open Portal through a reverse proxy with HTTPS, enter the proxy's address. Otherwise pairing is blocked.

## MCP

Other AI apps can use Portal at your Home Assistant address, followed by `/api/openwebui_portal/mcp`, with your Home Assistant login. Portal needs no hostname of its own for this. See [the guide](https://github.com/zmnatz/ha-owui-portal#mcp).

## Good to know

- Anyone on your network can open Portal and ask to be added, but sees nothing until you approve the code.
- The app can write to your Home Assistant configuration, to install the integration, and can send it a notification. Portal itself runs as a separate user without that access.
- Screens and saved pages are part of the app's backup. So is the key.
- Uninstalling the app leaves the integration. Delete its entry in **Devices & services**, then the folder `custom_components/openwebui_portal`.
