import sqlite3
import json
import sys
from database import init_system, get_db

def main():
    print("Initializing system database...")
    init_system()

    conn = get_db()
    cursor = conn.cursor()

    # Verify tables exist
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [r['name'] for r in cursor.fetchall()]
    print("Created tables:", tables)

    expected_tables = ['config', 'users', 'paket_soal', 'soal', 'raport_sesi', 'raport_detail', 'user_stats']
    for t in expected_tables:
        if t not in tables:
            print(f"Error: Table {t} is missing!")
            sys.exit(1)

    print("All required tables verified successfully.")

    # Check imported active package
    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    active = cursor.fetchone()
    print("Active package filename in config:", active['value'] if active else None)

    # Check questions count
    cursor.execute("SELECT COUNT(*) as count FROM soal")
    count = cursor.fetchone()['count']
    print(f"Total questions imported: {count}")

    # Fetch sample questions
    cursor.execute("SELECT id, type, points, question, options, kunci FROM soal LIMIT 2")
    rows = cursor.fetchall()
    for row in rows:
        print(f"Question ID: {row['id']}")
        print(f"  Type: {row['type']}")
        print(f"  Points: {row['points']}")
        print(f"  Question: {row['question'][:60]}...")
        print(f"  Options: {row['options']}")
        print(f"  Kunci: {row['kunci']}")

    conn.close()
    print("Database verification completed successfully!")

if __name__ == "__main__":
    main()
