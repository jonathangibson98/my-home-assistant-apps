# Personalized Info: Documentation

## Where the data lives

| What | Path |
|---|---|
| Main data file | `/homeassistant/ai_memory/people.yaml` |
| Backups (last 5) | `/homeassistant/ai_memory/backups/` |

## People and profiles

The **People** tab shows everyone as a card: picture, where they are now, and how much of their profile is filled in. Tap a card to open that person. They have, from the top:

- a **picture** (add your own, or use a link; without one it shows their Home Assistant person picture) and a summary: age, sign, birthday countdown, what is coming up in the next 30 days, and an optional **AI summary**
- **profile sections**: About; Work, school and routine; Likes, sizes and gifts; Vehicles (a main vehicle with the same details as the others); Dates, family and pets; Private (contact, health and memberships); Notes and custom fields. Each has a **Show on the sensors** switch. Private starts off, because anything on a sensor can be read by anyone with Home Assistant access
- **Your own fields**, **AI help**, **Places** and **Home Assistant** links (see below)

Birthday, nickname, pronouns, favorite teams and games in the profile are the same fields as under Your own fields, so nothing is entered twice. Please don't store passwords, card numbers or ID numbers: there are no fields for them on purpose.

Profile sections are saved in `/homeassistant/ai_memory/profiles.yaml`. Pictures are saved in `/homeassistant/www/personalized_info/` and show at `/local/personalized_info/...` (if you have never had a `www` folder, restart Home Assistant once).

Each person also gets **`sensor.person_profile_<name>`** (state: what they are doing now) with `profile`, `age`, `zodiac`, `days_until_birthday`, `upcoming_dates`, `dates_next_30_days`, `entity_picture`, `ai_summary` and more, and **`sensor.person_profiles` lists everyone. Add `sensor.person_profile_*` to your recorder excludes: they can be large.

## Birthday, home and Home Assistant links

Birthday is a date picker (tick "I don't know the year" for month and day only). Home is either a typed address or a linked Home Assistant zone; picking a zone links the person to a home place with that zone. Each Home Assistant entity link is in the section it belongs to (person and location in About, phone and notifications in Private, at work, work hours and asleep in Work, game console in Likes, calendar in Dates). Your own fields lists only what has no section.

## Works-today sensor

Open a person and tick **Works-today sensor**. Home Assistant then gets `binary_sensor.<name>_works_today`, on when they work today. It reads, in order: a day off (Work Hours), today's shift on their Work Hours sensor, then the Work days in their profile. Unticking removes the entity.

## Relationships

Open **Relationships between people** on the People tab, pick two people, choose how they are linked (dating, friends, siblings, parent / child, owner / pet...) and press Add link. The same card is on each person's page. A link belongs to both people, so nobody is the main one and it shows on both pages. The first time the add-on starts it builds links from the `girlfriend`, `boyfriend`, `partner` and `friends` fields you already had, and saves them in `relationships.yaml`. The sensors get `relationships` and `relationship_links`.

## Choosing a picture

**Add a picture** / **Change picture** on a person or place opens a sheet: upload from your device, paste a link, pick Automatic (the picture on their Home Assistant person), tap a Home Assistant person's picture, tap a **zone icon** (the icon set on that zone in Home Assistant, saved as a round picture; pick it again if you change the icon), tap a **custom icon** (any picture you saved in `/config/icons` or `/config/local_icons`; it is copied into `www/personalized_info`), or tap any image in your `www` folder. Uploads are saved to `www/personalized_info`.

## Fill the sections without the AI

Every person has a **Fill from what is saved (no AI)** button, and the People tab has one for everyone. It uses only what is already saved: name, work and home place addresses, "together since" dates and favorite artists. It never overwrites anything. New people are also filled this way automatically, once, and a field you clear stays cleared. If the AI button errors (busy, out of credit), the no-AI parts are still filled and the error is shown.

## Let the AI fill the sections

Open a person and use **✨ AI: fill the sections and help**, or use **✨ Fill everyone's sections with AI** at the bottom of the People tab. Your AI Task (the `ai_task_entity` option, the Default AI in ⚙️ Settings, or the first AI Task it finds) reads everything saved about the person, whatever the field names are, and files it into the sections. It never overwrites something already filled in, only adds, and it reads and writes the same fields as above. Check the result, then press **Save changes**. Tick "also remove the old fields it moved" if you don't want the old copies. What is on the page is sent to your AI provider.

## Your own fields and the sections are the same data

Fields you added by hand over time (`occupation`, `hobbies`, `friends`, `girlfriend`, `car`, `notes`, `usual_wake_time`, `home_location`, `sports`, `games`, `psn_id`...) show up in the matching profile section, marked ↔, and editing them there edits the original field under the name you already use. Nothing is copied or moved, so everything that reads those fields (the info sensor, other add-ons, AI prompts) keeps working. Other fields stay under **Your own fields**.

