"""Encrypted credentials; legacy single-key rows remain readable by v0.2.1."""
import json
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken

MARKER = '${MCP_USER_KEY}'
LEGACY = 'MCP_USER_KEY'
PREFIX = '${MCP_USER_'
VARIABLE = re.compile(r'\$\{(MCP_USER_[A-Z][A-Z0-9_]{0,63})\}')
MAX_FIELDS = 32


def marked_headers(connection):
    h = connection.get('headers') or {}
    if not isinstance(h, dict):
        return {}
    return {k: v for k, v in h.items() if isinstance(v, str) and PREFIX in v}


def variable_headers(connection):
    fields = {}
    for header, template in marked_headers(connection).items():
        if PREFIX in VARIABLE.sub('', template):
            raise ValueError('Invalid personal variable syntax')
        for match in VARIABLE.finditer(template):
            name = match.group(1)
            names = fields.setdefault(name, [])
            if header not in names:
                names.append(header)
    if len(fields) > MAX_FIELDS:
        raise ValueError('Too many personal variables')
    return fields


def _fingerprint(connection, headers):
    return hashlib.sha256(json.dumps([
        connection['info']['id'], connection['url'],
        sorted((k.lower(), v) for k, v in headers.items())
    ], ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def fingerprint(connection):
    # Same hash as v0.2.1 for unchanged legacy configurations.
    return _fingerprint(connection, marked_headers(connection))


def legacy_fingerprint(connection):
    # Only migrate KEY if its own original header templates are unchanged.
    # A new independent header may be added, but a modified KEY template cannot.
    headers = {k: v for k, v in marked_headers(connection).items() if MARKER in v}
    if headers and all(v in (MARKER, 'Bearer ' + MARKER) for v in headers.values()):
        return _fingerprint(connection, headers)
    return None


def render_headers(connection, values):
    fields = variable_headers(connection)
    if any(not values.get(name) for name in fields):
        raise ValueError('Missing personal credentials')
    # Single pass: never treat a value supplied by a user as a new template.
    result = {k: VARIABLE.sub(lambda m: values[m.group(1)], v)
              for k, v in marked_headers(connection).items()}
    if any(len(v) > 16384 or v != v.strip() or any(ord(ch) < 32 or ord(ch) >= 127 for ch in v) for v in result.values()) or sum(len(k) + len(v) for k, v in result.items()) > 65536:
        raise ValueError('Invalid rendered credential header')
    return result


class Store:
    def __init__(self, path, key):
        self.path = Path(path)
        self.cipher = Fernet(key.encode() if isinstance(key, str) else key)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(self._db()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS credentials (user_id TEXT NOT NULL, server_id TEXT NOT NULL, fingerprint TEXT NOT NULL, ciphertext BLOB NOT NULL, PRIMARY KEY(user_id, server_id))')
            db.execute('CREATE TABLE IF NOT EXISTS credentials_v3 (user_id TEXT NOT NULL, server_id TEXT NOT NULL, fingerprint TEXT NOT NULL, ciphertext BLOB NOT NULL, PRIMARY KEY(user_id, server_id))')

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def _read(self, db, table, user_id, server_id, fp):
        if fp is None:
            return None
        row = db.execute(f'SELECT ciphertext FROM {table} WHERE user_id=? AND server_id=? AND fingerprint=?', (user_id, server_id, fp)).fetchone()
        if row is None:
            return None
        try:
            u, s, f, secret = json.loads(self.cipher.decrypt(row[0]))
        except (InvalidToken, ValueError, TypeError):
            raise ValueError('Credential cannot be decrypted') from None
        if (u, s, f) != (user_id, server_id, fp):
            raise ValueError('Credential context mismatch')
        return secret

    def _write(self, db, table, user_id, server_id, fp, secret):
        encrypted = self.cipher.encrypt(json.dumps([user_id, server_id, fp, secret]).encode())
        db.execute(f'INSERT INTO {table} VALUES (?, ?, ?, ?) ON CONFLICT(user_id, server_id) DO UPDATE SET fingerprint=excluded.fingerprint,ciphertext=excluded.ciphertext', (user_id, server_id, fp, encrypted))

    def put(self, user_id, server_id, fp, secret):
        with closing(self._db()) as db, db:
            self._write(db, 'credentials', user_id, server_id, fp, secret)

    def get(self, user_id, server_id, fp):
        with closing(self._db()) as db:
            return self._read(db, 'credentials', user_id, server_id, fp)

    def _values(self, db, user_id, server_id, fp, names, legacy_fp):
        # Prefer v3 rows; legacy rows can only supply the exact original KEY.
        values = self._read(db, 'credentials_v3', user_id, server_id, fp)
        if values is not None:
            if not isinstance(values, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in values.items()):
                raise ValueError('Invalid credential data')
            return {k: v for k, v in values.items() if k in names}
        if LEGACY in names:
            old = self._read(db, 'credentials', user_id, server_id, legacy_fp)
            if old is not None:
                if not isinstance(old, str):
                    raise ValueError('Invalid legacy credential data')
                return {LEGACY: old}
        return {}

    def get_values(self, user_id, server_id, fp, names, legacy_fp):
        with closing(self._db()) as db:
            return self._values(db, user_id, server_id, fp, names, legacy_fp)

    def save_values(self, user_id, server_id, fp, names, legacy_fp, updates):
        if not updates or set(updates) - set(names):
            raise ValueError('Unknown or empty credential updates')
        with closing(self._db()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            values = self._values(db, user_id, server_id, fp, names, legacy_fp)
            values.update(updates)
            if set(names) == {LEGACY} and legacy_fp == fp:
                # Keep old storage format for genuinely unchanged single-key configs.
                self._write(db, 'credentials', user_id, server_id, fp, values[LEGACY])
                db.execute('DELETE FROM credentials_v3 WHERE user_id=? AND server_id=?', (user_id, server_id))
            else:
                self._write(db, 'credentials_v3', user_id, server_id, fp, values)
                db.execute('DELETE FROM credentials WHERE user_id=? AND server_id=?', (user_id, server_id))
            return set(values)

    def delete(self, user_id, server_id):
        with closing(self._db()) as db, db:
            db.execute('DELETE FROM credentials WHERE user_id=? AND server_id=?', (user_id, server_id))
            db.execute('DELETE FROM credentials_v3 WHERE user_id=? AND server_id=?', (user_id, server_id))
