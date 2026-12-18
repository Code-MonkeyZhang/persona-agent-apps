"""Reading a title from a link: the markup, the two video APIs and the proxies, all without the network."""

import gzip
import json
import zlib
from urllib.parse import urlencode

import pytest

from boards import webtitle

VIDEO = "https://www.youtube.com/watch?v=yIUOejRifIQ"
OEMBED = "https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DyIUOejRifIQ&format=json"
VIEW = "https://api.bilibili.com/x/web-interface/view?bvid=BV1zvCEzVE6F"


def _serve(monkeypatch, answers: dict[str, bytes | tuple[bytes, str | None]]):
    """Answer every request with the canned body whose marker is in its URL. Returns the calls it saw."""
    calls: list[tuple[str, str]] = []

    def fake_open(url: str, accept: str, timeout: float):
        calls.append((url, accept))
        for marker, body in answers.items():
            if marker in url:
                return body if isinstance(body, tuple) else (body, None)
        raise webtitle.TitleError("网站返回了 HTTP 404")

    monkeypatch.setattr(webtitle, "_open", fake_open)
    return calls


# --- YouTube and Bilibili -------------------------------------------------------


def test_a_youtube_link_is_named_by_the_oembed_api(monkeypatch):
    calls = _serve(monkeypatch, {"oembed": json.dumps({"title": "Obama on A.I."}).encode()})
    assert webtitle.fetch_title("https://youtu.be/yIUOejRifIQ?si=abc") == "Obama on A.I."
    assert calls == [(OEMBED, "application/json")]


@pytest.mark.parametrize("link", [
    "https://www.youtube.com/watch?v=yIUOejRifIQ&t=30s",
    "https://www.youtube.com/shorts/yIUOejRifIQ",
    "https://m.youtube.com/embed/yIUOejRifIQ",
    "https://music.youtube.com/live/yIUOejRifIQ",
])
def test_every_shape_of_a_youtube_link_names_the_same_video(monkeypatch, link):
    calls = _serve(monkeypatch, {"oembed": b'{"title": "Obama on A.I."}'})
    assert webtitle.fetch_title(link) == "Obama on A.I."
    assert [url for url, _ in calls] == [OEMBED]


def test_a_video_page_is_read_when_its_api_does_not_answer(monkeypatch):
    page = b"<html><head><meta property='og:title' content='The page title'></head></html>"
    calls = _serve(monkeypatch, {"oembed": b"<html>Not found</html>", "youtube.com/watch": page})
    assert webtitle.fetch_title(VIDEO) == "The page title"
    assert [url for url, _ in calls] == [OEMBED, VIDEO]
    # A link that names no video is handed to the API as it is, and its page is read when the API does not know it.
    playlist = "https://www.youtube.com/playlist?list=PL1"
    asked = f"{webtitle.YOUTUBE_OEMBED}?{urlencode({'url': playlist, 'format': 'json'})}"
    calls = _serve(monkeypatch, {"youtube.com/playlist": page})
    assert webtitle.fetch_title(playlist) == "The page title"
    assert [url for url, _ in calls] == [asked, playlist]


def test_a_bilibili_link_is_named_by_its_view_api(monkeypatch):
    body = json.dumps({"code": 0, "message": "0", "data": {"title": "我们给 Harness 写了篇 Paper"}}).encode()
    calls = _serve(monkeypatch, {"x/web-interface/view": body})
    link = "https://www.bilibili.com/video/BV1zvCEzVE6F/?p=1&vd_source=x"
    assert webtitle.fetch_title(link) == "我们给 Harness 写了篇 Paper"
    assert calls == [(VIEW, "application/json")]


def test_a_bilibili_page_is_read_when_the_api_knows_nothing(monkeypatch):
    page = "<html><head><title>哔哩哔哩</title></head></html>".encode()
    calls = _serve(monkeypatch, {"x/web-interface/view": b'{"code": -404, "data": None}', "b23.tv": page})
    assert webtitle.fetch_title("https://b23.tv/abc123") == "哔哩哔哩"
    # A short link carries no BV number, so it is never asked from the API.
    assert [url for url, _ in calls] == ["https://b23.tv/abc123"]
    calls = _serve(monkeypatch, {"x/web-interface/view": b'{"code": -404, "data": None}', "bilibili.com/video": page})
    assert webtitle.fetch_title("https://www.bilibili.com/video/BV1zvCEzVE6F/") == "哔哩哔哩"
    assert [url for url, _ in calls] == [VIEW, "https://www.bilibili.com/video/BV1zvCEzVE6F/"]


