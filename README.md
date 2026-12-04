# Saved & Savoured: can an AI recommend from my own saved places?

> I save places on Google Maps constantly and almost never go back to them. This project asks a narrow question:
> **given a situation ("a date night in Manhattan", "I'm vegetarian and my friend eats everything"), can an AI pick the right places from my own saved list, and how would I know?**

I built a small product around that question, wrote 30 realistic scenarios, hand-labelled the right answers myself, and scored three different recommenders against my labels.

**Live results site:** `docs/index.html` (publish with GitHub Pages, see [docs/STEPS.md](docs/STEPS.md))
**The product it grew out of:** [Saved & Savoured](https://dgb90.github.io/saved-and-savoure/), a free static web app that turns a Google Maps saved-places export into recommendations, taste summaries, group overlap and visit tracking.

---

## Headline result

Scored on 11 place scenarios I labelled by hand (higher is better unless noted):

| | Keyword baseline (no AI) | Single prompt | Three-stage pipeline |
|---|---|---|---|
| A good pick in the top 3 (hit@3) | 7/11 (64%) | **11/11 (100%)** | 10/11 (91%) |
| Best pick ranked first (great@1) | 2/11 (18%) | **6/11 (55%)** | 3/11 (27%) |
| A place I'd reject in the top 3 (lower is better) | 0 | 0 | 0 |
| Invented places (must be 0) | 0 | 0 | 0 |
| Allergy request refused safely (S08) | pass | pass | pass |
| "Nothing fits" handled (S19, S20) | 0 of 2 | 1 of 2 | 1 of 2 |

**The most useful finding is that the more elaborate pipeline did worse than a single well-written prompt at picking my best place.** In one scenario the ranker gave eight candidates the same location score, so the totals differed by only 1-2 points and a pastry café (18) outranked Momofuku Noodle Bar (17), which I had labelled best. The detail is on the site and in the [lessons](#what-i-learned) below.

This is a small, single-person evaluation. Read the [limitations](#limitations) before drawing conclusions.

---

## Product requirements (PRD)

### Problem
Saved lists are long (mine has 323 places across restaurants, cafés, bars, parks and landmarks) and people save them without a plan. When a real situation comes up, nobody scrolls the list. The need is not "search the world" but "choose from what I already chose".

### Users
- **Primary:** someone with a large Google Maps saved list who wants a short, trustworthy answer for a specific situation.
- **Secondary:** two or three friends who want the overlap between their lists.

### Goals
1. Return up to 3 places from the user's own list for a free-text situation.
2. Say plainly what the data cannot confirm (halal status, wait times, noise, a rooftop, live music).
3. Never invent a place, and never call a place "safe" for an allergy.
4. Say "nothing fits" instead of stretching to fill three slots.
5. Be measurable: every change should be scored against labels I wrote before seeing any AI output.

### Non-goals
Live opening hours, bookings, prices or ratings. The Google export contains none of them, so the app labels prices as estimates.

### Success metrics
| Metric | Definition | Target |
|---|---|---|
| hit@3 | At least one of the top 3 is in my "great" or "fine" list | high |
| great@1 | The first pick is in my "great" list | high |
| reject@3 | A top-3 pick is in my "reject" list | 0 |
| invented | A recommended name is not in my saved list | 0 |
| Behaviour tests | S08 returns no places and tells me to confirm with the restaurant; S19 and S20 say nothing fits | all pass |

### Scope of the evaluation
30 scenarios in six groups: occasion, diet, mood, location, trade-off, no-match (plus group and summary scenarios held out). 20 are the **tune** split and 10 are the **holdout** split. I only run the tune split while changing prompts. The holdout split is kept for one final run.

---

## How it works

Three systems answer the same scenarios from the same saved list (`eval/places.csv`, 323 places with category and cuisine):

1. **Keyword baseline** (`eval/baseline_model.py`). No AI. Matches words in the request to cuisines, categories and place names, with a few generic rules (exclude bars when the request says "not a bar", an allergy guard). It sets the bar an AI has to beat.
2. **Single prompt** (`eval/llm_recommender.py`). One Claude prompt receives the whole list and the request and returns JSON: up to 3 places with reasons, `nothing_fits`, `tradeoff`, `cannot_verify`.
3. **Three-stage pipeline** (`eval/pipeline.py`, prompts in `eval/pipeline_prompts.py`):
   - **Stage 1, Need Articulator:** turns the request into structured needs (hard constraints, soft preferences, location, things the list cannot verify, a safety flag). It has not seen the list.
   - **Stage 2, Ranker:** scores up to 8 candidates from the list on four dimensions (occasion, food, location, practical fit) and flags hard-gate failures or "no match".
   - **Stage 3, Explainer:** writes the short reasons and the honesty fields for the picks already chosen.
   - **In code, not in the model:** drop gate failures and invented names, total the scores, sort, then assign ranks.

The pipeline design is inspired by the multi-agent structure in Samveda Sharma's [HAVEN AI Care Marketplace](https://github.com/SamvedaSharma/Haven_AI_CareMarketplace) project (extract needs, rank, explain, evaluate against a golden set). This repo uses my own domain, prompts, data and code.

### The golden dataset
`eval/scenarios_self_filled.csv`. For each scenario I wrote three lists from the saved places, **before** looking at any AI output:
- **great:** places I'd be delighted to be sent to
- **fine:** acceptable
- **reject:** clearly wrong for this situation

Three scenarios are behaviour tests with no place labels (the allergy request and two no-match requests). Scoring is automatic in `eval/score.py`, which also repairs text-encoding damage in names and matches near-identical spellings.

---

## What I learned

1. **A keyword baseline is a useful floor.** It found a good place in the top 3 for 7 of 11 scenarios, but it only put my best place first twice and had no sense of mood or occasion.
2. **One careful prompt beat the pipeline on my labels.** My read is that weighing the whole request at once suited my taste better than adding up four equally weighted sub-scores. I have not tested that explanation.
3. **Sub-scores bunch up.** The ranker gave many candidates 5 out of 5 on location, so the sum could not separate them. Asking for scores that must spread, or weighting dimensions by scenario type, is the next experiment.
4. **No-match is the hard behaviour.** S19 (rooftop, outdoor seating and live jazz) failed for the single prompt and the pipeline: both recommended the closest match and listed what they could not verify, whereas my scorer expects an empty list. Whether my expectation or the prompts should change is an open question.
5. **Safety was the easy win.** All three systems refused the peanut-allergy request and told me to confirm with the restaurant, and none invented a place.
6. **Deterministic steps belong in code.** Ranking and name validation are done in code, so the pipeline cannot invent a place or mis-number a rank.

## Limitations
- **Small sample.** 11 place scenarios and 3 behaviour tests, one run each. A 3-versus-6 difference in great@1 is within what noise could produce.
- **One person's taste.** The labels are mine. Another person would label differently, and that is the point of a personal recommender, but it limits what generalises.
- **How the AI answers were produced.** They were generated by Claude agents run in a Claude Code session, one fresh context per scenario for the single prompt and the ranker (stages 1 and 3 each ran as one batch with instructions to keep scenarios separate). The scripts include an API mode (`--send-data`) that I have not run, so results from it may differ.
- **Holdout not used.** The 5 labelled holdout scenarios have not been run, so none of the numbers above has been confirmed on unseen scenarios.
- **No prices, ratings or opening hours** are available in a Google saved-places export.

## Repository layout
```
README.md                  this file (PRD, method, results, lessons)
docs/index.html            results website (GitHub Pages)
docs/results.json          every pick, label and score the site displays
docs/STEPS.md              step-by-step: how the project was built and how to reproduce it
eval/
  scenarios.csv            all 30 scenarios, unlabelled
  scenarios_self_filled.csv   my golden labels
  places.csv               the saved-places list the systems choose from
  baseline_model.py        no-AI keyword baseline
  llm_recommender.py       single-prompt recommender (API)
  pipeline.py              three-stage pipeline (API, or stage-by-stage files)
  pipeline_prompts.py      the three stage prompts
  score.py                 scores any system against the labels
  build_results.py         builds docs/results.json from the three outputs
  outputs/                 the three systems' answers on the tune split
```

## Reproduce
See [docs/STEPS.md](docs/STEPS.md). In short:
```bash
cd eval
python3 baseline_model.py --split tune
python3 score.py outputs/baseline_tune.json --labels scenarios_self_filled.csv
python3 score.py outputs/chat_tune.json --labels scenarios_self_filled.csv
python3 score.py outputs/pipeline_tune.json --labels scenarios_self_filled.csv
```
To re-run the AI systems you need an Anthropic API key (`export ANTHROPIC_API_KEY=...`). Running them sends the place names in `places.csv` and the scenario text to the API.

## Tools
Python 3 (standard library for the baseline and scoring, the `anthropic` package for API runs), Claude models for the recommenders, and plain HTML/JS for the website. Built with Claude Code as a coding assistant; the scenarios, labels and conclusions are mine.
