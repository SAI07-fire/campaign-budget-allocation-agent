
import sqlite3

databases = [
    "ads.sqlite",
    "delivery_report.sqlite",
    "outcome_reports.sqlite",
    "secondary_reports.sqlite",
    "case_scopes.sqlite",
    "ad_limits.sqlite",
    "ab_tests.sqlite",
    "video_segment_metrics.sqlite"
]

for database in databases:

    print("\n" + "=" * 50)
    print("DATABASE:", database)
    print("=" * 50)

    connection = sqlite3.connect("dataset/" + database)
    cursor = connection.cursor()

    cursor.execute("""
        SELECT name
        FROM sqlite_master
        WHERE type='table'
    """)

    tables = cursor.fetchall()

    for table in tables:

        table_name = table[0]

        print("\nTABLE:", table_name)

        query = f'SELECT * FROM "{table_name}" LIMIT 3'

        cursor.execute(query)

        rows = cursor.fetchall()

        for row in rows:
            print(row)

    connection.close()

print("\nRecord inspection completed!")
