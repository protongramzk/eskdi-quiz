from bottle import static_file
from app_instance import app

@app.route('/')
def user_page():
    return static_file('index.html', root='views')

@app.route('/admin')
def admin_page():
    return static_file('admin.html', root='views')
