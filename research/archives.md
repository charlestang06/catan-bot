# Historical research evidence

The [v1 evidence bundle](https://github.com/charlestang06/colonist-rl/releases/download/research-evidence-v1/colonist-research-evidence-v1.zip) contains the original generated journals and replay bundles. The [archive index](archives.json) pins the bundle digest and each member's original path, size, and SHA-256.

Restore the files from the repository root before running an archived command that reads them.

```sh
archive_dir=$(mktemp -d)
gh release download research-evidence-v1 \
  --repo charlestang06/colonist-rl \
  --pattern colonist-research-evidence-v1.zip --dir "$archive_dir"
python3 tools/research_archive.py "$archive_dir/colonist-research-evidence-v1.zip" --restore
```

To verify the download without restoring it, omit `--restore`. Repairing a missing copy leaves existing matching files intact. The verifier stops if it encounters a different file at a recorded path. Restored files are ignored by Git.

The archive contains nine outputs from V7 trade promotion, V8 SSL scale, protected pricing, fifth opening, opponent-hand forecasting, and the multi-plan follow-up. Study inputs, receipts, and reproduction commands retain their original names and digests.
