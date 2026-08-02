import nba_api
from nba_api.stats.endpoints import leaguestandings
from nba_api.stats.endpoints import teamgamelog
from nba_api.stats.endpoints import boxscoretraditionalv2
from nbainjuries import injury
from datetime import date, datetime, timedelta
from pathlib import Path
import os
import time
import pandas as pd

# Issues:
    # Players that return from injury are still being counted as injured
    # Players that switch teams in their career are keeping their first team


TEAM_ABBREVIATIONS = {
    "Atlanta Hawks": "ATL",
    "Boston Celtics": "BOS",
    "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI",
    "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL",
    "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW",
    "Houston Rockets": "HOU",
    "Indiana Pacers": "IND",
    "LA Clippers": "LAC",
    "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC",
    "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA",
    "Washington Wizards": "WAS",
}



# Cache box scores in memory and on disk so we only hit the API once per game.
_BOXSCORE_CACHE = {}
BOXSCORE_CACHE_DIR = Path("boxscore_cache")
API_REQUEST_DELAY_SECONDS = 0.75
BOXSCORE_TIMEOUT_SECONDS = 60
BOXSCORE_MAX_RETRIES = 4


def boxscore_cache_path(game_id):
    return BOXSCORE_CACHE_DIR / f"{str(game_id).zfill(10)}.csv"


def collect_season_game_ids(season_year):
    # Scans the team_game_stats folder and collects all the game IDs for the given season
    game_ids = set()
    for team_games_path in Path("team_game_stats").glob(f"*_{season_year}_games.csv"):
        team_games_df = pd.read_csv(team_games_path)
        game_ids.update(str(game_id).zfill(10) for game_id in team_games_df["Game_ID"].tolist())
    return sorted(game_ids)


def prefetch_boxscores_for_season(season_year):
    """Download box scores once per season instead of per player."""
    BOXSCORE_CACHE_DIR.mkdir(exist_ok=True)
    game_ids = collect_season_game_ids(season_year)
    missing_game_ids = [
        game_id for game_id in game_ids if not boxscore_cache_path(game_id).exists()
    ]

    if not missing_game_ids:
        print(f"Box score cache already complete for season {season_year} ({len(game_ids)} games).")
        return

    print(
        f"Prefetching {len(missing_game_ids)} box scores for season {season_year} "
        f"({len(game_ids) - len(missing_game_ids)} already cached)..."
    )

    for index, game_id in enumerate(missing_game_ids, start=1):
        if index == 1 or index % 25 == 0 or index == len(missing_game_ids):
            print(f"  Box score fetch progress: {index}/{len(missing_game_ids)}")
        fetch_game_player_stats(game_id)


def normalize_player_name(name):
    """Convert injury-report names like 'Holiday, Jrue' to 'Jrue Holiday'."""
    name = str(name).strip()
    if ", " in name:
        last, first = name.split(", ", 1)
        return f"{first} {last}"
    return name


def names_match(injury_name, boxscore_name):
    return normalize_player_name(injury_name).lower() == str(boxscore_name).strip().lower()


def player_logged_minutes(minutes_value):
    minutes_text = str(minutes_value).strip()
    return bool(minutes_text) and minutes_text not in {"DNP", "0:00", "0"}


def fetch_game_player_stats(game_id):
    game_id = str(game_id).zfill(10)
    if game_id in _BOXSCORE_CACHE:
        return _BOXSCORE_CACHE[game_id]

    cache_path = boxscore_cache_path(game_id)
    if cache_path.exists():
        player_stats = pd.read_csv(cache_path)
        _BOXSCORE_CACHE[game_id] = player_stats
        return player_stats

    player_stats = None
    for attempt in range(1, BOXSCORE_MAX_RETRIES + 1):
        try:
            time.sleep(API_REQUEST_DELAY_SECONDS)
            player_stats = boxscoretraditionalv2.BoxScoreTraditionalV2(
                game_id=game_id,
                timeout=BOXSCORE_TIMEOUT_SECONDS,
            ).get_data_frames()[0]
            BOXSCORE_CACHE_DIR.mkdir(exist_ok=True)
            player_stats.to_csv(cache_path, index=False)
            break
        except Exception as exc:
            if attempt == BOXSCORE_MAX_RETRIES:
                print(f"Could not fetch box score for game {game_id} after {attempt} tries: {exc}")
            else:
                time.sleep(attempt * 2)

    _BOXSCORE_CACHE[game_id] = player_stats
    return player_stats