## Notable people

People listed under `other` > `notable_people` get their own cards. Open one to add a picture, a name and notes.

## Pictures for places

Open a place on the **Places** tab and add a picture. It shows next to the place, and as a small badge on a person's card while they are at that place (the place needs its Home Assistant zone set).

## Using the UI

- **Save** writes the file. Nothing is saved until you press it. The bottom bar says "Unsaved changes" when you have edits pending.
- **+ field** adds a text value, **+ list** adds a one-per-line list, **+ group** adds a nested section.
- **✕** deletes a field. **Delete person** removes the whole card.
- Music genres and artists are one entry per line.

## Notes

- If two copies of the app run at once, the last save wins.
- The `homeassistant_config:rw` mapping is what lets the app read and write your config folder.

## Linking people to Home Assistant

Open a person and go to **Home Assistant** at the bottom of their card. Tap **Find automatically** (save first), or pick each entity yourself:

| Role | Usually | From |
|---|---|---|
| Person | `person.alex` | Home Assistant |
| Phone | `device_tracker.jons_iphone` | the Companion app (its `_battery_level` sensor is used too) |
| Phone notifications | `notify.mobile_app_jons_iphone` | the Companion app |
| Asleep | `binary_sensor.alex_asleep` | Sleep Tracker |
| At work / Work hours | `binary_sensor.alex_at_work` / `sensor.alex_hours` | Work Hours Tracker |
| Game console | `media_player.ps5_512` | PS5 Status |
| Calendar | `calendar.alex` | any calendar |
| Location sensor | your location sensor | Location Hub |

The info sensor then has, for each linked person:

