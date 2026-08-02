from math import nan
import pandas as pd
import os


# Collect all csv data into a list of dictionaries
def fetch_csv_data(file_path="/Users/spencerweishaar/JAPL/nba_injury_analysis/completed_game_splits"):
    all_splits = []
    for file in sorted(os.listdir(file_path)):
        if not file.endswith(".csv"):
            print(f"Skipping non-csv file: {file}")
            continue

        split = {}
        df = pd.read_csv(os.path.join(file_path, file))
        columns = df.columns.tolist()

        for i, row in df.iterrows():
            row_label = row.iloc[0].replace(" ", "_")
            row_values = row.iloc[1:]

            if i < 3:
                # first 3 rows are the pre/during/post game splits
                split[row_label] = {}
                for j, stat in enumerate(row_values):
                    split[row_label][columns[j + 1]] = float(stat)
            elif i == 4:
                split[row_label] = {}
                for stat in row_values:
                    if pd.isna(stat):
                        continue

                    inj_stat_name = stat.split(":", 1)[0].strip().replace(" ", "_")
                    inj_stat_value = stat.split(":", 1)[1].strip()

                    try:
                        # numeric values may be ints, floats, or negatives
                        inj_stat_value = float(inj_stat_value)
                    except ValueError:
                        pass   # leave categorical values (e.g. "Mild") as strings

                    split[row_label][inj_stat_name] = inj_stat_value
            else:
                # other rows are metadata; remove nans
                split[row_label] = row_values.dropna().tolist()
        
        split["name"] = file.split("_game")[0]
        
        all_splits.append(split)

    return all_splits

# Analyze the data
def analyze_data():
    all_splits = fetch_csv_data()
    for item in all_splits[0]:
        print(f"\n{item}: {all_splits[0][item]}\n")
    
    games_missed_high_to_low = sorted(all_splits, key=lambda x: x["Injury_Stats"]["Games_missed_for_this_injury"], reverse=True)
    relative_injury_high_to_low = sorted(all_splits, key=lambda x: x["Injury_Stats"]["Normalized_Relative_Injury_Severity"], reverse=True)
    positive_plus_minus_high_to_low = sorted(all_splits, key=lambda x: x["Post_Injury"]["W"] + x["Post_Injury"]["L"] - (x["Pre_Injury"]["W"] + x["Pre_Injury"]["L"]), reverse=True)
    negative_plus_minus_high_to_low = sorted(all_splits, key=lambda x: x["Post_Injury"]["W"] + x["Post_Injury"]["L"] - (x["Pre_Injury"]["W"] + x["Pre_Injury"]["L"]), reverse=False)
    for i, split in enumerate(games_missed_high_to_low):
        if i > 20:
            break
        # print(f"{games_missed_high_to_low[i]['name']}, games missed: {games_missed_high_to_low[i]['Injury_Stats']['Games_missed_for_this_injury']}")
        # print(f"{relative_injury_high_to_low[i]['name']}, relative injury impact: {relative_injury_high_to_low[i]['Injury_Stats']['Normalized_Relative_Injury_Severity']}")
        # print(f"{positive_plus_minus_high_to_low[i]['name']}, positive plus minus: {positive_plus_minus_high_to_low[i]['Post_Injury']['W'] + positive_plus_minus_high_to_low[i]['Post_Injury']['L'] - (positive_plus_minus_high_to_low[i]['Pre_Injury']['W'] + positive_plus_minus_high_to_low[i]['Pre_Injury']['L'])}")
        print(f"{negative_plus_minus_high_to_low[i]['name']}, negative plus minus: {negative_plus_minus_high_to_low[i]['Post_Injury']['W'] + negative_plus_minus_high_to_low[i]['Post_Injury']['L'] - (negative_plus_minus_high_to_low[i]['Pre_Injury']['W'] + negative_plus_minus_high_to_low[i]['Pre_Injury']['L'])}")

def main():
    analyze_data()

if __name__ == "__main__":
    main()
