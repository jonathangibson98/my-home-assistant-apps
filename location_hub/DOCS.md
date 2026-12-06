# Location Hub

Location Hub is the **Location** and **Alerts** pages for Home Assistant: who is home, switches, device trackers, a dashboard card and AI arrival alerts. One sidebar entry, one process. The Configuration tab holds the sensor name, log level and MQTT options (see *Configuration tab* below).

## Quick start

1. Install and **Start** the app.
2. Turn on **Show in sidebar**. A **Location Hub** entry appears in your sidebar and opens the home page.
3. Open **Location > Devices**, add one row per person (label and entity) and save.
4. Optional: set up **Alerts** (needs an `ai_task` entity and a `notify.*` service).

## Location and Alerts pages

The add-on opens on a **home page** with a tile for every section: the Location pages (Switches, Devices, Sensor trackers, Dashboard card) the Alerts pages (Arrival places, People & sensors, Notifications, Activity) and the Arrivals pages (Arrival places, Arrival settings, Live arrivals). Click a tile to open that part. On the Location and Alerts pages use the **Home** button at the top to return. **Save changes** at the bottom of a Hub page saves everything you edited there. Switches apply instantly and need no save.

### Location

- **Switches**: live on/off for `input_boolean.*` / `switch.*` entities. They appear when a Dashboard card person has such a tap entity, or a Sensor tracker has "Show as switch" on.
- **Devices**: the sensor name, plus one row per person (label, entity, optional home-state override). The sensor state is the number of people home; each person is an attribute (`alex: Home`, `sam: Greenville, South Carolina`). Home is decided by `zone.home` for entities with GPS, or the entity's own state without GPS. Away cities come from OpenStreetMap Nominatim. After a person has stayed at one spot for `idle_minutes`, their entry becomes what is at those coordinates (for example `Starbucks` or `12 Oak Street`) until they move; named zones and Home are never replaced.
- **Sensor trackers**: each row becomes a `device_tracker`. A matching home state means Home at your house coordinates, anything else is Away, unavailable/unknown is ignored. Deleting a row deletes the tracker.
- **Guessed places**: for someone you can't get a location for, add the person, then one or more times for them (each with the days, a time window and a place) (for example Work, Mon to Fri, 08:00 to 17:00). While they are away in that window the Location sensor shows that place. By default it is used only when they show as Away or unknown; switch **Only when there is no location** off to use it whenever they are away from home. Times follow Home Assistant's time zone.
- **Household**: mark each person Household or Other / guest. **Names for other places** on the same tab lets you pick any zone and give it an optional name for the household and another for everyone else; leave a box empty to keep the zone's own name. **Extra guests** on the same tab: pick a Text helper (`input_text`), press Save, then type names separated by commas and press **Update guests**. Each name appears on the Location sensor as at the house and is counted. They stay until you clear the box. The dashboard card gets a **Who else is here** box for typing them in. They do not get dashboard card tiles, arrival alerts or travel times.
- **Dashboard card**: a live **Preview** of the card at the top, then one row per person. Tap the picture to choose it: **Automatic**, a Home Assistant person picture, one of your images from the `www` folder, **Upload from this device**, or a pasted link. Uploads are saved to `www/location_hub/` and used as `/local/location_hub/...` (JPG, PNG, WebP or GIF, up to 8 MB). Pick **Household**, **Friends** or **Hidden** for each person; the tap entity is under each person, and titles, columns and the separator are in the fold-out below. Save, then copy the YAML (needs Mushroom and Bubble Card from HACS). New people appear here after you save them on Devices.
  - **Keep the card up to date in my dashboard**: turn it on, pick a dashboard, then pick where the card goes: **Add it inside** a pop-up's stack, a stack, grid or view, or **Replace a card** you pasted before. The add-on puts only the people card there, marks it, and from then on finds and updates that same card, even if you move it. Every other copy on any dashboard you can edit is updated too, including unedited-layout copies pasted in by hand (your own tweaks inside a copy are overwritten). If a copy already exists you do not need to pick a place. Automatic and YAML-mode dashboards are skipped. Needs Mushroom (and Bubble Card for the separator) from HACS; the page warns if they are missing. The YAML is still available, folded away, to paste by hand.

### Arrivals

