
from pathlib import Path
import pandas as pd

# Read Target's campaign brief
print("\n========== TARGET CAMPAIGN BRIEF ==========")

brief = Path("dataset/campaign_briefs/target.md")

print(brief.read_text(encoding="utf-8"))

# Read output JSON instructions
print("\n========== OUTPUT JSON INSTRUCTIONS ==========")

output_guide = Path("dataset/output_json.md")

print(output_guide.read_text(encoding="utf-8"))

# Inspect a worked example
print("\n========== FIRST SAMPLE OUTPUT ==========")

sample = pd.read_csv("dataset/sample_output.csv")

for column in sample.columns:
    print(f"\n{column}:")
    print(sample.iloc[0][column])

print("\n========== SAMPLE OUTPUT COLUMNS ==========")
print(list(sample.columns))

print("\nRULE INSPECTION COMPLETED!")
