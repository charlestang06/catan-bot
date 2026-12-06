# Third-party components

- Catanatron 3.3.0 uses the repository-root package at the commit pinned in `pyproject.toml` and the release benchmarks. [GPL-3.0 source at ecf9311](https://github.com/bcollazo/catanatron/tree/ecf931181b9a65bb4116a2153fb78c16f1438e00)
- PyTorch: https://pytorch.org — BSD-style license.
- NumPy: https://numpy.org — BSD-3-Clause.
- Gymnasium: https://gymnasium.farama.org — MIT.
- Pillow: https://python-pillow.org — HPND.
- Playwright (optional): https://playwright.dev/python/ — Apache-2.0.

Dependency licenses remain with their respective distributions. No Colonist
assets, private endpoints, credentials, or game recordings are bundled.

## V12 Compact256

The Open Seat referee bridges for JSettlers and Catanatron come from the GPL-3.0-or-later `Bridges/` directory at Lanzenbrecher revision `c78a3b38e5ab7506fbc8733fdfb5621e9b3ed81c`. The Java port in `integrations/jsettlers/v12/` adds local Swing Practice, direct worker startup, withdrawal of rejected counteroffers, and public table announcements. The external native assemblies, model graph, and pricing weights are supplied by the operator under the publisher's terms. [Upstream bridge and licensing notice](https://github.com/OfficialLahusa/Lanzenbrecher/tree/c78a3b38e5ab7506fbc8733fdfb5621e9b3ed81c/Bridges) · [Bridge license](integrations/jsettlers/v12/COPYING) · [Upstream software terms](https://github.com/OfficialLahusa/Lanzenbrecher/blob/c78a3b38e5ab7506fbc8733fdfb5621e9b3ed81c/LICENSE) · [Model card and terms](https://huggingface.co/Lahusa/lanzenbrecher-state-value-net)

## Experimental neural prior

The optional neural policy uses a separately installed Lanzenbrecher CPU runtime and its published `aru1cjq2` checkpoint. The release distributes first-party trained weights and the source for our public-observation bridge. The external engine, assemblies and ONNX checkpoint are obtained through the pinned upstream integration and retain their upstream terms. [Pinned upstream license](https://github.com/OfficialLahusa/Lanzenbrecher/blob/aabaa1912bd971265109e3eab15f9a340878142a/LICENSE) · [Installation](integrations/lanzenbrecher/README.md)