def get_player_played_dates(player_name, team_abbr, season_year):
    """Return game dates where the player logged minutes for this team."""
    team_stats_df = pd.read_csv(f"team_game_stats/{team_abbr}_{season_year}_games.csv")
    played_dates = set()

    for _, game_row in team_stats_df.iterrows():
        game_id = str(game_row["Game_ID"]).zfill(10)
        game_date = parse_report_date(game_row["GAME_DATE"])
        player_stats = fetch_game_player_stats(game_id)
        if player_stats is None:
            continue

        for _, player_row in player_stats.iterrows():
            if names_match(player_name, player_row["PLAYER_NAME"]) and player_logged_minutes(player_row["MIN"]):
                played_dates.add(game_date)
                break

    return played_dates


def parse_report_date(date_str):
    return datetime.strptime(date_str, "%m/%d/%Y").date()


def is_real_injury_out(report):
    """True when a report means the player is out because of a real injury/illness."""
    status = str(report[5]).strip()
    reason = str(report[6]).strip() if report[6] is not None else ""

    if status != "Out":
        return False
    if "G League" in reason or "Two-Way" in reason or "On Assignment" in reason:
        return False
    if reason == "Not With Team":
        return False
    return True


def player_is_available(report):
    return str(report[5]).strip() == "Available"


def dedupe_reports_by_date(reports):
    """Keep one report per day; later rows win if a player appears multiple times."""
    by_date = {}
    for report in reports:
        by_date[report[0]] = report
    return [by_date[day] for day in sorted(by_date.keys(), key=parse_report_date)]


def get_team_game_data(year):

    while True:
        try:
            full_year_str = f"{year}-{str(year+1)[-2:]}"  # Convert the year to the format "YYYY-YY" for the season parameter in the API calls
            regular_season = leaguestandings.LeagueStandings(season=full_year_str, season_type="Regular Season").get_data_frames()[0]
            break
        except:
            print(f"Error occurred while fetching league standings for year {year}. Retrying...")

    # post_season = leaguestandings.LeagueStandings(season=full_year_str, season_type="Playoffs").get_data_frames()[0]
    # print(f"regular_season:\n{regular_season}\n")
    # print(f"post_season:\n{post_season}\n")
    list_of_team_ids = regular_season["TeamID"].tolist()
    # return
    # print(list_of_team_ids)

    # export to CSV
    # demo_season.to_csv("demo_season.csv", index=False)


    # Get all game IDs for each team in the season
    # Note: Commented out right now to avoid making too many API calls during testing, and we have some data in csv files. Uncomment when ready to fetch game data for all teams.
    
    all_team_game_ids = {} # keys are team IDs, values are lists of game IDs

    # Loop through each team ID and fetch their game data, then extract the game IDs and save the game data to CSV files
    for team_id in list_of_team_ids:
        while True:
            try:
                team_games = teamgamelog.TeamGameLog(team_id=team_id, season=full_year_str).get_data_frames()[0]
                break
            except:
                print(f"Error occurred while fetching game data for team {team_id}. Retrying...")
        # print(team_games.head())  # Print the first few rows of the team's games
        year = team_games["GAME_DATE"].iloc[0][-4:]  # Extract the year from the first game's date
        team = team_games["MATCHUP"].iloc[0][:3]  # Extract the team abbreviation from the first game's matchup
        list_of_game_ids = team_games["Game_ID"].tolist()
        all_team_game_ids[f"{team}_{year}"] = list_of_game_ids # Changed the key from team_id to a combination of team abbreviation and year
        # Export each team's games to a separate CSV file
        # replace the dates in the "GAME_DATE" column with the format MM/DD/YYYY for easier processing later when we compare the game dates to the injury report dates, which are in the format MM/DD/YYYY. We can use the months_to_numbers dictionary to convert the month abbreviations to numbers.
        months_to_numbers = {
            "JAN": "01",
            "FEB": "02",
            "MAR": "03",
            "APR": "04",
            "MAY": "05",
            "JUN": "06",
            "JUL": "07",
            "AUG": "08",
            "SEP": "09",
            "OCT": "10",
            "NOV": "11",
            "DEC": "12",
        }
        print(f"team_games:\n{team_games}\n")
        game_ids = []
        for date in team_games["GAME_DATE"].tolist(): 
            month = date[:3]  # Extract the month abbreviation from the game date
            day = date[4:6]  # Extract the day from the game date
            year = date[-4:]  # Extract the year from the game date
            month_number = months_to_numbers.get(month, None)  # Convert the month abbreviation to a number using the months_to_numbers dictionary
            # if month_number is not None:
            formatted_date = f"{month_number}/{day}/{year}"  # Format the date as MM/DD/YYYY
            team_games.loc[team_games["GAME_DATE"] == date, "GAME_DATE"] = formatted_date  # Update the game date in the team_games DataFrame to the formatted date
            
        team_games.to_csv(f"team_game_stats/{team}_{year}_games.csv", index=False) # Removed team_id from the filename
        # Get game data from each game

    return all_team_game_ids

