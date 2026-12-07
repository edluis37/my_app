from flask import Flask, jsonify, request, render_template
import sqlite3, hashlib, threading, uuid
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing, contextmanager

app = Flask(__name__)
ROOT = Path(__file__).resolve().parent
DB = ROOT / 'students.db'
BACKUPS = ROOT / 'backups'
BACKUPS.mkdir(exist_ok=True)
LOCK = threading.RLock()

def connect(path=DB):
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    return c

@contextmanager
def transaction():
    with closing(connect()) as c:
        with c:
            c.execute('BEGIN IMMEDIATE')
            yield c

def init():
    with LOCK, transaction() as c:
        c.execute('CREATE TABLE IF NOT EXISTS students (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, age INTEGER NOT NULL CHECK(age >= 0))')
        c.execute('CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)')
        c.execute('INSERT OR IGNORE INTO schema_migrations VALUES (1)')

def version(c):
    return c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def check(c):
    if [r[0] for r in c.execute('PRAGMA integrity_check')] != ['ok']:
        raise ValueError('Database integrity check failed')

def backup(reason='manual'):
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '_' + reason + '_' + uuid.uuid4().hex[:8] + '.db'
    path = BACKUPS / name
    temp = path.with_suffix('.tmp')
    try:
        with closing(connect()) as src, closing(connect(temp)) as dst:
            src.backup(dst)
            check(dst)
        checksum = digest(temp)
        temp.replace(path)
        path.with_suffix('.sha256').write_text(checksum)
    finally:
        temp.unlink(missing_ok=True)
    return name

def verified(name):
    if Path(name).name != name or not name.endswith('.db'):
        raise ValueError('Invalid backup name')
    path = BACKUPS / name
    if not path.is_file() or not path.with_suffix('.sha256').is_file():
        raise ValueError('Backup or checksum missing')
    if digest(path) != path.with_suffix('.sha256').read_text().strip():
        raise ValueError('Checksum mismatch')
    return path

@app.get('/')
def home():
    return render_template('index.html')

@app.get('/api/state')
def state():
    with LOCK, closing(connect()) as c:
        return jsonify(version=version(c), students=[dict(r) for r in c.execute('SELECT * FROM students ORDER BY id')], backups=[{'name':p.name,'bytes':p.stat().st_size} for p in sorted(BACKUPS.glob('*.db'),reverse=True)])

@app.post('/api/students')
def add():
    d=request.get_json() or {}
    with LOCK, transaction() as c:
        c.execute('INSERT INTO students(name,email,age) VALUES (?,?,?)',(d['name'],d['email'],int(d['age'])))
        if version(c)==2:
            c.execute('UPDATE students SET course=? WHERE id=last_insert_rowid()', (d.get('course'),))
    return jsonify(ok=True)

@app.post('/api/backup')
def manual():
    with LOCK:
        return jsonify(backup=backup())

@app.post('/api/migrate/<direction>')
def migrate(direction):
    with LOCK:
        with closing(connect()) as c:
            v=version(c)
        if (direction,v) not in [('up',1),('down',2)]:
            raise ValueError('Migration not available')
        name=backup('pre_'+direction)
        with transaction() as c:
            c.execute('CREATE TABLE IF NOT EXISTS students_course_backup(student_id INTEGER PRIMARY KEY, course TEXT)')
            if direction=='down':
                c.execute('INSERT OR REPLACE INTO students_course_backup SELECT id,course FROM students')
                c.execute('ALTER TABLE students DROP COLUMN course')
                c.execute('DELETE FROM schema_migrations WHERE version=2')
            else:
                c.execute('ALTER TABLE students ADD COLUMN course TEXT')
                c.execute('UPDATE students SET course=(SELECT course FROM students_course_backup WHERE student_id=students.id) WHERE id IN (SELECT student_id FROM students_course_backup)')
                c.execute('INSERT INTO schema_migrations VALUES (2)')
        return jsonify(backup=name)

@app.post('/api/verify')
def verify():
    with LOCK:
        path=verified(request.json['name'])
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as c:
            check(c)
    return jsonify(ok=True)

@app.post('/api/restore')
def restore():
    d=request.get_json() or {}
    if d.get('confirm')!='RESTORE':
        raise ValueError('Explicit RESTORE confirmation required')
    with LOCK:
        path=verified(d['name'])
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as src:
            check(src)
            safety=backup('pre_restore')
            with closing(connect()) as dst:
                src.backup(dst)
                check(dst)
        return jsonify(safety_backup=safety)

@app.errorhandler(ValueError)
@app.errorhandler(KeyError)
@app.errorhandler(sqlite3.Error)
def error(e):
    return jsonify(error=str(e)),400

init()
if __name__=='__main__':
    app.run(debug=False, port=5001, threaded=True)
