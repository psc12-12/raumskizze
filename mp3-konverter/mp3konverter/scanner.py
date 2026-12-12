"""Durchsucht Webseiten nach verlinkten bzw. eingebetteten Audio- und Videodateien."""

from __future__ import annotations

import html
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Callable, Optional
from urllib.parse import unquote, urldefrag, urljoin, urlparse

from .converter import AUDIO_EXTS, MEDIA_EXTS, VIDEO_EXTS, Cancelled, unique_path

USER_AGENT = "Mozilla/5.0 (compatible; MP3-Konverter/1.0)"
TIMEOUT = 20
MAX_PAGE_BYTES = 5 * 1024 * 1024

_EXT_PATTERN = "|".join(sorted((e[1:] for e in MEDIA_EXTS), key=len, reverse=True))
# URLs in Skripten/JSON/Playlisten, die auf eine Mediendatei enden
_QUOTED_URL_RE = re.compile(
    r"""["']([^"'\s<>]+?\.(?:%s)(?:\?[^"'\s<>]*)?)["']""" % _EXT_PATTERN, re.IGNORECASE)
_ABS_URL_RE = re.compile(
    r"""https?:(?:\\?/){2}[^\s"'<>]+?\.(?:%s)(?:\?[^\s"'<>]*)?(?![\w.])""" % _EXT_PATTERN, re.IGNORECASE)
_MEDIA_TYPES = ("audio/", "video/")


@dataclass
class MediaLink:
    url: str
    name: str
    kind: str  # "Audio", "Video" oder "Medium"
    source_page: str
    title: str = ""
    size: Optional[int] = None
    extra: dict = field(default_factory=dict)

    @property
    def ext(self) -> str:
        return PurePosixPath(urlparse(self.url).path).suffix.lower()


def _media_ext(url: str) -> str:
    path = urlparse(url).path
    return PurePosixPath(unquote(path)).suffix.lower()


def _kind(ext: str, mime: str = "") -> str:
    if ext in AUDIO_EXTS or mime.startswith("audio/"):
        return "Audio"
    if ext in VIDEO_EXTS or mime.startswith("video/"):
        return "Video"
    return "Medium"


