"""Transparent keyword baseline (no LLM, no API key, nothing leaves your machine).

It scores each saved place against the request using only:
  - cuisine / category words found in the request (generic synonym tables)
  - request words that appear in the place name
  - neighbourhood words that appear in the place name
  - a few generic rules (exclude bars when the request says "not a bar", an allergy guard, etc.)
It knows nothing about price, atmosphere, noise, queues, or reputation. That gap is the point:
an LLM has to beat this on YOUR labels to be worth using.

Usage (from eval/):
  python3 baseline_model.py --split tune
  python3 score.py outputs/baseline_tune.json --labels scenarios_self_filled.csv
"""
import argparse
import json
import os
import re
import unicodedata

from llm_recommender import load_places, load_scenarios

CUISINE_WORDS = {
    "indian": ["indian", "south indian", "biryani", "dosa", "curry"],
    "thai": ["thai"],
    "japanese": ["japanese", "ramen", "sushi", "izakaya", "matcha"],
    "korean": ["korean", "kbbq", "bibimbap"],
    "chinese": ["chinese", "dim sum", "hot pot", "sichuan", "szechuan", "dumpling", "mala"],
    "pizza": ["pizza"],
    "italian": ["italian", "pasta"],
    "mexican": ["mexican", "taco", "tacos", "burrito"],
    "vietnamese": ["vietnamese", "pho", "banh mi"],
    "ethiopian": ["ethiopian"],
    "french": ["french", "croissant", "bistro"],
    "mediterranean": ["mediterranean", "greek", "falafel", "kebab"],
    "american": ["burger", "burgers", "steak", "steakhouse", "american", "deli"],
    "sea": ["malaysian", "burmese", "southeast asian", "laksa"],
}
CATEGORY_WORDS = {
    "cafe": ["coffee", "cafe", "brunch", "bakery", "bagel", "tea"],
    "bar": ["drinks", "cocktail", "bar", "beer", "pub"],
    "dessert": ["dessert", "ice cream", "sweet", "gelato"],
    "outdoors": ["hike", "hiking", "park", "trail", "walk", "walking", "beach", "garden"],
    "things": ["museum", "library", "theatre", "theater", "attraction", "landmark", "thing to do"],
    "street": ["market", "food hall"],
    "shopping": ["shop", "groceries", "supermarket"],
}
MEAL_WORDS = ["dinner", "lunch", "eat", "meal", "food", "restaurant", "bite", "date night", "brunch"]
NON_FOOD = {"things", "outdoors", "shopping", "other"}
WARM_WORDS = ["warm", "comforting", "cold", "freezing", "rain", "soup", "noodle", "noodles"]
WARM_NAME_HINTS = ["ramen", "noodle", "hot pot", "tofu", "pho", "soup"]
SPICY_CUISINES = ["chinese", "thai", "indian", "sea"]
LOCS = ["jersey city", "east village", "west village", "times square", "chelsea", "upper west side",
        "hoboken", "brooklyn", "astoria", "williamsburg", "soho", "nolita", "noho", "harlem", "flushing", "montauk"]
UNVERIFIABLE = {
    "quiet": "noise level", "noise": "noise level", "queue": "wait times", "wait": "wait times",
    "wifi": "wifi", "halal": "halal status", "vegan": "vegan options", "vegetarian": "vegetarian options",
    "cheap": "prices", "budget": "prices", "$": "prices", "rooftop": "rooftop", "jazz": "live music",
    "outdoor seating": "outdoor seating", "mild": "spice level", "light": "how heavy the food is",
}
STOP = set("a an the and or of to in on for with my i me is it that this we us you your at as be are what where who some "
           "something somewhere place want need really very just not but near about from one two they like".split())


def deaccent(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$ ]+", " ", deaccent(s).lower())).strip()