def get_injury_data(year):
    player_injuries = {} # Holds player names as keys and their injury info as values
    starting_date = datetime(year=year, month=10, day=1, hour=19, minute=30)
    ending_date = datetime(year=year+1, month=5, day=1, hour=19, minute=30)
    while True:
        if starting_date > ending_date:
            break
        
        # Get the year, month, day, hour, and minute from the starting date to use in the injury report query
        year = starting_date.year
        month = starting_date.month
        day = starting_date.day
        hour = starting_date.hour
        minute = starting_date.minute

        # Fetch injury data for the current date and time and save it to a csv file
        # if the injury data is not already in a csv file, fetch it from the API and save it to a csv file

        injury_report_date = f"{str(month).zfill(2)}-{str(day).zfill(2)}-{year}"
        print(f"Fetching injury data for {injury_report_date}...")
        injury_data_path = f"injury_data/injury_data_{injury_report_date}.csv"
        if not os.path.exists(injury_data_path):
            # continue
            try:
                injury_df = injury.get_reportdata(datetime(year=year, month=month, day=day, hour=hour, minute=minute), return_df=True)
                injury_report_date = injury_df["Game Date"].iloc[0].replace("/", "-")  # Get the report date from the first row of the injury data
                injury_df.to_csv(injury_data_path, index=False)  # Export injury data to CSV
                print(f"Injury data for {injury_report_date} saved to {injury_data_path}")
            except Exception as e:
                print(f"Error occurred while fetching injury data for {starting_date}: {e}")
                print(f"Day was not found, progressing a day ...")

            # Increase the day by 1 for the next iteration
            starting_date = starting_date + timedelta(days=1)
            continue

        # Process the injury data and store it in the player_injuries dictionary
        injury_df = pd.read_csv(injury_data_path)
        for index, row in injury_df.iterrows():
            player_name = str(row["Player Name"]).strip()  # Ensure player name is a string and remove any leading/trailing whitespace
            if player_name == "nan":
                continue  # Skip rows with missing player names
            injury_info = row.to_list()

            # Add the injury info to the player's entry in the master player_injuries dictionary
            if player_name not in player_injuries:
                player_injuries[player_name] = []
            
            # print(f"Adding injury info for player {player_name} on {injury_report_date}: {injury_info}\n")
            
            player_injuries[player_name].append(injury_info)

        # Print the player injuries for the current date
        # for player, injury_info in player_injuries.items():
        #    print(f"Player: {player}, Injury Info: {injury_info}")
        
        # Increase the day by 1 for the next iteration
        starting_date = starting_date + timedelta(days=1)
    
    return player_injuries

def load_team_game_dates(season_year, team_abbr):
    team_stats_df = pd.read_csv(f"team_game_stats/{team_abbr}_{season_year}_games.csv")
    return sorted(parse_report_date(game_date) for game_date in team_stats_df["GAME_DATE"].tolist())


def build_stint_record(active_stint, season_year):
    first_date = parse_report_date(active_stint["first_day"])
    last_date = parse_report_date(active_stint["last_day"])
    return {
        "team_abbr": active_stint["team_abbr"],
        "season_year": season_year,
        "first_day": active_stint["first_day"],
        "last_day": active_stint["last_day"],
        "reason": active_stint["reason"],
        "days": (last_date - first_date).days + 1,
        "games_missed": active_stint["games_missed"],
    }


