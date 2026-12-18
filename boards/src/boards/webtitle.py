"""
Reading the title of a web page from its link.

The Agent adds a card from a link alone, so the title comes from the page
itself. Two sites have an API that names a video exactly as the site shows
it. Every other page is read for its og:title or its title tag.

The requests go through the proxy the system names. urllib only reads the
environment, and a NO_PROXY variable alone makes it skip the system
settings, so both are merged here.
"""

from __future__ import annotations

import html
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from urllib.parse import ParseResult, parse_qs, urlencode, urlparse

TIMEOUT_SECONDS = 8
# A page names its title well within this many bytes.
MAX_PAGE_BYTES = 256 * 1024
MAX_TITLE_CHARS = 200
# Sites that answer only a browser's name, or answer scripts alone.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
YOUTUBE_OEMBED = "https://www.youtube.com/oembed"
BILIBILI_VIEW = "https://api.bilibili.com/x/web-interface/view"

_META_TAG = re.compile(r"<meta\s([^>]*)>", re.I)
_ATTR = re.compile(r"""([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
_TITLE_TAG = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_CHARSET = re.compile(rb"""charset\s*=\s*["']?([A-Za-z0-9_\-]+)""", re.I)
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_VIDEO_PATH = re.compile(r"^/(?:shorts|embed|live|v)/([A-Za-z0-9_-]+)")
_BVID = re.compile(r"BV[0-9A-Za-z]{10}")
_TITLE_META = ("og:title", "twitter:title")


class TitleError(Exception):
    """A title could not be read from a link, with a message that says why."""


# --- Proxies -------------------------------------------------------------------


def _system_proxies() -> dict[str, str]:
    """The proxies the system settings name, which urllib reads on its own only when the environment is silent."""
    reader = {"darwin": "getproxies_macosx_sysconf", "win32": "getproxies_registry"}.get(sys.platform)
    return getattr(urllib.request, reader, dict)() if reader else {}


def _proxies() -> dict[str, str]:
    """The proxies of the environment, with the ones of the system settings filled in where it names none."""
    return {**_system_proxies(), **urllib.request.getproxies_environment()}


# --- Requests ------------------------------------------------------------------


def _inflate(body: bytes, encoding: str) -> bytes:
    """The body of a response without the compression the server sent it with."""
    try:
        if encoding == "gzip":
            return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body)
        if encoding == "deflate":
            try:
                return zlib.decompressobj().decompress(body)
            except zlib.error:
                return zlib.decompressobj(-zlib.MAX_WBITS).decompress(body)
    except zlib.error:
        return body
    return body


def _open(url: str, accept: str, timeout: float) -> tuple[bytes, str | None]:
    """The body of one GET request and the charset its header names, or TitleError."""
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "gzip, deflate"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(_proxies()))
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_PAGE_BYTES)
            charset = response.headers.get_content_charset()
            encoding = response.headers.get("Content-Encoding", "").strip().lower()
    except urllib.error.HTTPError as error:
        raise TitleError(f"网站返回了 HTTP {error.code}") from error
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        raise TitleError(f"连不上这个链接：{error}") from error
    return _inflate(body, encoding), charset


def _json_title(url: str, path: tuple[str, ...], timeout: float) -> str:
    """One field of a JSON answer, as a title."""
    body, _ = _open(url, "application/json", timeout)
    try:
        value = json.loads(body.decode("utf-8", errors="replace"))
        for key in path:
            value = value[key]
    except (ValueError, KeyError, IndexError, TypeError):
        raise TitleError("接口没有返回标题") from None
    title = _clean_title(str(value))
    if not title:
        raise TitleError("接口没有返回标题")
    return title


def _page_title(url: str, timeout: float) -> str:
    """The title of a page from its markup: its og:title first, then its title tag."""
    body, charset = _open(url, "text/html,application/xhtml+xml", timeout)
    title = _title_from_html(_decode(body, charset))
    if not title:
        raise TitleError("页面没有标题")
    return title


# --- Markup --------------------------------------------------------------------


def _decode(body: bytes, charset: str | None) -> str:
    """The page as text, in the charset its header or its own markup names."""
    declared = _CHARSET.search(body[:4096])
    for encoding in (charset, declared[1].decode("ascii") if declared else None, "utf-8", "gb18030"):
        if not encoding:
            continue
        try:
            return body.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


def _attrs(source: str) -> dict[str, str]:
    """The attributes of one tag by their lower case name."""
    return {name.casefold(): next((value for value in groups if value), "") for name, *groups in _ATTR.findall(source)}


def _clean_title(text: str) -> str:
    """A title as one line of plain text, without control characters or entities."""
    flat = re.sub(r"[\x00-\x1f\x7f\u200b]", " ", html.unescape(text))
    return re.sub(r"\s+", " ", flat).strip()[:MAX_TITLE_CHARS].strip()


def _title_from_html(page: str) -> str:
    """The first title a page names: its og:title, its twitter:title or its title tag. Empty when it names none."""
    candidates: list[str] = []
    for match in _META_TAG.finditer(page):
        attrs = _attrs(match[1])
        if (attrs.get("property") or attrs.get("name")) in _TITLE_META:
            candidates.append(attrs.get("content", ""))
    match = _TITLE_TAG.search(page)
    if match:
        candidates.append(match[1])
    for candidate in candidates:
        title = _clean_title(candidate)
        if title:
            return title
    return ""


def _video_id(link: ParseResult) -> str | None:
    """The id of the video a YouTube link names, or None when the link is not one of a video."""
    if link.netloc.casefold() == "youtu.be":
        candidate = link.path.strip("/").split("/")[0]
    else:
        match = _VIDEO_PATH.match(link.path)
        candidate = match[1] if match else parse_qs(link.query).get("v", [""])[0]
    return candidate if _VIDEO_ID.match(candidate) else None


def _bvid(link: ParseResult) -> str | None:
    """The BV number of the video a Bilibili link names, or None when the link has none."""
    match = _BVID.search(link.path + link.query)
    return match[0] if match else None


# --- Entry point ---------------------------------------------------------------


def fetch_title(url: str, timeout: float = TIMEOUT_SECONDS) -> str:
    """The title of the page a link points at, or TitleError saying why it could not be read.

    YouTube and Bilibili are asked through their APIs, which name a video
    the way the site does, and their page is read when the API does not
    answer. Every other link goes straight to its page.
    """
    # Every request of one call shares the timeout, so a fallback never waits twice.
    deadline = time.monotonic() + timeout
    link = urlparse(url)
    host = link.netloc.split("@")[-1].split(":")[0].casefold()

    def left() -> float:
        return max(deadline - time.monotonic(), 0.5)

    if host == "youtu.be" or host.endswith("youtube.com"):
        video = _video_id(link)
        target = f"https://www.youtube.com/watch?v={video}" if video else url
        query = urlencode({"url": target, "format": "json"})
        try:
            return _json_title(f"{YOUTUBE_OEMBED}?{query}", ("title",), left())
        except TitleError:
            return _page_title(url, left())
    if host.endswith("bilibili.com"):
        bvid = _bvid(link)
        if bvid:
            try:
                return _json_title(f"{BILIBILI_VIEW}?{urlencode({'bvid': bvid})}", ("data", "title"), left())
            except TitleError:
                pass
        return _page_title(url, left())
    return _page_title(url, left())
