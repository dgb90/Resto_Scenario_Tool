"""Three-stage recommender: Need Articulator -> Ranker -> Explainer, with the gating and ranking done in code.

Output has the same shape as llm_recommender.py, so score.py can compare it with your golden labels:
  python3 score.py outputs/pipeline_tune.json --labels scenarios_self_filled.csv

Two ways to run it:

A) With an API key (sends your saved places to Anthropic, so it needs --send-data):
     python3 pipeline.py run --send-data                 # tune scenarios
     python3 pipeline.py run --send-data --split holdout # only when you are finished tuning

B) By hand / with agents, one stage at a time (no key needed):
     python3 pipeline.py stage1-prompts      -> writes work/stage1/<id>.txt ; save each JSON reply as work/need/<id>.json
     python3 pipeline.py stage2-prompts      -> writes work/stage2/<id>.txt ; save each JSON reply as work/scored/<id>.json
     python3 pipeline.py stage3-prompts      -> writes work/stage3/<id>.txt ; save each JSON reply as work/explain/<id>.json
     python3 pipeline.py assemble            -> writes outputs/pipeline_<split>.json
"""
import argparse
import csv
import json
import os
import re
import sys

from llm_recommender import build_user_prompt, load_places, load_scenarios, parse_json, places_block
from pipeline_prompts import STAGE1_SYSTEM, STAGE2_SYSTEM, STAGE3_SYSTEM

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = {"stage1": "claude-haiku-5-5", "stage2": "claude-sonnet-5-5", "stage3": "claude-sonnet-5-5"}
DIMS = ("occasion_fit", "food_fit", "location_fit", "practical_fit")
MIN_TOTAL = 12  # of 20; a candidate scoring below this is not worth recommending


