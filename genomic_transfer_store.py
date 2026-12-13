"""Short-lived, owner-bound transfer snapshots; never store them in URLs."""
import json
import os
from contextlib import closing
import secrets
import sqlite3
import time
from pathlib import Path

MAX_PAYLOAD_BYTES = 500_000
TTL_SECONDS = 900


def _database(path):
    fd = os.open(str(Path(path)), os.O_CREAT | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    os.close(fd)
    db = sqlite3.connect(str(Path(path)), timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS genomic_transfers (id TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL, payload TEXT NOT NULL)')
    return db


def save_transfer(path, owner, payload, *, now=None):
    if not isinstance(owner, str) or not owner:
        raise ValueError('A session owner is required.')
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    if len(text.encode('utf-8')) > MAX_PAYLOAD_BYTES:
        raise ValueError('Transfer exceeds the maximum permitted size.')
    timestamp = int(time.time() if now is None else now)
    identifier = secrets.token_urlsafe(32)
    with closing(_database(path)) as db, db:
        db.execute('DELETE FROM genomic_transfers WHERE expires <= ?', (timestamp,))
        if db.execute('SELECT COUNT(*) FROM genomic_transfers').fetchone()[0] >= 500:
            raise ValueError('Transfer storage is full; try again after existing transfers expire.')
        if db.execute('SELECT COUNT(*) FROM genomic_transfers WHERE owner=?', (owner,)).fetchone()[0] >= 20:
            raise ValueError('Too many active transfers for this session; try again after they expire.')
        db.execute('INSERT INTO genomic_transfers VALUES (?,?,?,?)', (identifier, owner, timestamp + TTL_SECONDS, text))
    return identifier


def get_transfer(path, owner, identifier, *, now=None):
    if not isinstance(owner, str) or not owner or not isinstance(identifier, str) or len(identifier) > 64:
        return None
    timestamp = int(time.time() if now is None else now)
    with closing(_database(path)) as db:
        row = db.execute('SELECT payload FROM genomic_transfers WHERE id=? AND owner=? AND expires>?',
                         (identifier, owner, timestamp)).fetchone()
    return json.loads(row[0]) if row else None
