"""Sphinx configuration for Colonist RL."""

from pathlib import Path
import sys

from docutils import nodes
from docutils.parsers.rst import Directive

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from build_archive import build_archive
from repository_links import linkcode_resolve, repository_role, revision

project = "Colonist RL"
extensions = ["myst_parser", "sphinx.ext.autodoc", "sphinx.ext.linkcode", "sphinx.ext.githubpages", "sphinxcontrib.mermaid"]
exclude_patterns = ["_build", "README.md"]
html_theme = "alabaster"
html_baseurl = "https://charlestang06.github.io/colonist-rl/"
autodoc_typehints = "none"
myst_heading_anchors = 3


class ResearchArchive(Directive):
    """Render the repository's Markdown index as a standard Sphinx list."""

    def run(self):
        archive = build_archive()
        base = (
            "https://github.com/charlestang06/colonist-rl/blob/"
            + archive["revision"]
        )
        listing = nodes.bullet_list()
        for document in archive["documents"]:
            entry = nodes.paragraph()
            entry += nodes.reference("", document["title"], refuri=f"{base}/{document['url']}")
            entry += nodes.Text(" ")
            entry += nodes.literal("", document["path"])
            listing += nodes.list_item("", entry)
        return [listing]


def setup(app):
    app.add_config_value("repository_revision", revision(), "env")
    app.add_directive("research-archive", ResearchArchive)
    app.add_role("repo", repository_role)

myst_fence_as_directive = ["mermaid"]
