import nba_api
from nba_api.stats.endpoints import leaguestandings
from nba_api.stats.endpoints import teamgamelog
from nbainjuries import injury
from datetime import date, datetime, timedelta
import pandas as pd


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


def find_injured_stints(player_injuries, year):

    # Switch/dict that takes full team name (ex Philidelphia 76ers) and returns the team abbreviation (PHI) with all 30 teams
    team_abbreviations = {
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
        "Washington Wizards": "WAS"
    }

    list_of_days_injured = []

    player_injury_stints = {}  # Holds player names as keys and the date ranges they were injured as values

    for player, injury_info in player_injuries.items():
        # print(f"Player: {player}, Injury Info: {injury_info}\n")
        full_player_team = injury_info[0][3]  # Get the player's team from the first injury report (assuming it's at index 2)
        abbr_player_team = team_abbreviations.get(full_player_team, None)  # Get the team abbreviation using the full team name
        injury_description = injury_info[0][6]  # Get the injury description from the first injury report (assuming it's at index 3)
        # print(f"Processing injury stints for player {player} from team {full_player_team} ({abbr_player_team}) in year {year} with injury description: {injury_description}\n")

        # year = "2023" # DUMMY VALUE FOR NOW, AUTOMATE THIS LATER

        # get list of game dates from team csv file for the player's team
        list_of_raw_game_dates = []
        list_of_game_dates = []
        # team_game_data = None
        if abbr_player_team is not None:
            team_game_data = pd.read_csv(f"team_game_stats/{abbr_player_team}_{year}_games.csv")  # Load the team's game data from the corresponding CSV file
            list_of_raw_game_dates = team_game_data["GAME_DATE"].tolist()  # Extract the list of game dates from the team's game data
        for date in list_of_raw_game_dates:
            '''month = date[:3]  # Extract the month abbreviation from the game date
            day = date[4:6]  # Extract the day from the game date
            year = date[-4:]  # Extract the year from the game date
            # month_number = months_to_numbers.get(month, None)  # Convert the month abbreviation to a number using the months_to_numbers dictionary
            # if month_number is not None:
            formatted_date = f"{month}/{day}/{year}"  # Format the date as MM/DD/YYYY'''
            list_of_game_dates.append(date)  # Add the formatted date to the list of game dates for the player's team
        
        # print(f"List of Game Dates for {abbr_player_team} in {year}: {list_of_game_dates}\n")

        currently_injured = False
        first_day_injured = ""
        last_day_injured = ""
        for report in injury_info:
            day = report[0]  # Get the day of the injury report (assuming it's at index 0)
            injury_status = report[5] # Get the injury status from the report (assuming it's at index 5)
            days_since_last_injury = (datetime.strptime(day, "%m/%d/%Y") - datetime.strptime(last_day_injured, "%m/%d/%Y")).days if last_day_injured else None  # Calculate the number of days since the last injury report if there is a last day injured
            # If player has been injured for consecutive days, we want to find the first day they were injured and the last day they were injured, then calculate the number of days they were injured for
            # If this is first day of injury for player, start a new injury stint and set the first day injured to the current report's day.
            # If player is already injured and the current report's day is within 1 day of the last day injured, update the last day injured to the current report's day.
            # If player was previously injured but the current report's day is more than 1 day after the last day injured, calculate the number of days they were injured for and reset the injury status. Then start a new injury stint if the current report indicates the player is injured.
            
            # States:
                # 
            # Idk if this first if will ever trigger, but I don't think it matters, the other cases will hangle everything I think.
            if (injury_status == "Out") and (days_since_last_injury is None): # If player is injured for the first time, start a new injury stint and set the first day injured to the current report's day
                first_day_injured = day  # Set the first day injured to the current report's day
                last_day_injured = day  # Set the last day injured to the current report's day
                currently_injured = True
                player_injury_stints[player] = []  # Create an instance of the player in the player_injury_stints dictionary to hold their injury stints

            elif (injury_status == "Out") and (days_since_last_injury is not None) and currently_injured: # and days_since_last_injury > 1): # If player is injured 
                prev_injured_game_index = list_of_game_dates.index(last_day_injured) if last_day_injured in list_of_game_dates else None  # Find the index of the first day injured in the list of game dates for the player's team
                curr_game_index = list_of_game_dates.index(day) if day in list_of_game_dates else None  # Find the index of the last day injured in the list of game dates for the player's team
                print(f"List of Game Dates: {list_of_game_dates}\n")
                print(f"last_day_injured: {last_day_injured}, day: {day}\n")
                print(f"Previous Injured Game Index: {prev_injured_game_index}, Current Game Index: {curr_game_index}\n")
                # Assume curr_game_index should equal prev_injured_game_index if its none
                
                if curr_game_index is None or prev_injured_game_index is None: # ***********************************************************
                    if days_since_last_injury <= 1:
                        last_day_injured = day
                        continue
                    number_of_days_injured = (datetime.strptime(last_day_injured, "%m/%d/%Y") - datetime.strptime(first_day_injured, "%m/%d/%Y")).days + 1
                    list_of_days_injured.append(number_of_days_injured)
                    player_injury_stints[player].append([first_day_injured, last_day_injured, number_of_days_injured])
                    first_day_injured = day
                    last_day_injured = day
                    currently_injured = True
                    continue
                curr_game_index = prev_injured_game_index if curr_game_index is None else curr_game_index  # Use the current game index if it's not None, otherwise use the previous injured game index (which means the current report's day is not in the list of game dates for the player's team, so we will just use the previous injured game index to determine if the injury reports are consecutive or not)
                if curr_game_index - prev_injured_game_index <= 1: # If the current report is the game after the last report and the player is curently injured, update the last day injured to the current report's day without calculating the number of days injured yet since the player is still injured
                    last_day_injured = day  # Update the last day injured to the current report's day
                    continue
                else: # If player's previous injury stint was not closed out, calculate the number of days they were injured for and reset the injury status before starting a new injury stint
                    # If the player was previously injured but is now healthy, calculate the number of days they were injured for and reset the injury status
                    number_of_days_injured = (datetime.strptime(last_day_injured, "%m/%d/%Y") - datetime.strptime(first_day_injured, "%m/%d/%Y")).days + 1  # Calculate the number of days the player was injured by finding the difference between the last and first
                    list_of_days_injured.append(number_of_days_injured)
                    player_injury_stints[player].append([first_day_injured, last_day_injured, number_of_days_injured])  # Add the injury stint to the player's entry in the player_injury_stints dictionary
                    print(f"Number of Days Injured: {number_of_days_injured}\n")
                
                    # Start the new injury stint for the current injury report
                    first_day_injured = day  # Set the first day injured to the current report's day
                    last_day_injured = day  # Set the last day injured to the current report's day
                    currently_injured = True

            else:  # If player is not currently injured according to the current report, but was previously injured, calculate the number of days they were injured for and reset the injury status
                if currently_injured:
                    # If the player was previously injured but is now healthy, calculate the number of days they were injured for and reset the injury status
                    number_of_days_injured = (datetime.strptime(last_day_injured, "%m/%d/%Y") - datetime.strptime(first_day_injured, "%m/%d/%Y")).days + 1  # Calculate the number of days the player was injured by finding the difference between the last and first
                    list_of_days_injured.append(number_of_days_injured)
                    player_injury_stints[player].append([first_day_injured, last_day_injured, number_of_days_injured])  # Add the completed injury stint before resetting state
                    currently_injured = False
            
            '''elif (injury_status == "Out") and days_since_last_injury <= 1: # If player is curently injured (will probably not trigger now that the previous case handles consecutive injuries, but just in case there are any edge cases where it does trigger), update the last day injured to the current report's day without calculating the number of days injured yet since the player is still injured
                if not currently_injured:
                    first_day_injured = day  # Set the first day injured if the player is not currently injured
                    currently_injured = True
                last_day_injured = day  # Update the last day injured to the current report's day'''

        # If player has not reported as healthy by the end of the injury reports, calculate the number of days they were injured for using the last day injured in the reports
        if currently_injured:
            number_of_days_injured = (datetime.strptime(last_day_injured, "%m/%d/%Y") - datetime.strptime(first_day_injured, "%m/%d/%Y")).days + 1  # Calculate the number of days the player was injured by finding the difference between the last and first
            list_of_days_injured.append(number_of_days_injured)
            player_injury_stints[player].append([first_day_injured, last_day_injured, number_of_days_injured])  # Add the injury stint to the player's entry in the player_injury_stints dictionary
        if player in player_injury_stints and player_injury_stints[player]:
            # append team abbr and year to the player's injury stint for later reference when we compare the injury stints to the game dates for the player's team
            player_injury_stints[player].append([abbr_player_team, year, number_of_days_injured, first_day_injured, last_day_injured, injury_description])  # Add the team abbreviation and year to the player's entry in the player_injury_stints dictionary for later reference when we compare the injury stints to the game dates for the player's team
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

    game_splits = {}  # Holds player names as keys and the game splits based on their injury stints as values

    for player, injury_stints in player_injury_stints.items():
        # print(f"Player: {player}, Injury Stints: {injury_stints}\n")
        try:
            team_abbr = injury_stints[-1][0]  # Get the team abbreviation from the last element of the injury stints list for the player (which we added in the find_injured_stints function for later reference when we compare the injury stints to the game dates for the player's team)
        except:
            print(f"No team abbreviation found for player {player}. Skipping game split analysis for this player.\n")
            continue
        year = injury_stints[-1][1]  # Get the year from the last element of the injury stints list for the player (which we added in the find_injured_stints function for later reference when we compare the injury stints to the game dates for the player's team)
        team_stats_df = pd.read_csv(f"team_game_stats/{team_abbr}_{year}_games.csv")  # Load the team's game data from the corresponding CSV file using the team abbreviation and year we extracted from the player's injury stints
        game_splits[player] = []  # Create an instance of the player in the game_splits dictionary to hold their game splits based on their injury stints
        for i, stint in enumerate(injury_stints):
            if stint == injury_stints[-1]:  # Skip the last element of the injury stints list for the player since it contains the team abbreviation and year, not an actual injury stint
                continue
            first_day_injured = stint[0]
            last_day_injured = stint[1]
            game_dates = team_stats_df["GAME_DATE"].tolist()  # Get the list of game dates for the player's team from the team's game data csv file
            first_injured_game_index = game_dates.index(first_day_injured) if first_day_injured in game_dates else None  # Find the index of the first day injured in the list of game dates for the player's team
            last_injured_game_index = game_dates.index(last_day_injured) if last_day_injured in game_dates else None  # Find the index of the last day injured in the list of game dates for the player's team
            print(f"game_dates for {player}:\n{game_dates}\n")
            print(f"first_day_injured for {player}: {first_day_injured}, last_day_injured for {player}: {last_day_injured}\n")
            print(f"first_injured_game_index for {player}: {first_injured_game_index}")
            print(f"last_injured_game_index for {player}: {last_injured_game_index}")

            post_injury_games_df = team_stats_df.iloc[:last_injured_game_index] if last_injured_game_index is not None else pd.DataFrame()  # Get the games that occurred after the player's injury stint based on the index of the last day injured in the list of game dates for the player's team
            during_injury_games_df = team_stats_df.iloc[last_injured_game_index:first_injured_game_index+1] if (first_injured_game_index is not None and last_injured_game_index is not None) else pd.DataFrame()  # Get the games that occurred during the player's injury stint based on the indices of the first and last days injured in the list of game dates for the player's team
            pre_injury_games_df = team_stats_df.iloc[first_injured_game_index+1:] if first_injured_game_index is not None else pd.DataFrame()  # Get the games that occurred before the player's injury stint based on the index of the first day injured in the list of game dates for the player's team
            # print(f"post_injury_games for {player}:\n{post_injury_games_df}\n")
            # print(f"during_injury_games for {player}:\n{during_injury_games_df}\n")
            # print(f"pre_injury_games for {player}:\n{type(pre_injury_games_df)}\n")

            # This dictionary will hold the average of each team stat for the games that occurred before, during, and after the player's injury stint for later comparison
            if pre_injury_games_df.empty or during_injury_games_df.empty or post_injury_games_df.empty:
                continue  # If all three DataFrames are empty, skip the rest of the loop and move on to the next injury stint since there are no games to analyze for this injury stint
            players_team_game_splits_avgs = {
                "post_injury": get_team_stat_avgs(post_injury_games_df),
                "during_injury": get_team_stat_avgs(during_injury_games_df),
                "pre_injury": get_team_stat_avgs(pre_injury_games_df)
            }
            game_splits[player].append(players_team_game_splits_avgs)  # Add the player's team game splits averages to the player's entry in the game_splits dictionary
            
            # print(f"Player: {player}, First Day Injured: {first_day_injured}, Last Day Injured: {last_day_injured}, Team: {team_abbr}, Year: {year}\n")
            # Find the games that fall within the injury stint date range for the player's team using the game dates we extracted from the team's game data csv file earlier
    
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
        year_player_injury_stints = all_player_injury_stints[year_index]
        for player, splits in year_game_splits.items():
            if player not in year_player_injury_stints or not year_player_injury_stints[player]:
                continue

            abbr_team = year_player_injury_stints[player][-1][0]  # Get the team abbreviation for the player from their injury stints data
            year = year_player_injury_stints[player][-1][1]
            injury_description = year_player_injury_stints[player][-1][5]  # Get the injury description
            for stint_index, split in enumerate(splits):
                first_day_injured = year_player_injury_stints[player][stint_index][0]
                last_day_injured = year_player_injury_stints[player][stint_index][1]
                # print(f"Player: {player}, time out: {first_day_injured} to {last_day_injured}\n")
                # print(f"Pre Injury: {split['post_injury']}\n")
                # print(f"During Injury: {split['during_injury']}\n")
                # print(f"Post Injury: {split['pre_injury']}\n")

                # Create a DataFrame to hold the game splits averages for easier comparison
                game_splits_df = pd.DataFrame({
                    "Pre Injury": split["pre_injury"],
                    "During Injury": split["during_injury"],
                    "Post Injury": split["post_injury"]
                })
                player_name = player.replace(" ", "")  # Replace spaces in the player's name with underscores for the filename
                first_injury_date = first_day_injured.replace("/", "-")  # Replace slashes in the injury date with dashes for the filename
                last_injury_date = last_day_injured.replace("/", "-")  # Replace slashes in the injury date with dashes for the filename

                game_splits_df = game_splits_df.transpose()  # Transpose the DataFrame to have the splits as rows and the stats as columns for easier comparison
                # Add row that has the injury time period and injury description for reference when analyzing the game splits averages, in a row at the bottom of the DataFrame
                num_cols = len(game_splits_df.columns)
                injury_info_row = [f"{first_day_injured} to {last_day_injured}", injury_description] + [""] * (num_cols - 2)
                game_splits_df.loc["Injury Info"] = injury_info_row

                game_splits_df.to_csv(f"completed_game_splits/{player_name}_{abbr_team}_{first_injury_date}-to-{last_injury_date}_game_splits_{stint_index}.csv", index=True)  # Export the game splits averages to a CSV file for later analysis

                # print(game_splits_df)
        

 
if __name__ == "__main__":
    main()
