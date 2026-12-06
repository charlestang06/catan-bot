"""Link Sphinx guides and Python API objects to the source checkout."""

import ast
from functools import cache
from pathlib import Path
import re
from urllib.parse import quote

from docutils import nodes
from docutils.utils import unescape

from build_archive import ROOT, git, page_name

REPOSITORY = "https://github.com/charlestang06/colonist-rl"


@cache
def revision():
    return git("rev-parse", "HEAD").strip()


def source_url(path, fragment=""):
    kind = "tree" if (ROOT / path).is_dir() else "blob"
    anchor = f"#{quote(fragment)}" if fragment else ""
    return f"{REPOSITORY}/{kind}/{revision()}/{quote(path)}{anchor}"


@cache
def python_source(path):
    return ast.parse((ROOT / path).read_bytes(), filename=path)


def symbol_anchor(path, name):
    scope = python_source(path)
    for part in name.split("."):
        scope = next(
            (
                node for node in getattr(scope, "body", ())
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == part
            ),
            None,
        )
        if scope is None:
            return None
    first_line = min([scope.lineno, *(node.lineno for node in scope.decorator_list)])
    return f"L{first_line}-L{scope.end_lineno}"


def repository_role(name, rawtext, text, lineno, inliner, options=None, content=None):
    """Resolve a repository path, Markdown heading or Python symbol."""
    text = unescape(text)
    explicit = re.fullmatch(r"(.+) <([^<>]+)>", text)
    label, target = explicit.groups() if explicit else (None, text)
    path, _, fragment = target.partition("#")
    path, _, symbol = path.partition("::")
    local_path = ROOT / path
    if not path or not local_path.resolve().is_relative_to(ROOT) or not local_path.exists():
        error = f"Unknown repository path: {path}"
    elif symbol:
        fragment = symbol_anchor(path, symbol) if local_path.suffix == ".py" else None
        error = None if fragment else f"Unknown Python symbol: {target}"
    else:
        error = None
    if error:
        message = inliner.reporter.error(error, line=lineno)
        return [inliner.problematic(rawtext, rawtext, message)], [message]
    env = inliner.document.settings.env
    if path in env.app.repository_sources and not symbol:
        uri = env.app.builder.get_relative_uri(env.docname, page_name(path))
        if fragment:
            uri += f"#{quote(fragment)}"
    else:
        uri = source_url(path, fragment)
    return [nodes.reference(rawtext, label or symbol or path, refuri=uri)], []


def linkcode_resolve(domain, info):
    if domain != "py" or not info["module"]:
        return None
    path = f"src/{info['module'].replace('.', '/')}.py"
    if not (ROOT / path).is_file():
        return None
    return source_url(path, symbol_anchor(path, info["fullname"]) or "")
