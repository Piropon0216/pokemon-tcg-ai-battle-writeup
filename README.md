# Marnie's Grimmsnarl ex — Closing the Race with a Supporter Nobody Runs

Supporting repository for our **Strategy Writeup** in the Kaggle
*Pokémon Trading Card Game — Battle* competition.

> **A one-of tech card absent from every deck we surveyed, and the measurement
> discipline that told us what our own A/B tests could not prove.**

The writeup argues that our binding constraint was never idea generation — it was
**detection**. This repository exists so that every quantitative claim in it can be
checked against the record that produced it.

---

## Evidence index

Each row maps a claim in the writeup to the file that backs it.

| Claim in the writeup | Where it comes from |
|---|---|
| **511 recorded trials**; 199 kept / 158 rejected / 138 no effect (38.9% / 30.9% / 27.0%) | [`experiments/results.json`](experiments/results.json) — 511 entries; group by the `verdict` field |
| Lt. Surge's Bargain slot trade: **z = +2.301** (cut Snorunt) vs **−1.724** (two copies) | [`experiments/results.json`](experiments/results.json), id `session80-lt-surge-bargain-1of` |
| Noise floor: **10.5 pt at N=200**, **~4 pt at N=400**, three-way triangulation | [`docs/NOISE_FLOOR.md`](docs/NOISE_FLOOR.md) → [`experiments/win_scenario_registry.json`](experiments/win_scenario_registry.json) |
| The +5.3 pt result that **reversed to −1.2 pt** and pooled to +2.0 pt | [`docs/NOISE_FLOOR.md`](docs/NOISE_FLOOR.md) §2 |
| Eight adopted changes all inside the noise floor (public score 792.6 → 625.1) | [`experiments/results.json`](experiments/results.json), id `session59-caseF-dh-mechanism-and-noise-floor-root-cause` |
| Ranked, *measured* loss causes: `LC-ENERGY-DEAD` 49, `LC-BENCH-EMPTY` 28, `LC-ACE-EXPOSED` 23 | [`experiments/loss_cause_registry.json`](experiments/loss_cause_registry.json) — the `causes[]` array, field `count` |
| **Two countermeasure functions, fully implemented, called from nowhere** | [`experiments/win_scenario_registry.json`](experiments/win_scenario_registry.json) (`WIN-ENERGY-DEAD-ESCAPE`) — chain tests: [`tools/test_energy_dead_escape_chain.py`](tools/test_energy_dead_escape_chain.py), [`tools/test_dragapult_bench_wipe_chain.py`](tools/test_dragapult_bench_wipe_chain.py) |
| Requirement suite at **38 PASS / 6 FAIL**, no regression | [`tools/decision_requirements.py`](tools/decision_requirements.py) |
| The negative result we kept: a KPT-flagged branch whose fix measured worse, and was recorded rather than discarded | [`experiments/results.json`](experiments/results.json) — entries with `verdict` = `hypothesis_rejected_*` (158 of them) |
| Firing-rate probes behind "offered vs chosen" | [`tools/probe_b3_hold_boss.py`](tools/probe_b3_hold_boss.py) |
| A/B harness used for every measurement above | [`tools/ab_test_agent_variant.py`](tools/ab_test_agent_variant.py) |
| The submitted agent and its 60-card list | [`agent/main.py`](agent/main.py), [`agent/deck.csv`](agent/deck.csv) |

---

## Layout

```
agent/
  main.py          the submitted agent
  deck.csv         the 60-card list (card IDs)
experiments/
  results.json                  511 trials — the experiment log
  loss_cause_registry.json      measured loss-cause census
  win_scenario_registry.json    win-path chain tests + noise-floor controls
tools/
  decision_requirements.py         requirement suite (38 PASS / 6 FAIL)
  ab_test_agent_variant.py         A/B harness
  test_energy_dead_escape_chain.py
  test_dragapult_bench_wipe_chain.py
  probe_b3_hold_boss.py            firing-rate probe
docs/
  NOISE_FLOOR.md   raw data for Section 4
```

---

## Reproduction

**The competition engine (`cg/`) and the official card database are not included here.**
They are Kaggle-provided material, and the competition rules prohibit redistributing them
in open-sourced code. To run anything in this repository you need the official
competition environment, which is freely available to competition participants.

With that in place:

```bash
# requirement suite
python tools/decision_requirements.py

# win-path chain tests
python tools/test_energy_dead_escape_chain.py
python tools/test_dragapult_bench_wipe_chain.py

# A/B measurement (see docs/NOISE_FLOOR.md for the control protocol)
python tools/ab_test_agent_variant.py \
    --baseline <build> --variant <build> --opponent <proxy> --n 400
```

`agent/deck.csv` is a list of card IDs only; it carries no card text from the official
database.

---

## Notes on the record

- **Opponent names are anonymized.** Where the experiment log analysed a specific match
  against another competitor, that competitor's display name has been replaced with
  `opponent_A`…`opponent_E` / `teacher_J`. Nothing else in the entries was altered.
- **Opponent agents named in the log (`luca_*`, `alakazam_replica_*`, `*_proxy`, …) are
  our own reconstructions** built from publicly visible replays, not copies of anyone's
  code. They exist only as measurement targets.
- **Most of the log is written in Japanese**, since it was our working record throughout
  the competition rather than a document written for publication. It is included
  unedited — the point of the index above is that the numbers can be checked without
  reading all of it.
- **The log includes our own mistakes and self-corrections**, deliberately. Several of the
  writeup's claims are about measurements we got wrong the first time; those entries
  (`corrects_prior_belief`, `CORRECTION_*`) are the evidence for that.

---

## License

[MIT](LICENSE). This covers our own code and records only — not any Kaggle-provided
material, which is not redistributed here.
