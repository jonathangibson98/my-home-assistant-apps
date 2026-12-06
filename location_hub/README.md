# Location Hub

Everyone's location sensor for Home Assistant, clickable switches, device trackers, a dashboard card generator, AI arrival alerts and near real-time Waze travel times. One add-on, one sidebar entry.

**Location**
- Household tab: mark who lives there and who is a guest. Household sees `Home`, everyone else sees `Our House`
- Names for other places: give any zone its own optional name for the household and for everyone else (for example Work and Jon's work)
- Guessed places: set where someone usually is at a given time (Work, weekdays 8 to 5) for people you can't track, used only while they are away
- One sensor with everyone's `Home` / `City, State` / zone name (or the place name once someone has stayed put for a set time), and a count of who is home. **You choose its name and entity ID** in the Configuration tab (or on the Location page) and Home Assistant follows when you change it
- Switches: tap `input_boolean` / `switch` entities to flip them
- Sensors to Device Trackers: turn any sensor into a real `device_tracker`
- Dashboard card: creates a Mushroom card (with Bubble separator) in Home Assistant and keeps it up to date for you (or gives you YAML to paste), with a live preview and a tap-to-pick picture chooser (upload from your phone, Home Assistant pictures or your images)

**Arrivals**
- A sensor per zone (`sensor.arrived_home`, `sensor.arrived_work`, ...) that shows who just arrived, with optional group names, plus `sensor.latest_arrival` and a `location_hub_arrival` event for automations

**Travel Times**
- Drive-time sensors from Waze for every person x place you pick (`sensor.<person>_to_<place>` with distance, route, ETA and arrived), polled fast while someone is moving and slow while they sit still
- Person to person routes, groups heading to the same place, distance trackers between people, direction of travel, address and AI place search, backups, and a Travel Times dashboard card
- Only creates the sensors you pick, with a small-database mode and a ready-made recorder exclude list to keep them out of history
- Non-admin Home Assistant users see the Live page only

**Alerts**
- Per-place arrival notifications with an AI-written message, dwell time, days, time windows and cooldown
- Preview or send a test from the UI, and an Activity log

Requirements: an MQTT broker (Mosquitto add-on or external) for the location sensor's unique ID and the travel sensors, an `ai_task` entity and a `notify.*` service for alerts. Open the **Documentation** tab for details.

Install: this add-on ships as a prebuilt image from the GitHub package `ghcr.io/jonathangibson98/{arch}-addon-location_hub`, so it installs fast on a Pi. Supports `aarch64` and `amd64`.
