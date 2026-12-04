"""Create paste-ready prompts (no API key needed) for running the eval in the Claude chat app.

Usage (from eval/):
  python3 make_paste_prompts.py                       # tune scenarios -> paste_prompts_tune.md + replies_tune.txt
  python3 make_paste_prompts.py --split holdout       # only when you are finished tuning

Then:
  1. Open paste_prompts_tune.md. For EACH scenario, start a NEW chat, paste that block, copy the reply.
  2. Paste each reply under its '=== S02 ===' marker in replies_tune.txt.
  3. python3 ingest_replies.py replies_tune.txt        # writes outputs/chat_tune.json
  4. python3 score.py outputs/chat_tune.json --labels scenarios_self_filled.csv
"""
import argparse
import os

from llm_recommender import SYSTEM_PROMPT, build_user_prompt, load_places, load_scenarios

INTRO = "Follow these instructions exactly for the request at the end.\n\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default="scenarios_self_filled.csv")
    ap.add_argument("--places", default="places.csv")
    ap.add_argument("--split", default="tune", choices=["tune", "holdout"])
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    places = load_places(os.path.join(here, a.places))
    scenarios = [s for s in load_scenarios(os.path.join(here, a.scenarios)) if s["split"] == a.split]

    parts = [
        f"# Paste-ready prompts ({a.split}, {len(scenarios)} scenarios)\n",
        "Use a NEW chat for every scenario, so one answer can't influence the next.\n"
        "Copy everything between the START and END lines of a block. Do not include the markers.\n"
        "This file contains your saved places. Keep it out of any public repo.\n",
    ]
    for s in scenarios:
        body = INTRO + SYSTEM_PROMPT + "\n\n" + build_user_prompt(s["scenario"], places)
        parts.append(f"\n\n=== {s['id']} ===  (new chat)\n----- START -----\n{body}\n----- END -----\n")
    with open(os.path.join(here, f"paste_prompts_{a.split}.md"), "w", encoding="utf-8") as f:
        f.write("".join(parts))

    with open(os.path.join(here, f"replies_{a.split}.txt"), "w", encoding="utf-8") as f:
        f.write("Paste each reply under its marker. Keep the marker lines exactly as they are.\n")
        for s in scenarios:
            f.write(f"\n=== {s['id']} ===\n\n")
    print(f"Wrote paste_prompts_{a.split}.md and replies_{a.split}.txt for {len(scenarios)} scenarios")


if __name__ == "__main__":
    main()
