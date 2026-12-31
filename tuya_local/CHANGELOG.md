# Changelog

## 2.6.0

- **Party Lights modes can use any Home Assistant icon.** On a music mode's New or Rename screen, type an emoji or an icon name like `mdi:disco-ball`, or search the icons and tap one. It shows in the mode list, the Music tab and the top of the Party tab. Needs internet on your phone to draw the icon picture.
- **Music sync now colors the lights from the picture showing right now**, instead of waiting for the album art to change. It happens when a song starts with the same cover, when your "only sync when" template turns true, and right after you change a music setting.

## 2.5.3

- **Send to AI Builder finds the add-on again.** It said it couldn't find AI Builder because Home Assistant doesn't let Local Hub list other add-ons. It now looks AI Builder up in Home Assistant's own side-panel list. If it still can't, the card is saved and waits in AI Builder > Build > Cards.

## 2.5.2

- **Copy and Send to AI Builder buttons** under the dashboard card in Party Lights > Setup. Copy puts the card text on your clipboard. Send to AI Builder opens its Build > Cards tab with the card already in the editor (needs AI Builder 3.40.0 or newer).
- **The card now shows your home-network address** (found from Home Assistant) instead of the Nabu Casa one, which can't reach that port. If the address can't be found it says `homeassistant.local`.

## 2.5.1

- **The Party page port is now in the Network section** of Local Hub's Configuration (**Party page for dashboards**), not in the options list. Type a free port there to turn the page on, leave it empty to keep it off. An older "Party dashboard port" option you may have set keeps working until you use the Network box.

## 2.5.0

- **Pick which Party entities Home Assistant gets.** In Party Lights > Setup > Home Assistant entities every entity has a switch. Untick one and it is removed from Home Assistant; tick it again and it comes back. Includes the album-art sensor.
- **Party page for a dashboard.** New option **Party dashboard port** (default 0 = off). Set it to a free port such as `8780`, restart Local Hub, and that port shows only the Party page: power, light mode and colors, with no settings, no other tabs and no sliders. Add it to a dashboard with a Webpage card (`type: iframe`, `url: http://YOUR-HA-ADDRESS:8780/`). Setup shows the exact card text. It only accepts the commands that page needs (start or end the party, pick a mode, pick colors); everything else is refused. It has no sign-in, so anyone on your home network can open it.

## 2.4.0

- **Bluetooth strips stay connected.** Each strip now gets a background keeper that holds the link, notices when it drops and reconnects (waiting longer between tries while the strip can't be heard). Commands go out instantly because the link is already open. Turn **Stay connected** off in a strip's settings to go back to letting go after 5 minutes (so the phone app can use it).
- **Better at hearing weak strips.** Looking for the strip is tried three times (10 seconds each) before giving up, and the connect has a longer timeout.
- **Real errors.** The strip's card and the add-on log now say what actually failed, not just "cannot hear the strip". A very weak signal (around -85 or worse) is the usual cause: move the Home Assistant box or the strip closer, or use a USB Bluetooth adapter on an extension cable.

## 2.3.0

- **Local Devices is tidier.** Four tabs: **All devices** (everything connected in one list, grouped by type, with On/Off for plugs and Bluetooth strips and a "needs attention" count), **Tuya** (Devices, Find and Account all inside it), **Cloud Intelligence** and **Bluetooth**. Cloud Intelligence plugs are no longer mixed into the Tuya list. Each kind of device is one entry in a list in the page, so a new kind later gets its own tab and its own group in All devices without crowding the others.

## 2.2.0

- **New section: Daily Facts.** Makes today's **notable birthdays** and **notable deaths** with your Home Assistant AI Task (the same idea as a Fact Maker automation). Tap **Make them now** or turn on **Make them automatically** (every 6, 12 or 24 hours and when the date changes). Someone who died today, this very year, gets a 🕯️ **Died today** tag and goes first. Wrong dates are thrown out. Results show up as `sensor.notable_birthdays` and `sensor.notable_deaths`, and can also be published to an MQTT topic you choose (for file_reader). Optional interests (typed, or read from a sensor's attributes) put matching people first.

## 2.1.0

- **Two sections now: Local Devices and Home Features.** Local Devices is everything above (Devices, Find, Account, Cloud Intelligence, Lights). **Home Features** holds **Party Lights**, **Sleep Tracker** and **Calendar Plus**, which now run inside Local Hub, so you install one add-on instead of three. They keep their own pages, shown inside Local Hub.
- **Shorter dropdowns.** Party Lights now puts only 10 modes in its Home Assistant mode dropdown (pick which ones under Setup → Modes in the dropdown; Short list and All modes buttons). Your own custom options in a linked helper are left alone. Each Bluetooth strip has the same: only 6 effects show by default, pick more under its Settings.
- **Your Sleep Tracker data comes over by itself** on first start, from the newest backup in the old add-on's backup folder (turn on its backups first, or press Back up now in the old add-on, then stop it). Party Lights has no export, so its settings have to be entered again. Stop the old Party Lights, Sleep Tracker and Calendar Plus add-ons first (two copies would make duplicate entities). Automations that call `hassio.addon_stdin` need the new add-on slug.
- **Calendar Plus is in Home Features too.** On first start it imports your calendars, people, kinds and settings from the newest backup of the old Calendar Plus add-on (stop the old one first). Same sensors and device, so your entity ids stay. Calendar events and links live in Home Assistant, so they aren't touched.
- New permissions (needed by the features): Home Assistant API, Supervisor API, stdin, the `/share` folder, and write access to the Home Assistant config folder (Calendar Plus installs its calendar part and keeps backups there).

