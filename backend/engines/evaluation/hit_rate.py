"""Selection hit rate (plan R5).

A reference moment (the owner's own pick, entered before AI results were visible) is a hit at k when one of the top-k
candidates for that source overlaps at least `min_overlap` of the reference moment's length. Machine times are used,
not human-adjusted ones, because this measures what the machine proposed.
Results are counts per source and overall; under 10 picks the report says the result is anecdotal.
"""

ANECDOTAL_BELOW = 10


def covered_fraction(ref: tuple[float, float], cand: tuple[float, float]) -> float:
    inter = max(0.0, min(ref[1], cand[1]) - max(ref[0], cand[0]))
    return inter / max(1e-6, ref[1] - ref[0])


def hit_rate(refs, cands, source_ids: list[str], ks=(5, 10), min_overlap: float = 0.5) -> dict:
    by_source: dict[str, list] = {sid: [] for sid in source_ids}
    for c in sorted(cands, key=lambda c: c.rank):
        by_source.setdefault(c.source_id, []).append(c)
    rows, totals = [], {k: 0 for k in ks}
    for sid in source_ids:
        mine = [r for r in refs if r.source_id == sid]
        ranked = by_source.get(sid, [])
        hits = {}
        for k in ks:
            top = ranked[:k]
            hits[k] = sum(1 for r in mine
                          if any(covered_fraction((r.start_s, r.end_s), (c.start_s, c.end_s)) >= min_overlap
                                 for c in top))
            totals[k] += hits[k]
        rows.append({"source_id": sid, "picks": len(mine), "candidates": len(ranked),
                     **{f"hits_top{k}": hits[k] for k in ks}})
    n = sum(r["picks"] for r in rows)
    return {
        "min_overlap": min_overlap,
        "picks": n,
        "per_source": rows,
        **{f"hit_rate_top{k}": (f"{totals[k]} of {n}" if n else "no picks") for k in ks},
        "precision_at_5": "not measured in Week 1 (needs accept/modify/reject ratings)",
        "anecdotal": n < ANECDOTAL_BELOW,
        "note": (f"Only {n} picks: anecdotal, not a measurement." if n < ANECDOTAL_BELOW else None),
    }
