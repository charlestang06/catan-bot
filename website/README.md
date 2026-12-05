# Documentation site

The project guide uses Sphinx and MyST Markdown. From the repository root, install the docs dependencies in a Python 3.11+ environment and build:

```sh
python -m pip install -r website/requirements.txt
python -m sphinx -W -b dirhtml website website/_build/html
python -m http.server --directory website/_build/html 8000
```

Open http://localhost:8000/. Edit the chapters in Markdown, the recorded trade replay in `_templates/home.html`, and the presentation and controls in `_static/`. The archive indexes Markdown at the build commit, which keeps its source links reproducible. The API reference imports the lightweight observation contracts directly from `src/`.

The [live site](https://charlestang06.github.io/colonist-rl/) is deployed from `main` by GitHub Actions. The repository's Pages publishing source is GitHub Actions.
