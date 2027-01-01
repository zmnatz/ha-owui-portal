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
| **Speaker** | Plays [announcements](#announcements) |

To add one, see [Add screens](../README.md#2-set-up-a-screen).

## Several screens in one browser

For frames side by side on a Home Assistant dashboard, for example, add a name of your choice to each address: `/portal?screen=left`, `/portal?screen=right`. Use lowercase letters and digits. Each is added as a screen of its own.

## Devices without a browser

An e-ink frame or an ESP32 can show a picture of a screen. To add one, you need a [Portal key](../README.md#create-a-portal-key) for all of Portal, as the app has:

1. Open **Settings** > **Devices & services** > **Open WebUI Portal** > **Configure** (the gear) > **Create image screen**.
2. Enter a name, and the size of the display in pixels: 64 to 3840 wide, and 64 to 2160 high.
3. Copy the picture address into your device. It is not shown again, and anyone on your home network who has it can see the screen.

The device loads the address from Home Assistant, on your home network only, and again whenever it wants a new picture. For a PNG instead, end the address in `.png`. If you lose the address, make a new link in [Portal's Admin page](#open-portals-admin-page). The old one then stops working.

An administrator's script can do the same:

```yaml
action: openwebui_portal.create_image_screen
data:
  name: Hallway frame
  width: 800
  height: 480
response_variable: screen
```

`screen.url` is the picture address, and `screen.viewer_id` is Portal's ID for the screen.

Portal draws these screens with Chromium, which the app includes. A Portal of your own needs it too, and approval of new screens turned on. They have no **Speaker**, and show a camera as a picture.

## Google Cast displays

Portal can show a screen on a Nest Hub, Chromecast or Google TV, as a picture that follows the dashboard. The display loads the pictures straight from Portal, on your home network.

```yaml
action: openwebui_portal.cast
data:
  name: Kitchen display
  dashboard: Morning
```

`name` is the display's name in Google Home. The first time, this adds the display as a screen in Home Assistant, on which you can then [pick what it shows](#pick-what-a-screen-shows). Leave out `dashboard` to show what the screen had last.

Portal stops when another app opens on the display, or someone stops casting in Google Home. Nothing brings it back by itself, also not a new dashboard or a restart of Portal: use the action again. **Connected** tells whether Portal is casting.

**Media that Home Assistant plays on the display is an exception.** It often uses the same app on the display as Portal, Google's default media receiver. Portal then can't tell, and puts its picture back at the next change, or after four minutes. Use `media_player.turn_off` on the display's own media player first. That also stops Portal from an automation, but `media_player.media_stop` does not.

**With the app,** the display loads the pictures from [Portal's own address](#portals-own-address), so the port must be open. The app looks up the address of your Home Assistant machine when it starts: if that changes, restart the app.

**A Portal of your own** must be on the same network as the display, which takes `--network host` in Docker. It also needs Chromium and Google Cast support, as Portal's `:chromium` image has, approval of new screens turned on, and a [key](../README.md#create-a-portal-key) for all of Portal.

Portal remembers the display's network address. If it gets another one and casting fails, delete the screen in [Portal's Admin page](#open-portals-admin-page) and use the action again. If the action says that the name is in use, rename the other screen there.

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

A timer that you set on a voice satellite counts down on the screen in the same area. It appears over the bottom corner of the dashboard, shows several timers together, says "Done" for 20 seconds when one finishes, and then goes away.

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

## Portal's own address

The app also has Portal on port 8000 of the machine that Home Assistant runs on, such as `http://homeassistant.local:8000`. Everything in [Portal's own guide](https://github.com/open-webui/portal/blob/v0.8.1/GUIDE.md) works there, for apps, scripts and devices that don't go through Home Assistant. They send an API key in the `X-API-Key` header. Make one for each in Admin > **API Keys**, limited to the devices it needs.

Home Assistant's checks don't apply at this address:

- Admin, at `/admin`, asks for the admin key instead of a Home Assistant login.
- Anyone who can reach the port can ask to add a screen. It shows nothing until you approve it.
- Keys are sent without encryption, so don't forward the port to the internet.

To close it, clear port 8000 under **Network** in the app's **Configuration** tab, and restart the app. Another number there changes the port. Home Assistant, `/portal` and `/portal/admin` keep working either way, but [Google Cast displays](#google-cast-displays) need it.

## Send to a room with Portal's own tools

Each screen gets a [tag](https://github.com/open-webui/portal/blob/v0.8.1/GUIDE.md#tags) in Portal with the name of its area in Home Assistant, such as `kitchen`. An AI app that uses Portal's tools can then send a page of its own to every screen in the room. The tag follows when you move the screen or rename the area. Tags that you set in Portal's Admin stay.

This needs Portal's admin key, as the app has. A tag has up to 32 characters and no commas, so a longer name is cut off.
