# Additional-candidate evidence

[Restore the original evidence bundle](../../../research/archives.md) to recover `cases.tar.gz` before following the [frozen reproduction guide](REPRODUCE.md). The original checksum list covers the guide and the tarball.

The current report was edited after the checksum list was published. After the guide copies the study to its scratch directory, recover the original report there before running its checksum command.

```sh
git -C "$repo" show 7a0c0c5419fa5a4c62e25a2b6ae13321452c0848:docs/experiments/fifth-opening-candidate/RESULT.md \
  > "$scratch/study/RESULT.md"
```
