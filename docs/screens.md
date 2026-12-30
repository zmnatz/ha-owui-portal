# Screens

Each screen is a device in Home Assistant. It has:

| On the device | What it does |
| --- | --- |
| **Connected** | Tells whether the screen is connected to Portal |
| **Frozen** | Tells when it [stopped responding](#notice-a-frozen-screen) |
| **Portal** | Names the dashboard it shows |
| **Show** | [Picks another one](#pick-what-a-screen-shows) |
| **Clear screen** | Clears it, and keeps the dashboard |
| **Message** | Shows a message over the dashboard |
| **Speaker** | Plays [announcements](#announcements). Not on [devices without a browser](#devices-without-a-browser) |

To add one, see [Add screens](../README.md#2-set-up-a-screen).

## Several screens in one browser

For frames side by side on a Home Assistant dashboard, for example, add a name of your choice to each address: `/portal?screen=left`, `/portal?screen=right`. Use lowercase letters and digits. Each is added as a screen of its own.

## Devices without a browser

An e-ink frame, an ESP32 display or a photo frame can show a screen as a picture, which Portal draws for it. Portal calls this an image screen. It needs a Portal of your own that has Chromium, such as its `:chromium` Docker image. The app cannot draw these yet.

1. Open [Portal's Admin page](#open-portals-admin-page) at your Home Assistant address.
2. Select **Devices** > **Add device** > **Image link**, and enter the size of the display.
3. Copy the link into the device. It looks like `http://homeassistant.local:8123/portal/screen/<secret>.jpg`. For PNG, change `.jpg` to `.png`.

The screen appears in Home Assistant by itself, and you put dashboards on it like on any other. Good to know:

- **The link is the login.** Anyone with it who is on your home network can see the screen. The integration keeps it out of Home Assistant's log. To replace it, use **New link** in the device's menu in Admin.
- **A camera is a picture** instead of live video. On a dashboard, a new one comes about every minute. Portal pages can't reach your home network when they are drawn, so Home Assistant sends the picture along. It is made smaller if needed, because Portal takes 64 KiB of values for a screen.
- **Connected turns off after about two minutes without a request,** also if the device just waits longer between pictures. Its dashboard goes on getting values, so the next picture is up to date. Messages, cameras and voice timers that go over the dashboard only reach it while it is connected, and may be gone before a slow device asks again.
- **Touch and buttons:** if you turn this on in Admin, the device can send what is tapped to `/portal/screen/<secret>/input`.

[Portal's guide](https://github.com/open-webui/portal/blob/main/GUIDE.md#image-links) has an example for ESPHome, and more about the requests. In its links, put your Home Assistant address and `/portal` before `/screen/`.

## Pick what a screen shows

Use the **Show** list on a Home Assistant dashboard, in a scene, or with `select.select_option`. It has:

- the dashboards you made through Home Assistant, which stay live;
- the pages that Portal saved, for this screen and your others, such as those from another AI app. They are shown as they were saved. With the same title, the screen's own page and then the newest one is listed. A page without a title is left out.

## Notice a frozen screen

A tablet's browser can hang while Portal still lists it as connected. So every two minutes the integration sends each connected screen something invisible that it must answer. After two misses in a row, its **Frozen** sensor turns on. It is unknown while the screen is not connected.

What gets a screen going again depends on the tablet. If Home Assistant can restart its browser or kiosk app, let an automation do that:

```yaml
alias: Restart a frozen kitchen tablet
triggers:
  - trigger: state
    entity_id: binary_sensor.kitchen_tablet_frozen
    to: "on"
actions:
  - action: button.press
    target:
      entity_id: button.kitchen_tablet_restart_browser
```

## Announcements

The **Speaker** is a media player for short sounds. Use it with any text-to-speech engine:

```yaml
action: tts.speak
target:
  entity_id: tts.home_assistant_cloud
data:
  media_player_entity_id: media_player.kitchen_tablet_speaker
  message: Dinner is ready
```

- **Browsers block sound at first.** The action then fails and says so. Tap the screen once after the page loads, or allow autoplay in the browser. Kiosk browsers often have a setting for it.
- It plays speech, files from **Media** and web addresses, up to 1 MB, which is about a minute. It is not for music: there is no pause or volume. Use the tablet's own volume.
- The dashboard stays up while it plays.

## Voice timers

On Home Assistant 2026.12 or later, a timer that you set on a voice satellite counts down on the screen in the same area. It appears over the bottom corner of the dashboard, shows several timers together, says "Done" for 20 seconds when one finishes, and then goes away.

- **Both need an area.** Give the satellite's device and the screen the same area. Without that, nothing is shown. An area set on the timer list itself counts instead of the device's.
- **A screen that shows another app's page is left alone.** Timers only go over dashboards from Home Assistant, and over empty screens.
- **It is on by default.** To turn it off, open **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure** > **Voice timers**.
- **The screen counts by itself,** so its clock must be right.
- It also works with a [limited key](../README.md#create-a-portal-key), on the screens that the key may use.

## Open Portal's Admin page

Admin manages Portal itself, such as its screens and API keys. You don't need it for daily use. You must be a Home Assistant administrator, on your home network. Open it in any of these ways:

- **Open Web UI** on the app's page. It also has links to open Admin in a new tab, and to use the browser as a screen.
- Your Home Assistant address followed by `/portal/admin`, such as `https://home.example.com/portal/admin`.
- **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure** (the gear) > **Open Portal's Admin page**, if you use the app.

Your Home Assistant login lets you in. If the browser doesn't have one, for example because you did not select **Keep me logged in**, the page has a button to sign in. That adds a login to your Home Assistant profile, where you can also end it. Once that login ends, or is no longer an administrator's, Admin closes too.

Portal also wants its admin key. Home Assistant adds the one it has, so you don't type it. If you gave the integration a [limited key](../README.md#create-a-portal-key), Admin asks you for the admin key. It also asks after **Sign out** there: reload the page to get back in without it. That button does not sign you out of Home Assistant.

To choose your own key, set **Admin key** in the app's **Configuration** tab. If you don't see it, turn on the switch for unused optional options. Save and restart the app. Home Assistant learns the new key by itself, and your screens stay approved. **Configure** shows the key, for other apps that need it.

The key manages all of Portal, so don't share it. If your Home Assistant address starts with `http://`, logins and keys are sent without encryption, so only use it on a network you trust.