The add-on version of the AppDaemon `PresenceSensors` app, for every zone instead of only home. It uses the people from **Location > Devices**.

- Each zone gets a sensor named `sensor.arrived_<zone>` (Home is `sensor.arrived_home`, Work is `sensor.arrived_work`). With **Track every zone** off, only the zones you add on the Places tab get one.
- The state says who arrived: `alex_home`, `jordan_alex_sam_work`, or a **group name**. To name a group, add the zone on the Places tab, add a group, tick the people and type the state you want (for example `alex_sam_home`). It is used when exactly those people arrive together within the **group window**.
- After the **clear time** with no new arrival, the state returns to `no one arriving`. When nobody is at the place it is `nobody home` (Home) or `nobody here` (other zones).
- Attributes: `place`, `zone`, `people` (who arrived), `arrived_at`, `count_here`, and a true/false `<person>_<zone>` for each person (for example `alex_home`).
- `sensor.latest_arrival` is the newest arrival at any zone (turn it off in Settings if you do not want it).
- Every arrival fires the event `location_hub_arrival` with `place`, `zone`, `place_slug`, `people`, `ids`, `key` and `test`. Use it as an automation trigger.
- The Live tab shows each sensor and has a **Test arrival** button. A test shows on the sensor until the clear time.
- Replacing the AppDaemon app: turn the app off first, then delete the old `sensor.arrived_home` it made with `set_state` (Developer tools > States has no delete, so restart Home Assistant). The add-on's sensor then takes the `sensor.arrived_home` ID. Recreate your combos as groups on the Home place.
- A person is at a place when their entity's state is that zone's name. `home` always means `zone.home`, and a Devices **home state override** also counts as home. `unavailable` and `unknown` are ignored.

### Alerts

- **Places**: zone, who triggers it, any/all mode, wait time, days, time window, title, extra details, custom style. Preview or Send test per place.
- **People & sensors**: the people alerts track, with notes for the message writer.
- **Notifications**: master switch, AI task entity, notify service, limits, global style, fallback text, household context sensor. The **Locations sensor** field is the "Our Locations" context for the AI. Leave it blank to use this add-on's own location sensor.
- **Activity**: the last 60 sent, skipped and previewed alerts.

Requirements for these pages: an MQTT broker (Mosquitto add-on or external) for the location sensor's unique ID (without one it falls back to a plain sensor with no unique ID), an `ai_task` entity and a `notify.*` service for alerts.

### Configuration tab

| Option | What it does |
| --- | --- |
| `sensor_name` | The name of the location sensor in Home Assistant, for example `Household Locations`. Change it and restart the add-on to rename the sensor (see *Naming the location sensor* below). |
| `sync_entity_id` | On by default. When the name changes, the entity ID is renamed to match. Turn off to keep your current entity ID. |
| `unique_id` | Optional. Paste the Unique ID from an old Location Tracker / Location Hub to keep the same sensor. First run only. |
| `idle_minutes` | Default 10. Once a person has stayed at one spot this many minutes, their entry on the location sensor shows what is there (a business name, else a street address) instead of `City, State`. `0` turns it off. |
| `idle_radius_m` | Default 100. How far (in meters) a phone can drift and still count as staying at one spot. |
| `backup_path` | Default `/share/location_hub_backups`. Where the Backup page saves backups. Must be inside `/share`. |
| `backup_keep` | Default 20. How many saved backups to keep; the oldest are deleted when you save a new one. |
| `log_level`, `log_location_updates` | Logging. |
| `mqtt_host`, `mqtt_port`, `mqtt_username`, `mqtt_password` | For the location sensor and device trackers. Leave blank to use the Mosquitto add-on. |

Option changes need a restart.

### Naming the location sensor

Type the name you want in the `sensor_name` option, for example `Household Locations`, and restart the add-on. Home Assistant shows that name right away.

