# Changelog

## Unreleased

- Show a dashboard on a [Google Cast display](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/screens.md#google-cast-displays), such as a Nest Hub or Chromecast, with the new `cast` action. With the app, the display loads the pictures from port 8000, so keep that open under **Network**. The app now also asks the Supervisor for your machine's network address. Update the app and the integration, then restart Home Assistant.
- Screens for devices without a browser, such as an e-ink frame or an ESP32: Portal draws the screen, and the device loads it as a picture from your Home Assistant address. [Make one](https://github.com/zmnatz/ha-owui-portal/blob/main/docs/screens.md#devices-without-a-browser) in the integration's **Configure** dialog, with the new `create_image_screen` action, or with __Add device__ > __Image link__ in Portal's Admin page. You get the picture's address once. These screens show a camera as a picture, and have no __Speaker__. A Portal of your own needs Chromium for this. Restart Home Assistant after this update.
- Integration: each screen gets a tag in Portal with the name of its area, so that Portal's own tools can send to a room. Tags that you set in Portal's Admin page stay.
- Portal 0.8.0, in which Portal's Admin calls screens devices. **It now needs Home Assistant 2026.12 and Portal 0.8.0.** Update the app and the integration together, then restart Home Assistant: one does not work with an older version of the other. If you run a Portal of your own, update that too.
- Portal's Admin page has __Add device__, with a QR code to open Portal on a tablet. You can give screens tags, so that AI apps can send a page to several at once.
- Integration: fix: you can create stores in Portal's Admin page.
- Integration: fix: __Open Portal__ in Portal's Admin page opens Portal, instead of Home Assistant.
- Integration: dev builds are now GitHub pre-releases. Testers can turn on __Include pre-releases__ in the Marketplace to install and update them, instead of running an update action.
- Integration: cameras play live on screens. The new `show_camera` action shows one over whatever is on a screen for a while, such as when someone rings the doorbell. A page of your own can show one with `data-camera`. Restart Home Assistant after this update.

- App: it now includes Chromium, to draw screens as pictures. So it is a download of about 375 MB, instead of 47 MB, and takes about 1 GB of disk space.
- App: security: an AppArmor profile limits what the app can do.
- App: Portal's own address, on port 8000, is for apps and agents that use an API key. To close it, clear the port under **Network** in the app's **Configuration** tab. Home Assistant doesn't need it.
- Security: Portal's Admin page needs a Home Assistant administrator's login, in **Open Web UI** and at `/portal/admin`. You no longer type the admin key there, because Home Assistant adds it. On port 8000, Admin asks for the admin key instead. Restart Home Assistant after this update.
- **The integration now comes from the Marketplace,** and the app no longer installs or updates it. If the app installed yours, install it from the Marketplace once, over the one you have: a notification has the link. Your screens and dashboards stay. Home Assistant then asks for restarts by itself.
- Integration: it finds the app by itself, and asks you to confirm the connection.
- App: it can no longer write to your Home Assistant configuration.
- A shorter guide, in three steps: install the app, set up a screen, and connect Claude, ChatGPT, Gemini or Open WebUI.
- A setup guide for AI agents: paste a prompt from the guide, and your AI walks you through setup on Home Assistant OS.
- The changelog now covers the app and the integration, and is also in the release notes on GitHub.

## 0.3.0

- Integration 0.3.0:
  - A __Portal__ card to show dashboards in Home Assistant, and to describe or change them in the card's editor. Each dashboard is also a device you can delete.
  - Weather forecasts on tiles, interactive to-do and shopping lists, and voice timers in the same room (Home Assistant 2026.12+).
  - A __Frozen__ sensor and __Speaker__ for announcements on each screen, Portal's Admin at `/portal/admin`, and live dashboards over MCP.
- __Open Web UI__ opens Portal's Admin page at your Home Assistant address, instead of the viewer on port 8000. It also has links to open Admin in a new tab, and to use the browser as a screen.
- Fix: the app no longer asks for a restart when an update only changes the integration's version.

## 0.2.3

- The app and the integration now share one version number.
- Portal 0.5.2.
- A screen that stops waiting to be approved drops off the list after about 20 seconds, instead of five minutes.
- Shared stores hold up to 10 MiB.
- Portal's Admin page shows live previews of every screen, and __Show__ there keeps a screen's stores.

## 0.1.3

- Portal 0.5.0. Restart Home Assistant after this update, then reload the screens that are open once. Later updates reload them by themselves.
- Calendars show their events, as an agenda or in a page of your own.
- One browser can be several screens, with `/portal?screen=left` and so on.

## 0.1.2

- Each screen has a __Show__ list, to pick a dashboard or a page that Portal saved. Restart Home Assistant after this update.

## 0.1.1

- Screens open at your Home Assistant address, followed by `/portal`.
- Portal is connected to Home Assistant without a form.
- A notification when the integration from the Marketplace is too old for the app.
- Fix: screens could not open Portal when `homeassistant.local` led to an IPv6 address.

## 0.1.0

- First version, with Portal 0.4.3.
