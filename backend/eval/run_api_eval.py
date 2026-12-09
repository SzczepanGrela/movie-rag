"""Measure ranked search results through a running MovieRAG HTTP API."""

import argparse
import json
from pathlib import Path
from statistics import median
from urllib.request import Request, urlopen

import yaml

from eval.metrics import recall_at_k, top1

QUERIES = Path(__file__).with_name("queries.yaml")


def evaluate(base_url: str, cases: list[dict], timeout: float = 15) -> dict:
    rows = []
    for case in cases:
        request = Request(
            f"{base_url.rstrip('/')}/api/search",
            data=json.dumps({"query": case["query"], "limit": 5}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
        results = payload["results"]
        ids = [row["movie_id"] for row in results]
        expected = case["expect"]
        rows.append(
            {
                "type": case["type"],
                "query": case["query"],
                "expected_id": expected,
                "rank": ids.index(expected) + 1 if expected in ids else None,
                "top_title": results[0]["title"] if results else None,
                "top1": top1(ids, expected),
                "in_top5": recall_at_k(ids, expected, k=5),
                "server_ms": payload["took_ms"],
            }
        )
    summary = {}
    for kind in sorted({row["type"] for row in rows}):
        bucket = [row for row in rows if row["type"] == kind]
        summary[kind] = {
            "queries": len(bucket),
            "top1_hits": sum(row["top1"] for row in bucket),
            "top5_hits": sum(row["in_top5"] for row in bucket),
            "median_server_ms": median(row["server_ms"] for row in bucket),
        }
    return {"summary": summary, "results": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--queries", type=Path, default=QUERIES)
    args = parser.parse_args()
    cases = yaml.safe_load(args.queries.read_text(encoding="utf-8"))
    print(json.dumps(evaluate(args.base_url, cases), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
