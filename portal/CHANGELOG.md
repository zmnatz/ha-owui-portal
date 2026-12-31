# Changelog

## 0.3.0.43

Test build of develop at ce70dea. Not released yet:

- Share the helper for links that open a new tab
- Test the ways to Admin that start in Home Assistant's own frontend
- Changelog: put what users must do for 0.4.0 first
- Integration: draw image screens in Home Assistant's timezone
- Upgrade skill: lean on Portal, and check what CI cannot see
- App: cast to displays from the app too
- Cast: say when Portal cannot tell that it lost the display
- Integration: cast a dashboard to a Google Cast display
- Require Home Assistant 2026.12 and Portal 0.8.0
- Fix the app's port, area tags and MJPEG cameras
- Changelog: drop the line about the Picture sensor
- Integration: fix creating image screens from Home Assistant
- Fix translation: remove angle brackets for hassfest
- Fix translation: remove backticks for hassfest
- Integration: Fix picture entity to use ImageEntity
- Integration: Add create_image_screen option to config flow
- Changelog: Add create_image_screen service entry
- Integration: Add create_image_screen service for image screens
- Fix: add /data/portal_lan_ip permission to AppArmor profile
- Fix: remove ingress_port, add LAN IP timeout and fallback
- Re-enable direct Portal port 8000 access with API key
- Fix camera picture backoff, log filtering, and browser video-to-picture transition
- Fix camera picture backoff and log filtering
- Integration: give screens a Portal tag for their area (#83)
- Fix CI issues: syntax errors, camera picture caching, log filtering
- Remove CI tests for Portal 0.4.3
- Update CHANGELOG for Portal 0.8.0 release
- update changelog
- feature: Add camera entity to devices
- feat: draw screens for devices without a browser, in the app (issue #80) (#88)
- feat: serve image screens at Home Assistant's address, as pictures
- fix: open the viewer from Portal's Admin, instead of Home Assistant (#87)
- feat: move to Portal 0.8.0, with a skill for the next upgrade (#85)
- fix: set git identity in the prerelease job (#78)
- Publish develop merges as Marketplace pre-releases (#77)
- docs: install the integration from develop, through the Marketplace (#76)
- test: browser tests for Admin's sign-in and key fill-in (#75)
- docs: say what Portal and this repository are, and lead with prompts (#72)
- feat: live cameras on screens, as a pop-up or in a page (#73)
- feat: one changelog for the app and the integration (#70)
- feat: require a Home Assistant login for Portal's Admin (#66)
- docs: the app's next changelog, and no more port 8000 (#65)
- chore(deps): bump astral-sh/setup-uv from 6.8.0 to 10.4.2 (#64)
- chore(deps): bump actions/checkout from 5.1.0 to 7.0.1 (#63)
- ci: pin actions to commits (#62)
- refactor: keep the app and the integration on one branch (#59)
- docs: how to branch and label app and integration work (#58)
- ci: build app-develop from app-next (#57)
- docs: configure agent skills for this repo (#50)
- fix: offer the restart after an update in Settings > Updates (#49)
- Update README.md to remove duplicate badge (#48)
- docs: add storybook home view screenshots (#47)
