
import pandas as pd
from pathlib import Path

# 1. Show campaign brief files
brief_folder = Path("dataset/campaign_briefs")

print("\n========== CAMPAIGN BRIEF FILES ==========")

for file in brief_folder.rglob("*"):
    if file.is_file():
        print(file)

# 2. Check whether case_36 has a worked example
sample = pd.read_csv("dataset/sample_output.csv")

print("\n========== SAMPLE OUTPUT FOR case_36 ==========")

matching = sample[sample["case_id"] == "case_36"]

if len(matching) > 0:
    print(matching.to_string(index=False))
else:
    print("case_36 is not present in sample_output.csv")

# 3. Display the first few sample case IDs
print("\n========== SAMPLE CASE IDs ==========")
print(sample["case_id"].head(10).tolist())

print("\nREFERENCE CHECK COMPLETED!")
