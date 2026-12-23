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
node --test test_ask_desk.mjs
```
