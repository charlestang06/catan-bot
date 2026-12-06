# Documentation site

The project guide uses Sphinx and MyST Markdown. From the repository root, install the docs dependencies in a Python 3.11+ environment and build:

```sh
python -m pip install -r website/requirements.txt
python -m sphinx -W -b dirhtml website website/_build/html
python -m http.server --directory website/_build/html 8000
```

Open http://localhost:8000/. Edit the guides in MyST Markdown. The site uses the stock Sphinx Alabaster theme. The archive renders tracked repository Markdown as Sphinx pages. Links between published documents stay on the site. Release citations use Markdown from the referenced Git tag or commit. The API reference imports the lightweight contract, board, and market modules directly from `src/`.

The [live site](https://charlestang06.github.io/colonist-rl/) is deployed from `main` by GitHub Actions. The repository's Pages publishing source is GitHub Actions.

## Linking to the repository

Use the MyST role `` {repo}`label <path>` `` for a file or directory in this checkout. Add `#heading-slug` for a GitHub-rendered Markdown heading or `::Class.method` to link to the defining lines of a Python symbol. Links resolve against the build commit. Commit changes before sharing a build so readers can open the same source on GitHub.

Use `literalinclude` with `:pyobject:` to embed named Python definitions and keep snippets synchronized with the implementation. Link to a fixed GitHub tag or commit when a result or code example belongs to a different revision.
