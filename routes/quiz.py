from bottle import request, response
import json
from app_instance import app
from database import get_db, recalculate_all_stats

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

    # Get details of active package
    cursor.execute("SELECT title, description FROM paket_soal WHERE filename = ?", (active_paket,))
    paket_info = cursor.fetchone()
    title = paket_info['title'] if paket_info else active_paket
    description = paket_info['description'] if paket_info else ""

    cursor.execute('''
        SELECT id, type, points, question, image, options, kunci
        FROM soal WHERE paket_filename = ?
    ''', (active_paket,))
    rows = cursor.fetchall()
    conn.close()

    list_soal = []
    for r in rows:
        list_soal.append({
            "id": r['id'],
            "type": r['type'],
            "points": r['points'],
            "question": r['question'],
            "image": r['image'],
            "options": json.loads(r['options']),
            # Do NOT send the answer key (kunci) to the client to prevent cheating
        })

    return {
        "status": "success",
        "paket": active_paket,
        "title": title,
        "description": description,
        "data": list_soal
    }


@app.post('/api/submit-all')
def submit_semua_jawaban():
    data = request.json or {}
    username = data.get('username')
    jawaban_list = data.get('jawaban', [])  # Array of {soal_id: str, pilihan: list of str}

    if not username:
        response.status = 400
        return {"status": "error", "message": "User tidak valid!"}

    conn = get_db()
    cursor = conn.cursor()

    # Get active packet filename
    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    active_row = cursor.fetchone()
    if not active_row:
        conn.close()
        return {"status": "error", "message": "Tidak ada paket soal aktif!"}
    active_paket = active_row['value']

    # Fetch all questions in the active packet to grade
    cursor.execute("SELECT id, type, points, kunci FROM soal WHERE paket_filename = ?", (active_paket,))
    questions = {r['id']: dict(r) for r in cursor.fetchall()}

    if not questions:
        conn.close()
        return {"status": "error", "message": "Paket soal aktif kosong atau tidak ditemukan!"}

    total_soal = len(questions)
    total_benar = 0
    total_salah = 0
    total_skor = 0.0
    skor_maksimal = sum(q['points'] for q in questions.values())

    # Map user's answers by question id
    user_ans_map = {}
    for item in jawaban_list:
        q_id = str(item.get('soal_id'))
        pilihan = item.get('pilihan', [])  # Should be a list of string, e.g. ["A"] or ["B", "C"]
        if not isinstance(pilihan, list):
            pilihan = [pilihan]
        user_ans_map[q_id] = sorted([p.upper() for p in pilihan if isinstance(p, str)])

    # First, let's create a temporary structure to hold detailed question evaluation
    detail_records = []

    for q_id, q_info in questions.items():
        type_ = q_info['type']
        points = q_info['points']
        kunci_list = sorted(json.loads(q_info['kunci']))

        # If user didn't answer, defaults to empty list
        user_ans = user_ans_map.get(q_id, [])

        # Strict matching: all chosen options must exactly match the key array
        is_correct = 1 if user_ans == kunci_list else 0
        poin_diraih = points if is_correct == 1 else 0.0

        if is_correct:
            total_benar += 1
        else:
            total_salah += 1

        total_skor += poin_diraih

        detail_records.append({
            "soal_id": q_id,
            "jawaban_user": json.dumps(user_ans),
            "kunci_jawaban": json.dumps(kunci_list),
            "is_correct": is_correct,
            "poin_diraih": poin_diraih
        })

    # Calculate final grade
    nilai_akhir = (total_skor / skor_maksimal * 100.0) if skor_maksimal > 0 else 0.0
    # KKM is 75
    status_kelulusan = 'LULUS' if nilai_akhir >= 75.0 else 'TIDAK LULUS'

    # Save to raport_sesi
    cursor.execute('''
        INSERT INTO raport_sesi (username, paket_filename, total_soal, total_benar, total_salah, total_skor, skor_maksimal, nilai_akhir, status_kelulusan)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (username, active_paket, total_soal, total_benar, total_salah, total_skor, skor_maksimal, nilai_akhir, status_kelulusan))

    sesi_id = cursor.lastrowid

    # Save details to raport_detail
    for det in detail_records:
        cursor.execute('''
            INSERT INTO raport_detail (sesi_id, soal_id, jawaban_user, kunci_jawaban, is_correct, poin_diraih)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (sesi_id, det['soal_id'], det['jawaban_user'], det['kunci_jawaban'], det['is_correct'], det['poin_diraih']))

    conn.commit()
    conn.close()

    # Recalculate global stats for user
    recalculate_all_stats()

    return {
        "status": "success",
        "message": "Kuis berhasil diselesaikan!",
        "sesi_id": sesi_id
    }


