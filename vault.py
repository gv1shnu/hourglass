"""The only application data writer. SQLite contains ciphertext, opaque IDs and a KDF salt."""
from camera_policy import REASONS

import hashlib
import hmac
import json
import os
import sqlite3
import uuid
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

CADENCE = 300
BATTERY_CADENCE = 600
MAGIC = b"Hourglass/1/"


def seal(key, data, context):
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, MAGIC + context)


def unseal(key, blob, context):
    return AESGCM(key).decrypt(blob[:12], blob[12:], MAGIC + context)


def hour_of(dt):
    return dt.replace(minute=0, second=0, microsecond=0)


def allocation(previous, current, mono, cadence=CADENCE):
    """Estimate the interval from the preceding observation. Drop delayed or discontinuous pairs."""
    if previous is None:
        return []
    stamp, tick, label = previous
    elapsed = current.timestamp() - stamp.timestamp()
    if (stamp.utcoffset() != current.utcoffset() or not 0 < elapsed <= cadence + 30
            or abs(elapsed - (mono - tick)) > 3):
        return []
    pieces = []
    while stamp < current:
        hour = hour_of(stamp)
        end = min(current, hour + timedelta(hours=1))
        pieces.append((hour.isoformat(), label, (end - stamp).total_seconds()))
        stamp = end
    return pieces


def open_database(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, timeout=3)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA synchronous=FULL")
    return db


def session_keys(private, peer, idx):
    shared = private.exchange(X25519PublicKey.from_public_bytes(peer))
    material = HKDF(algorithm=hashes.SHA256(), length=64, salt=idx,
                    info=b"Hourglass/2/sealed-sample").derive(shared)
    return material[:32], material[32:]


def pack(keys, value, context):
    inner, outer = keys
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    return seal(outer, seal(inner, data, b"i" + context), b"o" + context)


def unpack(keys, blob, context):
    inner, outer = keys
    return json.loads(unseal(inner, unseal(outer, blob, b"o" + context), b"i" + context))


class CaptureWriter:
    """Holds only the recipient public key and ephemeral keys for the current write."""
    def __init__(self, path):
        self.db = open_database(path)
        try:
            self.public, mask = self.db.execute("SELECT public,sources FROM recording WHERE id=1").fetchone()
            if mask not in (1, 2, 3):
                raise ValueError("Automatic sampling is paused.")
            self.mask = mask
            self.sources = [name for flag, name in ((1, "Screen"), (2, "Camera")) if mask & flag]
        except BaseException:
            self.db.close()
            raise
        self.previous = None
        self.cadence = CADENCE

    @staticmethod
    def settings(path):
        if not path.exists():
            return 0
        db = open_database(path)
        try:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recording'").fetchone():
                return 0
            return db.execute("SELECT sources FROM recording WHERE id=1").fetchone()[0]
        finally:
            db.close()

    @staticmethod
    def camera_reservation(path, value=None):
        if not path.exists():
            return False
        db = open_database(path)
        try:
            if value is not None:
                with db:
                    db.execute("CREATE TABLE IF NOT EXISTS camera_policy (id INTEGER PRIMARY KEY CHECK(id=1), reserved INTEGER NOT NULL)")
                    db.execute("INSERT OR REPLACE INTO camera_policy VALUES (1,?)", (int(value),))
                return value
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='camera_policy'").fetchone():
                return False
            row = db.execute("SELECT reserved FROM camera_policy WHERE id=1").fetchone()
            return bool(row and row[0])
        finally:
            db.close()

    @staticmethod
    def pause(path):
        if CaptureWriter.settings(path):
            db = open_database(path)
            try:
                with db:
                    db.execute("UPDATE recording SET sources=0 WHERE id=1")
            finally:
                db.close()

    def close(self):
        self.previous = None
        self.db.close()

    def record(self, when, tick, label, images, camera_skip=None, screen_skipped=False):
        expected = set(self.sources)
        if screen_skipped:
            if "Screen" not in expected:
                raise ValueError("Unexpected screen status.")
            expected.remove("Screen")
        if camera_skip is not None:
            if camera_skip not in REASONS or "Camera" not in expected:
                raise ValueError("Unexpected camera status.")
            expected.remove("Camera")
        if when.utcoffset() is None or set(images) != expected:
            raise ValueError("Incomplete evidence.")
        idx = uuid.uuid4().bytes
        ephemeral = X25519PrivateKey.generate()
        keys = session_keys(ephemeral, self.public, idx)
        stamp = when.isoformat()
        parts = allocation(self.previous, when, tick, self.cadence)
        meta = pack(keys, [stamp, label, parts], b"m"+idx)
        data = pack(keys, {"time":stamp, "app":label, "images":images, "camera_skip":camera_skip, "screen_skipped":screen_skipped}, b"e"+idx)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            config = self.db.execute("SELECT public,sources FROM recording WHERE id=1").fetchone()
            if config != (self.public, self.mask):
                raise ValueError("Recording settings changed.")
            self.db.execute("INSERT INTO sealed VALUES (?,?,?)", (idx, ephemeral.public_key().public_bytes_raw(), data))
            self.db.execute("INSERT INTO pending VALUES (?,?)", (idx, meta))
        self.previous = (when, tick, label)


