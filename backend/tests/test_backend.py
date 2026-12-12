import pytest
from fastapi.testclient import TestClient

from app import ytdlp_utils
from app.config import Settings
from app.main import create_app
from app.models import UnifiedTrack
from app.providers.base import ProviderDisabled, make_track
from app.services.dedupe import merge, norm, primary_artist
from app.services.resolver import match_score


class Fake:
    def __init__(self, name, tracks=None, exc=None):
        self.name, self.tracks, self.exc = name, tracks or [], exc

    async def search(self, q, limit, kind="songs"):
        if self.exc:
            raise self.exc
        return self.tracks


def T(src, nid, title, artist, dur=200, album=None, cover=None):
    return make_track(source=src, native_id=nid, title=title, artist=artist, duration=dur, album=album,
                      cover_url=cover, url=f"https://x/{src}/{nid}")


def make_client(tmp_path, providers):
    s = Settings(db_path=str(tmp_path / "t.db"), prewarm_matches=False)
    return TestClient(create_app(s, lambda c, st: providers))


def test_normalisation():
    assert norm("Blinding Lights (Official Video)") == "blinding lights"
    assert norm("Song - 2011 Remaster") == "song"
    assert norm("Track (feat. Someone)") == "track"
    assert primary_artist("The Weeknd, Daft Punk") == "the weeknd"
    assert primary_artist("Artist - Topic") == "artist"


def test_merge_keeps_badges_and_picks_playable_primary():
    out = merge({
        "youtube": [T("youtube", "yt1", "Blinding Lights", "The Weeknd", 200)],
        "spotify": [T("spotify", "sp1", "Blinding Lights", "The Weeknd", 201, album="After Hours", cover="sp.jpg")],
        "apple": [T("apple", "ap1", "Blinding Lights (Official Video)", "The Weeknd", 200, cover="ap.jpg"),
                  T("apple", "ap2", "Blinding Lights", "The Weeknd", 330)],   # extended mix -> separate
    })
    top = out[0]
    assert top.source == "youtube" and top.id == "youtube:yt1"
    assert {r.source for r in top.available_on} == {"youtube", "spotify", "apple"}
    assert top.album == "After Hours" and top.cover_url == "ap.jpg"
    assert len(out) == 2


def test_search_partial_failures(tmp_path):
    prov = {"youtube": Fake("youtube", [T("youtube", "a", "Hello", "Adele")]),
            "soundcloud": Fake("soundcloud", exc=RuntimeError("boom")),
            "spotify": Fake("spotify", exc=ProviderDisabled("no creds")),
            "apple": Fake("apple", [T("apple", "1", "Hello", "Adele")])}
    with make_client(tmp_path, prov) as c:
        j = c.get("/api/search", params={"q": "hello"}).json()
        assert len(j["results"]) == 1
        assert [b["source"] for b in j["results"][0]["availableOn"]] == ["youtube", "apple"]
        assert "boom" in j["errors"]["soundcloud"] and j["errors"]["spotify"].startswith("disabled")
        assert j["results"][0]["coverUrl"] is None and "streamUrl" in j["results"][0]


def test_resolve_spotify_via_youtube_match(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ytdlp_utils, "extract_audio",
                        lambda url, s: calls.append(url) or {"url": "http://cdn/a.m4a", "headers": {}, "ext": "m4a",
                                                             "expires": 9e12, "duration": 200})
    yt = Fake("youtube", [T("youtube", "WRONG", "Hello (Live)", "Adele Fans", 400), T("youtube", "RIGHT", "Hello", "Adele", 295)])
    with make_client(tmp_path, {"youtube": yt, "spotify": Fake("spotify")}) as c:
        sp = T("spotify", "sp9", "Hello", "Adele", 295)
        j = c.post("/api/resolve", json=sp.model_dump(by_alias=True)).json()
        assert j["matched"] is True and j["via"] == "youtube:RIGHT"
        assert j["streamUrl"].startswith("/api/audio?id=spotify%3Asp9")
        assert calls == ["https://www.youtube.com/watch?v=RIGHT"]
        # match is persisted: audio proxy can re-resolve from the id alone
        assert c.app.state.resolver.cache.get("spotify:sp9").via == "youtube:RIGHT"


def test_resolve_prefers_native_youtube_variant(tmp_path, monkeypatch):
    monkeypatch.setattr(ytdlp_utils, "extract_audio", lambda url, s: {"url": "http://cdn/b", "headers": {}, "ext": "m4a", "expires": 9e12, "duration": 1})
    merged = merge({"youtube": [T("youtube", "yy", "Song", "Band")], "apple": [T("apple", "aa", "Song", "Band")]})[0]
    with make_client(tmp_path, {"youtube": Fake("youtube")}) as c:
        j = c.post("/api/resolve", json=merged.model_dump(by_alias=True)).json()
        assert j["via"] == "youtube:yy" and j["matched"] is False


def test_library_and_cross_platform_playlist(tmp_path):
    a, b = T("youtube", "y1", "A", "X"), T("spotify", "s1", "B", "Y")
    with make_client(tmp_path, {"youtube": Fake("youtube")}) as c:
        assert c.post("/api/library/likes", json=a.model_dump(by_alias=True)).status_code == 201
        assert [t["id"] for t in c.get("/api/library/likes").json()] == ["youtube:y1"]
        pid = c.post("/api/playlists", json={"name": "Mix"}).json()["id"]
        for t in (a, b):
            assert c.post(f"/api/playlists/{pid}/tracks", json=t.model_dump(by_alias=True)).status_code == 201
        d = c.get(f"/api/playlists/{pid}").json()
        assert [t["source"] for t in d["tracks"]] == ["youtube", "spotify"] and d["trackCount"] == 2
        c.put(f"/api/playlists/{pid}/order", json=["spotify:s1", "youtube:y1"])
        assert [t["id"] for t in c.get(f"/api/playlists/{pid}").json()["tracks"]] == ["spotify:s1", "youtube:y1"]
        assert c.delete(f"/api/playlists/{pid}/tracks", params={"id": "youtube:y1"}).status_code == 200
        assert c.delete("/api/library/likes", params={"id": "youtube:y1"}).status_code == 200
        assert c.get("/api/playlists/999").status_code == 404


def test_match_score_penalises_live_and_duration():
    meta = T("spotify", "s", "Hello", "Adele", 295)
    good, live = T("youtube", "g", "Hello", "Adele", 296), T("youtube", "l", "Hello (Live)", "Adele", 400)
    assert match_score(meta, good) > 0.9 > match_score(meta, live)


def test_cors_for_artifact_origin_and_private_network(tmp_path):
    with make_client(tmp_path, {"youtube": Fake("youtube")}) as c:
        h = {"Origin": "https://abc123.claudeusercontent.com", "Access-Control-Request-Method": "POST",
             "Access-Control-Request-Private-Network": "true"}
        r = c.options("/api/resolve", headers=h)
        assert r.headers["access-control-allow-origin"] == h["Origin"]
        assert r.headers["access-control-allow-private-network"] == "true"
        assert "access-control-allow-origin" not in c.options("/api/resolve", headers={**h, "Origin": "https://evil.example"}).headers


def test_static_player_served_at_root(tmp_path):
    (tmp_path / "index.html").write_text("<html>player</html>")
    s = Settings(db_path=str(tmp_path / "t.db"), prewarm_matches=False, static_dir=str(tmp_path))
    with TestClient(create_app(s, lambda c, st: {"youtube": Fake("youtube")})) as c:
        assert "player" in c.get("/").text and c.get("/api/health").json() == {"ok": True}
