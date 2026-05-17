import sqlite3
import datetime
from flask import Flask, render_template, request, jsonify, g
import os

app = Flask(__name__)
DB_FILE = 'tracker.db'

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_FILE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        # Create tasks table
        db.execute('''
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Create sessions table
        db.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                start_time TIMESTAMP NOT NULL,
                end_time TIMESTAMP,
                tag TEXT,
                notes TEXT,
                FOREIGN KEY (task_id) REFERENCES tasks (id)
            )
        ''')
        
        # Create todos table
        db.execute('''
            CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                completed INTEGER DEFAULT 0,
                sort_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP
            )
        ''')
        
        # Migration: add sort_order column to todos if it doesn't exist
        try:
            db.execute('ALTER TABLE todos ADD COLUMN sort_order INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass # Column likely exists
        
        # Migration for existing table (simple check)
        try:
            db.execute('ALTER TABLE sessions ADD COLUMN tag TEXT')
        except sqlite3.OperationalError:
            pass # Column likely exists
        
        try:
            db.execute('ALTER TABLE sessions ADD COLUMN notes TEXT')
        except sqlite3.OperationalError:
            pass # Column likely exists

        db.commit()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/analytics')
def analytics():
    return render_template('analytics.html')

@app.route('/api/status', methods=['GET'])
def get_status():
    db = get_db()
    # Find currently running session (end_time is NULL)
    cur = db.execute('''
        SELECT s.id, s.start_time, s.tag, s.notes, t.name as task_name 
        FROM sessions s
        JOIN tasks t ON s.task_id = t.id
        WHERE s.end_time IS NULL
    ''')
    row = cur.fetchone()
    if row:
        return jsonify({
            'running': True,
            'task': row['task_name'],
            'tag': row['tag'],
            'notes': row['notes'],
            'start_time': row['start_time'],
            'session_id': row['id']
        })
    return jsonify({'running': False})

@app.route('/api/start', methods=['POST'])
def start_task():
    data = request.json
    task_name = data.get('task_name').strip()
    tag = data.get('tag', 'Other')
    if not task_name:
        return jsonify({'error': 'Task name required'}), 400
    
    db = get_db()
    
    # 1. Stop any running task
    now = datetime.datetime.now().isoformat()
    db.execute('UPDATE sessions SET end_time = ? WHERE end_time IS NULL', (now,))
    
    # 2. Find or create task
    cur = db.execute('SELECT id FROM tasks WHERE name = ?', (task_name,))
    row = cur.fetchone()
    if row:
        task_id = row['id']
    else:
        cur = db.execute('INSERT INTO tasks (name) VALUES (?)', (task_name,))
        task_id = cur.lastrowid
    
    # 3. Start new session
    db.execute('INSERT INTO sessions (task_id, start_time, tag) VALUES (?, ?, ?)', (task_id, now, tag))
    db.commit()
    
    return jsonify({'status': 'started', 'task': task_name, 'tag': tag, 'start_time': now})

@app.route('/api/stop', methods=['POST'])
def stop_task():
    data = request.json or {} # Handle empty body
    notes = data.get('notes')
    
    db = get_db()
    now = datetime.datetime.now().isoformat()
    
    if notes is not None:
        db.execute('UPDATE sessions SET end_time = ?, notes = ? WHERE end_time IS NULL', (now, notes))
    else:
        db.execute('UPDATE sessions SET end_time = ? WHERE end_time IS NULL', (now,))
        
    db.commit()
    return jsonify({'status': 'stopped', 'end_time': now})

@app.route('/api/note', methods=['POST'])
def update_note():
    data = request.json
    notes = data.get('notes')
    
    db = get_db()
    # Update currently running task
    db.execute('UPDATE sessions SET notes = ? WHERE end_time IS NULL', (notes,))
    db.commit()
    return jsonify({'status': 'note_updated'})

@app.route('/api/history', methods=['GET'])
def get_history():
    start_date = request.args.get('start') # ISO string YYYY-MM-DD
    end_date = request.args.get('end')     # ISO string YYYY-MM-DD
    
    query = '''
        SELECT s.id, s.start_time, s.end_time, s.tag, s.notes, t.name as task_name
        FROM sessions s
        JOIN tasks t ON s.task_id = t.id
        WHERE 1=1
    '''
    params = []
    
    if start_date:
        query += ' AND s.start_time >= ?'
        params.append(start_date)
    if end_date:
        # Add 1 day to end_date to make it inclusive if it's just a date
        query += ' AND s.start_time <= ?'
        # Simple hack: if end_date is just YYYY-MM-DD, append time
        if len(end_date) == 10:
            end_date += 'T23:59:59'
        params.append(end_date)
        
    query += ' ORDER BY s.start_time DESC'
    
    db = get_db()
    cur = db.execute(query, params)
    rows = cur.fetchall()
    
    history = []
    for r in rows:
        history.append({
            'id': r['id'],
            'task_name': r['task_name'],
            'tag': r['tag'],
            'notes': r['notes'],
            'start_time': r['start_time'],
            'end_time': r['end_time']
        })
        
    return jsonify(history)

@app.route('/api/recent', methods=['GET'])
def get_recent():
    db = get_db()
    # Get last 5 distinct tasks
    cur = db.execute('''
        SELECT t.name, MAX(s.start_time) as last_used
        FROM sessions s
        JOIN tasks t ON s.task_id = t.id
        GROUP BY t.id
        ORDER BY last_used DESC
        LIMIT 6
    ''')
    rows = cur.fetchall()
    recent = [r['name'] for r in rows]
    return jsonify(recent)

@app.route('/api/update/<int:session_id>', methods=['POST'])
def update_session(session_id):
    data = request.json
    new_end_time = data.get('end_time')
    
    if not new_end_time:
         return jsonify({'error': 'end_time required'}), 400

    db = get_db()
    db.execute('UPDATE sessions SET end_time = ? WHERE id = ?', (new_end_time, session_id))
    db.commit()
    return jsonify({'status': 'updated'})

# =====================
# Todo API Endpoints
# =====================

@app.route('/api/todos', methods=['GET'])
def get_todos():
    db = get_db()
    cur = db.execute('''
        SELECT id, text, completed, sort_order, created_at, completed_at 
        FROM todos 
        ORDER BY completed ASC, sort_order ASC, created_at DESC
    ''')
    rows = cur.fetchall()
    todos = []
    for r in rows:
        todos.append({
            'id': r['id'],
            'text': r['text'],
            'completed': bool(r['completed']),
            'sort_order': r['sort_order'] or 0,
            'created_at': r['created_at'],
            'completed_at': r['completed_at']
        })
    return jsonify(todos)

@app.route('/api/todos', methods=['POST'])
def create_todo():
    data = request.json
    text = data.get('text', '').strip()
    
    if not text:
        return jsonify({'error': 'Todo text required'}), 400
    
    db = get_db()
    now = datetime.datetime.now().isoformat()
    
    # Get the max sort_order and add 1 for new todo (add at end)
    cur = db.execute('SELECT COALESCE(MAX(sort_order), 0) + 1 as next_order FROM todos WHERE completed = 0')
    next_order = cur.fetchone()['next_order']
    
    cur = db.execute('INSERT INTO todos (text, sort_order, created_at) VALUES (?, ?, ?)', (text, next_order, now))
    db.commit()
    
    return jsonify({
        'id': cur.lastrowid,
        'text': text,
        'completed': False,
        'sort_order': next_order,
        'created_at': now
    })

@app.route('/api/todos/<int:todo_id>', methods=['PUT'])
def update_todo(todo_id):
    data = request.json
    db = get_db()
    
    if 'completed' in data:
        completed = 1 if data['completed'] else 0
        completed_at = datetime.datetime.now().isoformat() if completed else None
        db.execute('UPDATE todos SET completed = ?, completed_at = ? WHERE id = ?', 
                   (completed, completed_at, todo_id))
    
    if 'text' in data:
        db.execute('UPDATE todos SET text = ? WHERE id = ?', (data['text'], todo_id))
    
    db.commit()
    return jsonify({'status': 'updated'})

@app.route('/api/todos/<int:todo_id>', methods=['DELETE'])
def delete_todo(todo_id):
    db = get_db()
    db.execute('DELETE FROM todos WHERE id = ?', (todo_id,))
    db.commit()
    return jsonify({'status': 'deleted'})

@app.route('/api/todos/reorder', methods=['POST'])
def reorder_todos():
    data = request.json
    order = data.get('order', [])  # List of todo IDs in new order
    
    if not order:
        return jsonify({'error': 'Order list required'}), 400
    
    db = get_db()
    for index, todo_id in enumerate(order):
        db.execute('UPDATE todos SET sort_order = ? WHERE id = ?', (index, todo_id))
    db.commit()
    
    return jsonify({'status': 'reordered'})

# =====================
# Analytics API
# =====================

@app.route('/api/analytics', methods=['GET'])
def get_analytics():
    db = get_db()
    
    # Get date range from params, default to last 7 days
    end_date = request.args.get('end', datetime.date.today().isoformat())
    start_date = request.args.get('start', (datetime.date.today() - datetime.timedelta(days=7)).isoformat())
    
    # Time by tag
    cur = db.execute('''
        SELECT tag, SUM(
            CASE 
                WHEN end_time IS NOT NULL 
                THEN (julianday(end_time) - julianday(start_time)) * 24 * 60
                ELSE 0
            END
        ) as total_minutes
        FROM sessions
        WHERE start_time >= ? AND start_time <= ?
        GROUP BY tag
        ORDER BY total_minutes DESC
    ''', (start_date, end_date + 'T23:59:59'))
    
    by_tag = []
    for r in cur.fetchall():
        by_tag.append({
            'tag': r['tag'] or 'Other',
            'minutes': round(r['total_minutes'] or 0, 1)
        })
    
    # Time by day
    cur = db.execute('''
        SELECT date(start_time) as day, SUM(
            CASE 
                WHEN end_time IS NOT NULL 
                THEN (julianday(end_time) - julianday(start_time)) * 24 * 60
                ELSE 0
            END
        ) as total_minutes
        FROM sessions
        WHERE start_time >= ? AND start_time <= ?
        GROUP BY date(start_time)
        ORDER BY day ASC
    ''', (start_date, end_date + 'T23:59:59'))
    
    by_day = []
    for r in cur.fetchall():
        by_day.append({
            'day': r['day'],
            'minutes': round(r['total_minutes'] or 0, 1)
        })
    
    # Total time in range
    cur = db.execute('''
        SELECT SUM(
            CASE 
                WHEN end_time IS NOT NULL 
                THEN (julianday(end_time) - julianday(start_time)) * 24 * 60
                ELSE 0
            END
        ) as total_minutes
        FROM sessions
        WHERE start_time >= ? AND start_time <= ?
    ''', (start_date, end_date + 'T23:59:59'))
    
    total = cur.fetchone()
    total_minutes = round(total['total_minutes'] or 0, 1)
    
    # Session count
    cur = db.execute('''
        SELECT COUNT(*) as count FROM sessions
        WHERE start_time >= ? AND start_time <= ?
    ''', (start_date, end_date + 'T23:59:59'))
    session_count = cur.fetchone()['count']
    
    return jsonify({
        'by_tag': by_tag,
        'by_day': by_day,
        'total_minutes': total_minutes,
        'session_count': session_count,
        'start_date': start_date,
        'end_date': end_date
    })

if __name__ == '__main__':
    if not os.path.exists(DB_FILE):
        init_db()
    # Also run init on startup to ensure tables exist
    init_db()
    
    port = int(os.environ.get('PORT', 9999))
    app.run(port=port, debug=True)
