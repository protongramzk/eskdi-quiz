from bottle import request, response
from app_instance import app
from database import get_db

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
