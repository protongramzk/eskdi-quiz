import sqlite3
import json
import csv
import os
import glob

DATABASE = 'kuis_system.db'

def get_db():
    conn = sqlite3.connect(DATABASE, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.row_factory = sqlite3.Row
    return conn

def init_system():
    conn = get_db()
    cursor = conn.cursor()

    # Create config table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS config (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    # Create users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            nama TEXT NOT NULL
        )
    ''')

    # Create paket_soal table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS paket_soal (
            filename TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL
        )
    ''')

    # Create soal table (storing JSON objects to support single/multiple type, points, options, and kunci)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS soal (
            id TEXT PRIMARY KEY,
            paket_filename TEXT NOT NULL,
            type TEXT NOT NULL,
            points REAL NOT NULL,
            question TEXT NOT NULL,
            image TEXT,
            options TEXT NOT NULL,         -- JSON String key-value
            kunci TEXT NOT NULL,           -- JSON String list of correct options
            FOREIGN KEY(paket_filename) REFERENCES paket_soal(filename) ON DELETE CASCADE
        )
    ''')

    # Create raport_sesi table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS raport_sesi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            paket_filename TEXT NOT NULL,
            total_soal INTEGER NOT NULL,
            total_benar INTEGER NOT NULL,
            total_salah INTEGER NOT NULL,
            total_skor REAL NOT NULL,           -- Total poin yang diraih di sesi ini
            skor_maksimal REAL NOT NULL,        -- Total poin maksimal yang bisa didapat
            nilai_akhir REAL NOT NULL,          -- Nilai konversi (0 - 100)
            status_kelulusan TEXT NOT NULL,      -- 'LULUS' / 'TIDAK LULUS' (berdasarkan KKM)
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(username) REFERENCES users(username),
            FOREIGN KEY(paket_filename) REFERENCES paket_soal(filename)
        )
    ''')

    # Create raport_detail table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS raport_detail (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sesi_id INTEGER NOT NULL,
            soal_id TEXT NOT NULL,
            jawaban_user TEXT NOT NULL,         -- Di-store JSON String: ["A"] atau ["B", "C"]
            kunci_jawaban TEXT NOT NULL,        -- Di-store JSON String: ["A"] atau ["B", "C"]
            is_correct INTEGER NOT NULL,        -- 1 (Benar) atau 0 (Salah)
            poin_diraih REAL NOT NULL,          -- Poin yang didapat di soal ini
            FOREIGN KEY(sesi_id) REFERENCES raport_sesi(id) ON DELETE CASCADE
        )
    ''')

    # Create user_stats table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_stats (
            username TEXT PRIMARY KEY,
            total_kuis_diikuti INTEGER DEFAULT 0,
            total_skor_akumulasi REAL DEFAULT 0,
            rata_rata_nilai REAL DEFAULT 0,
            peringkat_global INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(username) REFERENCES users(username)
        )
    ''')

    # Auto Read CSV users
    if os.path.exists('database.csv'):
        with open('database.csv', mode='r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if 'username' in row and 'nama' in row:
                    cursor.execute(
                        "INSERT OR IGNORE INTO users (username, nama) VALUES (?, ?)",
                        (row['username'].strip(), row['nama'].strip())
                    )

    # Auto Read JSON Soal (New Schema)
    os.makedirs('soal', exist_ok=True)
    json_files = glob.glob('soal/*.json')

    for file_path in json_files:
        paket_filename = os.path.basename(file_path)
        with open(file_path, 'r', encoding='utf-8') as f:
            try:
                data = json.load(f)
                title = data.get('title', paket_filename)
                description = data.get('description', '')
                questions = data.get('questions', [])

                # Save or update paket_soal
                cursor.execute('''
                    INSERT OR REPLACE INTO paket_soal (filename, title, description)
                    VALUES (?, ?, ?)
                ''', (paket_filename, title, description))

                # Save or update questions
                for q in questions:
                    q_id = str(q.get('id'))
                    q_type = q.get('type', 'single')
                    points = float(q.get('points', 10))
                    question_text = q.get('question', '')
                    image = q.get('image', None)
                    options = json.dumps(q.get('options', {}))
                    kunci = json.dumps(q.get('kunci', []))

                    cursor.execute('''
                        INSERT OR REPLACE INTO soal (id, paket_filename, type, points, question, image, options, kunci)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (q_id, paket_filename, q_type, points, question_text, image, options, kunci))

            except Exception as e:
                print(f"Error reading {file_path}: {e}")

    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    if not cursor.fetchone() and json_files:
        default_paket = os.path.basename(json_files[0])
        cursor.execute("INSERT INTO config (key, value) VALUES ('active_paket', ?)", (default_paket,))

    conn.commit()
    conn.close()

    # Re-calculate global leaderboard and ranks
    recalculate_all_stats()

def recalculate_all_stats():
    """Recalculate ranks and user_stats table."""
    conn = get_db()
    cursor = conn.cursor()

    # Fetch all users
    cursor.execute("SELECT username FROM users")
    all_users = [r['username'] for r in cursor.fetchall()]

    for user in all_users:
        cursor.execute('''
            SELECT COUNT(id) as cnt, SUM(nilai_akhir) as total_val
            FROM raport_sesi WHERE username = ?
        ''', (user,))
        res = cursor.fetchone()
        count = res['cnt'] or 0
        total_val = res['total_val'] or 0.0
        avg_val = total_val / count if count > 0 else 0.0

        cursor.execute('''
            INSERT INTO user_stats (username, total_kuis_diikuti, total_skor_akumulasi, rata_rata_nilai, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(username) DO UPDATE SET
                total_kuis_diikuti = excluded.total_kuis_diikuti,
                total_skor_akumulasi = excluded.total_skor_akumulasi,
                rata_rata_nilai = excluded.rata_rata_nilai,
                updated_at = CURRENT_TIMESTAMP
        ''', (user, count, total_val, avg_val))

    # Calculate global ranking based on average score (rata_rata_nilai DESC, total_kuis_diikuti DESC, username ASC)
    cursor.execute('''
        SELECT username FROM user_stats
        ORDER BY rata_rata_nilai DESC, total_kuis_diikuti DESC, username ASC
    ''')
    ranked_users = [r['username'] for r in cursor.fetchall()]

    for index, user in enumerate(ranked_users):
        cursor.execute('''
            UPDATE user_stats SET peringkat_global = ? WHERE username = ?
        ''', (index + 1, user))

    conn.commit()
    conn.close()
