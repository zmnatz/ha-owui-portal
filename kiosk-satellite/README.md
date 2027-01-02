# Viewer for Open WebUI Portal, a Kiosk Satellite plugin

Makes a [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) kiosk a Portal screen, next to your own dashboard. The dashboard stays up until something is sent to the screen. Then the screen wakes, and Portal shows over the dashboard until it is cleared.

**This is a prototype.** It is not in Community Plugins, and you install it from a ZIP.

## Install

You need Kiosk Satellite 2026.12.45 or later, and the [Portal integration](../README.md) in Home Assistant.

1. [Build the ZIP](#build).
2. In Kiosk Satellite's Remote Admin, open **Plugin Manager**, and turn on **Enable Plugins**.
3. Choose **Developer Tools** > **Install from ZIP**, and select `dist/owui-portal-viewer-0.1.6.zip`.
4. Enable **Viewer for Open WebUI Portal**.
5. If the kiosk shows a code, add it in Home Assistant, in **Settings** > **Devices & services**, as [any screen](../README.md#2-set-up-a-screen). A kiosk on which you opened `/portal` before can still be approved, and then shows no code.

If `/portal` is the kiosk's Start URL, set that back to your dashboard. Otherwise both are the same screen.

## Use

Send something to the screen [as usual](../docs/screens.md): from an AI app, an automation, or the **Show** list on its device. **Clear screen** brings the dashboard back.

- **A swipe in from the top, left or right edge** closes what is on the kiosk, and leaves it on the screen in Home Assistant. It comes back when something is sent again.
- **Show the closed page again** and **Hide Portal** are actions, for a button in Home Assistant or a gesture. Touch gestures of Kiosk Satellite don't work while Portal shows, because Portal gets the touches.

| Setting | What it does |
| --- | --- |
| **Portal address** | Empty for `/portal` at the Home Assistant address that the kiosk has. For a Portal without Home Assistant, its own address, such as `http://portal.local:8000` |
| **Close after** | Goes back to the dashboard when nobody touched the page for this long, or leaves it open. Something new starts the time again |
| **Show a close button** | Adds a ✕ at the top left |
| **Show for pop-ups** | Also shows Portal for voice timers, messages and cameras. They show over the dashboard, which takes no touches until they are gone or closed |
| **Hold off the screensaver** | Keeps the screensaver away while Portal shows something |

## Limits

- Something new takes about a second to appear, and clearing up to a second.
- After the kiosk or the plugin restarts, a page that is still on the screen shows again, also if you closed it.
- With Kiosk Satellite's Battery Saver Mode, nothing may arrive while the screen is off.
- Pages can't use the kiosk's camera or microphone.

## How it works

Portal only sends to a screen that is connected. So the plugin keeps Portal's own viewer loaded in a WebView all the time. It is in an overlay of one dot, and moves to one that fills the screen while there is something to see. Every second it runs [`assets/state.js`](assets/state.js) in the viewer to find out. That depends on labels in Portal's page, which `tests/browser_kiosk.py` checks against a real Portal. [`Visibility.java`](src/io/github/zmnatz/portalviewer/Visibility.java) decides what to do with the answer.

The plugin sends nothing anywhere but to the Portal address.

## Build

You need Python 3, JDK 17 or later and an Android SDK with a platform and build-tools.

```sh
ANDROID_HOME=~/Library/Android/sdk ./build.sh
```

This also runs the tests of `Visibility`. The first time, it downloads Kiosk Satellite's plugin SDK, at a fixed commit.