def find_stints_for_team(out_reports_by_date, played_dates, team_game_dates, season_year, team_abbr):
    """
    Build stints from team schedule + injury reports + actual games played.

    A stint ends when the player plays again, or when the team plays a game
    where the player is not listed Out.
    """
    stints = []
    active_stint = None

    for game_date in team_game_dates:
        report = out_reports_by_date.get(game_date)

        if game_date in played_dates:
            if active_stint is not None:
                stints.append(build_stint_record(active_stint, season_year))
                active_stint = None
            continue

        if report is not None:
            if active_stint is None:
                active_stint = {
                    "team_abbr": team_abbr,
                    "first_day": report[0],
                    "last_day": report[0],
                    "reason": str(report[6]).strip(),
                    "games_missed": 1,
                }
            else:
                active_stint["last_day"] = report[0]
                active_stint["games_missed"] += 1
            continue

        if active_stint is not None:
            stints.append(build_stint_record(active_stint, season_year))
            active_stint = None

    if active_stint is not None:
        stints.append(build_stint_record(active_stint, season_year))

    return stints


def find_injured_stints(player_injuries, season_year):
    """
    Build injury stints for each player.

    Each stint is a dict with:
      team_abbr, season_year, first_day, last_day, reason, days, games_missed
    """
    player_injury_stints = {}
    team_dates_cache = {}
    played_dates_cache = {}

    prefetch_boxscores_for_season(season_year)

    for player, injury_info in player_injuries.items():
        sorted_reports = dedupe_reports_by_date(injury_info)
        out_reports_by_team = {}

        for report in sorted_reports:
            if not is_real_injury_out(report):
                continue

            team_abbr = TEAM_ABBREVIATIONS.get(report[3])
            if not team_abbr:
                continue

            game_date = parse_report_date(report[0])
            out_reports_by_team.setdefault(team_abbr, {})[game_date] = report

        if not out_reports_by_team:
            continue

        player_stints = []
        for team_abbr, out_reports_by_date in out_reports_by_team.items():
            cache_key = (season_year, team_abbr)
            if cache_key not in team_dates_cache:
                team_dates_cache[cache_key] = load_team_game_dates(season_year, team_abbr)

            played_cache_key = (player, season_year, team_abbr)
            if played_cache_key not in played_dates_cache:
                played_dates_cache[played_cache_key] = get_player_played_dates(player, team_abbr, season_year)

            player_stints.extend(
                find_stints_for_team(
                    out_reports_by_date,
                    played_dates_cache[played_cache_key],
                    team_dates_cache[cache_key],
                    season_year,
                    team_abbr,
                )
            )

        player_stints.sort(key=lambda stint: parse_report_date(stint["first_day"]))
        if player_stints:
            player_injury_stints[player] = player_stints

    return player_injury_stints

def get_team_stat_avgs(team_stats_df):
        # Calculate the average of each team stat for the given team stats DataFrame and return it as a dictionary
        team_stat_avgs = {}
        stat_columns = team_stats_df.columns[8:]  # Assuming the first 5 columns are not stats, adjust if necessary based on the actual structure of the team stats DataFrame
        print(f"team_stats_df:\n{team_stats_df}\n")
        num_of_wins = team_stats_df["WL"].tolist().count("W")  # Count the number of wins for the team in the given team stats DataFrame
        num_of_losses = team_stats_df["WL"].tolist().count("L")  # Count the number of losses for the team in the given team stats DataFrame
        for col in stat_columns:
            team_stat_avgs[col] = round(team_stats_df[col].mean(), 3)  # Calculate the average of the stat column and round to 3 decimal places, if the team stats DataFrame is not empty. If it is empty, set the average to 0 to avoid errors.
        team_stat_avgs["W"] = num_of_wins
        team_stat_avgs["L"] = num_of_losses

        return team_stat_avgs

