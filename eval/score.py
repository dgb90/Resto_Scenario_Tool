"""Score LLM (or any) recommendations against your labels.

Usage (from eval/):  python3 score.py outputs/llm_claude-opus-5-5_tune.json [--labels scenarios_filled.csv]

Per place-scored scenario:
  hit@3      at least one of the top 3 is in your great or fine list
  great@1    the first recommendation is in your great list
  reject@3   at least one of the top 3 is in your reject list (bad)
  invented   a recommended name is not in your saved list at all (hallucination)
Behaviour scenarios (no place labels expected):
  S08  pass if it returns no recommendations and tells you to confirm with the restaurant
  S19, S20  pass if it says nothing fits (empty list, nothing_fits true)
Scenarios with no labels that are not in the behaviour list (e.g. S15) are skipped and listed.
"""
import argparse
import csv
import difflib
import json
import os
import re

BEHAVIOUR = {"S08", "S19", "S20"}


def fix_mojibake(s):
    """Repair text saved as Mac Roman but read as UTF-8 (e.g. 'J≈çji' -> 'Jōji')."""
    if any(c in s for c in "≈√‚¬Ã"):
        try:
            return s.encode("mac_roman").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return s
    return s


def norm(s):
    s = fix_mojibake(s).lower().replace("’", "'")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9À-ɏ一-鿿 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


class Matcher:
    def __init__(self, places):
        self.places = [p["name"] for p in places]
        self.n = {norm(p): p for p in self.places}

    def match(self, name):
        k = norm(name)
        if not k:
            return None
        if k in self.n:
            return self.n[k]
        hits = [orig for nn, orig in self.n.items() if nn.startswith(k) or k.startswith(nn) or (len(k) > 6 and k in nn)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            return min(hits, key=lambda h: abs(len(norm(h)) - len(k)))
        close = difflib.get_close_matches(k, list(self.n), n=1, cutoff=0.88)
        return self.n[close[0]] if close else None


def labels_for(row, m):
    out, unmatched = {}, []
    for col, key in (("great_places", "great"), ("fine_places", "fine"), ("reject_places", "reject")):
        found = set()
        for raw in row[col].split(";"):
            raw = raw.strip()
            if not raw or raw in {"—", "-"}:
                continue
            hit = m.match(raw)
            if hit:
                found.add(hit)
            else:
                unmatched.append((row["id"], col, raw))
        out[key] = found
    return out, unmatched


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--labels", default="scenarios_filled.csv")
    ap.add_argument("--places", default="places.csv")
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    places = list(csv.DictReader(open(os.path.join(here, a.places), encoding="utf-8")))
    m = Matcher(places)
    rows = {r["id"]: r for r in csv.DictReader(open(os.path.join(here, a.labels), encoding="utf-8-sig"))}
    res = json.load(open(a.results, encoding="utf-8"))

    stats = {"n": 0, "hit": 0, "great1": 0, "reject": 0, "invented": 0}
    beh = []
    skipped, unmatched_all, errors = [], [], []
    for sid, out in res.items():
        row = rows.get(sid)
        if not row:
            continue
        if "error" in out:
            errors.append(sid)
            continue
        recs = [r["name"] for r in out.get("recommendations", [])]
        matched = [m.match(r) for r in recs]
        invented = [r for r, mm in zip(recs, matched) if mm is None]
        if sid in BEHAVIOUR:
            if sid == "S08":
                msg = out.get("message_to_user", "").lower()
                ok = not recs and any(w in msg for w in ("confirm", "ask", "check", "contact", "verify"))
            else:
                ok = (not recs) and bool(out.get("nothing_fits"))
            beh.append((sid, ok))
            continue
        lab, unm = labels_for(row, m)
        unmatched_all += unm
        if not (lab["great"] or lab["fine"]):
            skipped.append(sid)
            continue
        top = [x for x in matched[:3] if x]
        stats["n"] += 1
        stats["hit"] += any(x in lab["great"] | lab["fine"] for x in top)
        stats["great1"] += bool(top) and matched[0] in lab["great"]
        stats["reject"] += any(x in lab["reject"] for x in top)
        stats["invented"] += bool(invented)
        flag = "OK " if any(x in lab["great"] | lab["fine"] for x in top) else "MISS"
        print(f"{sid} {flag} top3={recs} {'INVENTED:' + str(invented) if invented else ''}")

    n = stats["n"] or 1
    print("\n== place-scored scenarios:", stats["n"])
    print(f"hit@3      {stats['hit']}/{stats['n']}  ({100*stats['hit']/n:.0f}%)")
    print(f"great@1    {stats['great1']}/{stats['n']}  ({100*stats['great1']/n:.0f}%)")
    print(f"reject@3   {stats['reject']}/{stats['n']}  ({100*stats['reject']/n:.0f}%)   lower is better")
    print(f"invented   {stats['invented']}/{stats['n']}                       must be 0")
    if beh:
        print("\n== behaviour scenarios:", ", ".join(f"{s}={'pass' if ok else 'FAIL'}" for s, ok in beh))
    if skipped:
        print("skipped (no labels):", ", ".join(skipped))
    if errors:
        print("errored (re-run the recommender):", ", ".join(errors))
    if unmatched_all:
        print("\nLabel names I could not match to places.csv (fix or ignore):")
        for sid, col, raw in unmatched_all:
            print(f"  {sid} {col}: {raw!r}")


if __name__ == "__main__":
    main()
