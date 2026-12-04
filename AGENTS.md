# Research workflow

For new V9 full-game policy comparisons, use `python -m colonist_rl.v9_research`
with a frozen manifest and a shared results cache. Read `docs/v9-research.md`
before starting. Use the production evaluator and its multi-offer market.
Extend the shared runner when a new V9 policy needs support instead of creating
another standalone arena. Add focused tests for that integration.

Historical study runners retain their original rules and seeds for reproduction.
Do not silently migrate or relabel old results. The neural checkpoint evaluator
currently uses separate single-offer rules; do not describe those results as
production V9 market comparisons. If a study cannot use the shared runner,
record the missing capability and rule differences in its protocol and report.

Keep development and confirmation boards disjoint. Freeze sources, checkpoints,
opponents, step limits and success criteria before confirmation. Report unresolved
games, paired results, uncertainty and latency; the runner currently supplies
only descriptive paired outcomes, so calculate uncertainty separately when needed.
Do not promote a policy based only on forecast accuracy or selected replays.
