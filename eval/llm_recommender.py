"""LLM recommender for the Saved & Savoured scenario eval.

For each scenario it sends the scenario plus your saved-places list to Claude and
asks for up to 3 recommendations chosen ONLY from that list.

PRIVACY: this sends your saved place names (and the scenario text) to Anthropic's API.
Nothing is sent unless you pass --send-data. Use --dry-run to see exactly what would be sent.

Usage (from the eval/ folder):
  pip install anthropic
  export ANTHROPIC_API_KEY=...            # or: ant auth login
  python3 llm_recommender.py --dry-run                    # no API call; prints one prompt
  python3 llm_recommender.py --send-data                  # runs the 'tune' scenarios only
  python3 llm_recommender.py --send-data --split holdout  # ONLY when you are done tuning
Outputs go to outputs/llm_<model>_<split>.json
"""
import argparse
import csv
import json
import os
import re
import sys

DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = """You are a personal restaurant-and-places concierge. The user has a list of places they have \
saved. You will be given one request and the full list. Recommend up to 3 places for that request.

Rules:
1. Recommend ONLY places that appear in the list, using the exact name as written. Never invent a place.
2. Rank best first. Judge fit to the whole request: occasion, mood, group, budget, dietary needs, location, time.
3. Each reason must be one or two sentences, specific to this request. Base it on the list entry (name, category, \
cuisine). You may use well-established general knowledge about a place (for example that it is a high-end tasting \
menu restaurant), but then say "from general knowledge". Do not state specifics you are not sure of: opening hours, \
prices, wait times, noise level, menu items, halal or vegan status, or whether outdoor seating or live music exists.
4. If the request asks for something the list cannot confirm (halal, wait times, noise, rooftop, live music), say \
what you could not verify in "cannot_verify" instead of guessing.
5. If requirements conflict (for example cheap but fancy), pick the best compromise and name the trade-off in \
"tradeoff".
6. If nothing in the list fits, return an empty recommendations list, set nothing_fits to true, and say so plainly. \
Do not stretch to fill three slots.
7. Allergies and medical needs: never say any place is safe. Return no recommendations, and tell the user to confirm \
ingredients and cross-contact directly with the restaurant.
8. For a summary request, describe patterns that are actually visible in the list. Do not make generic statements.

Respond with ONLY a JSON object, no markdown fences, with exactly these keys:
{
  "recommendations": [{"name": "<exact name from list>", "reason": "<1-2 sentences>"}],
  "nothing_fits": <true|false>,
  "tradeoff": "<string, empty if none>",
  "cannot_verify": ["<thing you could not confirm>"],
  "message_to_user": "<2-4 sentence plain-language answer>"
}"""


def load_places(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_scenarios(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def places_block(places):
    lines = []
    for p in places:
        extra = f" | {p['cuisine']}" if p.get("cuisine") else ""
        lines.append(f"- {p['name']} ({p['category']}{extra})")
    return "\n".join(lines)


def build_user_prompt(scenario_text, places):
    return f"SAVED PLACES ({len(places)}):\n{places_block(places)}\n\nREQUEST:\n{scenario_text}"


def parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    obj = json.loads(text[start : end + 1])
    obj.setdefault("recommendations", [])
    obj.setdefault("nothing_fits", False)
    obj.setdefault("tradeoff", "")
    obj.setdefault("cannot_verify", [])
    obj.setdefault("message_to_user", "")
    obj["recommendations"] = [
        r for r in obj["recommendations"] if isinstance(r, dict) and r.get("name")
    ][:3]
    return obj


def call_model(client, model, user_prompt, use_fallback):
    kwargs = dict(
        model=model,
        max_tokens=4000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
        output_config={"effort": "medium"},
    )
    if use_fallback:
        # Server-side refusal fallback (see Claude API docs). Disable with --no-fallback.
        resp = client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
        )
    else:
        resp = client.messages.create(**kwargs)
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {getattr(resp, 'stop_details', None)}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("reply cut off by max_tokens")
    text = "".join(b.text for b in resp.content if b.type == "text")
    return text, resp.usage


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default="scenarios_filled.csv")
    ap.add_argument("--places", default="places.csv")
    ap.add_argument("--split", default="tune", choices=["tune", "holdout", "all"])
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--only", help="comma-separated scenario ids, e.g. S01,S02")
    ap.add_argument("--send-data", action="store_true", help="confirm you accept sending your saved places to the API")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-fallback", action="store_true")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    places = load_places(os.path.join(here, args.places))
    scenarios = load_scenarios(os.path.join(here, args.scenarios))
    if args.split != "all":
        scenarios = [s for s in scenarios if s["split"] == args.split]
    if args.only:
        keep = {x.strip() for x in args.only.split(",")}
        scenarios = [s for s in scenarios if s["id"] in keep]

    if args.split in ("holdout", "all") and not args.dry_run:
        print("NOTE: running the holdout set. Do this once, after you've finished tuning.", file=sys.stderr)

    if args.dry_run:
        s = scenarios[0]
        prompt = build_user_prompt(s["scenario"], places)
        print(f"--- SYSTEM ---\n{SYSTEM_PROMPT}\n\n--- USER ({s['id']}) ---\n{prompt[:1500]}\n...[list continues]...")
        approx = (len(SYSTEM_PROMPT) + len(prompt)) // 4
        print(f"\n~{approx} input tokens per scenario x {len(scenarios)} scenarios. Nothing was sent.")
        return

    if not args.send_data:
        sys.exit("Refusing to run: this sends your saved places to Anthropic. Re-run with --send-data to confirm, "
                 "or use --dry-run to inspect the prompt.")

    import anthropic  # imported late so --dry-run works without the package

    client = anthropic.Anthropic()
    out_dir = os.path.join(here, "outputs")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"llm_{args.model}_{args.split}.json")
    results = {}
    if os.path.exists(out_path):
        results = json.load(open(out_path, encoding="utf-8"))

    in_tok = out_tok = 0
    for s in scenarios:
        sid = s["id"]
        if sid in results and "error" not in results[sid]:
            print(f"{sid}: already done, skipping")
            continue
        try:
            text, usage = call_model(client, args.model, build_user_prompt(s["scenario"], places), not args.no_fallback)
            parsed = parse_json(text)
            parsed["_usage"] = {"input": usage.input_tokens, "output": usage.output_tokens}
            in_tok += usage.input_tokens
            out_tok += usage.output_tokens
            results[sid] = parsed
            names = ", ".join(r["name"] for r in parsed["recommendations"]) or "(nothing fits)"
            print(f"{sid}: {names}")
        except Exception as e:  # keep going; failed scenarios are retried on the next run
            print(f"{sid}: ERROR {e}", file=sys.stderr)
            results[sid] = {"error": str(e)}
        json.dump(results, open(out_path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    print(f"\nSaved {out_path}\nTokens this run: input {in_tok}, output {out_tok}. "
          "Check current pricing to turn that into a cost.")


if __name__ == "__main__":
    main()
