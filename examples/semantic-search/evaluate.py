#!/usr/bin/env python3
"""Compare mounted substring and semantic search with a local BM25 baseline."""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess


HERE = Path(__file__).resolve().parent
METHODS = ("literal", "bm25", "semantic")
# Frozen alongside the queries. Use the same tokenizer for BM25 and overlap.
STOP = set("""a an the and or but if so as at by for from in into of on onto to
with without that than this these those it its is are am was were be been being
do does did have has had can could may might should will would i me my we our
you your they their them he she his her who which what when where why how
each any all some both more most also only just then there here""".split())


def tokenize(text):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", text)
    return re.findall(r"[^\W_]+", text.casefold())


def overlap(query, document):
    shared = query & document
    return {
        "matched_terms": sorted(shared),
        "query_coverage": len(shared) / len(query) if query else None,
        "zero": not shared,
    }


class BM25:
    """Okapi BM25, positive Robertson IDF, unique content terms per query."""

    def __init__(self, documents):
        self.counts = {p: Counter(t for t in words if t not in STOP)
                       for p, words in documents.items()}
        self.lengths = {p: sum(counts.values()) for p, counts in self.counts.items()}
        size = len(self.counts)
        self.mean_length = sum(self.lengths.values()) / size
        document_frequency = Counter(t for counts in self.counts.values() for t in counts)
        self.idf = {t: math.log1p((size - n + 0.5) / (n + 0.5))
                    for t, n in document_frequency.items()}

    def rank(self, terms):
        scores = {}
        for path, counts in self.counts.items():
            length_factor = 1.2 * (0.25 + 0.75 * self.lengths[path] / self.mean_length)
            score = sum(self.idf[t] * counts[t] * 2.2 / (counts[t] + length_factor)
                        for t in sorted(terms & counts.keys()))
            if score > 0:
                scores[path] = score
        return sorted(scores, key=lambda p: (-scores[p], p)), scores


def mounted_search(search, flags, query, catalog):
    command = [str(search), *flags, "--", query]
    run = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, timeout=600)
    if run.returncode:
        raise RuntimeError(f"{command!r} exited {run.returncode}: {run.stderr.strip()}")
    paths = run.stdout.splitlines()
    if len(set(paths)) != len(paths) or set(paths) - catalog.keys():
        raise ValueError(f"unexpected paths for {query!r}: {paths!r}")
    if "--limit" in flags and len(paths) > 3:
        raise ValueError(f"search returned {len(paths)} paths for --limit 3")
    return paths


def rank(paths, path):
    return paths.index(path) + 1 if path in paths else None


def check_mounted_catalog(search, catalog):
    # The executable records the mounted metadata as one JSON row per comment.
    # Refuse to compare different corpora if the mount has changed underfoot.
    actual = {}
    with search.open(encoding="utf-8") as script:
        for line in script:
            if line.startswith("#["):
                path, searchable = json.loads(line[1:])
                if path.startswith("tools/"):
                    actual[path] = searchable
    expected = {p: t["name"].lower() + "\0" + t["description"].lower()
                for p, t in catalog.items()}
    if actual != expected:
        raise ValueError("mounted search catalog differs from the names and descriptions in tools.json")


def summarize(cases, methods):
    positive = [case for case in cases if case["expected"] is not None]
    negative = [case for case in cases if case["expected"] is None]
    summary = {"positive_count": len(positive), "negative_count": len(negative)}
    for method in methods:
        ranks = [case["results"][method]["target_rank"] for case in positive]
        empty = sum(not case["results"][method]["paths"] for case in negative)
        summary[method] = {
            "top1_hits": ranks.count(1),
            "top3_hits": sum(r is not None and r <= 3 for r in ranks),
            "positive_no_result": sum(not c["results"][method]["paths"] for c in positive),
            "negative_no_result": empty,
            "negative_false_positive": len(negative) - empty,
        }
    return summary