def find_game_splits(player_injury_stints, year):

    game_splits = {}

    for player, injury_stints in player_injury_stints.items():
        if not injury_stints:
            continue

        game_splits[player] = []

        for stint in injury_stints:
            team_abbr = stint["team_abbr"]
            season_year = stint["season_year"]
            first_day_injured = stint["first_day"]
            last_day_injured = stint["last_day"]
            games_missed = stint["games_missed"]
            if not team_abbr:
                continue

            team_stats_df = pd.read_csv(f"team_game_stats/{team_abbr}_{season_year}_games.csv")
            game_dates = team_stats_df["GAME_DATE"].tolist()

            first_injured_game_index = game_dates.index(first_day_injured) if first_day_injured in game_dates else None
            last_injured_game_index = game_dates.index(last_day_injured) if last_day_injured in game_dates else None

            if first_injured_game_index is None or last_injured_game_index is None:
                continue

            # Team game logs are reverse-chronological (most recent game first).
            post_injury_games_df = team_stats_df.iloc[:last_injured_game_index]
            during_injury_games_df = team_stats_df.iloc[last_injured_game_index:first_injured_game_index + 1]
            pre_injury_games_df = team_stats_df.iloc[first_injured_game_index + 1:]

            if pre_injury_games_df.empty or during_injury_games_df.empty or post_injury_games_df.empty:
                continue

            game_splits[player].append({
                "pre_injury": get_team_stat_avgs(pre_injury_games_df),
                "during_injury": get_team_stat_avgs(during_injury_games_df),
                "post_injury": get_team_stat_avgs(post_injury_games_df),
                "first_day": first_day_injured,
                "last_day": last_day_injured,
                "reason": stint["reason"],
                "team_abbr": team_abbr,
                "season_year": season_year,
                "games_missed": games_missed,
                "games_missed_percentage": round(games_missed / len(game_dates), 3),
            })

    return game_splits


def assess_injury_severity(all_game_splits, avg_injury_lookup):
    # Find the following for the player:
        # Assess how severe the player's injury was (ex sprained ankle is lower severity than a broken leg)
        # Assess how severe the the player's injury was compared to that type of injury's average severity 
            # For this, we can use the average time missed for that type of injury and compare it to the player's time missed
        # Generate a score that combines the severity of the injury and the severity of the injury compared to the average severity of that type of injury. For example, a severe sprained thumb might have a similar score to a moderate sprained ankle.

    all_relative_injury_severitys = []
    all_avg_games_missed = []
    all_player_games_missed = []
    all_player_games_missed_percentages = []
    all_overall_injury_severitys = []

    for year_game_splits in all_game_splits:
        for player, game_splits in year_game_splits.items():
            for split in game_splits:
                injury_description = split["reason"]
                injury_data = avg_injury_lookup.get(injury_description)
                if injury_data:
                    # get the games the player missed, average time for that type of injury missed, the percentage of games the player missed, and the severity of the injury
                    avg_games_missed = injury_data[1]
                    player_games_missed = split["games_missed"]
                    player_games_missed_percentage = split["games_missed_percentage"]
                    relative_injury_severity = (player_games_missed - avg_games_missed) # days difference between the player's games missed and the average games missed
                    # Append these stats to the master lists
                    all_relative_injury_severitys.append(relative_injury_severity)
                    all_avg_games_missed.append(avg_games_missed)
                    all_player_games_missed.append(player_games_missed)
                    all_player_games_missed_percentages.append(player_games_missed_percentage)

                    overall_injury_severity = (relative_injury_severity + player_games_missed) / 2 # average of the relative injury severity score, and player's games missed
                    all_overall_injury_severitys.append(overall_injury_severity)

    # sorts the values from lowest to highest
    sorted_relative_injury_severitys = sorted(all_relative_injury_severitys)
    sorted_avg_games_missed = sorted(all_avg_games_missed)
    sorted_player_games_missed = sorted(all_player_games_missed)
    sorted_player_games_missed_percentages = sorted(all_player_games_missed_percentages)
    sorted_overall_injury_severitys = sorted(all_overall_injury_severitys)

    print(f"sorted_relative_injury_severitys[0]: {sorted_relative_injury_severitys[0]}\n")
    print(f"sorted_avg_games_missed[0]: {sorted_avg_games_missed[0]}\n")
    print(f"sorted_player_games_missed[0]: {sorted_player_games_missed[0]}\n")
    print(f"sorted_player_games_missed_percentages[0]: {sorted_player_games_missed_percentages[0]}\n")
    print(f"sorted_overall_injury_severitys[0]: {sorted_overall_injury_severitys[0]}\n")
    
    total_relative_injury_severity = sum(all_relative_injury_severitys)
    total_avg_games_missed = sum(all_avg_games_missed)
    total_player_games_missed = sum(all_player_games_missed)
    total_player_games_missed_percentages = sum(all_player_games_missed_percentages)

    average_relative_injury_severity = total_relative_injury_severity / len(all_relative_injury_severitys)
    average_avg_games_missed = total_avg_games_missed / len(all_avg_games_missed)
    average_player_games_missed = total_player_games_missed / len(all_player_games_missed)
    average_player_games_missed_percentages = total_player_games_missed_percentages / len(all_player_games_missed_percentages)

    max_relative_injury_severity = max(all_relative_injury_severitys)
    max_avg_games_missed = max(all_avg_games_missed)
    max_player_games_missed = max(all_player_games_missed)
    max_player_games_missed_percentages = max(all_player_games_missed_percentages)

    min_relative_injury_severity = min(all_relative_injury_severitys)
    min_avg_games_missed = min(all_avg_games_missed)
    min_player_games_missed = min(all_player_games_missed)
    min_player_games_missed_percentages = min(all_player_games_missed_percentages)

    max_values = [max_relative_injury_severity, max_avg_games_missed, max_player_games_missed, max_player_games_missed_percentages]
    min_values = [min_relative_injury_severity, min_avg_games_missed, min_player_games_missed, min_player_games_missed_percentages]
    sorted_lists = [sorted_relative_injury_severitys, sorted_avg_games_missed, sorted_player_games_missed, sorted_player_games_missed_percentages, sorted_overall_injury_severitys]
    return max_values, min_values, sorted_lists

