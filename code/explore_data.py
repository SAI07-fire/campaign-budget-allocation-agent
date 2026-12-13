
import sqlite3
import os

# Location of our competition databases
database_folder = "dataset"

# Find database files
for filename in os.listdir(database_folder):

    if filename.endswith(".sqlite"):

        print("\n==============================")
        print("DATABASE:", filename)
        print("==============================")

        path = os.path.join(database_folder, filename)

        # Connect to database
        connection = sqlite3.connect(path)
        cursor = connection.cursor()

        # Find all tables
        cursor.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type='table'
        """)

        tables = cursor.fetchall()

        # Display table names and columns
        for table in tables:

            table_name = table[0]

            print("\nTABLE:", table_name)

            cursor.execute(
                f'PRAGMA table_info("{table_name}")'
            )

            columns = cursor.fetchall()

            for column in columns:
                print(" -", column[1])

        connection.close()

print("\nDatabase inspection completed!")
