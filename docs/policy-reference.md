# AI policy reference

Six controls exported from the owner's AI governance catalogue into `dbt/seeds/ai_policy_reference.csv`.
How to run the export: `plan.md`, step 1x.

## Proposed link from rules to controls
| Rule | Control | Fit |
|---|---|---|
| R1 read only, R4 allowed functions | CPS234.IS_CONTROLS_DESIGN | reasonable |
| R2 masked models only | APP.11 | good |
| R3 every column tagged | CPG235.METADATA | good |
| R8 known role | CPG235.ACCESS_CONTROLS | good |
| R5 refuse what cannot be checked, R7 allow | CPS230.CONTROLS-AI | loose |
| R6 human for suspected queries | ASIC.LICENSEE_GOV_GAP | **weak**: the catalogue has no REP 798 control on human oversight |

## Read before committing
- Control names are the catalogue's own summaries, not the regulators' wording.
- Source links have not been opened or checked. The APP.11 link points to OAIC guidance on AI products, not to the
  APP 11 page.
- The repository is meant to be public, so this file will be published.
