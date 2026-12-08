"""Publish repository Markdown beside the curated Sphinx guides."""

import hashlib
import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
REPOSITORY = "https://github.com/charlestang06/catan-bot"
RAW = "https://raw.githubusercontent.com/charlestang06/catan-bot"
SOURCE_ROOTS = ("docs/", "datasets/", "integrations/", "research/")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def page_name(path, revision=None):
    prefix = f"repository-pages/{revision}" if revision else "repository-pages"
    return f"{prefix}/{path.removesuffix('.md')}"


def write_if_changed(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text() != content:
        path.write_text(content)


def prepare_archive(app):
    paths = set(git("ls-files", "-z").split("\0"))
    sources = {
        path: (ROOT / path).read_text(encoding="utf-8")
        for path in sorted(paths)
        if path.endswith(".md")
        and (path.startswith(SOURCE_ROOTS) or path in {"README.md", "website/README.md", "THIRD_PARTY.md"})
        and (ROOT / path).is_file()
    }

    # Keep release citations pinned to the original document revisions.
    pinned = {}
    for guide in sorted(SITE.glob("*.md")):
        for match in re.finditer(
            rf"{re.escape(REPOSITORY)}/blob/([^/]+)/([^\s)#]+\.md)",
            guide.read_text(),
        ):
            revision, path = match.groups()
            if revision != "main" and (revision, path) not in pinned:
                try:
                    pinned[revision, path] = git("show", f"{revision}:{path}")
                except subprocess.CalledProcessError:
                    # A shallow checkout may lack history. CI fetches it for the archive.
                    continue

    app.repository_sources = sources
    app.repository_pinned = pinned
    app.repository_revision = git("rev-parse", "HEAD").strip()
    catalog = []
    generated = set()
    entries = [(None, path, text) for path, text in sources.items()]
    entries.extend((revision, path, text) for (revision, path), text in pinned.items())
    for index, (revision, path, text) in enumerate(entries):
        docname = page_name(path, revision)
        output = SITE / f"{docname}.rst"
        title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), path)
        title = re.sub(r"[`*]", "", title)
        if revision:
            title += f" ({revision[:12]})"
        catalog.append((docname, title, path, revision, text))
        digest = hashlib.sha256(text.encode()).hexdigest()
        write_if_changed(output, f"{title}\n{'=' * len(title)}\n\n.. repository-document:: {index}\n\n.. {digest}\n")
        generated.add(output)

    app.repository_catalog = catalog
    for obsolete in (SITE / "repository-pages").rglob("*.rst"):
        if obsolete not in generated:
            obsolete.unlink()


def localize_guide_links(app, docname, source):
    def local_link(match):
        revision, path, fragment = match.groups()
        if revision == "main":
            curated = {
                ("README.md", "#v9-architecture"): "architecture.md",
                ("docs/adapters.md", "#jsettlers-practice"): "adapters.md#jsettlers-practice",
            }.get((path, fragment))
            if curated:
                return curated
        if fragment:
            # Archived headings are rendered from Markdown rather than Sphinx labels.
            return match[0]
        if (revision, path) in app.repository_pinned:
            page = page_name(path, revision)
        elif revision == "main" and path in app.repository_sources:
            page = page_name(path)
        else:
            return match[0]
        relative = posixpath.relpath(page, posixpath.dirname(docname) or ".")
        return f"{relative}.rst"

    source[0] = re.sub(
        rf"{re.escape(REPOSITORY)}/blob/([^/]+)/([^\s)#]+\.md)(#[^\s)]*)?",
        local_link,
        source[0],
    )


def archive_source(app, docname, source):
    if not docname.startswith("repository-pages/"):
        localize_guide_links(app, docname, source)
    if docname != "archive":
        return
    groups = {}
    for page, title, path, revision, _ in app.repository_catalog:
        group = "Release snapshots" if revision else {
            "docs": "Guides and research reports",
            "datasets": "Datasets",
            "integrations": "Integrations",
            "research": "Research packages",
        }.get(path.split("/")[0], "Project documentation")
        groups.setdefault(group, []).append(page)
    for group, pages in groups.items():
        source[0] += f"\n## {group}\n\n```{{toctree}}\n:maxdepth: 1\n\n"
        source[0] += "\n".join(pages) + "\n```\n"


def archive_outdated(app, env, added, changed, removed):
    # The catalog and resolved local targets can change without a source edit.
    return sorted(env.found_docs - removed)


def render_document(app, docname, revision, path, text):
    markdown = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    markdown.use(anchors_plugin, min_level=1, max_level=6)
    tokens = markdown.parse(text)
    if tokens and tokens[0].type == "heading_open" and tokens[0].tag == "h1":
        tokens = tokens[3:]

    def destination(url, image):
        parts = urlsplit(url)
        suffix = (f"?{parts.query}" if parts.query else "") + (f"#{parts.fragment}" if parts.fragment else "")
        if parts.scheme in {"http", "https"} or parts.netloc:
            match = re.fullmatch(r"/charlestang06/(?:catan-bot|colonist-rl)/blob/([^/]+)/(.+)", parts.path)
            if parts.netloc != "github.com" or not match:
                return url
            reference, target = match.groups()
            target = unquote(target)
        elif parts.scheme or not parts.path:
            return url
        else:
            reference = revision
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(parts.path)))
        if reference in {None, "main", app.repository_revision} and target.startswith("src/colonist_rl/"):
            target = "src/catan_bot/" + target.removeprefix("src/colonist_rl/")
        if (reference, target) in app.repository_pinned:
            page = page_name(target, reference)
        elif reference in {None, "main", app.repository_revision} and target in app.repository_sources:
            page = page_name(target)
        else:
            root = RAW if image else f"{REPOSITORY}/blob"
            page = f"{root}/{reference or app.repository_revision}/{quote(target)}"
            return page + suffix
        return app.builder.get_relative_uri(docname, page) + suffix

    for token in tokens:
        if token.type == "table_open":
            token.attrSet("class", "docutils align-default")
        for child in token.children or []:
            if child.type in {"link_open", "image"}:
                attr = "src" if child.type == "image" else "href"
                child.attrSet(attr, destination(child.attrGet(attr), child.type == "image"))
    return markdown.renderer.render(tokens, markdown.options, {})
