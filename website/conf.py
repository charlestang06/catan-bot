"""Sphinx configuration for Colonist RL."""

from pathlib import Path
import sys

from docutils import nodes
from sphinx.util.docutils import SphinxDirective

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from build_archive import archive_outdated, archive_source, localize_guide_links, prepare_archive, render_document
from repository_links import linkcode_resolve, repository_role, revision

project = "Colonist RL"
extensions = ["myst_parser", "sphinx.ext.autodoc", "sphinx.ext.linkcode", "sphinx.ext.githubpages", "sphinxcontrib.mermaid"]
exclude_patterns = ["_build", "README.md"]
html_theme = "alabaster"
html_static_path = ["_static"]
html_css_files = ["catan-strategy.css"]
html_baseurl = "https://charlestang06.github.io/colonist-rl/"
autodoc_typehints = "none"
myst_heading_anchors = 3


class RepositoryDocument(SphinxDirective):
    """Render original Markdown inside the Sphinx page."""

    required_arguments = 1

    def run(self):
        docname, _, path, revision, text = self.env.app.repository_catalog[int(self.arguments[0])]
        html = render_document(self.env.app, docname, revision, path, text)
        return [nodes.raw("", html, format="html")]


def localize_included_links(app, relative_path, parent_docname, source):
    localize_guide_links(app, parent_docname, source)


def add_narrow_strategy_figures(app, doctree):
    if app.env.docname not in {"catan-strategy", "strategy-methods"} or app.builder.format != "html":
        return
    for figure in doctree.findall(nodes.figure):
        wide = next(figure.findall(nodes.image), None)
        if wide is None or not wide["uri"].startswith("strategy-figures/"):
            continue
        narrow = wide.deepcopy()
        narrow["uri"] = wide["uri"].removesuffix(".svg") + "-mobile.svg"
        wide["classes"].append("strategy-wide")
        narrow["classes"].append("strategy-narrow")
        figure.insert(figure.index(wide) + 1, narrow)


def setup(app):
    app.add_config_value("repository_revision", revision(), "env")
    app.add_role("repo", repository_role)
    app.add_directive("repository-document", RepositoryDocument)
    app.connect("builder-inited", prepare_archive)
    app.connect("doctree-read", add_narrow_strategy_figures, priority=100)
    app.connect("source-read", archive_source)
    app.connect("include-read", localize_included_links)
    app.connect("env-get-outdated", archive_outdated)


myst_fence_as_directive = ["mermaid"]
