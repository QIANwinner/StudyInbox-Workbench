"""arXiv paper PDF fetcher and general web article text extractor."""
import html
import ipaddress
import re
import socket
import textwrap
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import courses


def _pdf():
    import pymupdf
    return pymupdf


def __getattr__(name):
    if name == "pdf":
        m = _pdf()
        globals()["pdf"] = m
        return m
    raise AttributeError(name)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


def _is_public_host(host: str) -> bool:
    if not host:
        return False
    low = host.lower().strip("[]")
    if low in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or low.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(low)
        return ip.is_global
    except ValueError:
        return "." in low


def canonical_arxiv(raw: str) -> str:
    u = urlsplit((raw or "").strip())
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or host not in ("arxiv.org", "www.arxiv.org", "ar5iv.labs.arxiv.org"):
        return ""
    m = re.match(r"^/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?|[a-z-]+(?:\.[A-Z]{2})?/[0-9]{7}(?:v\d+)?)(?:\.pdf)?/?$", u.path)
    if not m:
        return ""
    return "https://arxiv.org/abs/" + m.group(1)


def canonical_web(raw: str) -> str:
    """Canonicalize a non-video, non-arXiv public web article URL."""
    s = (raw or "").strip()
    if courses.canonical(s) or canonical_arxiv(s):
        return ""
    u = urlsplit(s)
    if u.scheme not in ("http", "https") or u.username or u.password:
        return ""
    if not _is_public_host(u.hostname or ""):
        return ""
    # Strip fragment only; preserve path & query
    return u._replace(fragment="").geturl()


def classify_url(raw: str) -> tuple[str, str]:
    """Return (kind, canonical_url) where kind in {'youtube','bilibili','arxiv','web',''}."""
    vid = courses.canonical(raw)
    if vid:
        return ("youtube" if "youtu" in vid else "bilibili"), vid
    arx = canonical_arxiv(raw)
    if arx:
        return "arxiv", arx
    web = canonical_web(raw)
    if web:
        return "web", web
    return "", ""


def extract_all_links(text: str) -> list[tuple[str, str]]:
    """Extract all supported links (YouTube, Bilibili, arXiv, Web articles) preserving order and deduping."""
    seen = set()
    out = []
    for r in re.findall(r'https?://[^\s<>"，。；【】（）]+', text or ""):
        cleaned = r.rstrip(").,;!?]}'\"")
        kind, url = classify_url(cleaned)
        if kind and url not in seen:
            seen.add(url)
            out.append((kind, url))
    return out


def fetch_arxiv_title(arxiv_id: str) -> str:
    try:
        req = Request(f"https://export.arxiv.org/api/query?id_list={arxiv_id}", headers={"User-Agent": UA})
        with urlopen(req, timeout=15) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        entry = root.find("a:entry", ns)
        if entry is not None:
            t = entry.findtext("a:title", default="", namespaces=ns)
            t = " ".join(t.split())
            if t:
                return t[:120]
    except Exception:
        pass
    return f"arXiv_{arxiv_id}"


class ArxivDoc:
    """Wrapper around a downloaded arXiv PDF carrying readable paper title & source URL."""

    needs_pass = False

    def __init__(self, url: str, state: Path, put, get, say):
        self.url = url
        self.arxiv_id = url.split("/abs/")[-1]
        meta_file = state / "arxiv.meta.json"
        pdf_file = state / "arxiv.pdf"
        if meta_file.is_file():
            self.title = get(meta_file).get("title", f"arXiv_{self.arxiv_id}")
        else:
            say(f"正在获取 arXiv 论文元信息：{self.arxiv_id}…")
            self.title = fetch_arxiv_title(self.arxiv_id)
            put(meta_file, {"title": self.title, "url": url, "id": self.arxiv_id})
        if not pdf_file.is_file() or pdf_file.stat().st_size < 1000:
            say(f"正在下载 arXiv 论文 PDF：{self.title[:50]}…")
            pdf_url = f"https://arxiv.org/pdf/{self.arxiv_id}.pdf"
            req = Request(pdf_url, headers={"User-Agent": UA})
            tmp = state / "arxiv.pdf.part"
            with urlopen(req, timeout=60) as resp:
                data = resp.read()
            if not data.startswith(b"%PDF") or len(data) < 1000:
                raise RuntimeError("未能从 arXiv 下载到有效的 PDF 文件。")
            tmp.write_bytes(data)
            tmp.replace(pdf_file)
        self._doc = _pdf().open(str(pdf_file))
        self.needs_pass = self._doc.needs_pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._doc.close()

    def __len__(self):
        return len(self._doc)

    def __getitem__(self, i):
        return self._doc[i]