- `now`: location, asleep (and since when), at work, work hours, what they're playing, calendar event, phone battery, and a one-line `text`
- `status` (everyone's `now`), `status_text` (one line per person) and `entities` (what each person is linked to)

It's checked every minute and only sent to Home Assistant when something changed.

## One place for every person

The info sensor's `everyone` attribute has one entry per person (household, friends and notable people), keyed by name:

```
{{ state_attr('sensor.personalized_info', 'everyone').alex.summary }}
{{ state_attr('sensor.personalized_info', 'everyone_text') }}
```

Profile sections appear in a summary only when they are switched on for both the sensor and the AI. This filtering applies to `summary` and `everyone_text`, not to the other attributes.

## Linked entities and prefill

Each person has a **Linked entities** card with every entity link in one place. The **Check linked entities** button lists the empty fields those entities can fill and copies the ones you tick. For everyone at once, the **Link entities for everyone** card on the People page reads a birthday sensor or calendar and fills birthdays by matching names. Existing values are never overwritten unless you tick them.

## Other tab

Free-form sections for anything that is not about one person. Pick a recommended one or add a list, fields or table. They are in the `other_text` attribute of the info sensor.

## Birthdays

Add **Birthday** to a person (2000-01-15, or 01-15 without the year). The info sensor gets `birthdays` (sorted by days until, with the age they're turning when the year is known), `birthdays_today` and `birthdays_text`. Use them in AI announcements, for example a Birthday Announce automation that runs when `birthdays_today` isn't empty.

## Quick add fields

The **Quick add** buttons add fields other add-ons and AI prompts can use: nickname, say name as (how a voice should say it), pronouns, favorite teams, games they play, PSN ID, shows and movies, work schedule, usual bedtime and wake time. Blank fields stay out of the sensor.

## Work Hours and Releases

The **Work** tab is the Work Hours Tracker (hours spent in the zones you pick, one file per person, schedule, days off, MQTT sensors) and the **Releases** tab is the Release Tracker (shows, movies, games, albums and anything else with a release date). They used to be separate add-ons.

**Moving over from the old add-ons**

1. Update the old **Work Hours Tracker** (1.16 or newer) and **Release Tracker** (1.10 or newer) add-ons and let each start once. They save a copy of their data to `/share/personalized_info_import/`.
2. Update **Personalized Info**. On its first start it imports that copy. The tab shows when it did.
3. Check the Work and Releases tabs, then uninstall the old add-ons. The sensors keep the same entity IDs because they use the same unique IDs and topics, so your dashboards and automations need no changes.

If the old add-ons weren't updated first, open the tab, update them, start them once and tap **Import from the old add-on**. That replaces what this add-on has for that tab. The files in `/share/personalized_info_import/` (they include your TMDB key) are safe to delete once you've moved.

Work Hours' Configuration options are in this add-on's Configuration tab, named `Work Hours, ...`. Sending `backup` with `hassio.addon_stdin` to this add-on backs up both.

## Places and zones

To add several places at once, tap **Import from zones** on the **Places** tab, tick the zones you want and pick **Private residence** or **Business** for each. Each one becomes a place already linked to its zone (zones that already have a place aren't listed).

Open a place on the **Places** tab and set its **Home Assistant zone** (or tap **Find matching zone**). Then, for anyone linked to their `person` on the People tab:

- their status says where they are by the place's name and what it is to them, for example **at Office (work)** or **at Our House (home)**
- the place lists who's there (`people_here` on the place, and `places_text` on the info sensor)

Home Assistant reports a person in a zone by the zone's name, and `home` for `zone.home`, so the zone has to exist in Home Assistant (make one with Zone Creator if it doesn't).

## Business hours and Fill from the web

On a business, **Set several days at once** sets the same hours for the days you tick (Weekdays, Weekend, Every day or any mix). **Edit each day** is for exceptions.

**Fill from the web** (in the place's AI help) looks the place up and lets you pick which results to keep. Each result says where it came from. For real Google data (address, phone, website, opening hours) create a Google Places API key (Places API (New) enabled) and paste it into the add-on's **Google Places API key** option. Without a key the AI fills in what it can and marks guesses. Private residences only get an address, parking and notes.

## Fields that are covered elsewhere

Some fields repeat what a linked place or the birthday already says. Those are hidden on the People tab (listed under **Covered elsewhere**) and left out of the sensor:

| Field | Covered when |
|---|---|
| `home_location`, `home`, `address`, `lives_in`... | their **home** place has a zone or an address |
| `work_location`, `workplace`, `works_at`... | their **work** place has a zone or an address |
| `age` | the birthday has a year (the sensor works the age out) |
| a second birthday field | they already have `dob` or `birthday` |

**Remove them** deletes them from the file. A home location the home place doesn't have yet becomes that place's address.

## Default AI for all add-ons

**✨ Default AI** at the top of the page sets the AI Task entity every add-on uses when its own `ai_task_entity` option is empty: Personalized Info, Creator & AI Builder, Pi Health Monitor, Photo Hub, Sleep Tracker, Work Hours, Team Tracker Lite, Release Tracker, Mobile Files and iCloud Lite. **Automatic** uses the first AI Task Home Assistant has.

It's also an entity in Home Assistant, `select.default_ai_task` (`sensor.default_ai_task` without an MQTT broker), so you can switch it from a dashboard or an automation.

## AI help

Each person (and place) has an **✨ AI help** row. It uses a Home Assistant AI Task entity: set `ai_task_entity`, or leave it empty to use the first one. Nothing changes until you tap something, and it all still needs **Save changes**.

- **Suggest fields**: fields worth adding, matched to the names other people use.
- **Fill from notes**: free text in, fields out. Untick anything wrong, then **Add**.
- **Tidy fields**: merge duplicates, rename unclear fields, drop empty ones.
- **Gift ideas** for someone, from what's saved.
- **Ask** tab: ask anything about the people, places and music here.

What's on the page is sent to your AI provider when you use these.

## Shuffle sensors

**🎲 Shuffle sensors** at the top of the page make random picks for dashboards and announcements (they replace the `interests_shuffle` and `artist_shuffle` AppDaemon apps):

- **Random interest** (default `sensor.random_interest`): state = an item from the fields you list (hobbies, games, favorite teams…) of someone who's home; attributes `name`, `person`, `field`. With a **wildcard** entity (an input_select), it sometimes picks one of its options instead (`name: Wildcard`).
- **Random artist** (default `sensor.random_artist`): state = an artist from the music of the people who are home, plus the shared list; attributes `name`, `genres`. It picks again when someone gets home (checked every minute).

Who's home: each person's linked person entity (People tab → Home Assistant), or a **locations sensor** with one attribute per person (for example `alex: Home`), with the states that count as home. Leave out pets or guests by name.

Moving from AppDaemon: remove the two apps from `apps.yaml`, restart Home Assistant once so the old sensors are gone, then turn these on so they take the same entity IDs.

## Compact info sensor

Turn on **Compact info sensor** in the add-on's Configuration tab to keep the full info sensor, with each person's music cut to a few genres and artists, their work stats added and your upcoming releases included. The person profile, work hours and release entities are not created; the pages here work as before, and the music sensor stays.

## Linking entities to any field

Wherever it makes sense, a field has an optional **linked entity** under it: weight, next checkup, wake time, bedtime, leave and home times, the main vehicle, and a row's entity on every list (more vehicles, medications, important dates, people and pets, subscriptions, custom fields). The live value goes into the info sensor and into the text your AI tasks read, like `Weight: 180 (linked entity: sensor.scale = 81.2 kg)`. A linked date helper also fills in a date you left empty (a renewal, a birthday, a checkup), so the countdown works. The **AI fill** is given a list of entities that match what is saved about the person and may suggest links; it can only use entities that exist, and you check the result before saving.

Sections that used to be separate (Contact, Health, Memberships, Daily routine, Sizes, Family) were merged into the ones above. Everything saved keeps working: it moves into its new section the first time the page or the sensor reads it.
