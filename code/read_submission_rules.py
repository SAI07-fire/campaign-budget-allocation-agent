
from pathlib import Path

files = [
    "problem_statement.md",
    "AGENTS.md",
    "agent_trace_instructions.md"
]

for filename in files:
    path = Path(filename)

    print("\n" + "=" * 65)
    print("FILE:", filename)
    print("=" * 65)

    if path.exists():
        print(path.read_text(encoding="utf-8"))
    else:
        print("FILE NOT FOUND")

