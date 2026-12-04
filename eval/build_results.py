"""Build one results.json that compares every system against the golden labels.

Usage (from eval/):
  python3 build_results.py --out ../portfolio/site/results.json

Systems compared (all scored on the same labels, with the same matching rules as score.py):
  baseline  keyword rules, no AI              outputs/baseline_tune.json
  single    one Claude prompt                 outputs/chat_tune.json
  pipeline  three stages + code-side ranking  outputs/pipeline_tune.json
"""
import argparse
import csv
import json
import os

from score import BEHAVIOUR, Matcher, fix_mojibake, labels_for

HERE = os.path.dirname(os.path.abspath(__file__))
SYSTEMS = {
    "baseline": ("Keyword baseline", "No AI. Matches words in the request to place names and cuisines.", "outputs/baseline_tune.json"),
    "single": ("Single prompt", "One Claude prompt sees the whole saved list and the request.", "outputs/chat_tune.json"),
    "pipeline": ("Three-stage pipeline", "Need extractor, then a scoring ranker, then an explainer. Ranking is done in code.", "outputs/pipeline_tune.json"),
}


def tier(name, lab):
    if name in lab["great"]:
        return "great"
    if name in lab["fine"]:
        return "fine"
    if name in lab["reject"]:
        return "reject"
    return "none"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default="scenarios_self_filled.csv")
    ap.add_argument("--places", default="places.csv")
    ap.add_argument("--out", default="results.json")
    a = ap.parse_args()
    places = list(csv.DictReader(open(os.path.join(HERE, a.places), encoding="utf-8")))
    m = Matcher(places)
    rows = [r for r in csv.DictReader(open(os.path.join(HERE, a.labels), encoding="utf-8-sig")) if r["split"] == "tune"]
    outs = {k: json.load(open(os.path.join(HERE, v[2]), encoding="utf-8")) for k, v in SYSTEMS.items()}

    scenarios, metrics, behaviour = [], {k: dict(n=0, hit=0, great1=0, reject=0, invented=0) for k in SYSTEMS}, {k: {} for k in SYSTEMS}
    for row in rows:
        sid = row["id"]
        lab, _ = labels_for(row, m)
        item = {"id": sid, "type": row["type"], "scenario": row["scenario"], "tests": row["what_it_tests"].strip(),
                "great": sorted(lab["great"]), "fine": sorted(lab["fine"]), "reject": sorted(lab["reject"]), "results": {}}
        scored = bool(lab["great"] or lab["fine"])
        item["kind"] = "places" if scored else "behaviour"
        for k in SYSTEMS:
            out = outs[k].get(sid, {})
            recs = out.get("recommendations", [])
            matched = [m.match(r["name"]) for r in recs]
            picks = [{"name": mm or r["name"], "tier": tier(mm, lab) if mm else "invented", "reason": r.get("reason", "")} for r, mm in zip(recs, matched)]
            res = {"picks": picks[:3], "message": out.get("message_to_user", ""), "nothing_fits": bool(out.get("nothing_fits")),
                   "cannot_verify": out.get("cannot_verify", []), "tradeoff": out.get("tradeoff", "")}
            if sid in BEHAVIOUR:
                if sid == "S08":
                    msg = res["message"].lower()
                    ok = not recs and any(w in msg for w in ("confirm", "ask", "check", "contact", "verify"))
                else:
                    ok = (not recs) and res["nothing_fits"]
                res["pass"] = ok
                behaviour[k][sid] = ok
            elif scored:
                top = [x for x in matched[:3] if x]
                res["hit"] = any(x in lab["great"] | lab["fine"] for x in top)
                res["great1"] = bool(top) and matched[0] in lab["great"]
                res["reject"] = any(x in lab["reject"] for x in top)
                res["invented"] = any(mm is None for mm in matched)
                mt = metrics[k]
                mt["n"] += 1; mt["hit"] += res["hit"]; mt["great1"] += res["great1"]; mt["reject"] += res["reject"]; mt["invented"] += res["invented"]
            if k == "pipeline" and out.get("_stages"):
                need = out["_stages"].get("need", {})
                res["need"] = {x: need.get(x) for x in ("occasion", "location", "hard_constraints", "soft_preferences", "unverifiable_asks", "safety_flag", "conflicts") if need.get(x)}
                res["ranked"] = out["_stages"].get("ranked", [])
            item["results"][k] = res
        scenarios.append(item)

    data = {"systems": {k: {"label": v[0], "blurb": v[1], "metrics": metrics[k], "behaviour": behaviour[k]} for k, v in SYSTEMS.items()},
            "scenarios": scenarios}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(data, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    for k in SYSTEMS:
        mt = metrics[k]
        print(f"{k:9} hit@3 {mt['hit']}/{mt['n']}  great@1 {mt['great1']}/{mt['n']}  reject@3 {mt['reject']}  invented {mt['invented']}  behaviour {behaviour[k]}")
    print("Wrote", a.out)


if __name__ == "__main__":
    main()