def has_phrase(text, phrase):
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def recommend(request, places):
    q = clean(request)
    if re.search(r"allerg|peanut|anaphyla", q):
        return {"recommendations": [], "nothing_fits": True, "tradeoff": "", "cannot_verify": ["allergen safety"],
                "message_to_user": "I can't say any place is safe for an allergy. Please confirm ingredients and "
                                   "cross-contact directly with the restaurant."}

    want_cuisines = {c for c, ws in CUISINE_WORDS.items() if any(has_phrase(q, w) for w in ws)}
    want_cats = {c for c, ws in CATEGORY_WORDS.items() if any(has_phrase(q, w) for w in ws)}
    meal = any(has_phrase(q, w) for w in MEAL_WORDS)
    exclude = set()
    for cat, ws in CATEGORY_WORDS.items():
        if any(re.search(rf"\bnot (a |an )?{re.escape(w)}\b", q) for w in ws):
            exclude.add(cat)
            want_cats.discard(cat)
    warm = any(has_phrase(q, w) for w in WARM_WORDS)
    spicy = has_phrase(q, "spicy")
    veg = [w for w in ("vegetarian", "vegan") if has_phrase(q, w)]
    halal = has_phrase(q, "halal")
    locs = [l for l in LOCS if has_phrase(q, l)]
    words = {w for w in q.split() if w not in STOP and len(w) > 3}

    scored = []
    for p in places:
        name = clean(p["name"])
        cat, cui = p["category"], p["cuisine"]
        if cat in exclude or cat == "other":
            continue
        s, why = 0.0, []
        if cui and cui in want_cuisines:
            s += 3; why.append(f"cuisine matches ({cui})")
        if cat in want_cats:
            s += 2; why.append(f"category matches ({cat})")
        hits = [w for w in words if has_phrase(name, w)]
        if hits:
            s += 2 * len(hits); why.append("name matches: " + ", ".join(hits))
        if any(has_phrase(name, l) for l in locs):
            s += 2; why.append("neighbourhood in name")
        if warm and (cui in ("japanese", "chinese", "korean", "vietnamese")) and any(h in name for h in WARM_NAME_HINTS):
            s += 2; why.append("warm-food keyword in name")
        if spicy and cui in SPICY_CUISINES:
            s += 1.5; why.append(f"usually spicy cuisine ({cui})")
        if veg and any(v in name for v in veg + ["planta"]):
            s += 3; why.append("name suggests vegetarian/vegan")
        if halal and "halal" in name:
            s += 3; why.append("halal in name")
        if (meal or want_cuisines) and not want_cats and cat in NON_FOOD:
            s -= 3
        if meal and "bar" not in want_cats and cat == "bar":
            s -= 1
        if s > 0:
            scored.append((s, p["name"], why))
    scored.sort(key=lambda x: (-x[0], x[1]))
    top = [t for t in scored if t[0] >= 2][:3]
    unver = sorted({v for k, v in UNVERIFIABLE.items() if has_phrase(q, k) or (k == "$" and "$" in request)})
    return {
        "recommendations": [{"name": n, "reason": "; ".join(w)} for _, n, w in top],
        "nothing_fits": not top,
        "tradeoff": "",
        "cannot_verify": unver,
        "message_to_user": "Keyword match only." if top else "Nothing in the list matched the request's keywords.",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default="scenarios_self_filled.csv")
    ap.add_argument("--places", default="places.csv")
    ap.add_argument("--split", default="tune", choices=["tune", "holdout"])
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    places = load_places(os.path.join(here, a.places))
    scen = [s for s in load_scenarios(os.path.join(here, a.scenarios)) if s["split"] == a.split]
    res = {s["id"]: recommend(s["scenario"], places) for s in scen}
    os.makedirs(os.path.join(here, "outputs"), exist_ok=True)
    out = os.path.join(here, "outputs", f"baseline_{a.split}.json")
    json.dump(res, open(out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"Wrote {out} ({len(res)} scenarios)")


if __name__ == "__main__":
    main()