# --- Any other page ----------------------------------------------------------------


def test_a_page_is_named_by_its_og_title_and_otherwise_by_its_title_tag(monkeypatch):
    page = "<html><head><meta content=\"Behind\" property='og:title'><title>  Only\n a   title </title></head></html>"
    _serve(monkeypatch, {"example.com": page.encode()})
    assert webtitle.fetch_title("https://example.com/a") == "Behind"
    _serve(monkeypatch, {"example.com": page.replace("Behind", "").encode()})
    assert webtitle.fetch_title("https://example.com/b") == "Only a title"


def test_entities_are_resolved_and_a_long_title_is_cut(monkeypatch):
    page = "<title>A &#39;quoted&#39; &amp; long title</title>"
    _serve(monkeypatch, {"example.com": page.encode()})
    assert webtitle.fetch_title("https://example.com/a") == "A 'quoted' & long title"
    _serve(monkeypatch, {"example.com": f"<title>{'x' * 400}</title>".encode()})
    assert len(webtitle.fetch_title("https://example.com/b")) == webtitle.MAX_TITLE_CHARS


def test_the_charset_comes_from_the_header_or_from_the_markup(monkeypatch):
    chinese = "<html><head><title>少数派</title></head></html>"
    _serve(monkeypatch, {"example.com": (chinese.encode("gb18030"), "gb18030")})
    assert webtitle.fetch_title("https://example.com/a") == "少数派"
    _serve(monkeypatch, {"example.com": '<html><head><meta charset="gbk"></head><body><title>少数派</title></body></html>'.encode("gbk")})
    assert webtitle.fetch_title("https://example.com/b") == "少数派"
    # A page that is not valid in any charset it names still comes back as text.
    _serve(monkeypatch, {"example.com": (b"<title>Caf\xe9</title>", "utf-8")})
    assert webtitle.fetch_title("https://example.com/c").startswith("Caf")


def test_an_unreadable_link_says_why(monkeypatch):
    _serve(monkeypatch, {"example.com": b"<html><head></head><body>nothing</body></html>"})
    with pytest.raises(webtitle.TitleError, match="页面没有标题"):
        webtitle.fetch_title("https://example.com/empty")
    _serve(monkeypatch, {"oembed": b"<html>Not found</html>", "youtube.com/watch": b""})
    with pytest.raises(webtitle.TitleError, match="页面没有标题"):
        webtitle.fetch_title(VIDEO)


def test_every_request_of_one_call_shares_one_timeout(monkeypatch):
    seen: list[float] = []

    def fake_open(url: str, accept: str, timeout: float):
        seen.append(timeout)
        raise webtitle.TitleError("网站返回了 HTTP 404")

    monkeypatch.setattr(webtitle, "_open", fake_open)
    with pytest.raises(webtitle.TitleError):
        webtitle.fetch_title(VIDEO, timeout=6)
    assert len(seen) == 2 and 0 < seen[1] <= seen[0] <= 6


# --- The wire level -----------------------------------------------------------------


@pytest.mark.parametrize("body", [b"", b"<title>x</title>" * 50])
def test_a_compressed_body_comes_back_as_it_was_sent(body):
    maker = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    assert webtitle._inflate(gzip.compress(body), "gzip") == body
    assert webtitle._inflate(zlib.compress(body), "deflate") == body
    assert webtitle._inflate(maker.compress(body) + maker.flush(), "deflate") == body
    assert webtitle._inflate(body, "identity") == body
    assert webtitle._inflate(b"not gzip", "gzip") == b"not gzip"


def test_the_proxies_of_the_environment_are_completed_by_the_ones_of_the_system(monkeypatch):
    system = {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}
    monkeypatch.setattr(webtitle, "_system_proxies", lambda: system)
    monkeypatch.setattr(webtitle.urllib.request, "getproxies_environment", lambda: {"no": "localhost"})
    assert webtitle._proxies() == {**system, "no": "localhost"}
    # A proxy the environment names wins over the one the system names.
    monkeypatch.setattr(webtitle.urllib.request, "getproxies_environment", lambda: {"https": "http://127.0.0.1:1"})
    assert webtitle._proxies()["https"] == "http://127.0.0.1:1"
