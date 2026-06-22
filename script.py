import nba_api
from nba_api.stats.endpoints import leaguestandings
from nba_api.stats.endpoints import teamgamelog
from nbainjuries import injury
from datetime import date, datetime, timedelta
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

# Max calendar days between "Out" injury reports to count as one stint.
MAX_STINT_GAP_DAYS = 2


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
        try:
            injury_df = injury.get_reportdata(datetime(year=year, month=month, day=day, hour=hour, minute=minute), return_df=True)
            injury_report_date = injury_df["Game Date"].iloc[0].replace("/", "-")  # Get the report date from the first row of the injury data
            injury_df.to_csv(f"injury_data/injury_data_{injury_report_date}.csv", index=False)  # Export injury data to CSV
        except Exception as e:
            print(f"Error occurred while fetching injury data for {starting_date}: {e}")
            print(f"Day was not found, progressing a day ...")
            # Increase the day by 1 for the next iteration
            starting_date = starting_date + timedelta(days=1)
            continue

        # Process the injury data and store it in the player_injuries dictionary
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


def find_injured_stints(player_injuries, season_year):
    """
    Build injury stints for each player.

    Each stint is a dict with:
      team_abbr, season_year, first_day, last_day, reason, days
    """
    player_injury_stints = {}

    for player, injury_info in player_injuries.items():
        sorted_reports = dedupe_reports_by_date(injury_info)
        stints = []
        active_stint = None
        last_out_date = None

        def close_active_stint():
            nonlocal active_stint, last_out_date
            if active_stint is None:
                return

            first_date = parse_report_date(active_stint["first_day"])
            last_date = parse_report_date(active_stint["last_day"])
            stints.append({
                "team_abbr": active_stint["team_abbr"],
                "season_year": season_year,
                "first_day": active_stint["first_day"],
                "last_day": active_stint["last_day"],
                "reason": active_stint["reason"],
                "days": (last_date - first_date).days + 1,
            })
            active_stint = None
            last_out_date = None

        for report in sorted_reports:
            report_day = parse_report_date(report[0])
            team_abbr = TEAM_ABBREVIATIONS.get(report[3])

            if is_real_injury_out(report):  # Is the player actually injured, not just questionable, doubtful, or probable
                # if active_stint and last_out_date and (report_day - last_out_date).days > MAX_STINT_GAP_DAYS: # Is the player still injured 
                #     close_active_stint()

                if active_stint is None:
                    active_stint = {
                        "team_abbr": team_abbr,
                        "first_day": report[0],
                        "last_day": report[0],
                        "reason": str(report[6]).strip(),
                    }
                else:
                    active_stint["last_day"] = report[0]
                    if team_abbr:
                        active_stint["team_abbr"] = team_abbr

                last_out_date = report_day
                continue

            if active_stint and (player_is_available(report) or str(report[5]).strip() in {"Questionable", "Doubtful", "Probable"}):
                close_active_stint()

        close_active_stint()

        if stints:
            player_injury_stints[player] = stints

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
            })

    return game_splits

def main():

    all_team_game_ids = [] 
    all_player_injuries = []
    all_player_injury_stints = []
    all_game_splits = []

    first_year = 2021
    last_year = 2026

    # for year in range(first_year, last_year):
    #     print(f"Fetching game data for all teams for the {year}-{str(year+1)[-2:]} season...\n")
    #    all_team_game_ids = get_team_game_data(year)  # Fetch game data for all teams and save to CSV files
        
    for year in range(first_year, last_year):

        player_injuries = get_injury_data(year)  # Fetch injury data for the specified date range and save to CSV files
        all_player_injuries.append(player_injuries)  # Add the player injuries for the current year to the master list of all player injuries for each year

    for year in range(first_year, last_year):
        
        player_injury_stints = find_injured_stints(all_player_injuries[year - first_year], year)  # Process the injury data to find the date ranges that each player was injured for
        all_player_injury_stints.append(player_injury_stints) 
    
    for year in range(first_year, last_year): 

        game_splits = find_game_splits(all_player_injury_stints[year - first_year], year)
        all_game_splits.append(game_splits)

    print(f"len of all_player_injury_stints: {len(all_player_injury_stints)}\n")
    print(f"len of all_game_splits: {len(all_game_splits)}\n")
    print(f"len of all_player_injuries: {len(all_player_injuries)}\n")
    print(f"len of all_player_injury_stints[0]: {len(all_player_injury_stints[0])}\n")
    print(f"len of all_game_splits[0]: {len(all_game_splits[0])}\n")
    print(f"all_player_injury_stints[0]: {len(all_player_injury_stints[0])}\n")
    print(f"len of all_player_injury_stints[2]: {len(all_player_injury_stints[2])}\n")
    print(f"len of all_game_splits[2]: {len(all_game_splits[2])}\n")
    print(f"all_player_injury_stints[2]: {len(all_player_injury_stints[2])}\n")
    # return

    for year_index, year_game_splits in enumerate(all_game_splits):
        for player, splits in year_game_splits.items():
            for stint_index, split in enumerate(splits):
                abbr_team = split["team_abbr"]
                first_day_injured = split["first_day"]
                last_day_injured = split["last_day"]
                injury_description = split["reason"]

                game_splits_df = pd.DataFrame({
                    "Pre Injury": split["pre_injury"],
                    "During Injury": split["during_injury"],
                    "Post Injury": split["post_injury"]
                })
                player_name = player.replace(" ", "")
                first_injury_date = first_day_injured.replace("/", "-")
                last_injury_date = last_day_injured.replace("/", "-")

                game_splits_df = game_splits_df.transpose()
                num_cols = len(game_splits_df.columns)
                injury_info_row = [f"{first_day_injured} to {last_day_injured}", injury_description] + [""] * (num_cols - 2)
                game_splits_df.loc["Injury Info"] = injury_info_row

                game_splits_df.to_csv(
                    f"completed_game_splits/{player_name}_{abbr_team}_{first_injury_date}-to-{last_injury_date}_game_splits_{stint_index}.csv",
                    index=True,
                )

 
if __name__ == "__main__":
    main()
