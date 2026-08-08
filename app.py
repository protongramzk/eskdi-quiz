import sqlite3
import json
import csv
import os
import glob
from bottle import Bottle, request, response, run

app = Bottle()
DATABASE = 'kuis_system.db'

def get_db():
    conn = sqlite3.connect(DATABASE, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.row_factory = sqlite3.Row
    return conn

# --- INIT DATABASE & AUTO LOAD DATA ---
def init_system():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS config (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            nama TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS soal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paket_nama TEXT NOT NULL,
            pertanyaan TEXT NOT NULL,
            pilihan_a TEXT NOT NULL,
            pilihan_b TEXT NOT NULL,
            pilihan_c TEXT NOT NULL,
            pilihan_d TEXT NOT NULL,
            kunci_jawaban TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS jawaban (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            soal_id INTEGER NOT NULL,
            pilihan TEXT NOT NULL,
            is_correct INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(username, soal_id) ON CONFLICT REPLACE
        )
    ''')

    # Auto Read CSV
    if os.path.exists('database.csv'):
        with open('database.csv', mode='r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if 'username' in row and 'nama' in row:
                    cursor.execute(
                        "INSERT OR IGNORE INTO users (username, nama) VALUES (?, ?)",
                        (row['username'].strip(), row['nama'].strip())
                    )

    # Auto Read JSON Soal
    os.makedirs('soal', exist_ok=True)
    json_files = glob.glob('soal/*.json')

    for file_path in json_files:
        paket_name = os.path.basename(file_path)
        with open(file_path, 'r', encoding='utf-8') as f:
            try:
                data_soal = json.load(f)
                for item in data_soal:
                    cursor.execute('''
                        SELECT id FROM soal WHERE paket_nama = ? AND pertanyaan = ?
                    ''', (paket_name, item['pertanyaan']))
                    if not cursor.fetchone():
                        cursor.execute('''
                            INSERT INTO soal (paket_nama, pertanyaan, pilihan_a, pilihan_b, pilihan_c, pilihan_d, kunci_jawaban)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        ''', (
                            paket_name,
                            item['pertanyaan'],
                            item['pilihan']['A'],
                            item['pilihan']['B'],
                            item['pilihan']['C'],
                            item['pilihan']['D'],
                            item['kunci'].upper()
                        ))
            except Exception as e:
                print(f"Error reading {file_path}: {e}")

    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    if not cursor.fetchone() and json_files:
        default_paket = os.path.basename(json_files[0])
        cursor.execute("INSERT INTO config (key, value) VALUES ('active_paket', ?)", (default_paket,))

    conn.commit()
    conn.close()


# ==========================================
# API ENDPOINTS
# ==========================================

@app.post('/api/login')
def login():
    data = request.json or {}
    username = data.get('username', '').strip()
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT username, nama FROM users WHERE username = ?", (username,))
    user = cursor.fetchone()
    conn.close()

    if user:
        return {"status": "success", "user": dict(user)}
    
    response.status = 401
    return {"status": "error", "message": "Username tidak terdaftar di database.csv!"}


@app.get('/api/soal-aktif')
def get_soal_aktif():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    row = cursor.fetchone()
    if not row:
        conn.close()
        return {"status": "error", "message": "Belum ada paket soal yang diaktifkan!"}

    active_paket = row['value']
    cursor.execute('''
        SELECT id, pertanyaan, pilihan_a, pilihan_b, pilihan_c, pilihan_d 
        FROM soal WHERE paket_nama = ?
    ''', (active_paket,))
    rows = cursor.fetchall()
    conn.close()

    list_soal = []
    for r in rows:
        list_soal.append({
            "id": r['id'],
            "pertanyaan": r['pertanyaan'],
            "pilihan": {
                "A": r['pilihan_a'],
                "B": r['pilihan_b'],
                "C": r['pilihan_c'],
                "D": r['pilihan_d']
            }
        })
    
    return {"status": "success", "paket": active_paket, "data": list_soal}


@app.post('/api/submit-all')
def submit_semua_jawaban():
    data = request.json or {}
    username = data.get('username')
    jawaban_list = data.get('jawaban', [])  # Array of {soal_id, pilihan}

    if not username:
        response.status = 400
        return {"status": "error", "message": "User tidak valid!"}

    conn = get_db()
    cursor = conn.cursor()

    for item in jawaban_list:
        soal_id = item.get('soal_id')
        pilihan = item.get('pilihan', '').upper()

        cursor.execute("SELECT kunci_jawaban FROM soal WHERE id = ?", (soal_id,))
        soal = cursor.fetchone()
        if soal:
            is_correct = 1 if soal['kunci_jawaban'] == pilihan else 0
            cursor.execute('''
                INSERT INTO jawaban (username, soal_id, pilihan, is_correct)
                VALUES (?, ?, ?, ?)
            ''', (username, soal_id, pilihan, is_correct))

    conn.commit()
    conn.close()
    return {"status": "success", "message": "Semua jawaban berhasil dikirim!"}


@app.get('/api/admin/rekap')
def get_rekap_live():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    row_paket = cursor.fetchone()
    active_paket = row_paket['value'] if row_paket else ""

    cursor.execute('''
        SELECT 
            u.username,
            u.nama,
            COUNT(CASE WHEN j.is_correct = 1 THEN 1 END) AS total_benar,
            COUNT(j.id) AS total_dijawab,
            (COUNT(CASE WHEN j.is_correct = 1 THEN 1 END) * 10) AS skor
        FROM users u
        LEFT JOIN jawaban j ON u.username = j.username
        GROUP BY u.username
        ORDER BY skor DESC, u.nama ASC
    ''')
    rows = cursor.fetchall()

    cursor.execute("SELECT DISTINCT paket_nama FROM soal")
    semua_paket = [r['paket_nama'] for r in cursor.fetchall()]

    conn.close()

    return {
        "status": "success",
        "active_paket": active_paket,
        "daftar_paket": semua_paket,
        "rekap": [dict(r) for r in rows]
    }


@app.post('/api/admin/set-paket')
def set_paket_aktif():
    data = request.json or {}
    paket_baru = data.get('paket_nama')

    if not paket_baru:
        response.status = 400
        return {"status": "error", "message": "Nama paket wajib diisi!"}

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES ('active_paket', ?)", (paket_baru,))
    cursor.execute("DELETE FROM jawaban")

    conn.commit()
    conn.close()
    return {"status": "success", "message": f"Paket diubah ke {paket_baru}. Rekap jawaban di-reset!"}


# ==========================================
# FRONTEND PAGES (HTML + JS)
# ==========================================

@app.route('/')
def user_page():
    return '''
    <!DOCTYPE html>
    <html lang="id">
    <head>
        <meta charset="UTF-8">
        <title>Kuis Online</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="preconnect" href="https://fonts.googleapis.com">
        <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
        <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
        
        <style>
            :root {
                --font-main: 'Plus Jakarta Sans', sans-serif;
                --bg-ocean: #070c18;
                --surface-card: #0f172a;
                --surface-card-hover: #1e293b;
                --primary: #38bdf8;
                --primary-container: #0c4a6e;
                --primary-hover: #0284c7;
                --text-main: #f8fafc;
                --text-muted: #94a3b8;
                --border-color: #1e293b;
                --accent-blue: #0284c7;
                --danger: #ef4444;
                --success: #10b981;
            }

            * { box-sizing: border-box; margin: 0; padding: 0; }
            body {
                font-family: var(--font-main);
                background-color: var(--bg-ocean);
                color: var(--text-main);
                min-height: 100vh;
                display: flex;
                flex-direction: column;
                align-items: center;
                padding: 16px;
            }

            .container {
                width: 100%;
                max-width: 580px;
                display: flex;
                flex-direction: column;
                gap: 16px;
            }

            /* One UI Large Header Concept */
            .oneui-header {
                padding: 32px 12px 16px 12px;
                text-align: center;
            }
            .oneui-header h1 {
                font-size: 2rem;
                font-weight: 800;
                letter-spacing: -0.025em;
                background: linear-gradient(135deg, #38bdf8 0%, #0284c7 100%);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
            }
            .oneui-header p {
                font-size: 0.9rem;
                color: var(--text-muted);
                margin-top: 6px;
                font-weight: 500;
            }

            .card {
                background: var(--surface-card);
                border: 1px solid var(--border-color);
                border-radius: 24px;
                padding: 24px;
                box-shadow: 0 10px 30px -10px rgba(0, 0, 0, 0.5);
                backdrop-filter: blur(8px);
            }

            .badge {
                display: inline-block;
                background: var(--primary-container);
                color: var(--primary);
                font-size: 0.75rem;
                font-weight: 700;
                padding: 6px 14px;
                border-radius: 9999px;
                margin-bottom: 12px;
                letter-spacing: 0.05em;
                text-transform: uppercase;
            }

            input[type="text"] {
                width: 100%;
                background: var(--bg-ocean);
                border: 1.5px solid var(--border-color);
                color: var(--text-main);
                padding: 16px 20px;
                border-radius: 16px;
                font-size: 1rem;
                font-family: var(--font-main);
                margin-top: 8px;
                transition: all 0.2s ease;
                outline: none;
            }
            input[type="text"]:focus {
                border-color: var(--primary);
                box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.2);
            }

            .btn {
                font-family: var(--font-main);
                font-weight: 700;
                font-size: 0.95rem;
                border: none;
                padding: 16px 24px;
                border-radius: 9999px;
                cursor: pointer;
                transition: all 0.2s ease;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                width: 100%;
            }
            .btn-primary {
                background: var(--primary);
                color: #031527;
            }
            .btn-primary:hover {
                background: #7dd3fc;
                transform: translateY(-2px);
            }
            .btn-danger {
                background: var(--danger);
                color: white;
            }

            /* Radio List Option Tile */
            .pilihan-container {
                display: flex;
                flex-direction: column;
                gap: 10px;
                margin-top: 14px;
            }

            .pilihan-tile {
                background: var(--bg-ocean);
                border: 1.5px solid var(--border-color);
                border-radius: 16px;
                padding: 14px 18px;
                color: var(--text-main);
                font-size: 0.95rem;
                font-weight: 500;
                cursor: pointer;
                transition: all 0.2s ease;
                display: flex;
                align-items: center;
                gap: 12px;
                text-align: left;
            }
            .pilihan-tile:hover {
                border-color: var(--primary-hover);
                background: var(--surface-card-hover);
            }
            .pilihan-tile.active {
                background: var(--primary-container);
                border-color: var(--primary);
                color: var(--primary);
                font-weight: 700;
            }

            .option-key {
                width: 28px;
                height: 28px;
                border-radius: 50%;
                background: var(--surface-card-hover);
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 0.85rem;
                font-weight: 700;
                flex-shrink: 0;
            }
            .pilihan-tile.active .option-key {
                background: var(--primary);
                color: #031527;
            }

            /* Completed Card */
            .completed-box {
                text-align: center;
                padding: 40px 20px;
            }
            .completed-icon {
                width: 72px;
                height: 72px;
                background: var(--primary-container);
                color: var(--primary);
                border-radius: 50%;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 2rem;
                margin: 0 auto 20px auto;
            }
        </style>
    </head>
    <body>

        <div class="container">
            <!-- Header One UI Area -->
            <div class="oneui-header">
                <h1>Kuis Interaktif</h1>
                <p id="header-subtitle">Silakan login untuk memulai sesi jawaban</p>
            </div>

            <!-- Login Box -->
            <div id="login-box" class="card">
                <span class="badge">Sesi Peserta</span>
                <h2 style="font-size:1.3rem; margin-bottom:8px;">Masuk ke Kuis</h2>
                <p style="color:var(--text-muted); font-size:0.88rem; margin-bottom:16px;">Masukkan username yang sudah terdaftar di sistem CSV.</p>
                
                <input type="text" id="username-input" placeholder="Masukkan username..." autocomplete="off">
                <p id="login-err" style="color:var(--danger); font-size:0.85rem; margin-top:8px;"></p>
                
                <button class="btn btn-primary" onclick="login()" style="margin-top:20px;">
                    Mulai Kerjakan Soal
                </button>
            </div>

            <!-- Quiz Box -->
            <div id="kuis-box" class="card" style="display:none;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                    <div>
                        <span class="badge" id="paket-display">Paket Kuis</span>
                        <h2 id="user-display" style="font-size:1.2rem;"></h2>
                    </div>
                    <button class="btn btn-danger" onclick="logout()" style="width:auto; padding:8px 16px; font-size:0.8rem;">Logout</button>
                </div>
                <hr style="border:0; border-top:1px solid var(--border-color); margin-bottom:20px;">
                
                <div id="soal-container"></div>

                <button class="btn btn-primary" id="btn-submit-all" onclick="selesaikanKuis()" style="margin-top:28px;">
                    Selesaikan & Kirim Soal
                </button>
            </div>

            <!-- Completed Screen -->
            <div id="completed-box" class="card completed-box" style="display:none;">
                <div class="completed-icon">✓</div>
                <h2 style="font-size:1.5rem; margin-bottom:8px;">Kuis Telah Selesai!</h2>
                <p style="color:var(--text-muted); margin-bottom:24px;">Jawaban kamu sudah berhasil tersimpan di server. Terima kasih telah berpartisipasi.</p>
                <button class="btn btn-primary" onclick="logout()">Keluar dari Halaman</button>
            </div>
        </div>

        <script>
            let currentUser = JSON.parse(localStorage.getItem('quiz_user'));
            let selectedAnswers = {}; // { soal_id: 'A' }

            function checkAuth() {
                if(currentUser) {
                    document.getElementById('login-box').style.display = 'none';
                    document.getElementById('completed-box').style.display = 'none';
                    document.getElementById('kuis-box').style.display = 'block';
                    document.getElementById('user-display').innerText = currentUser.nama;
                    document.getElementById('header-subtitle').innerText = "Selamat mengerjakan, " + currentUser.nama;
                    loadSoal();
                } else {
                    document.getElementById('login-box').style.display = 'block';
                    document.getElementById('kuis-box').style.display = 'none';
                    document.getElementById('completed-box').style.display = 'none';
                    document.getElementById('header-subtitle').innerText = "Silakan login untuk memulai sesi jawaban";
                }
            }

            async function login() {
                const username = document.getElementById('username-input').value;
                const res = await fetch('/api/login', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({username})
                });
                const data = await res.json();
                if(res.ok) {
                    localStorage.setItem('quiz_user', JSON.stringify(data.user));
                    currentUser = data.user;
                    checkAuth();
                } else {
                    document.getElementById('login-err').innerText = data.message;
                }
            }

            function logout() {
                localStorage.removeItem('quiz_user');
                currentUser = null;
                selectedAnswers = {};
                checkAuth();
            }

            async function loadSoal() {
                const res = await fetch('/api/soal-aktif');
                const data = await res.json();
                const container = document.getElementById('soal-container');
                container.innerHTML = '';
                
                if(!data.data || data.data.length === 0) {
                    container.innerHTML = '<p style="color:var(--text-muted); text-align:center;">Belum ada soal untuk kuis ini.</p>';
                    document.getElementById('btn-submit-all').style.display = 'none';
                    return;
                }

                document.getElementById('paket-display').innerText = data.paket;
                document.getElementById('btn-submit-all').style.display = 'flex';

                data.data.forEach((s, idx) => {
                    let html = `
                        <div style="margin-bottom:28px;">
                            <p style="font-weight:600; font-size:1.05rem; margin-bottom:12px; line-height:1.5;">
                                <span style="color:var(--primary);">${idx+1}.</span> ${s.pertanyaan}
                            </p>
                            <div class="pilihan-container">`;
                            
                    for(let opt in s.pilihan) {
                        html += `
                            <div class="pilihan-tile" id="tile-${s.id}-${opt}" onclick="pilihJawaban(${s.id}, '${opt}')">
                                <div class="option-key">${opt}</div>
                                <div>${s.pilihan[opt]}</div>
                            </div>`;
                    }
                    html += `</div></div>`;
                    container.innerHTML += html;
                });
            }

            function pilihJawaban(soalId, opt) {
                selectedAnswers[soalId] = opt;
                
                // Unset class active di pilihan lain untuk soal ini
                const tiles = document.querySelectorAll(`[id^="tile-${soalId}-"]`);
                tiles.forEach(t => t.classList.remove('active'));

                // Set class active di pilihan terpilih
                const activeTile = document.getElementById(`tile-${soalId}-${opt}`);
                if(activeTile) activeTile.classList.add('active');
            }

            async function selesaikanKuis() {
                if(Object.keys(selectedAnswers).length === 0) {
                    if(!confirm("Kamu belum memilih jawaban apapun. Yakin mau keluar?")) return;
                }

                let payloadJawaban = [];
                for(let soalId in selectedAnswers) {
                    payloadJawaban.push({
                        soal_id: parseInt(soalId),
                        pilihan: selectedAnswers[soalId]
                    });
                }

                const res = await fetch('/api/submit-all', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        username: currentUser.username,
                        jawaban: payloadJawaban
                    })
                });

                if(res.ok) {
                    document.getElementById('kuis-box').style.display = 'none';
                    document.getElementById('completed-box').style.display = 'block';
                    document.getElementById('header-subtitle').innerText = "Sesi Kuis Berhasil Diselesaikan";
                }
            }

            checkAuth();
        </script>
    </body>
    </html>
    '''

@app.route('/admin')
def admin_page():
    return '''
    <!DOCTYPE html>
    <html lang="id">
    <head>
        <meta charset="UTF-8">
        <title>Admin Dashboard - Kuis Live</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="preconnect" href="https://fonts.googleapis.com">
        <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
        <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
        
        <style>
            :root {
                --font-main: 'Plus Jakarta Sans', sans-serif;
                --bg-ocean: #070c18;
                --surface-card: #0f172a;
                --primary: #38bdf8;
                --primary-container: #0c4a6e;
                --text-main: #f8fafc;
                --text-muted: #94a3b8;
                --border-color: #1e293b;
                --danger: #ef4444;
            }

            * { box-sizing: border-box; margin: 0; padding: 0; }
            body {
                font-family: var(--font-main);
                background-color: var(--bg-ocean);
                color: var(--text-main);
                min-height: 100vh;
                padding: 24px;
                display: flex;
                justify-content: center;
            }

            .container { width: 100%; max-width: 800px; display: flex; flex-direction: column; gap: 20px; }

            .card {
                background: var(--surface-card);
                border: 1px solid var(--border-color);
                border-radius: 24px;
                padding: 24px;
            }

            select, button {
                font-family: var(--font-main);
                padding: 12px 18px;
                border-radius: 14px;
                border: 1px solid var(--border-color);
                outline: none;
            }
            select { background: var(--bg-ocean); color: var(--text-main); width: 60%; }
            button { background: var(--primary); color: #031527; font-weight: 700; cursor: pointer; border: none; }

            table { width: 100%; border-collapse: collapse; margin-top: 16px; }
            th, td { padding: 14px; text-align: left; border-bottom: 1px solid var(--border-color); font-size: 0.9rem; }
            th { background: #182238; color: var(--primary); font-weight: 700; }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="card">
                <h2 style="font-size:1.4rem; margin-bottom:12px;">Admin Control Panel</h2>
                <div style="display:flex; gap:10px; align-items:center;">
                    <select id="select-paket"></select>
                    <button onclick="gantiPaket()">Ganti & Reset</button>
                </div>
            </div>

            <div class="card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <h3 style="font-size:1.2rem;">Live Leaderboard</h3>
                    <span style="color:#34d399; font-size:0.8rem; font-weight:600;">● Auto Refresh</span>
                </div>
                <table>
                    <thead>
                        <tr>
                            <th>Username</th>
                            <th>Nama</th>
                            <th>Dijawab</th>
                            <th>Benar</th>
                            <th>Skor</th>
                        </tr>
                    </thead>
                    <tbody id="tb-rekap"></tbody>
                </table>
            </div>
        </div>

        <script>
            async function fetchRekap() {
                const res = await fetch('/api/admin/rekap');
                const data = await res.json();
                
                const select = document.getElementById('select-paket');
                if(select.children.length === 0) {
                    data.daftar_paket.forEach(p => {
                        let opt = document.createElement('option');
                        opt.value = p;
                        opt.innerText = p;
                        if(p === data.active_paket) opt.selected = true;
                        select.appendChild(opt);
                    });
                }

                const tbody = document.getElementById('tb-rekap');
                tbody.innerHTML = '';
                data.rekap.forEach(r => {
                    tbody.innerHTML += `
                        <tr>
                            <td>${r.username}</td>
                            <td>${r.nama}</td>
                            <td>${r.total_dijawab}</td>
                            <td>${r.total_benar}</td>
                            <td><b style="color:var(--primary);">${r.skor}</b></td>
                        </tr>
                    `;
                });
            }

            async function gantiPaket() {
                const paket = document.getElementById('select-paket').value;
                if(!confirm("Mengganti paket akan mereset rekap kuis. Lanjutkan?")) return;

                const res = await fetch('/api/admin/set-paket', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({paket_nama: paket})
                });
                const data = await res.json();
                alert(data.message);
                fetchRekap();
            }

            fetchRekap();
            setInterval(fetchRekap, 2000);
        </script>
    </body>
    </html>
    '''

if __name__ == '__main__':
    init_system()
    print("🚀 Server Kuis Material You (Deep Ocean) Berjalan di http://0.0.0.0:5000")
    run(app, host='0.0.0.0', port=5000)
