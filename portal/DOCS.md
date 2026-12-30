**This is a test build of develop.** Turn on **Include pre-releases** in the Marketplace, and install the integration's pre-release too: see [how to test develop](https://github.com/zmnatz/ha-owui-portal/blob/develop/docs/development.md#test-develop-in-home-assistant).

# Open WebUI Portal

Describe a display to your AI, and it appears on a tablet or another screen, with live values from Home Assistant. This app runs [Portal](https://github.com/open-webui/portal), the server that shows the displays. The Open WebUI Portal integration, from the Marketplace, connects it to Home Assistant.

**Alpha software.** Back up Home Assistant before you install or update.

## Set up

1. **Install the app and the integration.** Start the app. Then [add the integration from the Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration), and confirm the connection. It needs no address or API key. See [the steps](https://github.com/zmnatz/ha-owui-portal#1-install-the-app).
2. **Set up a screen.** On the screen, open your Home Assistant address followed by `/portal`, such as `https://home.example.com/portal`. This only works on your home network. Within about 15 seconds the screen is discovered in **Settings** > **Devices & services**. Select **Add**, compare the code, and choose a name and area.
3. **Connect your AI.** Add Portal to [Claude, ChatGPT, Gemini or Open WebUI](https://github.com/zmnatz/ha-owui-portal#mcp) over MCP, and choose what it may show. This needs Home Assistant 2026.12 or later. The apps are separate products: connect the one you use to Home Assistant, not to each other.

Then ask it for something: see [prompts to copy](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/use-cases.md).

**Advanced:** Home Assistant's own assistant can [make displays too](https://github.com/zmnatz/ha-owui-portal#4-let-your-assistant-use-it).

If an earlier version of the app installed the integration, install it from the Marketplace once, over the one you have. Your screens and dashboards stay.

To use another Portal server, stop the app before you add the integration. If you already connected the integration to another server, the app leaves that alone. Delete the integration's entry first to use the app instead. Screens and saved pages do not move over.

## Options

- **Admin key:** manages all of Portal. Home Assistant uses it for you, also on Portal's Admin page. Without one, the app makes a key, which you find in **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure**. Or set your own here. Home Assistant learns the new key by itself.
- **Trusted proxies:** if screens open Portal through a reverse proxy with HTTPS, enter the proxy's address. Otherwise pairing is blocked.
- **Expose Portal port:** allows direct access to Portal on port 8000 for API key authentication (default: on). When disabled, Portal is only reachable through Home Assistant (Admin at `/portal/admin`, screens at `/portal`).

## Good to know

- **Open Web UI** opens Admin at your Home Assistant address, followed by `/portal/admin`. It only opens on your home network, for a Home Assistant administrator who is signed in. You don't need the admin key. It also links to the viewer, to use that browser as a screen.
- **Direct Portal access.** By default, Portal's port 8000 is exposed on your network. Other apps and agents can connect directly using an API key (the admin key or one you create in **Admin > API Keys**). Use `http://<portal-ip>:8000` with the `X-API-Key` header. Disable **Expose Portal port** in the app's options to only allow access through Home Assistant.
- Anyone on your network can open Portal and ask to be added, but sees nothing until you approve the code.
- The app can read your Home Assistant configuration, to see whether the integration is there, and can send a notification. It can't change your configuration. Portal itself runs as a separate user without that access.
- AppArmor limits what the app can do. In your configuration it can only read two files of the integration, and Portal can only write its own data. Chromium, which draws screens as pictures for devices without a browser, runs as another user and can read none of this.
- The app includes Chromium, so it takes about 1 GB of disk space. Chromium starts when something asks for a picture, and stops a few minutes after the last time. A device cannot load these pictures through Home Assistant [yet](https://github.com/zmnatz/ha-owui-portal/issues/81). Portal's Admin page also looks for Google Cast devices, which [does not work from the app](https://github.com/zmnatz/ha-owui-portal/issues/84).
- Screens and saved pages are part of the app's backup. So is the key.
- Uninstalling the app leaves the integration. Uninstall that in the Marketplace.
