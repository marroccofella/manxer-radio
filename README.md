# manxer-radio

Manxer Radio public listener and broadcast delivery: https://marroccofella.github.io/manxer-radio/

## How an edition reaches listeners

| Part | What it does |
|---|---|
| `station.py` | Reads the public feeds, writes and voices the edition, publishes `manifest.json` (what plays) and `sources.json` (every report read). |
| `radio-desk/briefing-<date>.json` | Reviewed copy. Broadcast only if its SHA-256 is listed in `broadcast-releases.json`. |
| `radio-desk/island-facts.json` | Who holds which public office, exported from the Britannic Atlas government map. Shown in writing, never spoken. |
| `player.html` | The listener. "Ask Kit & Ellie" and all choices run in the browser. |
| `.github/workflows/hourly.yml` | Publishes at most hourly. GitHub drops most scheduled runs, so it is offered four chances an hour and skips while the edition on air is under 50 minutes old. |
| `.github/workflows/checks.yml` | Runs the tests on every push. It does not hold up a broadcast. |

## Listener profiles and important announcements

My radio lets listeners save a nickname, an optional area, news types, presenter mood and time checks. The player
uses 14 days of completed listening history in this browser. Profiles are optional. A listener can clear history,
delete a profile or switch to Guest. Profiles do not sync across devices and the station does not receive them.

An important announcement must be part of a reviewed, dated briefing and covered by the exact release hash. Add
an announcement object to an individual briefing report. Use UTC start and end times and the same key across
editions for the same notice. Leave areas empty for an island-wide notice. Valid area codes are
douglas, north, south, west, central and away. Visitors who choose All areas can hear any applicable notice.

```json
{
  "key": "example-road-notice",
  "startsAt": "2026-12-26T08:00:00Z",
  "endsAt": "2026-12-26T18:00:00Z",
  "areas": ["south"],
  "maxPlays": 2,
  "gapMinutes": 45,
  "recap": "An original short version checked against the same sources."
}
```

A profile hears the full report first. If another play is due within the approved window, the player alternates
between the full version and the reviewed recap when a recap recording is available. Allow 1–3 plays with at least
20 minutes between plays and a window of up to 24 hours. The original script and the recap pass through the same
review and exact-hash release. A production retry is unnecessary when a recap recording is unavailable.

## Island facts

The Atlas map is the one place these facts are researched and corrected. Never edit the export by hand. After the map
is refreshed:

```
node --experimental-strip-types tools/export_island_facts.mjs "<path to the Britannic Atlas project>"
```

Only posts held on the day, whose cited page was read and states them, are exported. The station drops a post when
its term ends, and withholds the whole file once the map's review is more than 120 days old. A missing or damaged
file never stops a broadcast.

## Tests

```
python -m unittest discover -p "test_*.py"
node --test test_ask_desk.mjs test_listener_profiles.mjs test_radio_rollover.mjs
```
