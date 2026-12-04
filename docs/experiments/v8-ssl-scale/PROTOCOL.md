# Expanded v8 forecast

Use the stock policy and the same two four-player fields and seat rotation as the pilot. The simulator source for this run is commit `0670d428ce8de0f303349b724e52aa0ea5d1b56b`. Replay the 512 pilot games with equality checks on the action trace, terminal class and original 13 inputs. Add 2,048 games starting at board ID 1013000000. Sort within each cohort by board ID before splitting.

| Cohort | Train | Validation | Test |
|---|---:|---:|---:|
| Pilot | 256 | 128 | 128 |
| New | 1,664 | 128 | 256 |

Predict visible point gain between consecutive focal end turns and imminent rival victory with the original survival class. Give each board equal weight. Final windows contribute only to the latter objective. No future observation, opponent private hand, future dice, hidden VP, deck order, seat identity or board ID is a model input. The focal observer's resource beliefs and current public geometry may enter the expanded model. Its hypothetical rolls use a fixed draw independent of game chance.

Compare the frozen pilot, the same 13-feature recipe refit with additional data, and a model with the expanded public inputs. For the imminent-win task also compare identical expanded networks with and without SSL pretraining. Both expanded transfer arms learn corrections to the same public starting odds derived from scoring routes, prospective purchases and visible points. Select epochs and candidate models on validation boards. Report paired board-bootstrap intervals and absolute losses on the two test cohorts separately. A 10% relative reduction from the pilot on the same metric is the target for a substantial gain. Forecasting strength and match win rate are distinct measures.

As a secondary label-efficiency test, fine-tune the same networks with terminal labels from only the first 64 training layouts. The SSL encoder still sees all 1,920 training layouts without their terminal labels. Both comparison arms use the same 256 validation layouts for early stopping.

## Playing strength

Before scoring held-out boards, freeze three interventions. The first uses predicted rival point gain and victory from the live robber prompt and the two preceding focal end turns to weight robber denial. The second also ranks second-settlement sites by predicted future public economic development. The third uses the same two interventions with a lower placement threshold. Fit the opening model only to stock-v8 rival seats in forecast training games. Train it to predict visible progress at the sixth, tenth and fourteenth focal end turns. Freeze interventions on the first 64 new validation layouts. Pick the arm with the most focal wins there, breaking ties in the order above. Play that arm on all 256 new test layouts regardless of its screening result. Reuse the stock control from the exact layout, focal seat, field, and chance tape. Report gained/lost wins, field results and a 95% whole-board bootstrap interval stratified by seat and field. Treat playing strength as improved only if the confirmation interval is above zero. Screen results are for selection only.

If a combined arm wins screening, also play the identical opening rule alone on all confirmation boards. Report the paired change from adding the robber forecast to that opening.

Before any screen or confirmation results, reserve an additional 512 gameplay-only layouts at board IDs 1013003000 through 1013003511. Run the same frozen selected arm and stock v8 on every layout, whatever the first 256 boards show. Alternate peer and mixed fields and balance all four focal seats. Report this independent replication separately and report the stratified paired interval across all 768 boards. The combined-vs-opening-only ablation remains on the first 256. The 512 extra layouts supply no model training, early stopping or policy-selection examples.
