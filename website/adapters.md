```{include} ../docs/adapters.md
:relative-images:
```

## Follow the integration code

| Path | Implementation and verification |
| --- | --- |
| JSettlers robot seat | {repo}`Java planner client <integrations/jsettlers/java/colonist/jsettlers/PlannerClient.java>` → {repo}`Python decision worker <src/colonist_rl/adapters/jsettlers.py::_Session.choose>` → {repo}`Practice tests <tests/test_jsettlers_practice.py>` |
| JSettlers human seat | {repo}`WebSeat <integrations/jsettlers/web/java/soc/web/WebSeat.java>` · {repo}`trade confirmation <integrations/jsettlers/web/java/soc/web/TradeConfirmation.java>` · {repo}`web README <integrations/jsettlers/web/README.md>` |
| Colonist browser | {repo}`browser transport <src/colonist_rl/adapters/colonist/browser.py>` · {repo}`action execution <src/colonist_rl/adapters/colonist/execution.py>` |
| Verified physical capture | {repo}`capture records and reader <src/colonist_rl/adapters/capture.py>` · {repo}`photo adapter <src/colonist_rl/adapters/physical/__init__.py::PhysicalBoardAdapter>` |
| Lanzenbrecher | {repo}`Open Seat integration <integrations/lanzenbrecher/README.md>` · {repo}`simulator adapter <src/colonist_rl/adapters/lanzenbrecher.py>` |