def jparse(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(text[text.find("{"): text.rfind("}") + 1])


# ---------- the parts that are code, not model judgement ----------
def rank_candidates(scored, valid_names, k=3):
    """Drop gate failures and invented names, total the scores, sort, THEN assign ranks."""
    if scored.get("safety_stop") or scored.get("no_match"):
        return []
    valid = {n.lower(): n for n in valid_names}
    rows, seen = [], set()
    for i, c in enumerate(scored.get("candidates", [])):
        name = valid.get(str(c.get("name", "")).strip().lower())
        if not name or name in seen or c.get("gate_failed"):
            continue
        s = c.get("scores", {})
        try:
            total = sum(int(s[d]) for d in DIMS)
        except (KeyError, ValueError, TypeError):
            continue
        if total < MIN_TOTAL:
            continue
        seen.add(name)
        rows.append({"name": name, "total": total, "order": i, "slot": c.get("slot", "")})
    rows.sort(key=lambda r: (-r["total"], r["order"]))
    # multi-part plans: take the best per slot first, then fill by score
    picked, slots = [], set()
    for r in rows:
        if r["slot"] and r["slot"] not in slots and len(picked) < k:
            picked.append(r); slots.add(r["slot"])
    for r in rows:
        if r not in picked and len(picked) < k:
            picked.append(r)
    picked.sort(key=lambda r: (-r["total"], r["order"]))
    for rank, r in enumerate(picked, 1):
        r["rank"] = rank
    return picked


def assemble_one(need, scored, explain, places):
    names = [p["name"] for p in places]
    picks = rank_candidates(scored, names)
    reasons = (explain or {}).get("reasons", {})
    lookup = {k.lower(): v for k, v in reasons.items()}
    recs = [{"name": p["name"], "reason": lookup.get(p["name"].lower(), "")} for p in picks]
    stop = bool(scored.get("safety_stop") or need.get("safety_flag"))
    if stop:
        recs = []
    return {
        "recommendations": recs,
        "nothing_fits": (not recs) and not stop,
        "tradeoff": (explain or {}).get("tradeoff", ""),
        "cannot_verify": (explain or {}).get("cannot_verify", need.get("unverifiable_asks", [])),
        "message_to_user": (explain or {}).get("message_to_user", ""),
        "_stages": {"need": need, "ranked": picks, "no_match_reason": scored.get("no_match_reason", "")},
    }


# ---------- prompt builders ----------
def stage1_prompt(request):
    return f"REQUEST:\n{request}"


def stage2_prompt(request, need, places):
    return (f"SAVED PLACES ({len(places)}):\n{places_block(places)}\n\nREQUEST:\n{request}\n\n"
            f"STRUCTURED NEED:\n{json.dumps(need, indent=2, ensure_ascii=False)}")


def stage3_prompt(request, need, picks, places):
    info = {p["name"]: next((f"{x['category']}" + (f" | {x['cuisine']}" if x.get("cuisine") else "") for x in places if x["name"] == p["name"]), "") for p in picks}
    return (f"REQUEST:\n{request}\n\nSTRUCTURED NEED:\n{json.dumps(need, indent=2, ensure_ascii=False)}\n\n"
            f"CHOSEN PLACES, ranked best first:\n" + ("\n".join(f"{p['rank']}. {p['name']} ({info[p['name']]})" for p in picks) or "(none chosen)")
            + f"\n\nSAFETY STOP: {bool(need.get('safety_flag'))}\nNO MATCH: {not picks}")


def get_scenarios(a):
    rows = load_scenarios(os.path.join(HERE, a.scenarios))
    if a.split != "all":
        rows = [r for r in rows if r["split"] == a.split]
    # behaviour rows have no labels but are still run
    return rows


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(text)


def load_json(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "stage1-prompts", "stage2-prompts", "stage3-prompts", "assemble"])
    ap.add_argument("--scenarios", default="scenarios_self_filled.csv")
    ap.add_argument("--places", default="places.csv")
    ap.add_argument("--split", default="tune", choices=["tune", "holdout", "all"])
    ap.add_argument("--send-data", action="store_true")
    a = ap.parse_args()
    places = load_places(os.path.join(HERE, a.places))
    scs = get_scenarios(a)
    work = os.path.join(HERE, "work")
    if a.split in ("holdout", "all"):
        print("NOTE: this uses the holdout set. Do it once, after you've finished tuning.", file=sys.stderr)

    if a.cmd == "stage1-prompts":
        for s in scs:
            write(f"{work}/stage1/{s['id']}.txt", STAGE1_SYSTEM + "\n\n" + stage1_prompt(s["scenario"]))
        print(f"Wrote {len(scs)} stage-1 prompts. Save each reply as work/need/<id>.json")
    elif a.cmd == "stage2-prompts":
        for s in scs:
            need = load_json(f"{work}/need/{s['id']}.json")
            if need is None:
                print("missing need for", s["id"]); continue
            write(f"{work}/stage2/{s['id']}.txt", STAGE2_SYSTEM + "\n\n" + stage2_prompt(s["scenario"], need, places))
        print("Wrote stage-2 prompts. Save each reply as work/scored/<id>.json")
    elif a.cmd == "stage3-prompts":
        for s in scs:
            need, scored = load_json(f"{work}/need/{s['id']}.json"), load_json(f"{work}/scored/{s['id']}.json")
            if need is None or scored is None:
                print("missing stage output for", s["id"]); continue
            picks = rank_candidates(scored, [p["name"] for p in places])
            write(f"{work}/stage3/{s['id']}.txt", STAGE3_SYSTEM + "\n\n" + stage3_prompt(s["scenario"], need, picks, places))
        print("Wrote stage-3 prompts. Save each reply as work/explain/<id>.json")
    elif a.cmd == "assemble":
        out = {}
        for s in scs:
            need, scored = load_json(f"{work}/need/{s['id']}.json"), load_json(f"{work}/scored/{s['id']}.json")
            if need is None or scored is None:
                out[s["id"]] = {"error": "missing stage output"}; continue
            out[s["id"]] = assemble_one(need, scored, load_json(f"{work}/explain/{s['id']}.json"), places)
        path = os.path.join(HERE, "outputs", f"pipeline_{a.split}.json")
        write(path, json.dumps(out, indent=2, ensure_ascii=False))
        print("Wrote", path)
    else:  # run through the API
        if not a.send_data:
            sys.exit("Refusing to run: this sends your saved places to Anthropic. Re-run with --send-data to confirm.")
        import anthropic
        client = anthropic.Anthropic()

        def ask(stage, system, user):
            r = client.messages.create(model=MODELS[stage], max_tokens=3000, system=system, messages=[{"role": "user", "content": user}])
            return jparse("".join(b.text for b in r.content if b.type == "text"))
        out = {}
        for s in scs:
            try:
                need = ask("stage1", STAGE1_SYSTEM, stage1_prompt(s["scenario"]))
                scored = ask("stage2", STAGE2_SYSTEM, stage2_prompt(s["scenario"], need, places))
                picks = rank_candidates(scored, [p["name"] for p in places])
                explain = ask("stage3", STAGE3_SYSTEM, stage3_prompt(s["scenario"], need, picks, places))
                out[s["id"]] = assemble_one(need, scored, explain, places)
                print(s["id"], [r["name"] for r in out[s["id"]]["recommendations"]])
            except Exception as e:
                out[s["id"]] = {"error": str(e)}; print(s["id"], "ERROR", e, file=sys.stderr)
        path = os.path.join(HERE, "outputs", f"pipeline_{a.split}.json")
        write(path, json.dumps(out, indent=2, ensure_ascii=False))
        print("Wrote", path)


if __name__ == "__main__":
    main()
