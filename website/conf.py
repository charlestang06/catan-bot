"""Sphinx configuration for the public project guide."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_archive import build_archive

project = "Colonist RL"
extensions = ["myst_parser", "sphinx.ext.autodoc", "sphinx.ext.githubpages"]
exclude_patterns = ["_build", "README.md"]
templates_path = ["_templates"]
html_theme = "basic"
html_static_path = ["_static"]
html_baseurl = "https://charlestang06.github.io/colonist-rl/"
html_context = {
    "repository_url": "https://github.com/charlestang06/colonist-rl",
    "navigation": {
        "index": "Overview",
        "architecture": "Architecture",
        "experiments": "Experiments",
        "run": "Run locally",
        "reference": "Python reference",
        "archive": "Archive",
    },
    "archive": build_archive(),
}
autodoc_typehints = "none"
myst_heading_anchors = 3
