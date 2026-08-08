import os
from bottle import run, static_file
from app_instance import app
from database import init_system

# Import routes to register them with the bottle app
import routes.auth
import routes.quiz
import routes.admin
import routes.pages

# Serve static assets
@app.route('/static/<filename:path>')
def serve_static(filename):
    return static_file(filename, root='static')

if __name__ == '__main__':
    # Initialize DB and import questions & users
    init_system()
    print("🚀 Server Kuis Material You (Deep Ocean) Berjalan di http://0.0.0.0:5000")
    run(app, host='0.0.0.0', port=5000)