- The **entity ID** follows the name by default: `Household Locations` becomes `sensor.household_locations`. The add-on renames it in Home Assistant's entity registry for you (needs MQTT). The sensor keeps its permanent unique ID, so renaming never makes a duplicate. **Home Assistant does not update dashboards, cards or automations that use the old entity ID**, so change those yourself. Turn this off with the `sync_entity_id` option to keep the entity ID you have.
- If the rename says the ID is already used, an old unavailable entity is holding it. Delete that one in *Settings > Devices & services > Entities*, then restart the add-on.
- You can also rename it on the **Location > Devices** page without a restart. Whichever you changed last wins: if you rename on the page and later change the option, the option wins; restarting without touching the option keeps the page's name.
- Old-style values such as `sensor.location_tracker` still work and are shown as `Location Tracker`.
- Want an entity ID that is different from the name? On **Location > Devices**, type it in the **Entity ID** box (it must look like `sensor.something`) and save. Your choice is kept; it is not changed back later. Changing it in Home Assistant itself (the sensor's gear) also works, and the add-on picks it up.

### Prebuilt image

`config.yaml` has `image: "ghcr.io/jonathangibson98/{arch}-addon-location_hub"`. Home Assistant replaces `{arch}` with `aarch64` or `amd64` and downloads that image, tagged with the add-on's version, instead of building on your Pi. The repo's GitHub Action builds and publishes it whenever you push to `main` with a new `version` (no tags or releases needed). The package must be **public** or Home Assistant cannot pull it. If an install says the image was not found, the build has not finished yet (check the Actions tab) or the version in `config.yaml` was never pushed.

### Data stored

The pages keep `devices.json`, `trackers.json`, `settings.json`, `card.json` and `config.json` in `/data/hub`, which is included in add-on backups.

### Moving over from the separate add-ons

- **From Location Hub 1.x or 2.x** (slug `location_hub`): install this version over it. Your settings are kept. The map and its history are gone; `tracker.db` and the map's old `settings.json` stay in `/data` unused and can be ignored.
- **From Location Tracker / Arrival Alerts**: add-ons cannot read each other's data, so re-enter settings once. To keep the old location sensor, copy the **Unique ID** from the old Location Tracker UI into the `unique_id` option before the first start.
- **From the Travel Times add-on**: see *Moving over from the old Travel Times add-on* under Travel Times below.
- Stop the old add-ons first: they use the same ingress port and MQTT topics.
- If a sensor or device tracker comes up with a `_2` suffix, delete the old unavailable entity in Settings, Entities, then restart.

## Travel Times

Near real-time Waze drive-time sensors: person to place, person to person, groups, and distance trackers between people. It used to be its own add-on; it now lives here as the **Travel Times** group on the home page (open `travel/` or tap a tile). Sensors keep their entity IDs, MQTT topics and device, so dashboards and automations carry over.

It needs the same MQTT broker as the location sensor (the MQTT options on the Configuration tab apply to both). Its data is in `/data/travel`, separate from `/data/hub`, and is included in add-on backups. The hub's Backup page does **not** cover it: use the Travel **Backup** page.

### Moving over from the old Travel Times add-on

1. In the **old** Travel Times add-on, open **Backup**, pick the folder **Share**, and tap **Back up now**.
2. Stop the old add-on (they use the same MQTT topics, so don't run both).
3. In Location Hub, open **Travel backup**, pick the same Share folder and **Restore** that file.
4. Open **Live** to check the routes, then uninstall the old add-on. If the dashboard card was installed, it is kept and updated automatically.

### Using Travel Times
- People: name + the person/device_tracker that holds their GPS.
- Places: a zone, "lat, lon", or a street address.
- Routes: each route is one sensor. "From" is a person; "To" is a place or another person (follows them live).
  Existing setups keep their sensors; use "Everyone -> all places" to fill in every combination.
- Routes: grouped by person. Tap a person's name to track every place for them; tap a chip to turn a single route on or off.
- Groups: 2+ people going to one or more places (for example you and your partner heading home or to the airport). Each destination you pick gets its own sensor. The state follows the rule you pick (longest, shortest or combined total); attributes list each person and the total time and distance.
- Trackers: how far apart people are. Pick 2 people for one tracker, or 3+ and every pair is tracked (3 people = 3 pairs, 4 = 6, up to 8).
  Each tracker makes a drive-time sensor and a distance sensor (under "Sensors to create" you can switch either one off, or both). Choose what they report: the farthest pair (how spread out the group is), the closest pair, or the average.
  Attributes list every pair (drive minutes, road distance, straight-line distance) plus the closest and farthest pair. Tick "Also make a sensor for each pair" for one sensor per combination.
  Each pair needs one Waze call (A to B; the time is the same either way), shared with any existing person-to-person route, and the usual moving/parked update speeds apply.
- Find a place (fast): the Find tab's "Address" mode searches US Census, OpenStreetMap and Photon at the same time and shows results as soon as the first answers. It also does search-as-you-type, businesses, and "lat, lon". Tap Add to save it as a place. It only gets routes (sensors) for the people you tick under "Also track it from"; tick nobody and it is just saved, with no sensors.
  The 🔎 button on a place does the same and fills in that place's coordinates.
- Find a place (AI): choose an `ai_task` entity in Settings, type e.g. "closest Lowe's", pick Near Home or a person, and tap Add.
  The model suggests places, the add-on geocodes the addresses for accurate coordinates, and the place is added, with routes only for the people ticked (none if you tick nobody).
  Results are only as good as the model's knowledge; a model with web search gives the best results.
- Save. Sensors appear under Settings > Devices & services > MQTT.

### Keeping Travel Times out of the database
Every sensor writes to Home Assistant's history database each time its state or attributes change, and the add-on cannot stop that itself. These options (Settings > Database) cut it down:
- **Only make what you pick.** Places you add create no sensors until you tick a person; trackers let you turn off the drive-time and/or distance sensor, and switching one off deletes that sensor. Routes you already have stay until you untick them.
- **Small database mode.** Whole-number minutes and distance, no ETA / last-calculated / straight-line attributes, and no long-term statistics. Values only change when the answer really changes, so far fewer rows are written. It takes effect on the next update and republishes the sensors.
- **Keep them out completely.** Open *Keep them out of the database* in the same settings page: it lists your exact Travel Times sensors as a ready-to-paste `recorder:` block. Paste it into `configuration.yaml` (merge it if you already have a `recorder:` section) and restart Home Assistant. Excluded sensors still work for cards and automations; they just have no history graph.
- **Clean up.** *Clear stored history now* deletes what is already stored for those sensors. *Clear their history for me* does that automatically every hour or day. That removes history after it was written; it does not stop it being written.

### Direction of travel (optional)
Switch it on only where you want it. It adds one sensor each and uses no extra Waze calls: it compares the straight-line distance now with the distance a few minutes ago (Settings > Direction of travel).
- Routes: Routes tab > the 🧭 chips under each person (or **All**). Sensor `sensor.<person>_direction_to_<place>`: `toward`, `away`, `stopped`, `arrived` or `unknown`. Attributes: `heading`, `change` and `closing_speed` (negative change = getting closer).
- Groups: *Also track direction of travel*. `toward` or `away` when everyone who is moving agrees, otherwise `mixed`.
- Trackers: the direction extra gives `closing`, `spreading`, `steady` or `together`.
- People: *Heading sensor* gives a compass direction while they move, with speed.
- Driving past a place sideways keeps the last known direction instead of flipping. Straight-line distance can say `away` for a moment on a winding road that has to curve away from the place first.

### How "real time" works
Every 5s the add-on reads each person's GPS from HA. If someone moved more than the threshold since the last
Waze call, the pair refreshes every "moving" interval (default 60s). Otherwise every "parked" interval (default 10 min).
Inside the arrival radius the sensor is 0 and no Waze call is made. A global cap (default 20 calls/min) protects you from Waze.

### Who can see what
Home Assistant admins see every page. Any other Home Assistant user who opens the add-on gets the Travel Times Live page only (the hub's own pages, settings and API are admin only too). The add-on reads who is asking from the ingress headers and checks that user against Home Assistant's user list (refreshed every minute); the server rejects every other request from non-admins, so it is not just hidden. If Home Assistant can't be asked, or a request carries no user, nobody is treated as admin; check the add-on log for "Could not check admin users".

### Notes
- Uses Waze's unofficial routing endpoint (same one the HA Waze integration uses). It can change or rate-limit without warning.
- Location freshness is limited by how often the phone reports GPS.

### Travel backups
The Travel **Backup** page (separate from the hub's Backup page) saves your people, places, routes and settings as a JSON file. Pick the folder with the folder picker:
add-on storage (default, included in Home Assistant backups), `/share`, `/media` or `/config`.
Turn on daily or weekly automatic backups and choose how many files to keep. Restore replaces your current setup with the chosen file
(the backup folder and schedule are kept). 

### Dashboard card
Settings > Dashboard card > **Install card** copies the card into `/config/www/travel-times-card/` and adds it to your dashboard resources
(if `/config/www` didn't exist, restart Home Assistant once; if your dashboards are in YAML mode, add the resource shown yourself).
Then add a **Travel Times** card from the card picker. Every option is in the card's visual editor (Content, Filter, Size & fit,
Text & spacing, Tiles, Look). You can also use YAML. Any option left out uses its default.

```yaml
type: custom:travel-times-card
# content
title: Travel Times
layout: list          # list or tiles
group_by: person      # person, place or none
sort: name            # name or minutes
people: [Alex, Sam]     # optional filter
places: [Home, Work]  # optional filter
entities: []          # optional: only these sensors
show_groups: true
show_trackers: true
show_distance: true
show_direction: true  # shows toward / away / stopped when direction is switched on
show_via: false
show_members: true
warn_above: 30        # minutes, value turns orange
alert_above: 60       # minutes, value turns red
# size (numbers are px; "50%", "30vw", "20em" also work)
width: 480
height: 270
min_width: 200
max_width: 800
min_height: 120
max_height: 600
aspect_ratio: "16:9"  # height follows the width (ignored when height is set)
align: center         # left, center or right (when narrower than its space)
fit: shrink           # scroll, shrink (text shrinks to fit) or clip
min_font_scale: 0.5   # smallest text size when shrinking
# text and spacing
font_size: 14         # px
font_scale: 1.2       # multiplier, bigger text for a TV
title_scale: 1
value_scale: 1
padding: 8            # px
gap: 8                # px between rows / tiles
row_height: 40        # px, minimum height of each row / tile
border_radius: 12     # px
# tiles
columns: 3
tile_min_width: 136   # px, used when columns is not set
# look
transparent: false
hide_scrollbar: false
# auto scroll (only moves when the list is taller than the card)
auto_scroll: true
scroll_mode: continuous  # continuous or page
scroll_speed: 30         # px per second (continuous)
scroll_pause: 3          # seconds to wait at the top and bottom (continuous)
scroll_interval: 5       # seconds between page jumps (page)
scroll_resume: 10        # seconds to stay still after a touch / scroll
```

Sizing tips:
- **Exact px box:** set `width` and `height`. Add `fit: shrink` and the text scales down so everything is visible without scrolling.
- **Keep a ratio:** set `aspect_ratio` (for example `16:9`) and leave `height` empty. Use `width` or `max_width` to choose how wide it is.
- **Sections view:** with no px height or ratio you can drag the card's corner to resize it. With a px height or ratio the card sizes itself.

## Backups

Two ways, and they work together:

- **The Backup page** (home page tile, or the **Backup** button at the top of the page). **Save backup now** writes one JSON file with your devices, sensor trackers, dashboard card, sensor settings, alert places and people, and the add-on options. Files go to `backup_path` (default `/share/location_hub_backups`), which is **kept when you uninstall the add-on**. The newest `backup_keep` (default 20) are kept. **Download a copy** saves the same file to your phone or computer.
- **Restore** picks a saved backup, or a file you upload. Before anything changes, a safety copy of your current data is saved (shown in the same list, never deleted automatically). Then the files are replaced, the add-on options are restored if you leave that ticked, and the add-on restarts. Your MQTT password is never put in a backup, and a restore keeps the one you have now.
- **Home Assistant's own backups** also include the add-on's `/data`, and are the way to carry the add-on's options across an uninstall if you did not save a backup first.

To move to a fresh install: save a backup, uninstall, reinstall, open the Backup page and restore it.

## Troubleshooting

- **Location sensor unavailable**: check MQTT. The Location page shows `Mode: MQTT` or `REST (no unique ID)`.
- **Someone shows `unknown`**: wrong entity ID. Check Developer Tools, States.
- **Alerts never send**: check Alerts > Activity for "skipped" reasons (cooldown, time window, paused) and that the AI entity and notify service are set on the Notifications page.
- **Log shows MQTT errors**: install and start the Mosquitto broker app, or enter your broker details manually.

Set the log level to `DEBUG` in the app's Configuration tab for more detail.

## What it does not do

- It does not talk to Apple, Google or any cloud service for locations. It only reads Home Assistant. Away city names and idle place names come from OpenStreetMap Nominatim.
- It does not record location history or draw a map.
