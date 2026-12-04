# Stable V10 package verification

The final runtime commit is `b7ba843e822a42874f4cac659d0cd567f10f5d39`, with production-runner source fingerprint `29129ffaa2c80dd098b0b1c050b6cd07dcc209faefb8eb3be1449bc700de782b`. Both `v10` and `v10-ladder` use the qualified plain ladder. The original win-rate confirmation used the earlier frozen package; the later, independently registered four-arm trial determined whether adding forecasts to the ladder warranted a new confirmation. [Original qualification and game records](../QUALIFICATION.md) · [Four-arm selection and game records](../../v10-pr34-compare/REPORT.md)

The final V10 and pinned V9 reproduced the complete ordered audiences, prices and passes on all 195 production offer opportunities and 175 archived human-game development decisions. All 20 available final-slot direct prices were retained. [Original and final quote hashes](quote-verification.json)

Two offline builds produced the same wheel (SHA-256 `e650306e0651641a505292599f2e07f53f6802de9d2ca768710e905a6eb14656`). The installed console passed eleven checks covering the default and all ten named selectors. Package source files, installed and wheel RECORD digests, and all six V9 checkpoints verified. [Package receipt](wheel-receipt.json)

With its selector override unset, the official JSettlers2 Practice server seated four V10 ladder bots. Seat 2 reached ten points on turn 64, with final scores of 8–7–10–7. The game recorded 177 offers and 34 settled trades, a maximum of three submissions per player turn, and zero worker fallbacks. [Native receipt](native/receipt.json) · [Game journal](native/public-replay.jsonl.gz) · [Server log](native/server.log.gz)
