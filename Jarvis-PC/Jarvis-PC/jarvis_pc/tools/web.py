"""Web tools: open pages, search, and read a page as plain text."""
from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from html.parser import HTMLParser

from . import tool

_ENGINES = {
    "google": "https://www.google.com/search?q=",
    "youtube": "https://www.youtube.com/results?search_query=",
    "bing": "https://www.bing.com/search?q=",
    "duckduckgo": "https://duckduckgo.com/?q=",
    "maps": "https://www.google.com/maps/search/",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=",
}


def _normalize(url: str) -> str:
    url = str(url).strip()
    # "javascript:", "mailto:", "data:" ... have a scheme but no "//"; "localhost:3000" is a host and port.
    if re.match(r"^[a-z][a-z0-9+.-]*:(?!//)(?!\d+(?:/|$))", url, re.I):
        raise PermissionError("only http and https links can be opened")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I):
        url = "https://" + url
    parts = urllib.parse.urlparse(url)
    try:
        parts.port  # raises ValueError for a malformed port
    except ValueError:
        raise PermissionError("that is not a valid web address")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PermissionError("only http and https links can be opened")
    return url


@tool("open_url", "Open a web address in the default browser.", {"url": "web address, e.g. youtube.com"})
def open_url(ctx, url):
    url = _normalize(url)
    webbrowser.open(url)
    return f"Opened {url}"


@tool("web_search", "Search the web in the browser. Engines: google, youtube, bing, duckduckgo, maps, wikipedia.",
      {"query": "what to search for", "engine": "optional, default google"})
def web_search(ctx, query, engine="google"):
    base = _ENGINES.get(str(engine).strip().lower(), _ENGINES["google"])
    url = base + urllib.parse.quote_plus(str(query).strip())
    webbrowser.open(url)
    return f"Searched {str(engine).lower() if str(engine).lower() in _ENGINES else 'google'} for '{query}'."


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _check_public(url: str) -> None:
    host = urllib.parse.urlparse(url).hostname
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise PermissionError(f"could not resolve {host}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise PermissionError("pages on private or local addresses are not fetched")


@tool("read_webpage", "Download a web page and return its text (first part only).",
      {"url": "web address"}, readonly=True)
def read_webpage(ctx, url):
    url = _normalize(url)
    opener = urllib.request.build_opener(_NoRedirect)
    for _ in range(4):  # follow redirects by hand so every hop is checked
        _check_public(url)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Jarvis-PC"})
        try:
            with opener.open(req, timeout=10) as resp:
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read(500_000)
                charset = resp.headers.get_content_charset() or "utf-8"
            break
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = _normalize(urllib.parse.urljoin(url, e.headers["Location"]))
                continue
            return f"The page answered with HTTP {e.code}."
        except (urllib.error.URLError, OSError) as e:
            return f"Could not fetch the page: {e}"
    else:
        return "Too many redirects."
    text = raw.decode(charset, errors="replace")
    if "html" in ctype.lower() or "<html" in text[:500].lower():
        parser = _Text()
        parser.feed(text)
        text = " ".join(parser.parts)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:5000] + (" ... (cut)" if len(text) > 5000 else "")