def fetch_relative_injury_severitys(all_game_splits):
    revised_all_game_splits = {}
    injury_averages_df = pd.read_csv("nba_injury_games_missed.csv")
    # Key = injury_description, value = list of the other columns for that row
    avg_injury_lookup = {
        row["injury_description"]: row.drop("injury_description").tolist()
        for _, row in injury_averages_df.iterrows()
    }

    max_values, min_values, sorted_lists = assess_injury_severity(all_game_splits, avg_injury_lookup)

    max_relative_injury_severity = max_values[0]
    max_player_games_missed = max_values[2]
    min_relative_injury_severity = min_values[0]
    min_player_games_missed = min_values[2]
    sorted_relative_injury_severitys = sorted_lists[0]
    sorted_player_games_missed = sorted_lists[2]
    sorted_overall_injury_severitys = sorted_lists[4]

    normalized_overall_injury_severitys = []

    normalized_relative_injury_severitys = []
    player_games_missed_normalized_list = []
    percentile_relative_injury_severitys = []
    percentile_player_games_missed_list = []
    percentile_overall_injury_severity_list = []

    catagorized_relative_injury_severitys = []
    catagorized_overall_injury_severitys = []
    catagorized_player_games_missed_list = []

    for year_game_splits in all_game_splits:
        for player, game_splits in year_game_splits.items():
            revised_all_game_splits[player] = [] # add the player to the revised all game splits dictionary
            for split in game_splits:
                injury_description = split["reason"]
                injury_data = avg_injury_lookup.get(injury_description)
                if injury_data:

                    avg_games_missed = injury_data[1]
                    player_games_missed = split["games_missed"]
                    player_games_missed_percentage = split["games_missed_percentage"]  

                    relative_injury_severity = (player_games_missed - avg_games_missed) # days difference between the player's games missed and the average games missed
                    
                    # Normalize the values
                    relative_injury_severity_normalized = round((relative_injury_severity - min_relative_injury_severity) / (max_relative_injury_severity - min_relative_injury_severity), 3) # normalization to get a value between 0 and 1
                    player_games_missed_normalized = round((player_games_missed - min_player_games_missed) / (max_player_games_missed - min_player_games_missed), 3) # normalization to get a value between 0 and 1
                    
                    # Normalized overall injury severity score
                    normalized_overall_injury_severity = round(((relative_injury_severity_normalized + player_games_missed_normalized) / 2), 3) # average of the normalized injury severity score and the normalized player's games missed
                    normalized_overall_injury_severitys.append(normalized_overall_injury_severity)


                    # Normalized values lists
                    normalized_relative_injury_severitys.append(relative_injury_severity_normalized)
                    player_games_missed_normalized_list.append(player_games_missed_normalized)

                    temp_overall_injury_severity = (relative_injury_severity + player_games_missed) / 2 # average of the injury severity score and the player's games missed

                    # Percentile values
                    
                    percentile_player_games_missed = round((sorted_player_games_missed.index(player_games_missed)) / len(sorted_player_games_missed), 3) # percentile of the player's games missed - taking away subtracting the length of the list from the index of the player's games missed to reverse the percentile calculation on all the percentiles
                    percentile_relative_injury_severity = round((sorted_relative_injury_severitys.index(relative_injury_severity)) / len(sorted_relative_injury_severitys), 3) 
                    
                    # percentile of the injury severity score
                    percentile_overall_injury_severity = round((sorted_overall_injury_severitys.index(temp_overall_injury_severity)) / len(sorted_overall_injury_severitys), 3) # percentile of the overall injury severity score
                    
                    # Percentile values lists
                    percentile_relative_injury_severitys.append(percentile_relative_injury_severity)
                    percentile_player_games_missed_list.append(percentile_player_games_missed)
                    percentile_overall_injury_severity_list.append(percentile_overall_injury_severity)

                    catagorized_relative_injury_severity = "Mild" if percentile_relative_injury_severity < 0.33 else "Moderate" if percentile_relative_injury_severity < 0.66 else "Severe"
                    catagorized_overall_injury_severity = "Mild" if percentile_overall_injury_severity < 0.33 else "Moderate" if percentile_overall_injury_severity < 0.66 else "Severe"
                    catagorized_player_games_missed = "Mild" if percentile_player_games_missed < 0.33 else "Moderate" if percentile_player_games_missed < 0.66 else "Severe"

                    catagorized_relative_injury_severitys.append(catagorized_relative_injury_severity)
                    catagorized_overall_injury_severitys.append(catagorized_overall_injury_severity)
                    catagorized_player_games_missed_list.append(catagorized_player_games_missed)

                    # TO-DO:
                        # Add all stats to a revised all_game_splits dictionary
                        # Maybe add an overall injury severity score (see google doc)
                        # Note: Make sure all stats we want to add to all_game_stats is actually added (dumb note, but important)
                        # Anything else you think of
                    
                    
                    revised_all_game_splits[player].append({
                        "pre_injury": split["pre_injury"],
                        "during_injury": split["during_injury"],
                        "post_injury": split["post_injury"],
                        "first_day": split["first_day"],
                        "last_day": split["last_day"],
                        "reason": split["reason"],
                        "team_abbr": split["team_abbr"],
                        "player_games_missed": player_games_missed,
                        "player_games_missed_percentage": player_games_missed_percentage,
                        "relative_injury_severity": relative_injury_severity, #*
                        "normalized_relative_injury_severity": relative_injury_severity_normalized, #*
                        "normalized_overall_injury_severity": normalized_overall_injury_severity, #*
                        "percentile_relative_injury_severity": percentile_relative_injury_severity, #*
                        "percentile_player_games_missed": percentile_player_games_missed, #*
                        "percentile_overall_injury_severity": percentile_overall_injury_severity, #*
                        "normalized_relative_injury_severitys": normalized_relative_injury_severitys,
                        "player_games_missed_normalized": player_games_missed_normalized, #*
                        # "normalized_overall_injury_severitys": normalized_overall_injury_severitys,
                        # "percentile_relative_injury_severitys": percentile_relative_injury_severitys,
                        # "percentile_player_games_missed": percentile_player_games_missed,
                        # "percentile_overall_injury_severitys": percentile_overall_injury_severitys,
                        "catagorized_relative_injury_severity": catagorized_relative_injury_severity,
                        "catagorized_overall_injury_severity": catagorized_overall_injury_severity,
                        "catagorized_player_games_missed": catagorized_player_games_missed,
                    })

    return revised_all_game_splits


