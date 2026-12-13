
import pandas as pd
import sqlite3
import os
import glob

# 1. Load the first marketing request
requests = pd.read_csv("dataset/marketing_requests.csv")
request = requests.iloc[0]

case_id = request["case_id"]
campaign_id = request["campaign_id"]

print("\n========== REQUEST ==========")
print(request.to_string())

# 2. Connect to the databases
def load_table(database, table):
    connection = sqlite3.connect("dataset/" + database)
    data = pd.read_sql_query(
        f'SELECT * FROM "{table}"',
        connection
    )
    connection.close()
    return data

scopes = load_table("case_scopes.sqlite", "case_scopes")
ads = load_table("ads.sqlite", "ads")
deliveries = load_table("delivery_report.sqlite", "delivery_report")
outcomes = load_table("outcome_reports.sqlite", "outcome_reports")
secondary = load_table("secondary_reports.sqlite", "secondary_reports")
limits = load_table("ad_limits.sqlite", "ad_limits")

# 3. Find scopes belonging to this request
case_scopes = scopes[scopes["case_id"] == case_id]
print("\n========== MATCHING SCOPES ==========")
print(case_scopes.to_string(index=False))

# 4. Find advertisements belonging to this campaign
campaign_ads = ads[ads["campaign_id"] == campaign_id]
print("\n========== CAMPAIGN ADS ==========")
print(campaign_ads.to_string(index=False))

# 5. Find deliveries for those ads and scopes
scope_ids = case_scopes["scope_id"].tolist()
ad_ids = campaign_ads["ad_id"].tolist()

case_deliveries = deliveries[
    deliveries["scope_id"].isin(scope_ids)
    & deliveries["ad_id"].isin(ad_ids)
]

print("\n========== MATCHING DELIVERIES ==========")
print("Number of deliveries:", len(case_deliveries))
print(case_deliveries.head(10).to_string(index=False))

# 6. Find outcome and secondary evidence
delivery_ids = case_deliveries["delivery_id"].tolist()

case_outcomes = outcomes[
    outcomes["delivery_id"].isin(delivery_ids)
]

case_secondary = secondary[
    secondary["delivery_id"].isin(delivery_ids)
]

print("\n========== OUTCOME REPORTS ==========")
print(case_outcomes.head(10).to_string(index=False))

print("\n========== SECONDARY REPORTS ==========")
print(case_secondary.head(10).to_string(index=False))

# 7. Find applicable limit records for these ads/scopes
case_limits = limits[
    limits["scope_id"].isin(scope_ids)
    & limits["ad_id"].isin(ad_ids)
]

print("\n========== AD LIMITS ==========")
print(case_limits.to_string(index=False))

# 8. Locate the campaign brief
brief_files = glob.glob("dataset/campaign_briefs/**/*", recursive=True)
matches = [
    path for path in brief_files
    if os.path.isfile(path) and campaign_id in os.path.basename(path)
]

print("\n========== CAMPAIGN BRIEF FILES ==========")
print(matches if matches else "No filename match found.")
print("\nTRACE COMPLETED!")
