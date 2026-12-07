# SQLite Backup Lab
Python 3.9+, SQLite 3.35+, Flask. Local single-process teaching app only.

Run: python3 -m venv venv; source venv/bin/activate; pip install -r requirements.txt; python app.py. Open http://127.0.0.1:5000.

Test: UP, add a student with a course, DOWN, UP. Course is restored. Create a manual backup, add another student, restore the earlier snapshot. The newer state is preserved in a pre_restore snapshot. Verify checks SHA-256 and SQLite integrity. No automatic deletion of backups.

SQLite online backup API copies the complete committed database, including WAL-backed data. Migrations use transactions. A process-local lock serializes app operations; do not run multiple workers or external writers during migrations/restores. Existing database compatibility assumes the schema shown in app.py; use a copy first. Backups contain personal data: restrict access, encrypt and copy to separate storage. Local snapshots do not protect against disk failure, ransomware or deletion of the whole directory. No authentication, offsite replication or scheduled backup is included. Never expose this teaching server publicly.