class Vault:
    def __init__(self, path, password, create=False):
        path = Path(path)
        self.keys = None
        self.previous = None
        if create and len(password) < 12:
            raise ValueError("Choose a passphrase of at least 12 characters.")
        if create:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # O_EXCL prevents another creator or a broken database being overwritten.
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        self.db = open_database(path)
        try:
            self.db.execute("PRAGMA journal_mode=DELETE")
            if create:
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("CREATE TABLE header (salt BLOB NOT NULL, envelope BLOB NOT NULL)")
                self.db.execute("CREATE TABLE evidence (id BLOB PRIMARY KEY, payload BLOB NOT NULL)")
                self.db.execute("CREATE TABLE hours (id BLOB PRIMARY KEY, payload BLOB NOT NULL)")
                salt = os.urandom(16)
            else:
                salt, wrapper = self.db.execute("SELECT salt,envelope FROM header").fetchone()
            kek = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode())
            if create:
                keys = os.urandom(96)
                wrapper = seal(kek, keys, b"keys" + salt)
                self.db.execute("INSERT INTO header VALUES (?,?)", (salt, wrapper))
                self.db.commit()
            else:
                keys = unseal(kek, wrapper, b"keys" + salt)
            self.keys = (keys[:32], keys[32:64], keys[64:96])
            self.private = X25519PrivateKey.from_private_bytes(hmac.digest(
                self.keys[2], b"Hourglass/2/recipient-private-key", hashlib.sha256))
            public = self.private.public_key().public_bytes_raw()
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("CREATE TABLE IF NOT EXISTS recording (id INTEGER PRIMARY KEY CHECK(id=1), public BLOB, sources INTEGER NOT NULL)")
                self.db.execute("CREATE TABLE IF NOT EXISTS sealed (id BLOB PRIMARY KEY, ephemeral BLOB NOT NULL, payload BLOB NOT NULL)")
                self.db.execute("CREATE TABLE IF NOT EXISTS pending (id BLOB PRIMARY KEY, meta BLOB NOT NULL)")
                self.db.execute("INSERT OR IGNORE INTO recording VALUES (1,?,0)", (public,))
                if self.db.execute("SELECT public FROM recording WHERE id=1").fetchone()[0] != public:
                    raise ValueError("Recording key does not match this journal.")
        except BaseException:
            self.db.close()
            # Keep a failed new vault for diagnosis. Never replace an existing vault.
            raise

    def close(self):
        self.previous = None
        self.keys = self.private = None
        self.db.close()

    def _pack(self, value, context):
        return pack(self.keys[:2], value, context)

    def _read(self, blob, context):
        return unpack(self.keys[:2], blob, context)

    def enable(self, sources):
        mask = (1 if "Screen" in sources else 0) | (2 if "Camera" in sources else 0)
        if not mask:
            raise ValueError("Select a capture source.")
        with self.db:
            self.db.execute("UPDATE recording SET sources=? WHERE id=1", (mask,))

    def _hour_id(self, hour):
        return hmac.digest(self.keys[2], hour.encode(), hashlib.sha256)

    def _get_hour(self, hour):
        idx = self._hour_id(hour)
        row = self.db.execute("SELECT payload FROM hours WHERE id=?", (idx,)).fetchone()
        return (self._read(row[0], b"h"+idx) if row else
                {"hour": hour, "evidence": [], "estimated_seconds": {}})

    def record(self, when, tick, label, images):
        if when.utcoffset() is None or not images:
            raise ValueError("Expected a local timestamp and at least one evidence image.")
        when = datetime.fromisoformat(when.isoformat())  # freeze recorded UTC offset
        idx = uuid.uuid4().bytes
        sample = {"time": when.isoformat(), "app": label, "images": images}
        blob = self._pack(sample, b"e"+idx)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("INSERT INTO evidence VALUES (?,?)", (idx, blob))
            self._merge(idx, sample["time"], label, allocation(self.previous, when, tick))
        self.previous = (when, tick, label)

    def _merge(self, idx, stamp, label, pieces):
        hour = hour_of(datetime.fromisoformat(stamp)).isoformat()
        edits = {hour: self._get_hour(hour)}
        edits[hour]["evidence"].append([idx.hex(), stamp, label])
        for bucket, app, seconds in pieces:
            if bucket not in edits:
                edits[bucket] = self._get_hour(bucket)
            counts = edits[bucket]["estimated_seconds"]
            counts[app] = counts.get(app, 0) + seconds
        for bucket, summary in edits.items():
            key = self._hour_id(bucket)
            self.db.execute("INSERT OR REPLACE INTO hours VALUES (?,?)",
                            (key, self._pack(summary, b"h"+key)))

    def index_batch(self, limit=64):
        # Merge only small encrypted summary deltas. Images stay sealed until selected.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            pending = self.db.execute("SELECT p.id,p.meta,s.ephemeral FROM pending p LEFT JOIN sealed s "
                                      "ON p.id=s.id ORDER BY p.rowid LIMIT ?", (limit,)).fetchall()
            for idx, meta, peer in pending:
                self._merge(idx, *unpack(session_keys(self.private, peer, idx), meta, b"m"+idx))
                self.db.execute("DELETE FROM pending WHERE id=?", (idx,))
        return len(pending)

    def hours(self):
        rows = (self._read(blob, b"h"+idx) for idx, blob in self.db.execute("SELECT id,payload FROM hours"))
        return sorted(rows, key=lambda row: datetime.fromisoformat(row["hour"]).timestamp(), reverse=True)

    def evidence(self, hex_id):
        idx = bytes.fromhex(hex_id)
        row = self.db.execute("SELECT payload FROM evidence WHERE id=?", (idx,)).fetchone()
        if row:
            return self._read(row[0], b"e"+idx)
        peer, blob = self.db.execute("SELECT ephemeral,payload FROM sealed WHERE id=?", (idx,)).fetchone()
        return unpack(session_keys(self.private, peer, idx), blob, b"e"+idx)


def describe(hour):
    counts = Counter(row[2] for row in hour["evidence"])
    seconds = hour["estimated_seconds"]
    labels = sorted(set(counts) | set(seconds), key=lambda k: (-seconds.get(k, 0), -counts[k], k))
    return "\n".join(f"{label}   ·   {seconds.get(label, 0)/60:.1f} estimated min   ·   {counts[label]} observations"
                     for label in labels)