class _ArticleExtractor(HTMLParser):
    SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "aside", "iframe", "form", "button"}
    BLOCK_TAGS = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "pre", "blockquote", "tr", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_title = False
        self.title_parts = []
        self.chunks = []
        self.buf = []

    def _flush(self):
        s = " ".join("".join(self.buf).split())
        if s:
            self.chunks.append(s)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if tag == "title":
            self.in_title = True
        if self.skip_depth == 0 and tag in self.BLOCK_TAGS:
            self._flush()
            if tag in ("h1", "h2", "h3"):
                self.buf.append("#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if tag == "title":
            self.in_title = False
        if self.skip_depth == 0 and tag in self.BLOCK_TAGS:
            self._flush()

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        if self.skip_depth == 0:
            self.buf.append(data)

    def result(self) -> tuple[str, str]:
        self._flush()
        title = " ".join("".join(self.title_parts).split())[:120]
        # Filter out ultra-short nav noise while preserving headings & content paragraphs
        lines = []
        seen = set()
        for c in self.chunks:
            if len(c) < 6 and not c.startswith("#"):
                continue
            if c in seen:
                continue
            seen.add(c)
            lines.append(c)
        return title, "\n\n".join(lines)


def _fetch_article(url: str) -> tuple[str, list[str]]:
    host = urlsplit(url).hostname or ""
    # DNS safety check to prevent private-network SSRF
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise RuntimeError("出于安全限制，仅支持抓取公网文章链接。")
    except RuntimeError:
        raise
    except Exception:
        pass

    req = Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8"})
    with urlopen(req, timeout=25) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        raw = resp.read(6 * 1024 * 1024)
    charset = "utf-8"
    m = re.search(r"charset=([a-zA-Z0-9_-]+)", ctype)
    if m:
        charset = m.group(1)
    text = raw.decode(charset, errors="replace")

    if "text/plain" in ctype or "markdown" in ctype:
        title = urlsplit(url).path.rsplit("/", 1)[-1] or host
        body = text.strip()
    else:
        parser = _ArticleExtractor()
        parser.feed(text)
        title, body = parser.result()
        title = title or host

    if len(body) < 80:
        raise RuntimeError("未能从该网页提取到足够正文（可能需要登录或纯前端动态渲染），建议另存为 PDF 投喂。")

    # Chunk into ~2600-char readable pages
    pages = []
    cur = []
    cur_len = 0
    for para in body.split("\n\n"):
        if cur and cur_len + len(para) > 2600:
            pages.append("\n\n".join(cur))
            cur = [para]
            cur_len = len(para)
        else:
            cur.append(para)
            cur_len += len(para) + 2
    if cur:
        pages.append("\n\n".join(cur))
    return html.unescape(title), pages[:40]


class _WebPage:
    def __init__(self, idx: int, text: str):
        self.idx = idx
        self.text = text
        self.rect = _pdf().Rect(0, 0, 940, 1160)

    def get_text(self) -> str:
        return self.text

    def get_pixmap(self, **opts):
        m_pdf = _pdf()
        with m_pdf.open() as tmp:
            p = tmp.new_page(width=940, height=1160)
            p.insert_text((30, 42), f"Section {self.idx + 1}", fontname="hebo", fontsize=20)
            lines = "\n".join(textwrap.wrap(self.text[:2500], width=54))
            p.insert_textbox(m_pdf.Rect(30, 80, 910, 1140), lines, fontname="china-s", fontsize=15, lineheight=1.35)
            return p.get_pixmap(**opts)


class WebArticleDoc:
    """Text-only document wrapper for public web articles & technical docs."""

    needs_pass = False
    text_only = True

    def __init__(self, url: str, state: Path, put, get, say):
        self.url = url
        cache = state / "article.data.json"
        if cache.is_file():
            info = get(cache)
            self.title = info["title"]
            self.pages = info["pages"]
        else:
            say(f"正在抓取网页文章正文：{url[:60]}…")
            self.title, self.pages = _fetch_article(url)
            put(cache, {"title": self.title, "url": url, "pages": self.pages})

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __len__(self):
        return len(self.pages)

    def __getitem__(self, i):
        return _WebPage(i, self.pages[i])


class LocalTextDoc:
    """Text-only document wrapper for local Markdown / quick-pasted text notes."""

    needs_pass = False
    text_only = True
    url = ""

    def __init__(self, src: Path):
        raw = src.read_bytes()
        text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", errors="replace").strip()
        if len(text) < 15:
            raise RuntimeError("文本笔记内容过短，请至少输入 15 个字符。")
        first_line = text.splitlines()[0].strip()
        self.title = first_line.lstrip("# ").strip()[:90] if first_line.startswith("#") else src.stem
        paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        pages = []
        cur = []
        cur_len = 0
        for para in paras:
            if cur and cur_len + len(para) > 2400:
                pages.append("\n\n".join(cur))
                cur = [para]
                cur_len = len(para)
            else:
                cur.append(para)
                cur_len += len(para) + 2
        if cur:
            pages.append("\n\n".join(cur))
        self.pages = pages[:40] or [text[:2400]]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __len__(self):
        return len(self.pages)

    def __getitem__(self, i):
        return _WebPage(i, self.pages[i])