## 2.0.0

- **Renamed to Local Hub** (sidebar, page title). The add-on keeps its internal ID, so nothing needs reinstalling and your Tuya devices, plugs and settings stay as they are.
- **New Lights tab: Bluetooth LED strips, no extra integration.** Strips that use the Lotus Lantern, LotusLamp X or duoCo Strip apps (names like ELK-BLEDOM, LEDBLE, MELK) are found, added and controlled right here. Each strip you add becomes a Home Assistant light with color, brightness and 22 effects, made with MQTT discovery like every other Local Hub device. This replaces the elkbledom integration, so remove it after you move your strips over.
- Tap **Find strips**, then **Add**. You never type a Bluetooth address (you can still add one by hand if the scan cannot hear it).
- The add-on now asks for access to the host's Bluetooth (`host_dbus`). Home Assistant shows this when you update.
- Strips are only connected when needed and let go after 5 minutes, so the phone app works again in between.
- The Bluetooth command bytes follow the elkbledom and elkbledom-fastlink integrations (MIT licensed).

## 1.6.0

- **Every Tuya device and every Cloud Intelligence plug is now its own Home Assistant device**, so you can give each one an area (Settings → Devices). Before, everything sat under one device called Local Devices. Existing entities move over on their own and keep their entity IDs; an empty "Local Devices" device may be left behind and can be deleted.
- **The capture page now tells you what it sees:** whether your phone reached it, whether the phone refused the certificate, which sites it talked to, and how many codes it found. If a capture comes back empty, this says why.

## 1.5.1

- Fixed **Start capture** failing with "Is port 8080 already in use?". The port was fine: the capture tool crashes on Alpine 3.25, so the add-on is back on 3.24. A failed start now shows the real reason.
- Connected Cloud Intelligence plugs now have their own section on the **Devices** tab, with On and Off.

## 1.5.0

- **Cloud Intelligence plugs connect right here**: tap **Connect** on a saved plug and it shows up in Home Assistant as a switch. No separate integration needed.
- The plug's IP address is found automatically, and found again if it changes.
- Add a plug by hand, set how often it is checked, and turn it on or off from the page.

## 1.4.0

- **Cloud Intelligence plugs are now saved**: captured codes stay on the page after you stop the capture or restart the add-on. Name each plug so you know which is which, or delete it. **Stop and clear** is now **Stop capture**.

## 1.3.0

- **Renamed to Local Devices** (sidebar, page title and the Home Assistant device). The add-on keeps its internal ID, so nothing needs reinstalling and your settings stay. The device in Settings → Devices is renamed on its own.
- **Cloud Intelligence tab**: a short-lived capture (starts only when you tap it, stops after 30 minutes) that shows the device name, access key, access token and product key for your Cloud Intelligence plugs, with copy buttons, ready to paste into the [Cloud Intelligence Plugs](https://github.com/jonathangibson98/ha-cloud-intelligence-plugs) integration. Stop and clear forgets the codes.

## 1.2.0

- **Robot vacuums**: a device page now has a **Robot vacuum setup** panel. It guesses which data points are the status, start/pause, mode and battery, you check the numbers, and it creates one proper Home Assistant vacuum (start, pause, stop, return to dock, battery, status, optional fan speed and find-my-robot). Cloud sync sets this up on its own for vacuums it recognises.
- **Friendly names for modes**: every select (and the vacuum's fan speeds) has a **Name the options** box. Type a friendly name next to each raw value; Home Assistant shows and sends the friendly one.
- **No more "DP n" clutter**: unnamed data points are now off by default, there is a **Hide all unnamed "DP n" entities** button, and setting up the vacuum hides the data points it replaces.
- Fixed doubled names like "Living Room Lamp Living Lamp".

## 1.1.0

- **One Home Assistant device**: every entity from every Tuya device now lives under a single device called **Tuya Local**, instead of one device per lamp or plug. Each entity name starts with the Tuya device's name (for example `Dresser Lamp Light`), so entity IDs read `light.dresser_lamp_light`. Entities keep their unique IDs, so history and dashboards carry over. The old per-device entries are left empty in Settings → Devices: delete them there.

## 1.0.0

First release.

- **Find devices**: listens for Tuya devices on your network and shows each one's IP address and protocol version. Devices you already added are moved to their new IP address automatically.
- **Check connection**: a step by step test for one device (is it on the network, does port 6668 answer, which protocol version and key work) that says in plain words what is wrong, and fixes the protocol version and IP address when it can.
- **Sign in with a QR code** (Smart Life / Tuya Smart app, no developer account) to fetch every device's local key and data point list from your Tuya account, once.
- **Import from LocalTuya**: brings in the devices, IP addresses, keys and entities saved in LocalTuya.
- **Local control** over protocol 3.1 to 3.5, with automatic protocol detection and automatic reconnects. Devices are published to Home Assistant with MQTT discovery: switches, lights (brightness, colour temperature, colour), numbers, selects, sensors and binary sensors.
- Rename entities or hide the ones you do not want from the device card.
