"""Turn replies pasted from the chat app into the JSON format score.py reads.

Usage (from eval/):  python3 ingest_replies.py replies_tune.txt
Writes outputs/chat_<split>.json, where <split> comes from the file name (replies_tune.txt -> tune).
"""
import json
import os
import re
import sys

from llm_recommender import parse_json


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python3 ingest_replies.py replies_tune.txt")
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, sys.argv[1])
    text = open(path, encoding="utf-8").read()
    split = re.search(r"replies_(\w+)\.txt", os.path.basename(path))
    split = split.group(1) if split else "tune"

    chunks = re.split(r"^=== (S\d+) ===\s*$", text, flags=re.M)
    results, empty, bad = {}, [], []
    for sid, body in zip(chunks[1::2], chunks[2::2]):
        body = body.strip()
        if not body:
            empty.append(sid)
            continue
        try:
            results[sid] = parse_json(body)
        except Exception as e:
            bad.append((sid, str(e)))
            results[sid] = {"error": f"could not parse pasted reply: {e}"}

    os.makedirs(os.path.join(here, "outputs"), exist_ok=True)
    out = os.path.join(here, "outputs", f"chat_{split}.json")
    json.dump(results, open(out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"Wrote {out}: {sum('error' not in v for v in results.values())} parsed")
    if empty:
        print("Still empty (paste these replies):", ", ".join(empty))
    for sid, err in bad:
        print(f"{sid} could not be parsed ({err}). Check the pasted reply is the full JSON object.")


if __name__ == "__main__":
    main()
