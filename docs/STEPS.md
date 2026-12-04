# How this project was built, step by step

This is the working order, so you can follow it for your own list or your own domain.

## 1. Get the raw material
- Export your saved places from [Google Takeout](https://takeout.google.com) (choose only **Saved**). You get one CSV per list, with a title, note and Google Maps link for each place. There are no prices, ratings or coordinates.
- Real lists are messy: restaurants sit beside theatres, buildings and addresses. A recommender is only as good as its sorting of these.

## 2. Sort every place into a category and cuisine
- Categories: restaurant, café, bar, dessert, street food, things to do, outdoors, shopping, other.
- Cuisine applies to restaurants only.
- I tagged the list with AI help and then checked it, and built a review screen in the app ("Did we sort these right?") so a user can correct any place. Corrections feed back into the recommendations.
- The cleaned list used for the evaluation is `eval/places.csv` (323 places).

## 3. Write the scenarios (the questions)
- 30 realistic situations in `eval/scenarios.csv`, grouped by what they test: occasion, diet, mood, location, trade-off, no-match, group, summary.
- Include some that should produce **no answer**: an allergy ("which places are safe?") and requests the list cannot satisfy (a steakhouse in Montauk). A recommender that always answers is not trustworthy.
- Split them: 20 `tune` (use while improving) and 10 `holdout` (run once at the end, so you cannot overfit to them).

## 4. Write the golden answers yourself, before seeing any AI output
- Open `eval/scenarios_self_filled.csv`. For each place scenario fill three columns from your own saved list: `great_places`, `fine_places`, `reject_places`.
- Follow `eval/LABELLING_GUIDE.md`. Do not look at any model answer first, or your labels will drift towards it.
- Leave labels blank for behaviour tests and score them on the response instead.

## 5. Build a no-AI baseline
- `python3 eval/baseline_model.py --split tune` matches keywords in the request to cuisines, categories and names.
- It tells you what an AI must beat to be worth using.

## 6. Build the AI recommenders
**Single prompt** (`eval/llm_recommender.py`). One system prompt with eight rules (only recommend places in the list, never invent, say what you cannot verify, state trade-offs, say "nothing fits", never call anything safe for an allergy) plus the full list and the request. It returns JSON.

**Three-stage pipeline** (`eval/pipeline.py`, `eval/pipeline_prompts.py`):
1. *Need Articulator* turns the request into hard constraints, soft preferences, location, "cannot verify" items and a safety flag, without seeing the list.
2. *Ranker* scores up to 8 candidates on occasion, food, location and practical fit, and flags gate failures and "no match".
3. *Explainer* writes the reasons and honesty fields.
4. Code (not a model) drops gate failures and invented names, sorts by total score, then assigns ranks.

You can run either with an API key, or stage by stage with files (`python3 pipeline.py stage1-prompts`, then save each reply, and so on, then `assemble`).

## 7. Score everything the same way
```bash
cd eval
python3 score.py outputs/baseline_tune.json --labels scenarios_self_filled.csv
python3 score.py outputs/chat_tune.json     --labels scenarios_self_filled.csv
python3 score.py outputs/pipeline_tune.json --labels scenarios_self_filled.csv
```
Metrics: **hit@3** (a good pick in the top 3), **great@1** (best pick first), **reject@3** (a bad pick in the top 3, lower is better), **invented** (a name not in your list, must be 0), plus pass/fail behaviour tests.

## 8. Read the failures, not just the numbers
- For each miss, open the scenario and ask whether the system or your label is wrong.
- In this project the pipeline lost to the single prompt, and the cause turned out to be tied scores. That is a lesson you only get by reading the picks.
- `python3 eval/build_results.py --out docs/results.json` combines all three systems into one file, and `docs/index.html` displays it.

## 9. Only then touch the holdout
Run the holdout scenarios once with the final prompts (`--split holdout`). Report those numbers separately from the tune numbers. I have not done this step yet.

## 10. Publish
1. Create a GitHub repo (here, `Resto_Scenario_Tool`) and upload this folder. If your browser's upload page will not take folders, drag the *files* in each folder, or use GitHub Desktop.
2. In the repo go to **Settings → Pages**, set the source to the `main` branch and the `/docs` folder, and save.
3. After a minute or two the site is at `https://<your-username>.github.io/<repo-name>/`.

## Privacy checklist before publishing
- `eval/places.csv` contains place names only (no addresses, notes or personal data). Check it contains nothing you would not want public.
- Never commit an API key. `.gitignore` already excludes `.env`.
- Do not upload `eval/work/`, `eval/paste_prompts_*.md` or any AI-labelled answer key (`.gitignore` excludes them).
