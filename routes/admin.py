from bottle import request, response
import json
from app_instance import app
from database import get_db

@app.get('/api/admin/rekap')
def get_rekap_live():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    row_paket = cursor.fetchone()
    active_paket = row_paket['value'] if row_paket else ""

    # Live Leaderboard of all users based on active package or overall stats
    cursor.execute('''
        SELECT
            u.username,
            u.nama,
            us.total_kuis_diikuti,
            us.total_skor_akumulasi,
            ROUND(us.rata_rata_nilai, 1) AS rata_rata,
            us.peringkat_global
        FROM users u
        LEFT JOIN user_stats us ON u.username = us.username
        ORDER BY us.rata_rata_nilai DESC, us.total_kuis_diikuti DESC, u.nama ASC
    ''')
    rows = cursor.fetchall()

    cursor.execute("SELECT DISTINCT filename FROM paket_soal")
    semua_paket = [r['filename'] for r in cursor.fetchall()]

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

    conn.commit()
    conn.close()
    return {"status": "success", "message": f"Paket diubah ke {paket_baru}."}
