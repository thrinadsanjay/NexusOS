"""An application's README for its page in Nexus Applications.

Installed applications have the release README on disk (lifecycle keeps README.md in
``release/``). Before install it is read from GitHub at the pinned commit (``source_ref``),
or the default branch for image-only entries whose homepage is a GitHub repository, and
cached per commit. The text is cleaned for display: images, badges and raw HTML are removed
(nothing on the page loads a remote resource) and relative links point at GitHub.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import httpx

from nexus_core import paths
from nexus_core.apps.registry import AppDefinition

GITHUB_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")
MAX_BYTES = 256 * 1024
MAX_CHARS = 60_000
NEGATIVE_TTL = 3600  # a README that could not be fetched is retried after an hour


def github_repo(app: AppDefinition) -> tuple[str, str] | None:
    for url in ((app.deployment.source_repo if app.deployment else None), app.homepage):
        m = GITHUB_RE.match(url or "")
        if m:
            return m.group(1), m.group(2)
    return None


def _ref(app: AppDefinition) -> str:
    ref = app.deployment.source_ref if app.deployment and app.deployment.source_repo else ""
    return ref if ref and REF_RE.match(ref) else "HEAD"


def links(app: AppDefinition) -> dict:
    """Web links for the page: repository, the pinned commit and the README there."""
    repo = github_repo(app)
    if not repo:
        return {"repository": app.homepage or "", "commit": "", "readme": ""}
    base = f"https://github.com/{repo[0]}/{repo[1]}"
    ref = _ref(app)
    return {
        "repository": base,
        "commit": f"{base}/tree/{ref}" if ref != "HEAD" else "",
        "readme": f"{base}/blob/{ref}/README.md",
    }


def clean(text: str, blob_base: str = "") -> str:
    """Markdown fit for QML's MarkdownText: no images or HTML, absolute links."""
    out, fence = [], False
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<(picture|svg|video|script|style)\b.*?</\1>", "", text, flags=re.S | re.I)
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            out.append(line)
            continue
        if fence:
            out.append(line)
            continue
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)  # images (and badge images)
        line = re.sub(r"!\[[^\]]*\]\[[^\]]*\]", "", line)
        line = re.sub(r"\[\s*\]\([^)]*\)", "", line)  # links left empty by a removed badge
        line = re.sub(r"<[^>]+>", "", line)  # raw HTML tags; their text stays
        if blob_base:
            line = re.sub(
                r"\]\((?!https?://|mailto:|#)([^)\s]+)\)", lambda m: f"]({blob_base}/{m.group(1).lstrip('./')})", line
            )
        out.append(line)
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    if len(cleaned) > MAX_CHARS:
        cleaned = cleaned[:MAX_CHARS].rsplit("\n", 1)[0] + "\n\n…"
    return cleaned


# Qt rich text understands a subset of HTML 4 + CSS: every element gets inline styles. Colours
# and the code font are placeholders the page fills from its theme (@TEXT@, @MUTED@, @ACCENT@,
# @CODEBG@, @BORDER@, @MONO@), so the same HTML suits the light and the dark theme.
_STYLES = {
    "h1": "font-size:22px; font-weight:600; margin-top:2px; margin-bottom:10px;",
    "h2": "font-size:17px; font-weight:600; margin-top:20px; margin-bottom:8px;",
    "h3": "font-size:15px; font-weight:600; margin-top:16px; margin-bottom:6px;",
    "h4": "font-size:13px; font-weight:600; margin-top:12px; margin-bottom:4px;",
    "p": "margin-top:0px; margin-bottom:10px; line-height:140%;",
    "ul": "margin-top:0px; margin-bottom:10px;",
    "ol": "margin-top:0px; margin-bottom:10px;",
    "li": "margin-bottom:4px; line-height:140%;",
    "blockquote": "color:@MUTED@; margin-left:12px; margin-bottom:10px;",
    "a": "color:@ACCENT@; text-decoration:none;",
    "code": "font-family:@MONO@; background-color:@CODEBG@;",
    "th": "background-color:@CODEBG@; font-weight:600;",
}


def to_html(markdown: str) -> str:
    """HTML for a QML Text in RichText mode, from cleaned Markdown (raw HTML is escaped)."""
    try:
        from markdown_it import MarkdownIt
    except ImportError:  # python3-markdown-it missing: the page shows the Markdown as text
        return ""
    md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable(["table", "strikethrough"])
    html = md.render(markdown)
    html = re.sub(  # code blocks: a shaded box (Qt has no padding on <pre>)
        r"<pre><code[^>]*>(.*?)</code></pre>",
        lambda m: (
            '<table width="100%" cellpadding="10" cellspacing="0" bgcolor="@CODEBG@" style="margin-bottom:12px;">'
            '<tr><td><pre style="font-family:@MONO@; white-space:pre-wrap; margin:0px;">'
            + m.group(1).rstrip("\n")
            + "</pre></td></tr></table>"
        ),
        html,
        flags=re.S,
    )
    html = html.replace(
        "<table>",
        '<table width="100%" border="1" cellpadding="6" cellspacing="0" '
        'style="border-color:@BORDER@; border-style:solid; margin-bottom:12px;">',
    )
    for tag, style in _STYLES.items():
        html = re.sub(rf"<{tag}(?=[ >])", f'<{tag} style="{style}"', html)
    return html


def _cache(app: AppDefinition) -> Path:
    d = paths.data_dir() / "cache" / "readme"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d / f"{app.id}-{_ref(app).replace('/', '_')[:60]}.md"


def read(app: AppDefinition, installed_dir: Path | None = None, transport=None) -> dict:
    """{"text", "source": "release"|"github"|"", "url"}; text is "" when there is none."""
    url = links(app)["readme"]
    repo = github_repo(app)
    blob = url.rsplit("/", 1)[0] if url else ""
    if installed_dir is not None:
        local = installed_dir / "release" / "README.md"
        if local.is_file():
            return _result(clean(local.read_text(errors="replace")[:MAX_BYTES], blob), "release", url)
    if not repo:
        return _result("", "", "")
    cache = _cache(app)
    if cache.is_file():
        body = cache.read_text(errors="replace")
        fresh = time.time() - cache.stat().st_mtime < NEGATIVE_TTL
        if body or fresh:
            return _result(clean(body, blob), "github" if body else "", url)
    raw = f"https://raw.githubusercontent.com/{repo[0]}/{repo[1]}/{_ref(app)}/README.md"
    body = ""
    try:
        with httpx.Client(transport=transport, timeout=8, follow_redirects=True) as client:
            r = client.get(raw)
            if r.status_code == 200 and len(r.content) <= MAX_BYTES:
                body = r.text
    except httpx.HTTPError:
        return _result("", "", url)  # offline: try again next time
    cache.write_text(body)  # empty: none there (retried after NEGATIVE_TTL)
    return _result(clean(body, blob), "github" if body else "", url)


def _result(text: str, source: str, url: str) -> dict:
    return {"text": text, "html": to_html(text) if text else "", "source": source, "url": url}
