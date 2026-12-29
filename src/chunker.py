"""Pure-HTTP HTML -> Clean Markdown converter and overlapping RAG chunker (stdlib only)."""

from __future__ import annotations

import html as html_lib
import re
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any

SKIP_TAGS = {"script", "style", "noscript", "nav", "footer", "header", "aside", "svg", "form", "iframe"}
HEADING_MAP = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "##### ", "h6": "###### "}
BLANK_LINES_RE = re.compile(r"\n{3,}")
MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")


class _MarkdownExtractor(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.skip_depth = 0
        self.in_title = False
        self.in_pre = False
        self.in_code = False
        self.in_heading: str | None = None
        self.title_parts: list[str] = []
        self.md_parts: list[str] = []
        self.headings: list[str] = []
        self.heading_buf: list[str] = []
        self.links: list[str] = []
        self.current_href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_dict = dict(attrs)
        if t == "title":
            self.in_title = True
            return
        if t in SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if t in HEADING_MAP:
            self.in_heading = t
            self.heading_buf = []
            self.md_parts.append(f"\n\n{HEADING_MAP[t]}")
        elif t == "pre":
            self.in_pre = True
            self.md_parts.append("\n\n```\n")
        elif t == "code" and not self.in_pre:
            self.in_code = True
            self.md_parts.append("`")
        elif t == "li":
            self.md_parts.append("\n- ")
        elif t in ("p", "div", "section", "article", "blockquote", "tr"):
            self.md_parts.append("\n\n")
        elif t == "br":
            self.md_parts.append("\n")
        elif t == "a":
            href = (attr_dict.get("href") or "").strip()
            if href and not href.startswith(("#", "mailto:", "javascript:", "tel:")):
                abs_url = urllib.parse.urljoin(self.base_url, href)
                abs_url = abs_url.split("#")[0]
                if abs_url.startswith(("http://", "https://")):
                    self.links.append(abs_url)
                    self.current_href = abs_url

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
            return
        if t in SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return
        if t in HEADING_MAP and self.in_heading == t:
            h_text = " ".join("".join(self.heading_buf).split())
            if h_text and len(self.headings) < 40:
                self.headings.append(h_text)
            self.in_heading = None
            self.md_parts.append("\n\n")
        elif t == "pre" and self.in_pre:
            self.in_pre = False
            self.md_parts.append("\n```\n\n")
        elif t == "code" and self.in_code:
            self.in_code = False
            self.md_parts.append("`")
        elif t == "a":
            self.current_href = None

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.skip_depth > 0:
            return
        if self.in_pre:
            self.md_parts.append(data)
            return
        cleaned = MULTI_SPACE_RE.sub(" ", data.replace("\r", " "))
        if self.in_heading:
            self.heading_buf.append(cleaned)
        self.md_parts.append(cleaned)

    def get_result(self) -> tuple[str, str, list[str], list[str]]:
        title = " ".join("".join(self.title_parts).split()).strip()
        raw_md = html_lib.unescape("".join(self.md_parts))
        lines = [line.rstrip() for line in raw_md.split("\n")]
        md = BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()
        dedup_links = list(dict.fromkeys(self.links))
        return title, md, self.headings, dedup_links


def _chunk_markdown(text: str, chunk_size: int, overlap: int) -> list[str]:
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    step_back = min(overlap, max(0, chunk_size // 3))

    while start < len(text):
        end = min(len(text), start + chunk_size)
        if end < len(text):
            # Prefer cutting cleanly at paragraph or line boundaries
            para_cut = text.rfind("\n\n", start + chunk_size // 2, end)
            line_cut = text.rfind("\n", start + chunk_size // 2, end)
            space_cut = text.rfind(" ", start + chunk_size // 2, end)
            for candidate in (para_cut, line_cut, space_cut):
                if candidate > start:
                    end = candidate
                    break
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(start + 1, end - step_back)

    return chunks


def _fetch_html(url: str) -> str | None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "rag-docs-to-markdown-chunker/1.0 (+https://apify.com)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "html" not in ctype and "text" not in ctype:
            return None
        return resp.read().decode("utf-8", errors="replace")


def crawl_and_chunk(actor_input: dict[str, Any]) -> list[dict[str, Any]]:
    raw_starts = actor_input.get("startUrls") or []
    start_urls: list[str] = []
    for entry in raw_starts:
        if isinstance(entry, dict) and entry.get("url"):
            start_urls.append(str(entry["url"]).strip())
        elif isinstance(entry, str) and entry.strip():
            start_urls.append(entry.strip())

    max_pages = int(actor_input.get("maxPages", 10))
    same_domain = bool(actor_input.get("sameDomainOnly", True))
    chunk_size = int(actor_input.get("chunkSizeChars", 1800))
    overlap = int(actor_input.get("chunkOverlapChars", 200))

    allowed_domains = {urllib.parse.urlparse(u).netloc.lower() for u in start_urls if u.startswith("http")}
    queue: deque[str] = deque(start_urls)
    visited: set[str] = set()
    output_chunks: list[dict[str, Any]] = []
    pages_done = 0

    while queue and pages_done < max_pages:
        url = queue.popleft()
        if url in visited:
            continue
        visited.add(url)

        try:
            body = _fetch_html(url)
        except Exception as exc:  # noqa: BLE001
            print(f"[chunker] Failed fetching {url}: {exc}")
            continue
        if not body:
            continue

        parser = _MarkdownExtractor(url)
        parser.feed(body)
        title, md, headings, links = parser.get_result()
        if len(md) < 40:
            continue

        pages_done += 1
        chunks = _chunk_markdown(md, chunk_size, overlap)
        now_iso = datetime.now(timezone.utc).isoformat()
        for idx, ch in enumerate(chunks, start=1):
            output_chunks.append(
                {
                    "sourceUrl": url,
                    "title": title or url,
                    "chunkIndex": idx,
                    "totalChunks": len(chunks),
                    "estTokens": max(1, round(len(ch) / 4)),
                    "wordCount": len(ch.split()),
                    "headings": headings[:8],
                    "markdown": ch,
                    "collectedAt": now_iso,
                }
            )

        for link in links:
            if link in visited:
                continue
            if same_domain and urllib.parse.urlparse(link).netloc.lower() not in allowed_domains:
                continue
            if link.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".zip", ".css", ".js")):
                continue
            queue.append(link)

    print(f"[chunker] Crawled {pages_done} pages -> {len(output_chunks)} clean RAG chunks.")
    return output_chunks
