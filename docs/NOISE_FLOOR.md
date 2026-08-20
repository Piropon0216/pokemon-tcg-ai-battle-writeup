# Noise Floor — the control experiments behind Section 4

This document holds the raw measurements behind **Section 4 of the writeup**
("What our A/B tests could actually prove").

Every number here is a **control**: a comparison between configurations that were
identical, or between a change and a matchup where that change was *proven unable to
execute*. Any difference these produce is noise by construction.

The primary record for all of it is
[`experiments/win_scenario_registry.json`](../experiments/win_scenario_registry.json)
(keys `noise_floor_control`, `noise_floor_triangulated`, `NOISE_FLOOR_WARNING`,
`CORRECTION_noise_floor`).

---

## 1. The four control rows

| # | Control | N | Observed difference | Source key |
|---|---|---|---|---|
| A | Same agent vs itself (`_s90_gearvalue` vs `sample_dragapult`) | 400 | **+1.8 pt** (273/400 = 68.2% vs 280/400 = 70.0%), z = +0.536 | `noise_floor_control.N400_control` |
| B | Same baseline agent, two independent runs | 400 | **+3.8 pt** (66.2% vs 70.0%) | `CORRECTION_noise_floor` |
| C | A change **proven unreachable** in that matchup | 400 | **+3.0 pt** (219/399 = 54.8% vs 231/400 = 57.8%), z = +0.855 | `containment_ab_alakazam` |
| D | Same agent vs itself | **200** | **+10.5 pt** (131/200 = 65.5% vs 152/200 = 76.0%), z = **+2.308** | `NOISE_FLOOR_WARNING` |

### Why row C is the strongest evidence

Row C compares a modified build against its baseline on `alakazam_replica_LB700`, a
matchup where we had **deterministically verified `opp_bench_spread_damage = 0`** — the
modified code path is structurally unreachable there. The build cannot behave differently
from its baseline, so the observed **+3.0 pt is 100% noise by construction**, not merely
"probably noise".

### Why row D is the alarming one

Row D is the *same configuration measured twice*. It produced **z = +2.308**, above the
conventional 1.96 significance threshold. In this environment, at N=200, a nominally
"significant" result can be produced by nothing at all.

---

## 2. The floor, and the correction we had to make

Triangulating rows A, B and C (`noise_floor_triangulated`):

```
A  same-config control, N=400 ........ +1.8 pt (z = +0.536)
B  same baseline across runs, N=400 .. +3.8 pt
C  structurally unreachable, N=400 ... +3.0 pt (z = +0.855)
                                        --------
                        all within      1.8 - 3.8 pt
```

**→ The noise floor at N=400 is roughly 4 pt. At N=200 it is roughly 10 pt.**

We record a self-correction here, because the first version of this conclusion was wrong:

> After running control A once and getting 1.8 pt, we called 1.8 pt "the floor at N=400."
> That was too optimistic. The *same baseline agent* subsequently swung 66.2% → 70.0%
> (3.8 pt) between two runs. **A noise floor cannot be established from a single control
> run** — it needs repeated measurement to see the distribution.

The practical consequence was immediate. A change we had measured at **+5.3 pt (z = 1.604,
N=400)** looked like "three times the noise floor" under the optimistic reading. Under the
corrected floor it was merely *comparable to* the floor — and on replication it came back
at **−1.2 pt (z = −0.384)**, the opposite sign.

| Run | N | Baseline | Variant | Delta | z |
|---|---|---|---|---|---|
| run 1 | 400 | 265/400 = 66.2% | 286/400 = 71.5% | **+5.3 pt** | +1.604 |
| run 2 (replication) | 400 | 280/400 = 70.0% | 275/400 = 68.8% | **−1.2 pt** | −0.384 |
| pooled | 800 | 545/800 = 68.1% | 561/800 = 70.1% | **+2.0 pt** | +0.866 |

Pooled, it sits **below the ~4 pt floor**. Verdict recorded as
`no_measurable_effect` — "correct, but the effect is below our measurement limit."

---

## 3. What we changed in our own process

1. **N ≥ 400** for any adoption decision. N=200 results are screening only.
2. **Run a same-configuration control alongside** the A/B, in the same session, to
   establish the zero point for that run.
3. **Replicate before believing a direction.** A single run's sign is not a result.
4. **Never compare against a reference value from an earlier session.** Baselines drift
   between runs; `--reuse-baseline` is not valid for a final decision.

### The retrospective cost

This is the uncomfortable part, and Section 4 states it plainly. Applying the corrected
floor backwards invalidates a large amount of our own earlier work:

- Any result in the **z = ±1.2–1.6 band never had the power** to separate signal from noise.
- In one earlier audit
  ([`experiments/results.json`](../experiments/results.json), id
  `session59-caseF-dh-mechanism-and-noise-floor-root-cause`), **all eight adopted changes**
  from two sessions were found to have z values inside the noise floor — every one of them
  `neutral` or `no_measurable_effect`. The root cause of a 792.6 → 625.1 public-score
  decline was not any single bad change; it was that **the adoption rule itself ("adopt if
  z > 0") sat below the noise floor**, so eight expected-value-zero changes were stacked
  onto the build, each one adding real complexity and one of them (`v4 gate`) actively
  re-introducing a bug an earlier fix had removed.

That is the finding Section 4 is built on: the binding constraint was never idea
generation, it was **knowing what our measurements could not tell us.**

---

## 4. Reproducing these controls

The A/B harness used is
[`tools/ab_test_agent_variant.py`](../tools/ab_test_agent_variant.py).

A control run is just an A/B where both sides are the *same* build:

```bash
python tools/ab_test_agent_variant.py \
    --baseline <build> --variant <same build> \
    --opponent sample_dragapult --n 400
```

**Note:** reproduction requires the competition engine (`cg/`) and the official card
database, which are Kaggle-provided material and are deliberately not redistributed
here. See the README for details.
