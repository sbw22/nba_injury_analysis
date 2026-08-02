# NBA Injury Analysis

Analyzes how NBA team performance changes around player injury stints. The pipeline pulls team game logs and daily injury reports, identifies consecutive stretches where a player was out with a real injury, compares team stats before / during / after each stint, and scores injury severity against historical averages for that injury type.

## Scripts

### `script.py` — data collection and game-split generation

Main pipeline. For seasons 2021–2025 it gathers injuries, builds stints, computes pre/during/post team averages, scores severity, and writes one CSV per stint into `completed_game_splits/`.

#### Box score helpers

| Function | Role |
| --- | --- |
| `boxscore_cache_path` | Path for a cached box-score CSV under `boxscore_cache/`. |
| `collect_season_game_ids` | Collects all `Game_ID`s for a season from `team_game_stats/`. |
| `prefetch_boxscores_for_season` | Downloads any missing box scores for a season once (with progress logging). |
| `fetch_game_player_stats` | Loads a game’s box score from memory cache, disk cache, or the NBA API (with retries and rate limiting). |
| `get_player_played_dates` | Returns dates the player actually logged minutes for a team (used to close injury stints). |

#### Name / report helpers

| Function | Role |
| --- | --- |
| `normalize_player_name` | Converts `"Last, First"` injury-report names to `"First Last"`. |
| `names_match` | Case-insensitive match between injury-report and box-score names. |
| `player_logged_minutes` | True when minutes are real (not empty / DNP / `0:00`). |
| `parse_report_date` | Parses `MM/DD/YYYY` strings to `date` objects. |
| `is_real_injury_out` | True when status is `"Out"` for a real injury/illness (excludes G League, Two-Way, Not With Team, etc.). |
| `player_is_available` | True when status is `"Available"`. |
| `dedupe_reports_by_date` | Keeps one report per calendar day (later rows win). |

#### Data fetching

| Function | Role |
| --- | --- |
| `get_team_game_data` | Fetches league standings and each team’s game log via `nba_api`, normalizes dates to `MM/DD/YYYY`, and writes `team_game_stats/{ABBR}_{YEAR}_games.csv`. |
| `get_injury_data` | Walks Oct 1 → May 1 day-by-day, loads or fetches daily injury reports into `injury_data/`, and builds a `{player_name: [report_rows]}` dict. |

#### Injury stints

| Function | Role |
| --- | --- |
| `load_team_game_dates` | Sorted list of a team’s game dates for a season. |
| `build_stint_record` | Builds a stint dict: team, season, first/last day, reason, days, games missed. |
| `find_stints_for_team` | Walks the team schedule; starts/extends a stint when the player is listed Out and has not played; ends it when they play again or are not listed Out on a game day. |
| `find_injured_stints` | Prefetches box scores, then for each player builds Out-report maps by team and runs `find_stints_for_team`. |

#### Game splits and severity

| Function | Role |
| --- | --- |
| `get_team_stat_avgs` | Averages box-score-style team columns for a slice of games; also counts W/L. |
| `find_game_splits` | For each stint, slices the reverse-chronological team log into pre / during / post windows and stores averages plus stint metadata. Skips stints missing any of the three windows. |
| `assess_injury_severity` | Compares each stint’s games missed to averages in `nba_injury_games_missed.csv`; returns min/max and sorted lists used for normalization and percentiles. |
| `fetch_relative_injury_severitys` | Attaches relative severity, min–max normalized scores, percentiles, and Mild/Moderate/Severe labels to each split. |

#### `main`

Runs the pipeline for `first_year`–`last_year` (currently 2021–2026):

1. `get_injury_data` per season  
2. `find_injured_stints` per season  
3. `find_game_splits` per season  
4. `fetch_relative_injury_severitys` across all seasons  
5. Writes one CSV per stint under `completed_game_splits/`

Team-game fetching via `get_team_game_data` is present but commented out when those CSVs already exist.

---

### `analysis.py` — load and rank completed splits

Reads the CSVs produced by `script.py` and prints ranked views of the results.

| Function | Role |
| --- | --- |
| `fetch_csv_data` | Loads every CSV in `completed_game_splits/`. For each file: rows 0–2 become `Pre_Injury` / `During_Injury` / `Post_Injury` stat dicts; the Injury Stats row is parsed into key/value pairs (numeric when possible); remaining rows are metadata lists; `name` is taken from the filename before `_game`. |
| `analyze_data` | Loads all splits and sorts them by games missed, normalized relative severity, and post-minus-pre games played (W+L). Prints the top results for the active ranking. |
| `main` | Calls `analyze_data`. |

---

## `zip_files/` format

Snapshots of the `completed_game_splits/` output, named by archive date:

```text
completed_game_splits_{M}-{D}-{YY}.zip
completed_game_splits_{M}-{D}-{YY}_{n}.zip   # optional revision suffix
```

Examples: `completed_game_splits_6-18-26.zip`, `completed_game_splits_6-25-26_3.zip`.

### Archive layout

```text
completed_game_splits/
  {PlayerName}_{TEAM}_{MM-DD-YYYY}-to-{MM-DD-YYYY}_game_splits_{index}.csv
  ...
__MACOSX/...   # optional macOS metadata (ignore)
```

### Filename pattern

| Part | Meaning |
| --- | --- |
| `PlayerName` | Player name as used in the export (spaces removed; often `"Last,First"`) |
| `TEAM` | Three-letter team abbreviation |
| `MM-DD-YYYY-to-MM-DD-YYYY` | First and last game dates of the injury stint |
| `index` | Zero-based stint index for that player |

### CSV contents

Each file is a transposed table with:

1. **Header** — team stats: `MIN`, `FGM`, `FGA`, `FG_PCT`, …, `PTS`, plus `W` and `L`
2. **`Pre Injury`** — team averages for games before the stint
3. **`During Injury`** — team averages for games during the stint
4. **`Post Injury`** — team averages for games after the stint
5. **`Injury Info`** — date range and injury description
6. **`Injury Stats`** — `"Label: value"` cells for severity metrics (games missed, normalized/percentile/categorical scores, etc.)

Earlier archives (e.g. `6-18-26`) may only include the three average rows; later ones (e.g. `6-25-26_*`) include the Injury Info and Injury Stats rows as well.

---

## Supporting data directories

| Path | Contents |
| --- | --- |
| `team_game_stats/` | Per-team season game logs from `nba_api` |
| `injury_data/` | Daily injury report CSVs |
| `boxscore_cache/` | Cached traditional box scores by game ID |
| `completed_game_splits/` | Per-stint output CSVs (also packaged under `zip_files/`) |
| `nba_injury_games_missed.csv` | Lookup of average games missed by injury description |
