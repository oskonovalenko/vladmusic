"""SQLite library: liked tracks, cross-platform playlists, YouTube match cache."""
import os
import time

import aiosqlite

from .models import PlaylistDetail, PlaylistOut, UnifiedTrack

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks(
  id TEXT PRIMARY KEY, data TEXT NOT NULL, title TEXT, artist TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS likes(
  track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE, added_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS playlists(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT DEFAULT '', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS playlist_tracks(
  playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
  track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, added_at REAL NOT NULL, PRIMARY KEY(playlist_id, track_id));
CREATE INDEX IF NOT EXISTS idx_pt_pos ON playlist_tracks(playlist_id, position);
CREATE TABLE IF NOT EXISTS match_cache(
  src_id TEXT PRIMARY KEY, yt_id TEXT NOT NULL, score REAL, updated_at REAL);
"""


def _track(row) -> UnifiedTrack:
    return UnifiedTrack.model_validate_json(row["data"])


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA foreign_keys=ON")
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.executescript(SCHEMA)
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()

    async def _all(self, sql: str, args=()) -> list:
        async with self.conn.execute(sql, args) as cur:
            return await cur.fetchall()

    async def _one(self, sql: str, args=()):
        async with self.conn.execute(sql, args) as cur:
            return await cur.fetchone()

    # ---- tracks ---------------------------------------------------------
    async def upsert_track(self, t: UnifiedTrack) -> None:
        await self.conn.execute(
            "INSERT INTO tracks(id,data,title,artist,updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET data=excluded.data,title=excluded.title,artist=excluded.artist,updated_at=excluded.updated_at",
            (t.id, t.model_dump_json(by_alias=True), t.title, t.artist, time.time()))

    async def get_track(self, track_id: str) -> UnifiedTrack | None:
        row = await self._one("SELECT data FROM tracks WHERE id=?", (track_id,))
        return _track(row) if row else None

    # ---- likes ----------------------------------------------------------
    async def like(self, t: UnifiedTrack) -> None:
        await self.upsert_track(t)
        await self.conn.execute("INSERT OR IGNORE INTO likes(track_id,added_at) VALUES(?,?)", (t.id, time.time()))
        await self.conn.commit()

    async def unlike(self, track_id: str) -> bool:
        cur = await self.conn.execute("DELETE FROM likes WHERE track_id=?", (track_id,))
        await self.conn.commit()
        return cur.rowcount > 0

    async def likes(self) -> list[UnifiedTrack]:
        rows = await self._all("SELECT t.data FROM likes l JOIN tracks t ON t.id=l.track_id ORDER BY l.added_at DESC")
        return [_track(r) for r in rows]

    # ---- playlists ------------------------------------------------------
    async def create_playlist(self, name: str, description: str = "") -> PlaylistOut:
        now = time.time()
        cur = await self.conn.execute("INSERT INTO playlists(name,description,created_at) VALUES(?,?,?)", (name, description, now))
        await self.conn.commit()
        return PlaylistOut(id=cur.lastrowid, name=name, description=description, created_at=now, track_count=0)

    async def playlists(self) -> list[PlaylistOut]:
        rows = await self._all(
            "SELECT p.*, (SELECT COUNT(*) FROM playlist_tracks WHERE playlist_id=p.id) AS n FROM playlists p ORDER BY p.created_at DESC")
        return [PlaylistOut(id=r["id"], name=r["name"], description=r["description"], created_at=r["created_at"], track_count=r["n"]) for r in rows]

    async def playlist(self, pid: int) -> PlaylistDetail | None:
        p = await self._one("SELECT * FROM playlists WHERE id=?", (pid,))
        if not p:
            return None
        rows = await self._all(
            "SELECT t.data FROM playlist_tracks pt JOIN tracks t ON t.id=pt.track_id WHERE pt.playlist_id=? ORDER BY pt.position", (pid,))
        tracks = [_track(r) for r in rows]
        return PlaylistDetail(id=p["id"], name=p["name"], description=p["description"], created_at=p["created_at"],
                              track_count=len(tracks), tracks=tracks)

    async def rename_playlist(self, pid: int, name: str, description: str) -> bool:
        cur = await self.conn.execute("UPDATE playlists SET name=?,description=? WHERE id=?", (name, description, pid))
        await self.conn.commit()
        return cur.rowcount > 0

    async def delete_playlist(self, pid: int) -> bool:
        cur = await self.conn.execute("DELETE FROM playlists WHERE id=?", (pid,))
        await self.conn.commit()
        return cur.rowcount > 0

    async def add_to_playlist(self, pid: int, t: UnifiedTrack) -> bool:
        if not await self._one("SELECT 1 FROM playlists WHERE id=?", (pid,)):
            return False
        await self.upsert_track(t)
        row = await self._one("SELECT COALESCE(MAX(position),-1)+1 AS p FROM playlist_tracks WHERE playlist_id=?", (pid,))
        await self.conn.execute("INSERT OR IGNORE INTO playlist_tracks(playlist_id,track_id,position,added_at) VALUES(?,?,?,?)",
                                (pid, t.id, row["p"], time.time()))
        await self.conn.commit()
        return True

    async def remove_from_playlist(self, pid: int, track_id: str) -> bool:
        cur = await self.conn.execute("DELETE FROM playlist_tracks WHERE playlist_id=? AND track_id=?", (pid, track_id))
        await self.conn.commit()
        return cur.rowcount > 0

    async def reorder_playlist(self, pid: int, ids: list[str]) -> None:
        await self.conn.executemany("UPDATE playlist_tracks SET position=? WHERE playlist_id=? AND track_id=?",
                                    [(i, pid, tid) for i, tid in enumerate(ids)])
        await self.conn.commit()

    # ---- Spotify/Apple -> YouTube match cache ---------------------------
    async def get_match(self, src_id: str) -> tuple[str, float] | None:
        row = await self._one("SELECT yt_id,score FROM match_cache WHERE src_id=?", (src_id,))
        return (row["yt_id"], row["score"]) if row else None

    async def put_match(self, src_id: str, yt_id: str, score: float) -> None:
        await self.conn.execute("INSERT OR REPLACE INTO match_cache(src_id,yt_id,score,updated_at) VALUES(?,?,?,?)",
                                (src_id, yt_id, score, time.time()))
        await self.conn.commit()