def filename_from_url(url: str) -> str:
    name = PurePosixPath(unquote(urlparse(url).path)).name or "download"
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "download"


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.media: list[tuple[str, str, str]] = []   # (url, title, mime)
        self.pages: list[str] = []
        self.base: Optional[str] = None
        self.page_title = ""
        self._in_title = False
        self._anchor: Optional[dict] = None
        self._media_ctx: Optional[str] = None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "base" and a.get("href") and self.base is None:
            self.base = a["href"]
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            href = a.get("href", "")
            self._anchor = {"href": href, "text": "", "title": a.get("title", ""),
                            "type": a.get("type", "").lower(), "download": "download" in a}
        elif tag in ("audio", "video"):
            self._media_ctx = a.get("title", "")
            if a.get("src"):
                self.media.append((a["src"], self._media_ctx, tag + "/"))
        elif tag == "source" and a.get("src"):
            mime = a.get("type", "").lower() or (self._media_ctx is not None and "media/") or ""
            self.media.append((a["src"], self._media_ctx or "", mime))
        elif tag in ("embed", "object", "track"):
            src = a.get("src") or a.get("data")
            if src:
                self.media.append((src, a.get("title", ""), a.get("type", "").lower()))
        elif tag == "meta":
            prop = (a.get("property") or a.get("name") or "").lower()
            if prop in ("og:audio", "og:video", "og:audio:url", "og:video:url",
                        "og:audio:secure_url", "og:video:secure_url", "twitter:player:stream"):
                if a.get("content"):
                    self.media.append((a["content"], "", "media/"))
        elif tag == "link" and a.get("href"):
            if a.get("type", "").lower().startswith(_MEDIA_TYPES):
                self.media.append((a["href"], a.get("title", ""), a["type"].lower()))
        elif tag in ("iframe", "frame") and a.get("src"):
            self.pages.append(a["src"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._anchor is not None:
            anc = self._anchor
            self._anchor = None
            href = anc["href"]
            if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
                return
            title = (anc["title"] or anc["text"]).strip()
            if _media_ext(href) in MEDIA_EXTS or anc["type"].startswith(_MEDIA_TYPES):
                self.media.append((href, title, anc["type"]))
            else:
                self.pages.append(href)
        elif tag in ("audio", "video"):
            self._media_ctx = None

    def handle_data(self, data):
        if self._in_title:
            self.page_title += data
        if self._anchor is not None:
            self._anchor["text"] += data


def _fetch(url: str) -> tuple[str, str, str]:
    """Lädt eine Seite. Gibt (finale URL, Content-Type, Text) zurück."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        ctype = resp.headers.get("Content-Type", "")
        final = resp.geturl()
        if not ctype.lower().startswith(("text/", "application/xhtml", "application/xml",
                                         "application/rss", "application/atom", "application/json")) and ctype:
            return final, ctype, ""
        data = resp.read(MAX_PAGE_BYTES)
        charset = resp.headers.get_content_charset() or "utf-8"
    try:
        text = data.decode(charset, "replace")
    except LookupError:
        text = data.decode("utf-8", "replace")
    return final, ctype, text


def _normalize(url: str) -> str:
    return urldefrag(url)[0]


def scan_website(
    url: str,
    depth: int = 0,
    same_domain: bool = True,
    max_pages: int = 50,
    log: Optional[Callable[[str], None]] = None,
    found: Optional[Callable[[MediaLink], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> list[MediaLink]:
    """Durchsucht eine Webseite (und optional verlinkte Unterseiten) nach Mediendateien.

    depth=0: nur die angegebene Seite, depth=1: zusätzlich alle direkt verlinkten Seiten usw.
    """
    url = url.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url
    start_host = urlparse(url).netloc.lower()
    log = log or (lambda msg: None)

    results: dict[str, MediaLink] = {}
    visited: set[str] = set()
    queue: list[tuple[str, int]] = [(_normalize(url), 0)]

    def add(media_url: str, title: str, mime: str, page: str):
        media_url = _normalize(media_url)
        if not media_url.lower().startswith(("http://", "https://")):
            return
        if media_url in results:
            if title and not results[media_url].title:
                results[media_url].title = title
            return
        ext = _media_ext(media_url)
        link = MediaLink(
            url=media_url,
            name=filename_from_url(media_url),
            kind=_kind(ext, mime),
            source_page=page,
            title=" ".join(title.split())[:200],
        )
        results[media_url] = link
        if found:
            found(link)

    while queue and len(visited) < max_pages:
        if cancel_event is not None and cancel_event.is_set():
            raise Cancelled()
        page, level = queue.pop(0)
        if page in visited:
            continue
        visited.add(page)
        log(f"Lade Seite: {page}")
        try:
            final, ctype, text = _fetch(page)
        except urllib.error.HTTPError as e:
            log(f"  Fehler {e.code}: {e.reason}")
            continue
        except Exception as e:  # Netzwerkfehler, Zeitüberschreitung, ...
            log(f"  Fehler: {e}")
            continue
        visited.add(_normalize(final))

        if ctype.lower().startswith(_MEDIA_TYPES):
            add(final, "", ctype.lower(), page)
            continue
        if not text:
            continue

        parser = _LinkParser()
        try:
            parser.feed(text)
            parser.close()
        except Exception as e:
            log(f"  HTML konnte nicht vollständig gelesen werden: {e}")
        base = urljoin(final, parser.base) if parser.base else final
        page_title = " ".join(parser.page_title.split())

        before = len(results)
        for raw, title, mime in parser.media:
            add(urljoin(base, html.unescape(raw.strip())), title, mime, final)

        # Mediendateien, die nur in Skripten, JSON oder Playlisten stehen
        candidates = [m.group(1) for m in _QUOTED_URL_RE.finditer(text)]
        candidates += [m.group(0) for m in _ABS_URL_RE.finditer(text)]
        for raw in candidates:
            raw = html.unescape(raw.replace("\\/", "/"))
            if raw.startswith("//"):
                raw = urlparse(final).scheme + ":" + raw
            add(urljoin(base, raw), "", "", final)

        new = len(results) - before
        log(f"  {new} Mediendatei(en) gefunden" + (f" – „{page_title}“" if page_title else ""))

        if level < depth:
            for href in parser.pages:
                nxt = _normalize(urljoin(base, html.unescape(href.strip())))
                parsed = urlparse(nxt)
                if parsed.scheme not in ("http", "https"):
                    continue
                if same_domain and parsed.netloc.lower() != start_host:
                    continue
                if nxt not in visited:
                    queue.append((nxt, level + 1))

    if queue and len(visited) >= max_pages:
        log(f"Seitenlimit von {max_pages} erreicht – Suche beendet.")
    return list(results.values())


def fetch_size(link: MediaLink) -> Optional[int]:
    """Ermittelt die Dateigröße per HEAD-Anfrage (falls der Server sie meldet)."""
    req = urllib.request.Request(link.url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            length = resp.headers.get("Content-Length")
            link.size = int(length) if length and length.isdigit() else None
    except Exception:
        link.size = None
    return link.size


def download(
    url: str,
    dest_dir: str | Path,
    progress: Optional[Callable[[float], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    referer: Optional[str] = None,
) -> Path:
    """Lädt eine Datei herunter und gibt den lokalen Pfad zurück."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": USER_AGENT}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        name = filename_from_url(resp.geturl())
        disp = resp.headers.get("Content-Disposition", "")
        m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", disp, re.IGNORECASE)
        if m:
            name = filename_from_url("/" + m.group(1))
        if not Path(name).suffix:
            ctype = resp.headers.get_content_type()
            guess = {"audio/mpeg": ".mp3", "audio/ogg": ".ogg", "audio/wav": ".wav",
                     "audio/x-wav": ".wav", "audio/flac": ".flac", "audio/mp4": ".m4a",
                     "video/mp4": ".mp4", "video/webm": ".webm"}.get(ctype, "")
            name += guess
        target = unique_path(dest_dir / name)
        total = resp.headers.get("Content-Length")
        total = int(total) if total and total.isdigit() else 0
        done = 0
        part = target.with_name(target.name + ".part")
        try:
            with open(part, "wb") as fh:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise Cancelled()
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    if progress and total:
                        progress(min(done / total, 1.0))
            part.replace(target)
        except BaseException:
            try:
                part.unlink()
            except OSError:
                pass
            raise
    if progress:
        progress(1.0)
    return target
