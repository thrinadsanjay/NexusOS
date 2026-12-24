"""README and links on an application's page (Nexus Applications)."""

from __future__ import annotations

import httpx
from nexus_core.apps import readme
from nexus_core.apps.registry import AppDefinition

SHA = "7a0df1b1453eda740247b31711daf712a96f26d7"


def _app(**deployment) -> AppDefinition:
    data = {"id": "demo", "name": "Demo", "version": "1", "summary": "s", "status": "experimental"}
    if deployment:
        data["deployment"] = {"project": "nexus-demo", **deployment}
    else:
        data.update(status="planned", status_reason="later", homepage="https://github.com/acme/demo")
    return AppDefinition(**data)


def test_clean_drops_images_html_and_absolutises_links():
    raw = (
        '<p align="center"><img src="https://evil.example/t.png"></p>\n'
        "[![CI](https://x/badge.svg)](https://x/actions) ![logo](docs/logo.png)\n"
        "<!-- hidden -->See [docs](docs/setup.md), [site](https://acme.dev) and [top](#install).\n"
        "```html\n<b>kept in code</b>\n```\n"
    )
    out = readme.clean(raw, "https://github.com/acme/demo/blob/abc")
    assert "img" not in out and "evil" not in out and "badge" not in out and "logo" not in out
    assert "hidden" not in out and "<p" not in out
    assert "[docs](https://github.com/acme/demo/blob/abc/docs/setup.md)" in out
    assert "[site](https://acme.dev)" in out and "[top](#install)" in out
    assert "<b>kept in code</b>" in out


def test_read_fetches_the_pinned_commit_once_and_prefers_the_release_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUSOS_DATA_DIR", str(tmp_path / "data"))
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, text="# Demo\n\nHello ![x](y.png)")

    app = _app(source_repo="https://github.com/acme/demo", source_ref=SHA, upstream_compose="compose.yml")
    links = readme.links(app)
    assert links["commit"] == f"https://github.com/acme/demo/tree/{SHA}"
    got = readme.read(app, transport=httpx.MockTransport(handler))
    assert got["text"] == "# Demo\n\nHello" and got["source"] == "github"
    assert seen == [f"https://raw.githubusercontent.com/acme/demo/{SHA}/README.md"]
    assert readme.read(app, transport=httpx.MockTransport(handler))["text"] == "# Demo\n\nHello"
    assert len(seen) == 1, "cached per commit"
    installed = tmp_path / "app"
    (installed / "release").mkdir(parents=True)
    (installed / "release" / "README.md").write_text("# Release copy")
    assert readme.read(app, installed)["source"] == "release"


def test_read_without_github_or_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUSOS_DATA_DIR", str(tmp_path / "data"))
    local = AppDefinition(id="localapp", name="X", version="1", summary="s", status="planned", status_reason="r")
    assert readme.read(local) == {"text": "", "html": "", "source": "", "url": ""}

    def down(request):
        raise httpx.ConnectError("offline")

    app = _app()
    assert readme.links(app)["readme"] == "https://github.com/acme/demo/blob/HEAD/README.md"
    got = readme.read(app, transport=httpx.MockTransport(down))
    assert got["text"] == "" and got["url"]
    # offline is not cached: the next open tries again
    got = readme.read(app, transport=httpx.MockTransport(lambda r: httpx.Response(200, text="Hi")))
    assert got["text"] == "Hi"


def test_html_is_styled_for_qt_and_escapes_html():
    html = readme.to_html(
        "# Title\n\nText with `code` and [a](https://x.dev).\n\n```sh\nls <dir>\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
    )
    assert '<h1 style="font-size:22px' in html and '<a style="color:@ACCENT@' in html
    assert 'bgcolor="@CODEBG@"' in html and "ls &lt;dir&gt;" in html
    assert "border-color:@BORDER@" in html and "<td" in html
    assert "<script" not in readme.to_html("<script>alert(1)</script>")
