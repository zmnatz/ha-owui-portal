# Open WebUI Portal

Describe a display to your AI, and it appears on a tablet or another screen, with live values from Home Assistant. This app runs [Portal](https://github.com/open-webui/portal), the server that shows the displays. It also installs the integration that connects Portal to Home Assistant.

**Alpha software.** Back up Home Assistant before you install or update.

## Set up

1. **Install the app.** Start it, and restart Home Assistant when it asks. Portal is then connected, without an address or API key.
2. **Set up a screen.** On the screen, open your Home Assistant address followed by `/portal`, such as `https://home.example.com/portal`. This only works on your home network. Within about 15 seconds the screen is discovered in **Settings** > **Devices & services**. Select **Add**, compare the code, and choose a name and area.
3. **Connect your AI.** Add Portal to [Claude, ChatGPT, Gemini or Open WebUI](https://github.com/zmnatz/ha-owui-portal#mcp) over MCP, and choose what it may show. This needs Home Assistant 2026.12 or later. The apps are separate products: connect the one you use to Home Assistant, not to each other.

Then ask it for something: see [prompts to copy](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/use-cases.md).

**Advanced:** Home Assistant's own assistant can [make displays too](https://github.com/zmnatz/ha-owui-portal#4-let-your-assistant-use-it).

If you have the integration from the Marketplace, update it there first. The app needs version 0.2.0 or later, and tells you if yours is older.

If you already connected the integration to another Portal server, the app leaves that alone. Delete the integration's entry first to use the app instead. Screens and saved pages do not move over.

## Options

- **Install the integration:** adds the integration and keeps it up to date. If you have it from the Marketplace, the app does not touch it.
- **Admin key:** manages all of Portal. Home Assistant uses it for you, also on Portal's Admin page. Without one, the app makes a key, which you find in **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure**. Or set your own here. Home Assistant learns the new key by itself.
- **Trusted proxies:** if screens open Portal through a reverse proxy with HTTPS, enter the proxy's address. Otherwise pairing is blocked.

## Good to know

- **Open Web UI** opens Admin at your Home Assistant address, followed by `/portal/admin`. It only opens on your home network, for a Home Assistant administrator who is signed in. You don't need the admin key. It also links to the viewer, to use that browser as a screen.
- Anyone on your network can open Portal and ask to be added, but sees nothing until you approve the code.
- The app can write to your Home Assistant configuration, to install the integration, and can send it a notification. Portal itself runs as a separate user without that access.
- AppArmor limits what the app can do. In your configuration it can only touch the integration's folder, and Portal can only write its own data.
- Screens and saved pages are part of the app's backup. So is the key.
- Uninstalling the app leaves the integration. Delete its entry in **Devices & services**, then the folder `custom_components/openwebui_portal`.