def evaluate(mount, tools_file, cases_file, methods):
    tools = json.loads(tools_file.read_text())
    queries = json.loads(cases_file.read_text())
    catalog = {"tools/" + tool["name"]: tool for tool in tools}
    if not catalog or len(catalog) != len(tools):
        raise ValueError("expected unique tool names in a nonempty catalog")
    search = mount / "search"
    check_mounted_catalog(search, catalog)
    documents = {p: tokenize(t["name"] + " " + t["description"]) for p, t in catalog.items()}
    bm25 = BM25(documents)
    ids = [q["id"] for q in queries]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("expected unique query ids in a nonempty suite")
    cases = []
    for q in queries:
        target = q["expected"]
        decoys = q.get("decoys", [])
        query = q["query"]
        if (target is not None and target not in catalog) or set(decoys) - catalog.keys():
            raise ValueError(f"unknown target or decoy for {q['id']}")
        all_terms = set(tokenize(query))
        terms = all_terms - STOP
        overlaps = {p: set(words) & terms for p, words in documents.items()}
        lexical_candidates = sorted(p for p, hits in overlaps.items() if hits)
        target_overlap = None
        if target:
            words = set(documents[target])
            target_overlap = {"all_words": overlap(all_terms, words),
                              "content_words": overlap(terms, words)}
            if q["group"] == "zero_overlap" and target_overlap["content_words"]["matched_terms"]:
                raise ValueError(f"nonzero content overlap for {q['id']}: {target_overlap}")
            if q.get("strict_zero") and not target_overlap["all_words"]["zero"]:
                raise ValueError(f"nonzero all-word overlap for {q['id']}: {target_overlap}")
            if q["group"] == "verbatim" and query.casefold() not in catalog[target]["description"].casefold():
                raise ValueError(f"verbatim query {q['id']} is absent from its target description")

        bm25_paths, bm25_scores = bm25.rank(terms)
        bm25_extra = {"scores": {p: round(bm25_scores[p], 6) for p in bm25_paths}}
        # Each ranker gives its paths and extra fields. Only the selected rankers run.
        # BM25 runs here, not in the mount.
        rankers = {
            "literal": lambda: (mounted_search(search, ["--tools"], query, catalog), {}),
            "bm25": lambda: (bm25_paths, bm25_extra),
            "semantic": lambda: (mounted_search(search, ["--semantic", "--tools", "--limit", "3"],
                                                query, catalog), {}),
        }
        results = {}
        for method in methods:
            hits, extra = rankers[method]()
            results[method] = {"paths": hits, "target_rank": rank(hits, target),
                               "decoy_ranks": {p: rank(hits, p) for p in decoys}, **extra}
        cases.append({**q, "all_word_count": len(tokenize(query)), "unique_content_terms": sorted(terms),
                      "target_overlap": target_overlap, "lexical_candidates": lexical_candidates,
                      "results": results})
    positive_overlaps = [c["target_overlap"] for c in cases if c["target_overlap"]]
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return {"catalog_size": len(tools), "catalog_sha256": digest(tools_file),
            "queries_sha256": digest(cases_file),
            "tokenization": "Unicode casefold and alphanumeric words; split snake_case and camelCase; no stemming",
            "stopwords": sorted(STOP),
            "bm25": "name plus description, k1=1.2, b=0.75, positive IDF, drop zero scores, ties by path",
            "scope": "Single relevant label per positive; null label means every returned path is a false positive. Semantic ranks are observed only through top 3.",
            "zero_overlap_positive_counts": {k: sum(o[k]["zero"] for o in positive_overlaps)
                                             for k in ("all_words", "content_words")},
            "methods": list(methods),
            "summary": summarize(cases, methods),
            "groups": {g: summarize([c for c in cases if c["group"] == g], methods)
                       for g in sorted({c["group"] for c in cases})},
            "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mount", type=Path, help="mounted catalog with the executable search entry")
    parser.add_argument("--output", type=Path, help="write JSON here (default: standard output)")
    parser.add_argument("--tools", type=Path, default=HERE / "tools.json",
                        help="catalog with the name and description of each mounted tool "
                             "(default: tools.json here)")
    parser.add_argument("--queries", type=Path, default=HERE / "queries.json",
                        help="labeled requests (default: queries.json here)")
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS),
                        help="rankers to run (default: all); semantic needs the E5 model")
    args = parser.parse_args()
    methods = [m for m in METHODS if m in args.methods]
    result = evaluate(args.mount.resolve(), args.tools, args.queries, methods)
    report = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