def main():

    all_team_game_ids = [] 
    all_player_injuries = []
    all_player_injury_stints = []
    all_game_splits = []
    all_game_splits_v2 = []

    first_year = 2021
    last_year = 2026

    #for year in range(first_year, last_year):
    #    print(f"Fetching game data for all teams for the {year}-{str(year+1)[-2:]} season...\n")
    #    all_team_game_ids.append(get_team_game_data(year))  # Fetch game data for all teams and save to CSV files
    
   
        
    for year in range(first_year, last_year):

        player_injuries = get_injury_data(year)  # Fetch injury data for the specified date range and save to CSV files
        all_player_injuries.append(player_injuries)  # Add the player injuries for the current year to the master list of all player injuries for each year

    for year in range(first_year, last_year):
        
        player_injury_stints = find_injured_stints(all_player_injuries[year - first_year], year)  # Process the injury data to find the date ranges that each player was injured for
        all_player_injury_stints.append(player_injury_stints) 
    
    for year in range(first_year, last_year): 

        game_splits = find_game_splits(all_player_injury_stints[year - first_year], year)
        all_game_splits.append(game_splits)

    '''for year_game_splits in all_game_splits:
        # all_game_splits is a list of dictionaries, each dictionary is a player and their game splits for the year. The game splits are a list of dictionaries, each dictionary is a stint and its game splits.
        for player, game_splits in year_game_splits.items():
            all_game_splits_v2.extend(assess_injury_severity(player, game_splits))'''
    
    all_game_splits_v2 = fetch_relative_injury_severitys(all_game_splits)


    print(f"len of all_player_injury_stints: {len(all_player_injury_stints)}\n")
    print(f"len of all_game_splits: {len(all_game_splits)}\n")
    print(f"len of all_player_injuries: {len(all_player_injuries)}\n")
    print(f"len of all_player_injury_stints[0]: {len(all_player_injury_stints[0])}\n")
    print(f"len of all_game_splits[0]: {len(all_game_splits[0])}\n")
    print(f"all_player_injury_stints[0]: {len(all_player_injury_stints[0])}\n")
    # print(f"len of all_player_injury_stints[2]: {len(all_player_injury_stints[2])}\n")
    # print(f"len of all_game_splits[2]: {len(all_game_splits[2])}\n")
    # print(f"all_player_injury_stints[2]: {len(all_player_injury_stints[2])}\n")
    # return

    # for year_index, year_game_splits in enumerate(all_game_splits):
    for player, splits in all_game_splits_v2.items():
        for stint_index, split in enumerate(splits):
            abbr_team = split["team_abbr"]
            first_day_injured = split["first_day"]
            last_day_injured = split["last_day"]
            injury_description = split["reason"]

            game_splits_df = pd.DataFrame({ 
                "Pre Injury": split["pre_injury"],
                "During Injury": split["during_injury"],
                "Post Injury": split["post_injury"],
            })
            player_name = player.replace(" ", "")
            first_injury_date = first_day_injured.replace("/", "-")
            last_injury_date = last_day_injured.replace("/", "-")

            game_splits_df = game_splits_df.transpose()
            num_cols = len(game_splits_df.columns)
            injury_info_row1 = [f"{first_day_injured} to {last_day_injured}", injury_description] + [""] * (num_cols - 2)
            
            injury_stats = {
                "Days difference between player's games missed and the average games missed for this injury": split["relative_injury_severity"],  # Pretty sure this is the days difference between the player's games missed and the average games missed for this injury
                "Games missed for this injury": split["player_games_missed"],
                "Normalized Relative Injury Severity": split["normalized_relative_injury_severity"],
                "Normalized Overall Injury Severity": split["normalized_overall_injury_severity"],
                "Normalized Player Games Missed": split["player_games_missed_normalized"],
                "Percentile Relative Injury Severity": split["percentile_relative_injury_severity"],
                "Percentile Player Games Missed": split["percentile_player_games_missed"],
                "Percentile Overall Injury Severity": split["percentile_overall_injury_severity"],
                "Catagorized Relative Injury Severity": split["catagorized_relative_injury_severity"],
                "Catagorized Overall Injury Severity": split["catagorized_overall_injury_severity"],
                "Catagorized Player Games Missed": split["catagorized_player_games_missed"],
            }
            
            injury_stats_row = []
            for name, stat in injury_stats.items():
                injury_stats_row.append(f"{name}: {stat}")

            print(f"len of injury_stats_row: {len(injury_stats_row)}\n")
            print(f"num_cols: {num_cols}\n")
            print(f"injury_stats_row: {injury_stats_row}\n")
            # fill out the rest of injury_stats_row with empty cells    
            injury_stats_row.extend([""] * (num_cols - len(injury_stats_row)))

            game_splits_df.loc["Injury Info"] = injury_info_row1
            game_splits_df.loc["Injury Stats"] = injury_stats_row


            game_splits_df.to_csv(
                f"completed_game_splits/{player_name}_{abbr_team}_{first_injury_date}-to-{last_injury_date}_game_splits_{stint_index}.csv",
                index=True,
            )

 
if __name__ == "__main__":
    main()
