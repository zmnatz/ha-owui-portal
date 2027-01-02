# Portal upgrade log

What each Portal version meant for this repository, newest upgrade first. Written with the [`upgrade-portal`](../../.claude/skills/upgrade-portal/SKILL.md) skill.

## 0.8.0 to 0.8.1 (2027-01-01)

Only the web page changed. The server, the image's build and the REST API did not.

### 0.8.1

- **Broke:** a screen that waits for approval now links to `/admin#devices`. On a screen at `/portal`, that address is Home Assistant's. Our proxy now points the link to `/portal/admin#devices`, and Admin's sign-in keeps the `#devices`, which it dropped. A screen still went to `/admin` ([#106](https://github.com/zmnatz/ha-owui-portal/issues/106)), so Home Assistant's `/admin` redirects to Admin too.
- **Tests:** `test_a_screen_links_to_admin` and `test_a_screen_links_to_admin_for_who_is_signed_in`, in the browser.
- **Nothing to do:** at Portal's own address, and in cards, where our proxy answers that the card is approved, so no code shows.

## 0.5.2 to 0.8.0 (2026-12-30)

All 261 tests that existed passed on 0.8.0 without a change. None of what is under **Broke** was caught by one.

### 0.5.3

- **Nothing to do:** **Show on all viewers**, and dragging a saved screen to another one, use routes that Admin already had. A copy has no state or stores, as before with broadcasts.

### 0.6.0

- **Broke:** Admin's **Add screen** asks for `/admin/screens`, which our proxy refused. Once let through, it showed an address and QR code with Portal's own host. With the app, that is an internal name. Our proxy now puts in Home Assistant's address, followed by `/portal`. The QR code needs a new requirement, `segno`, which Portal uses too.
- **Tests:** `test_add_device_shows_home_assistants_address`, `test_image_screens_reach_portal`, and `test_adding_devices` in the browser.
- **Features, done:** image links for ESP32 and e-ink. [#80](https://github.com/zmnatz/ha-owui-portal/issues/80) moved the app to the `:chromium` image, for everyone, because a second app would have its own key and data. [#81](https://github.com/zmnatz/ha-owui-portal/issues/81) passes the pictures on, at `/portal/screen/<secret>.jpg`, and [#92](https://github.com/zmnatz/ha-owui-portal/issues/92) makes these screens from Home Assistant.
- **Done in #84:** the `cast` action has Portal cast, and never does so by itself. Portal gives the display the address of its own network interface, which is internal in the app, and has no setting for another. So `portal/portal_server.py` starts Portal there, and replaces the address in `cast.play`. `tests/fake_cast` stands in for `pychromecast`.
- **Image screens in Home Assistant:** such a screen is marked with `image`. It has no **Speaker**, and gets a camera's picture instead of video, because Portal's Chromium can only load public addresses. It counts as disconnected after two minutes in which nothing fetched a picture (tried, with a shorter time). Its dashboard gets values all the same, so that was left as it is.

### 0.7.0

Viewers are now called devices.

- **Broke:** a device without a screen, such as a button, is in Portal's lists without a size. The integration stopped with `KeyError: 'width'`, so one button in Portal took down every screen in Home Assistant. It now leaves these devices out.
- **Broke:** Admin uses `/admin/devices`, which our proxy refused. Approving, renaming and deleting screens in Admin failed.
- **Broke:** the button **Viewer settings** became **Device settings**. Cards hide it by that label, so it showed up over dashboards.
- **Tests:** `test_devices_without_a_screen_are_not_screens`, `test_admin_manages_devices`, and `tests/browser_cards.py`, the first browser test of a card.
- **Nothing to do:** devices without a screen, such as buttons, and a key on a device that does have one. They work at Portal's own address, and the integration leaves them out. We filed [#82](https://github.com/zmnatz/ha-owui-portal/issues/82) to have them in Home Assistant, which was turned down for that reason. What stood in the way was that the app had closed port 8000.
- **Nothing to do:** what Admin shows of devices without a screen, their state and when they last checked in, comes over routes that it already had.
- **Nothing to do:** keys, events and webhooks also say `devices` now. The integration does not read those.
- **Done later:** the old names in the REST API. Portal still takes `viewer` and `/admin/viewers`, but only to keep older agents working. We kept them for 0.4.3, and moved to `device` when support for it ended. Pages can still use `portal.viewer`. MCP only answers with `devices`, and our proxy does not read that.

### 0.8.0

- **Broke:** nothing of its own. Admin's **Edit** sends tags to `/admin/devices`, which works since the fix for 0.7.0.
- **Tests:** `test_admin_manages_devices` sets a tag.
- **Features, done:** tags for Home Assistant's areas: [#83](https://github.com/zmnatz/ha-owui-portal/issues/83), in `area_tags.py`. Portal has no way to mark a tag as ours, so the integration remembers which ones it added.

### Found on the way

- Creating a store in Admin never worked through our proxy, since Portal 0.5.0: `POST /stores` was not on its list. Fixed, with `test_admin_adds_a_store`.
- **Open Portal** in Admin is a plain link to `/`, which at our address is Home Assistant and not the viewer. This was so on 0.5.2 too, and also for **Open Portal to connect a device** in the list of devices. Fixed: a script of ours in Admin has links to `/` open `/portal`, with `test_the_logo_opens_the_viewer` and `test_the_list_of_devices_opens_the_viewer` in the browser.

### Afterwards

What a review of the work that followed found. The skill has since changed to prevent these.

- **Built more than was needed.** An option of our own opened and closed port 8000, where the Supervisor's **Network** setting already does that. The Supervisor refused the whole app over it, and turning it off would have cut off Home Assistant too. CI was green.
- **Met the criteria, missed the point.** #83 asked that a screen's tag follows its area. It did, as `ha:area:kitchen`, so sending to `kitchen` still reached nothing.
- **Split by component.** #80 drew pictures in the app and #81 let devices load them. Neither was of use alone, and each left text behind that said the other was missing.
- **Kept too much.** Support for 0.4.3 shaped the code, the tests and the docs of this upgrade, and was removed the same day.
- **Not caught by a test:** the MJPEG stream that restarted every second. A test covered that code, but its stream failed at once, which hid the fault.