@app.get('/api/user/dashboard-stats')
def get_user_dashboard_stats():
    username = request.query.get('username')
    if not username:
        response.status = 400
        return {"status": "error", "message": "Username parameter wajib ada!"}

    conn = get_db()
    cursor = conn.cursor()

    # 1. Last session summary
    cursor.execute('''
        SELECT
            rs.paket_filename,
            p.title AS judul_kuis,
            rs.nilai_akhir,
            rs.total_benar,
            rs.total_soal,
            rs.status_kelulusan,
            rs.completed_at,
            rs.id AS sesi_id
        FROM raport_sesi rs
        JOIN paket_soal p ON rs.paket_filename = p.filename
        WHERE rs.username = ?
        ORDER BY rs.completed_at DESC
        LIMIT 1
    ''', (username,))
    last_session_row = cursor.fetchone()
    last_session = dict(last_session_row) if last_session_row else None

    # 2. Global statistics
    cursor.execute('''
        SELECT
            u.nama,
            us.total_kuis_diikuti,
            us.total_skor_akumulasi,
            ROUND(us.rata_rata_nilai, 1) AS rata_rata,
            us.peringkat_global
        FROM user_stats us
        JOIN users u ON us.username = u.username
        WHERE us.username = ?
    ''', (username,))
    stats_row = cursor.fetchone()
    stats = dict(stats_row) if stats_row else {
        "nama": "",
        "total_kuis_diikuti": 0,
        "total_skor_akumulasi": 0.0,
        "rata_rata": 0.0,
        "peringkat_global": 0
    }

    # 3. Active package info
    cursor.execute("SELECT value FROM config WHERE key = 'active_paket'")
    active_row = cursor.fetchone()
    active_paket_info = None
    if active_row:
        active_filename = active_row['value']
        cursor.execute("SELECT title, description FROM paket_soal WHERE filename = ?", (active_filename,))
        p_row = cursor.fetchone()
        active_paket_info = {
            "filename": active_filename,
            "title": p_row['title'] if p_row else active_filename,
            "description": p_row['description'] if p_row else ""
        }

    # 4. Top 3 Leaderboard
    cursor.execute('''
        SELECT
            u.nama,
            us.username,
            us.total_kuis_diikuti,
            ROUND(us.rata_rata_nilai, 1) AS rata_rata,
            us.peringkat_global
        FROM user_stats us
        JOIN users u ON us.username = u.username
        ORDER BY us.rata_rata_nilai DESC, us.total_kuis_diikuti DESC, us.username ASC
        LIMIT 3
    ''')
    leaderboard = [dict(r) for r in cursor.fetchall()]

    conn.close()

    return {
        "status": "success",
        "last_session": last_session,
        "global_stats": stats,
        "active_paket": active_paket_info,
        "leaderboard": leaderboard
    }


@app.get('/api/user/raport-detail/<sesi_id:int>')
def get_raport_detail(sesi_id):
    conn = get_db()
    cursor = conn.cursor()

    # Get session details
    cursor.execute('''
        SELECT
            rs.id,
            rs.username,
            rs.paket_filename,
            p.title AS judul_kuis,
            p.description AS deskripsi_kuis,
            rs.total_soal,
            rs.total_benar,
            rs.total_salah,
            rs.total_skor,
            rs.skor_maksimal,
            rs.nilai_akhir,
            rs.status_kelulusan,
            rs.completed_at
        FROM raport_sesi rs
        JOIN paket_soal p ON rs.paket_filename = p.filename
        WHERE rs.id = ?
    ''', (sesi_id,))
    session_row = cursor.fetchone()
    if not session_row:
        conn.close()
        return {"status": "error", "message": "Raport tidak ditemukan!"}

    session_info = dict(session_row)

    # Get question level snapshot details
    cursor.execute('''
        SELECT
            rd.soal_id,
            rd.jawaban_user,
            rd.kunci_jawaban,
            rd.is_correct,
            rd.poin_diraih,
            s.question,
            s.type,
            s.options
        FROM raport_detail rd
        JOIN soal s ON rd.soal_id = s.id
        WHERE rd.sesi_id = ?
    ''', (sesi_id,))
    detail_rows = cursor.fetchall()
    conn.close()

    details = []
    for r in detail_rows:
        details.append({
            "soal_id": r['soal_id'],
            "jawaban_user": json.loads(r['jawaban_user']),
            "kunci_jawaban": json.loads(r['kunci_jawaban']),
            "is_correct": r['is_correct'],
            "poin_diraih": r['poin_diraih'],
            "question": r['question'],
            "type": r['type'],
            "options": json.loads(r['options'])
        })

    return {
        "status": "success",
        "session": session_info,
        "details": details
    }
