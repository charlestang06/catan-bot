# Race to ten and self-supervised forecasting implementation plan

**Goal.** Find out whether a public planner that compares routes to ten wins more often than the current planner and trading heuristic, and whether forecast pretraining helps a student retain a qualified teacher's strength.

**Architecture.** The planner, forecast, and distillation modules consume the existing player view and legal actions. The study runners own simulator construction, whole-board roles, and outcome journals. All new simulator roles opt in to corrected road topology. Domestic offers are disabled, while legal maritime trades remain available.

## Parallel work

- [ ] Implement `RaceToTenPolicy.rank` and `.act`. Return current menu actions and ranked route scores with 24 common dice paths, six future own turns, and two opponent deadline scenarios. Check immediate wins, ties, legal roots, and future bank options using affected tests.
- [ ] Implement and run action-conditioned forecast pretraining. Use 32 TRAIN boards (168520000–168520031) and eight DEV boards (168520100–168520107). Export public trajectories, calibration scores, shared-chance trade/pass branch audits, and a transferable backbone checkpoint.
- [ ] Implement matched preference training from exact teacher-ranked candidate groups and prior own views. Keep architecture, teacher labels, and update schedule identical across the SSL and unchanged initialization. Test rank loss and checkpoint transfer before gameplay.

## Gameplay and decision

- [ ] Add an opt-in corrected topology argument to the existing block evaluator. Verify default parity and use it for every arm of the race study.
- [ ] Run an excluded smoke on seed 7. Run 144 resolved pilot games on 12 fresh boards (168521000–168521011), four seats, three focal arms (teacher, raw planner, trading heuristic), and identical three-heuristic background lineups. Write one journal per board and a public blind review packet with outcome-free alternative ordering. Report wins, VP, latency, and changed roots. A teacher must gain four wins out of 48 over both controls and pass the legal/guaranteed-win audit.
- [ ] If the pilot advances, confirm on 64 independent boards (168521100–168521163) under the same rules. Require a win-rate gain of at least eight percentage points and positive simultaneous board-level lower confidence bounds against both controls. Keep pilot and confirmation out of training.
- [ ] If the teacher qualifies, distill using the TRAIN source mixture and play both frozen students, teacher, and raw on 16 independent boards (168521200–168521215). Report wins, action families, paired board intervals, and latency. A forecast improvement alone does not select a student.
