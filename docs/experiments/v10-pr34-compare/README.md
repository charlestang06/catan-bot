# Forecast hands and the sequential price ladder

On 72 matched assignments per policy, the plain ladder won 34, the forecast ladder 32, the marginal-forecast pilot 32 and pinned V9 29. All 288 games finished. The combined policy missed the prespecified advancement criterion. The stable default is the plain ladder (`v10` or `v10-ladder`). [Frozen analysis and field results](REPORT.md) · [Release decision rule](RELEASE-RULE.md) · [Original game packets](receipts.tar.gz)

## Reproduce from the release checkout

The study binds its verifier to the exact playing package at `a557dbf9654178d6b7f5edf34b9dd8a517d32a20`. From the release checkout, use the pinned environment and extract those sources before running the verifier.

```sh
study=docs/experiments/v10-pr34-compare
work=$(mktemp -d)
git archive a557dbf9654178d6b7f5edf34b9dd8a517d32a20 src pyproject.toml | tar -x -C "$work"
tar -xzf "$study/receipts.tar.gz" -C "$work"
PYTHONPATH="$work/src" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python "$study/report.py" "$work/records" "$work/cache" --output "$work/check"
cmp "$study/summary.json" "$work/check/summary.json"
cmp "$study/REPORT.md" "$work/check/REPORT.md"
```

The earlier eight-board study of forecasts and the original pilot is archived under its historical selector names. On the stable release its forecast and stock arms are `v10-hand-forecast` and `v10-stock-hands`. [Earlier study and archived verifier](../v10-forecast-only/README.md)
