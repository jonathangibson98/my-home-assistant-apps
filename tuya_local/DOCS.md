# Local Hub: Documentation

## What you need

- The **Mosquitto broker** add-on (or your own MQTT broker, set in this add-on's Configuration).
- Home Assistant and your Tuya devices on the same network. This add-on runs on the **host network** so it can hear the devices' UDP announcements.
- For the QR login: the Smart Life or Tuya Smart app on your phone.

## Where things are

**Local Devices** has four tabs. **All devices** lists everything that is connected, grouped by type, with On/Off where it makes sense. **Tuya** has everything for Tuya devices (Devices, Find and Account inside it). **Cloud Intelligence** and **Bluetooth** have their own pages. A new kind of device later gets its own tab and its own group in All devices.

## Setup in five minutes

1. **Tuya, Account, Import from LocalTuya** (only if you used LocalTuya). Nothing is changed in LocalTuya. Then switch LocalTuya off for the devices you move, because **a Tuya device only accepts one local connection at a time**.
2. **Tuya, Account, sign in**: in the app go to *Me → Settings (gear) → Account and Security → User Code*, copy the code, paste it here, tap *Show QR code*, then scan the code with the app's scan icon and approve. Tap **Get my devices**. This fetches every device's current local key and its list of data points, once.
3. **Tuya, Find, Scan now**: devices on your network show up with their IP address. Saved devices get their IP address updated.
4. **All devices** (or **Tuya**): each device connects by itself. Open *Entities in Home Assistant* to rename an entity or hide one you do not want. The *On / Off* buttons let you test a switch or light.

Each Tuya device appears as its own Home Assistant device (Settings → Devices), so you can give it an area. Each entity's name starts with its Tuya device's name, so rename the device on its Settings panel *before* you rely on the entity IDs. Renaming later changes the display name; Home Assistant keeps the old entity ID.

## When a device will not connect

Open the device and tap **Check connection**. It tests, in order: is the device heard on the network, does its port answer, and which protocol version and key work. The text at the bottom says what to do. The usual causes:

| What you see | Cause | Fix |
|---|---|---|
| "The device refuses the connection" | Something else holds the device's single local connection: the Tuya Smart / Smart Life app open on a phone, LocalTuya, another add-on. | Close the phone apps, switch the other integration off, wait a minute. |
| "Connected, but the reply could not be read" | The local key or protocol version is wrong. Re-pairing a device in the app creates a new key. | Tuya, Account → **Get my devices**. |
| "The device does not answer" | Unplugged, weak Wi-Fi, or a new IP address. | Tuya, Find → **Scan now**. Give the device a fixed IP in your router. |

The add-on tries every protocol version by itself and remembers the one that works.

## Bluetooth lights (Bluetooth tab)

For LED strips and bulbs that use the **Lotus Lantern**, **LotusLamp X** or **duoCo Strip** apps (Bluetooth names like `ELK-BLEDOM`, `ELK-BLE`, `LEDBLE`, `MELK`, `ELK-BULB`). This replaces the elkbledom / LED BLE integrations.

1. Close the strip's phone app. A strip only talks to one device at a time.
2. **Bluetooth tab, Find strips**. Strips show up with their signal strength. Turn on *Show every Bluetooth device* if yours has an odd name.
3. Type a name and tap **Add**. The strip appears in Home Assistant as a light (color, brightness, effects). You can also use the On, Off, color, brightness and effect controls on the page.
4. If you used the elkbledom or LED BLE integration for the same strip, remove it, or you will have two lights for one strip.

Things to know:

- **Range**: the Home Assistant box needs to hear the strip. Put it within a few meters, or add an ESPHome Bluetooth proxy near the strip. The add-on uses the Bluetooth adapter of the machine running Home Assistant.
- **No state back**: these strips cannot report what they are doing. If you change one with the phone app or the remote, Home Assistant will not know until you change it again.
- **Connection**: by default the add-on keeps each strip connected and reconnects by itself if it drops. A strip only talks to one device at a time, so while the add-on holds it the phone app can't. Turn **Stay connected** off in the strip's settings and the add-on connects only when you send a command and lets go after 5 minutes.
- **Weak signal**: a signal of about -85 or worse (shown when you scan) is very weak and the connection will be flaky. Move the Home Assistant box or the strip closer, or use a USB Bluetooth adapter on an extension cable. Bluetooth proxies (ESPHome) don't help, the add-on uses the box's own Bluetooth.
- **Dimming**: by default brightness is done by dimming the color, which works on every strip. If your strip has its own brightness and you prefer it, open the strip's *Settings* and switch *Dimming*.
- **Short effect list**: only 6 effects show in the Home Assistant dropdown by default. Open the strip's *Settings*, tick the effects you want (they save by themselves), or use **Short list** / **All effects**.
- **Effect speed** is under *Settings*. It is sent before an effect starts.
- **"Bluetooth is not available"**: the add-on cannot see the host's Bluetooth. Restart the add-on after updating, and check Settings > System > Hardware for a Bluetooth adapter.
- **"Cannot hear the strip"**: it is off, out of range, or connected to the phone app. Close the app, switch the strip off and on, and try again.

The command bytes come from the open source elkbledom and elkbledom-fastlink integrations (MIT licensed).

## Entities

| Tuya data point | Home Assistant entity |
|---|---|
| on/off, settable | switch |
| on/off, read only | binary sensor |
| list of choices, settable | select |
| number, settable | number (with its range and unit) |
| number or text, read only | sensor (power, voltage, current, energy, battery, temperature and humidity get the right device class) |
| lights (`switch_led`, brightness, colour temperature, colour) | one light |

Things that are not mapped by hand (vacuums, climate, covers, fans) still work: their data points show up as switches, selects, numbers and sensors you can use in automations. Older lights that use the first-generation colour format (`colour_data` without `_v2`) are brightness and colour temperature only. Data points named *countdown* are hidden by default.

If the account has no data point list for a device (or you added it by hand), the add-on reads what the device reports and makes a switch for each on/off value and a sensor for each other value.

## Cloud Intelligence plugs

**Get the codes.** On the **Cloud Intelligence** tab tap **Start capture**, set your phone's Wi-Fi proxy to the server and port shown, install and trust the certificate from http://mitm.it, then open the Cloud Intelligence app and tap into each plug. The plugs appear on the page and are saved. Press **Stop capture**, turn the phone's proxy off and delete the certificate profile. The capture stops by itself after 30 minutes. You can also use **Add a plug by hand**.

**Connect.** Name the plug and tap **Connect**. It shows on the **All devices** tab and appears in Home Assistant as a switch on its own device, controlled over your network. If you used the Cloud Intelligence Plugs integration, delete that plug there first (Settings → Devices & Services). The new switch may have a different entity ID, so check your automations and dashboards.

**Codes and settings.** The IP address is found automatically; type it only if the plug is not found. You can change how often the plug is checked (3 to 300 seconds). If a plug starts rejecting its codes, capture it again: the new codes are picked up on their own.

Saved plugs are kept in `/data/ci_plugs.json` (part of add-on backups). Treat the codes like passwords.

## Robot vacuums and friendly names

Open the device, then **Robot vacuum setup**. The data point numbers are filled in from what the vacuum reports (status is usually 5, start/pause 2, power 1, mode 3, battery 6). Fix any that look wrong and tap **Create vacuum**. It makes one vacuum entity and hides the loose switches and sensors it replaces. For fan speeds, enter the data point and its values, then name them in the vacuum's **Name the fan speeds** box.

Any select entity has **Name the options**: type a friendly name beside each raw value (for example `smart` becomes `Whole house`). Leave a box empty to keep the original.

## Where things are stored

Everything is in the add-on's private data folder (`/data/tuya.json`), including your login token and each device's local key. It is not written to `/config`. The web page only answers requests that come through Home Assistant.

## MQTT topics

Entities publish to `tuya_local/<device id>/<entity id>/state` and listen on `.../set`. Availability is `tuya_local/<device id>/available` and `tuya_local/status`.

# Home Features

The second section at the top of Local Hub. Party Lights, Sleep Tracker and Calendar Plus each open their own page inside Local Hub. If you used the separate add-ons, stop them first, otherwise every entity shows up twice. On first start Local Hub brings over your Sleep Tracker data (from its newest backup) and your Calendar Plus settings (from its newest backup). Party Lights has no export, so its settings have to be entered again. Where the text below says "add-on", read "Local Hub".

## Party Lights

Music-synced lights, 25 light modes, color themes and 20+ party games, run from a phone-friendly page, a dashboard dropdown, an automation or MQTT.

**Shorter dropdown.** Only 10 modes go into the Home Assistant mode dropdown by default (Off, Sports, Music sync, Static colors, Color loop, Rainbow wave, Disco, Fire, Ocean waves, Shuffle shows). On the page open **Setup**, then **Modes in the dropdown**, and tick the ones you want. **Short list** goes back to the default 10 and **All modes** shows everything. The other modes still work from the page and from automations. If you linked your own helper, modes you never ticked are removed from it and your own options (like a "PS5") are left alone.

Music-synced lights, light shows and party games, set up on the add-on page. No AppDaemon needed: this replaces the `media_lights_sync` and `art_color` apps.

### Setup

The page works on a phone: the tabs (Lights, Games, Music, Setup) sit at the bottom of the screen, and the speed and brightness sliders stay in view while you scroll the light modes.

1. Install and start the add-on, turn on **Show in sidebar**, open **Party Lights**.
2. **Setup** tab: pick your party lights (color bulbs or light groups). Pick a TTS voice and speakers if you want announcements, and **Test the speakers**.
3. **Music sync** tab: pick the music players to follow and the lights to color.
4. Hit **Start the party**. The lights are saved first and put back when you end it (turn that off on Setup).

### Lights tab

- **Light mode**: tap one and the party starts. **Off** ends the party.
  - Off, Music sync, Static colors, Color loop, Rainbow wave, Disco, Chase, Pulse to the beat (set the BPM), Breathe, Strobe, Sparkle, Fire, Police, Lightning storm.
  - New in 1.1: **Twinkle** (random lights sparkle on and off), **Comet** (a bright head with a fading tail runs down the lights), **Ping pong** (one light bounces end to end), **Heartbeat** (double thump, follows the BPM), **Aurora** (slow greens, blues and purples), **Ocean waves** (blue swells), **Alternate** (every other light swaps colors, candy cane style), **Fireworks** (random bursts that fade out), **Spotlight** (one bright white light moves around, the rest stay dim), **Glitch** (random flickers), **Lava lamp** (slow, blobby color drift) and **Shuffle shows** (a different show every few minutes; set how often with the slider).
  - **Speed** and **Brightness** sliders.
- **Colors**: color themes for the shows, including the current album art, team colors (from a sensor with `team_colors`, like Team Tracker), your own colors, or **✨ AI colors**: describe a vibe and your Home Assistant AI picks the colors, effect and speed.
- New color themes: Aurora, Candy cane and Tropical.

Strobe and fast effects are limited by **Fastest change** on Setup (default 0.5 s) so slow bulbs and Zigbee networks keep up. Strobe can bother people with light sensitivity; use it with care.

### Games & extras

- **Power hour**: every minute the lights flash and it calls "Drink!" (or your words), optionally skipping to the next song.
- **Shot caller**: every few minutes it picks someone who's home (from `person` entities) and calls them out. Write your own lines with `{name}`. Leave people out under **Leave out**.
- **Countdown**: to a time (midnight for New Year's): "one minute!", a 10-second light countdown, a message and a 45-second celebration.
- **AI hype MC**: your AI writes a short hype line about the song and the crowd every few minutes.
- **Freeze dance**: the lights go ice blue and it shouts "Freeze!" at random times. Anyone who moves is out. It can pause a music player during the freeze.
- **Red light, green light**: all the lights go green ("Green light!") or red ("Red light!") at random.
- **Never have I ever** and **Truth or dare**: a new prompt every few minutes. Truth or dare picks someone who's home. Your AI writes new ones, or it uses the built-in list (keep it friendly; the built-in prompts are PG-13).
- **Party trivia**: asks a question, waits, then reads the answer. Pick a topic for AI questions, or use the built-in ones.
- **Name that tune**: says "Name that tune!", waits, then reveals the song and artist that's playing.
- **Rule maker**: adds a new house rule every so often (Kings Cup style).
- **Welcome arrivals**: flashes the lights and greets people by name when their `person` entity comes home.
- **Last call**: warns a set time before closing, dims the lights warm, then says goodnight and ends the party.
- **Quick hits** (one round each): Hot potato (lights tick faster until they blow), Light roulette (spins across the lights and lands on one), Cheers! (gold flash and a toast), Dance battle (two people home face off, each gets their own color), Flash, Drop the beat, Birthday blast and Blackout.

Every game has its own **⚙️ Settings**. Filter the list with **Games that run**, **Quick hits** or **Running now**. Ending the party stops every game.

Announcements use `tts.speak` with the voice and speakers from Setup. The AI uses `ai_task_entity`, or your default AI from Personalized Info, then the first AI Task.

### Music sync

The **Music** tab shows a checklist of what music sync needs (a player, music playing, lights, and your helper if you set one) with ✓ or ✕, so you can see straight away why it isn't syncing, and when it last synced.

#### Music modes

**Music sync** is the first mode. Tap **+ New mode** at the top of the Music tab to add more: give it a name (Movie night, Dinner, Kitchen only…) and an emoji, then start blank or as a copy of the mode you're on. Tap a mode's name to edit it; everything below (devices, settings, advanced) belongs to that mode.

- Each mode is a choice in the light mode list: on the Party tab, in the dashboard dropdown, in the `Light mode` select (MQTT) and with `hassio.addon_stdin` (for example `input: movie night`). Pick it to run it, and **Off** ends the party.
- A mode runs when it's picked. Give it a condition, a template or **Sync even when the party is off** and it also runs by itself, like a separate `media_lights_sync` app. Modes that run by themselves can fight over the same lights, so give them different ones.
- **Rename** and **Delete** are under the mode picker. Names must be different from every other mode. A linked dropdown helper keeps old names (the add-on never removes options from it), so remove any you no longer want in Home Assistant.

#### Devices

The **Devices** section lists the lights and music players music sync uses. Add one from the dropdown under each list. These are the devices of the mode picked above.

- **↑ ↓** change the order of the lights. Each light gets a different color from the art, in that order (or all the same color).
- The **switch** turns a device off for music sync without removing it.
- **✎ Edit** opens that device. For a light: **which color** it gets (Auto, or Color 1–8), its own **brightness %** and **fade** (empty uses the shared ones below). **Remove from music sync** takes it out of the list.
- **Music players**: none listed follows the album-art sensor's player, or whatever is playing.
- No lights listed? Music sync uses the party lights from Setup; tap **Use the party lights from Setup** to copy them here and edit them.

#### Settings

- **Boost colors** makes dull art look good on bulbs. **Brightness** 0 keeps the lights' current brightness.
- **Only sync when this entity is in this state**: for a mode helper (for example `select.sync_lights_mode` = `Music`). When set, it syncs whenever the helper says so, party mode or not. **Always sync** syncs whenever music plays.

#### Advanced (the `media_lights_sync` options)

| Setting | Same as in `apps.yaml` | What it does |
|---|---|---|
| Put lights back when the music stops | `reset_lights_after` | Saves the lights before the first sync and restores them when the player turns off or goes idle. |
| How colors are picked from the cover | `quantization_method` | Fast octree (default), Median cut, Max coverage or libimagequant. libimagequant falls back to Fast octree when it isn't available. |
| Only sync when this template is true | `condition.value_template` | A Home Assistant template. Replaces the helper condition when filled in. |
| Check HTTPS certificates of cover links | `verify_cert` | Turn off for self-signed certificates. |
| Home Assistant URL | `ha_url` | Used for cover links that don't include a host. |

#### Import from AppDaemon

Paste the `media_lights_sync` block from `apps.yaml` into **Import from AppDaemon** and tap **Import**. With one block, it fills in the mode you're on. With several blocks (you ran more than one app), each becomes its own mode named after the block. It fills in the lights, players, `transition`, `use_saturated_colors`, `use_current_brightness`, `reset_lights_after`, `quantization_method`, `verify_cert`, `ha_url` and `condition` (an entity and state, or a `value_template`). Like the app, it then syncs whenever the cover changes, even when the party is off, unless you gave it a condition. Per-device edits are made afterwards in **Devices**.

### Album art sensor

`sensor.music_art_brightness` by default: state = how bright the art is (0–255), attributes `color` (main color), `palette`, `text_color` (black or white, whichever reads better over the art), `title`, `player`. Needs MQTT.

### Pick the mode without opening the page

**A dropdown helper (easiest).** On **Setup**, under **Pick the mode without this page**, tap **Make one for me**. It creates `input_select.party_lights_mode` with every mode (Off, Music sync, Disco…). Put it on a dashboard, change it in an automation, or ask your voice assistant. Picking a mode starts the party with it; **Off** ends the party. When you change the mode on this page, the helper follows.

You can link a dropdown you already have instead (an `input_select` or `select`). Its options need to match the mode names. "On" or "Party" also works and starts the last mode.

**One dropdown for sports and party lights.** Every mode list has a **Sports** option next to Off and Music sync (the page, the helper, the `Light mode` select and `hassio.addon_stdin` with `input: sports`). Picking **Sports** stops the party, leaves the lights alone and lets Team Tracker Lite's **Score lights** take over: they show your team's colors and flash when someone scores. Picking any other mode (or **Off**) hands the lights back to the party, and **Off** puts the lights back the way they were before.

To set it up:
1. Make the helper above (or link your own `input_select`). Every mode, Sports included, is added to it for you. Nothing already in it is removed. A plain `select` (like the MQTT one) can't be changed from here, so it needs a **Sports** option of its own.
2. In **Team Tracker Lite → Score lights**, set *Only when this entity is in this state* to that same dropdown (for example `input_select.party_lights_mode`) and the state to `Sports`.
3. Turn off any second mode dropdown you had for sports.

Party Lights and Score lights never paint the lights at the same time: Score lights wait until the dropdown says Sports.

**From any automation or script, no MQTT needed**:

```yaml
action: hassio.addon_stdin
data:
  addon: <this add-on's slug, shown on Setup>
  input: disco
```

`input` can be `off`, any mode (`disco`, `rainbow wave`, `Lava lamp`), `party on` / `party off`, or `game trivia on` / `game trivia off` / `game roulette`.

### Home Assistant entities (MQTT)

With the Mosquitto broker add-on, you get one **Party Lights** device with just these:

| Entity | What it does |
|---|---|
| `switch.party_mode` | Party on or off |
| `select.party_effect` | Light mode. **Off** ends the party |
| `select.party_theme` | Colors |
| `number.party_brightness` / `number.party_speed` | Brightness and speed |
| `select.party_game` | Start a game. **None** stops every game |
| `select.party_quick_hit` | Run a quick hit (it goes back to "Pick one…" after) |
| `sensor.party_status` | What's happening: mode, colors, running games, music sync status |
| `sensor.music_art_brightness` | The album-art sensor (if it's on) |

Before 1.2 there was a switch or button for every game; they're removed automatically.

### Moving from AppDaemon

Turn off the `media_lights_sync` and `art_color` apps (remove them from `apps.yaml`), restart AppDaemon, restart Home Assistant once so the old `sensor.music_art_brightness` is gone, then start this add-on so its sensor takes the same entity ID.

## Sleep Tracker

Knows who is asleep by checking several signals at once (phone, Focus, lights, TV, motion), with MQTT sensors and sleep history.

Tracks whether the people you pick are asleep. One signal on its own lies: a phone on the charger doesn't mean someone's
asleep, and a light left on doesn't mean they're awake. So it checks several signals at once and only calls it when enough
of them agree, for long enough.

Open **Home Features, Sleep Tracker** in Local Hub to set everything up. The **Configuration** tab only has the check interval, how long
history is kept and optional MQTT settings.

### Setting someone up

1. Under **Track someone**, pick a person and tap **Add and set up**.
2. Their phone signals are suggested straight away. Pick their bedroom under **Bedroom area** and tap **Suggest signals** to add
   the lights, TVs and speakers, and motion sensors in that room.
3. Check the signals, change anything you want, and tap **Save**.

#### What gets suggested

| Signal | Sleepy when | Weight |
|---|---|---|
| Phone charging (`sensor.<phone>_battery_state`) | Charging or Full | 2 |
| Phone Focus (`binary_sensor.<phone>_focus`, iPhone) | on | 3 |
| Phone not moving (`sensor.<phone>_activity`) | Stationary | 1 |
| Phone sleep confidence (Android) | above 70 | 3 |
| Phone screen (`binary_sensor.<phone>_interactive`, Android) | off | 2 |
| Bedroom lights | all off. **Must be true** | 2 |
| Bedroom TV / speakers | not playing | 1 |
| Bedroom motion sensors | no motion for 10 minutes | 1 |

The phone sensors come from the Home Assistant Companion app. They're found through the phones attached to the person
(**Settings → People**). On iPhone, turn on the **Focus** sensor in the Companion app (**Settings → Companion App → Sensors**),
and give the app Focus permission, so Sleep Focus counts.

#### Signals

Each signal looks at one or more entities and says **sleepy** or **awake**:

- **is one of / is not one of**: the state (or an attribute) matches one of the values you list. Not case sensitive.
- **is below / is above**: a number.
- **hasn't changed for**: nothing changed for that many minutes (a motion sensor that has been quiet).
- With several entities, pick **all of them** (every light off) or **any of them**.
- **Weight** 1–5: how much it counts.
- **Must be true**: they can't fall asleep while it's false, and they wake up **the moment** it turns false. Good for "bedroom
  lights off": turn a light on at 3am and they're awake right away.
- Entities that are unavailable or unknown are left out of the maths instead of counting as awake.

### How it decides

- **Sleep confidence** is the share of the weight that says sleepy right now (0–100%).
- **Falling asleep:** confidence stays at or above **Falls asleep at** (70%) for **Must stay sleepy for** (15 min), every
  must-be-true signal is true, and it's inside **night hours**. The time they fell asleep is dated back to when the signals
  first agreed, so the waiting time doesn't cut the night short.
- **Waking up:** confidence stays under **Wakes below** (40%) for **Must stay awake for** (5 min), or a must-be-true signal turns
  false (straight away).
- The gap between the two levels stops it flipping back and forth.
- **Bathroom trips:** back asleep within **Same night if back asleep within** (20 min) and it stays one night, with an
  interruption counted. Asleep shorter than **Ignore sleeps shorter than** (20 min) isn't saved.
- **Night hours** (default 8 PM to 12 PM) is a window, not a bedtime. Turn on **Count naps** to also catch daytime sleep.
  Naps are kept apart from nights.
- **Only when they're home:** leaving home means awake.

#### Fixing it by hand

**Mark asleep now** starts their sleep right away, ignoring the signals until they agree. **Mark awake now** ends it, and the
signals are ignored for 30 minutes so it doesn't put them straight back to sleep. Both are also buttons in Home Assistant.
Tap **×** next to a night under **Recent** (twice) to delete a wrong one.

### Entities

Made over MQTT on a **Sleep Tracker** device (needs the Mosquitto broker add-on, or set your own broker in Configuration).
`<name>` is the person's id, for example `alex`.

| Entity | What |
|---|---|
| `binary_sensor.<name>_asleep` | on while asleep. Attributes: status, since, confidence, fell_asleep, asleep_minutes, interruptions_tonight, and each signal |
| `sensor.<name>_sleep_status` | Awake, Falling asleep, Asleep, Away or Not tracking |
| `sensor.<name>_sleep_confidence` | 0–100% |
| `sensor.<name>_last_sleep` | hours of the last night. Attributes: went_to_sleep(_time), woke_up(_time), minutes, in_bed_minutes, interruptions, awake_minutes, average_7_nights_hours, naps_today_minutes, history (last 14) |
| `button.<name>_mark_asleep` / `button.<name>_mark_awake` | the same as the buttons in the app |
| `binary_sensor.everyone_asleep` | on when everyone tracked who's home is asleep. Attributes: home, asleep, awake |

`last_sleep` changes as soon as they wake. Its `still_settling` attribute is true while the 20 minutes to lie back down
haven't passed yet.

#### Example automations

Lock up and turn everything off once the house is asleep:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.everyone_asleep
    to: "on"
    for: "00:05:00"
actions:
  - action: script.turn_off_lights_and_lock_door
```

Good-morning announcement when Alex gets up:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.alex_asleep
    from: "on"
    to: "off"
conditions:
  - condition: time
    after: "05:00:00"
    before: "12:00:00"
actions:
  - action: notify.mobile_app_jons_iphone
    data:
      message: >
        Morning. You slept {{ states('sensor.alex_last_sleep') }} hours
        ({{ state_attr('sensor.alex_last_sleep', 'went_to_sleep_time') }} to
        {{ state_attr('sensor.alex_last_sleep', 'woke_up_time') }}).
```

### Configuration tab

Every option is listed with its default in the [Configuration reference](#configuration-reference) at the end of this page.

Settings, the current state and history are kept in the add-on's own storage, so they survive restarts and updates and are
part of Home Assistant backups.

### Backups

Tap **Backups** at the bottom of the add-on page to back up, download or restore. A backup is a `.zip` with your people, their signals and settings, the current sleep state and the sleep history, plus everything in the Configuration tab.

| Option | Default | What |
|---|---|---|
| `backup_path` | `/share/addon_backups/sleep_tracker` | Where backups go, inside `/share`, `/media` or `/homeassistant`. A folder keeps several dated backups. A path ending in `.zip` keeps one file that is replaced each time |
| `backup_every` | `daily` | `off`, `daily` or `weekly` automatic backups |
| `backup_keep` | `10` | How many backups to keep in the folder. Older ones are deleted |

- **Back up now** makes one straight away. **Download** saves one to your phone or computer.
- **Restore** (tap twice) first saves a safety copy (`..._pre-restore_...zip`, the newest 3 are kept), puts the Configuration tab settings back, and restarts the add-on. The data is put back as it starts, before it reads anything.
- **Restore from a file** takes a backup `.zip` you downloaded, for example to move to another Home Assistant.
- A backup from a different add-on is refused. The page only works from the Home Assistant sidebar, never on the add-on's own ports, because backups include its settings.
- Backups also hold any passwords or API keys from the Configuration tab, so treat the backup folder like your secrets.

### AI help

**✨ Sleep insights**: one tap on a person's card and your Home Assistant AI Task reads their recent nights and explains them in plain words (average sleep, how regular bed and wake times are, weekdays vs weekends, wake-ups) with a tip or two.

It uses a Home Assistant AI Task entity (`ai_task_entity` on the Configuration tab; empty uses the first one). The data shown is sent to your AI provider when you tap it.

## Calendar Plus

Add calendar links (ICS or CalDAV) as real calendars, and add extra info like how old someone is turning on their birthday. On first start inside Local Hub it brings over your calendars, people and settings from the newest backup of the separate Calendar Plus add-on. Stop that add-on first. Your Local Calendar events and calendar links in Home Assistant stay where they are.

### Adding a calendar link

Calendar Plus includes the Live Calendar integration, so you don't need to install anything else.

1. Open **Calendar Plus** and tap **＋ Add a calendar link**.
2. Choose **A calendar link** and paste the `.ics` or `webcal://` address, or choose **A CalDAV server** (iCloud, Nextcloud, Fastmail and similar) and enter the server, username and app password. A server with several calendars asks which one.
3. Pick what kind of calendar it is (birthday, anniversary or plain) and tap **Add calendar**.

It shows up as a real `calendar.*` entity: it works in the Calendar panel, with `calendar.get_events` and with calendar triggers, and it checks for changes every 30 seconds (change it under **Settings** on the link). The same card shows a **push URL** you can call when your calendar changes so Home Assistant refreshes right away. Treat it like a password.

**First time only:** the add-on copies the integration into your Home Assistant config folder (`custom_components/live_calendar`), and Home Assistant has to restart once to load it. The page shows a **Restart Home Assistant** button when that is needed.

**Already using Live Calendar from HACS?** Calendar Plus won't touch a copy it didn't install. To switch: uninstall Live Calendar in HACS (your linked calendars stay), restart Home Assistant, then restart this add-on. It installs its own copy and your calendars come back on their own.

### Using it

1. Open **Calendar Plus** from the sidebar. Every calendar in Home Assistant is listed.
2. Turn on the ones you want and pick what kind each is: **Birthday**, **Anniversary** or **Just add days until and a sentence**.
3. For a birthday calendar, tap the names that show up and type each person's birth year (`1995`) or full birth date (`1995-06-14`). Tap **Save**.

**Sensors.** Each calendar you turn on gets a sensor (`sensor.calendar_plus_<name>`) with the extras, and the calendar itself is left alone (you can switch a linked calendar to put the extras inside its event titles instead). If MQTT is set up in Home Assistant, all the sensors sit under one **Calendar Plus** device.

**Pick where each calendar shows up.** Each calendar you turn on has a "Where does it show up?" choice: its own sensor and All events (the default), its own sensor only, or only in All events.

**One sensor for everything.** `sensor.calendar_plus_all_events` lists the upcoming events of every calendar you turned on, in its `events` attribute: your extras where you set them (like `Gabi's Birthday (turns 5)`) and plain calendar data for the rest. How many days ahead is the add-on option `combined_days` (30 by default). Example:

```
{% for e in state_attr('sensor.calendar_plus_all_events', 'events') or [] %}- {{ e.summary }}: {{ e.start }}
{% else %}(no events)
{% endfor %}
```

**Calendars from other integrations** (Holidays, Google, Local Calendar and so on) can't be changed from outside, so pick one under **Add a calendar that's already in Home Assistant** and Calendar Plus makes a **copy** of it, like `calendar.our_anniversary_plus`, with the extras inside. It then asks if you want to hide the original (deleting it would empty the copy). Older setups used a sensor named `sensor.calendar_plus_<calendar name>`, for example `sensor.calendar_plus_birthdays`. It updates every few minutes and again whenever you save here. It comes back by itself after Home Assistant restarts.

### What you get

The attributes below are on the calendar entity (linked calendars) or on the sensor (other calendars). A sensor's state is a sentence about the next event, like `Sam turns 36 on Monday`. The attributes hold the pieces:

| Attribute | Example |
|---|---|
| `message` | `Sam's Birthday` |
| `person` | `Sam` |
| `turning_age` | `36` (birthday calendars) |
| `current_age` | `35` before the birthday, `36` on the day |
| `years` | years since the start year (anniversary calendars) |
| `days_until` | `3` (`0` is today) |
| `next_date` | `2026-12-21` |
| `text` | `Sam turns 36 on Monday` |
| `today_text` | everything happening today, in one line |
| `today_count` | how many events are today |
| `upcoming` | a list of the next events, each with the same fields |
| `missing_years` | people whose birth year you haven't added yet |

Use it in a template, for example `{{ state_attr('sensor.calendar_plus_birthdays', 'turning_age') }}`, or on a card with `{{ states('sensor.calendar_plus_birthdays') }}`.

### Where the age comes from

In this order: the birth year or date you saved for that name, then a year in the event itself (`Sam (1990)`), then an age in the event (`turns 30`, `30th Birthday`). Names are matched without caring about capital letters, and extra words like `'s Birthday` are ignored. If no year is found, the sensor still works and lists the name under `missing_years`.

### Troubleshooting

- **No calendars listed:** add a calendar integration in Home Assistant first.
- **The age is missing:** add the person's birth year in the add-on, or check the name matches the event (see the **Coming up** list on the add-on page, which shows exactly what it reads).
- **Sensor not showing:** turn the calendar on in the add-on, then check the **Log** tab.

### Privacy

Names and birth years are saved in the add-on's own data folder. Calendar links and passwords are stored by Home Assistant itself, like any other integration. The add-on only writes to your config folder to install the Live Calendar files (`custom_components/live_calendar`).

### Backups

Calendar Plus saves a backup by itself whenever something changes: which calendars are on, the people and dates you added, the kind of each calendar, where each shows up, and the events of your Local Calendars (the ones you made here). They go in `/config/calendar_plus_backups` and the newest 10 are kept (option `backup_keep`). The **Backups** section at the bottom of the page can make one now, download one, restore one, or restore from a file you uploaded. Restoring saves what you have first, so you can undo it, and it never overwrites events that are already in a Local Calendar (if events were put back, restart Home Assistant once). Links to iCloud and other servers are not included, Home Assistant's own backup covers those.

# Daily Facts

The third section at the top of Local Hub. **Birthdays & Deaths** makes two lists for today's date with your Home Assistant AI Task: notable people born today and notable people who died today (born or died 1900 or later). It uses the AI Task from this add-on's Configuration tab (`ai_task_entity`), or your default AI Task.

1. Open **Daily Facts**, tap **Make them now**. It takes about a minute (two AI questions).
2. Turn on **Make them automatically** to refresh them every 6, 12 or 24 hours and when the date changes.
3. Under **Settings** you can type interests (people connected to them go first and get a star), read interests from a sensor's attributes (enter its entity id), list things to leave out, and choose how many of each (3 to 40).

**Died today.** Everyone in the deaths list died on today's month and day. If someone notable died today, this very year, they get a 🕯️ **Died today** tag, their text starts with "🕯️ Died today:", and they go to the top. The AI can only know about recent deaths it has been told about, so check the news for anything important.

**Wrong dates are dropped.** Every entry is checked against today's month and day and against the year, and anything that doesn't match is thrown away, so a list can come back shorter than you asked for. If a refresh fails, the last good list stays.

**In Home Assistant.** After the first run you get `sensor.notable_birthdays` and `sensor.notable_deaths` (state = how many; the `birthdays` / `deaths` attribute is the list, each with `name`, `year`, `known_for`, `relevant`, `reason`, `display`, and for deaths `died_today`; `text` is a ready-to-show list of lines). To feed a file reader or another consumer, enter an MQTT topic under Settings; the lists are published there as `{"birthdays": [...]}` and `{"deaths": [...]}`, retained.



## Party Lights: entities and the dashboard page

- **Entities**: Party Lights > Setup > Home Assistant entities has a switch for each entity. Only ticked ones exist in Home Assistant.
- **Party page for a dashboard**: open Local Hub > Configuration > **Network**, type a free port (for example `8780`) in **Party page for dashboards**, save and restart. Then add a Webpage card to a dashboard:

```yaml
type: iframe
url: http://YOUR-HA-ADDRESS:8780/
aspect_ratio: 150%
```

  The page shows only the Party controls (no settings, no other tabs). It has no sign-in, so only turn it on for a network you trust. If your dashboard is opened over https, the browser may block an http page inside it; open the dashboard over http on your home network instead.
