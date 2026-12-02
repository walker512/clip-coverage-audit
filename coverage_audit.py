"""Audit time coverage of a preselected fictional clip plan."""
import argparse
from bisect import bisect_right
from collections import defaultdict
import json
from pathlib import Path
import re
import sys

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
MAX_BYTES = 2_000_000
MAX_CLIPS = 20_000
MAX_REQUIREMENTS = 1000
MAX_DURATION_MS = 7 * 24 * 60 * 60 * 1000
MAX_FRAGMENT_REPORTS = 40_000


def _shape(value, keys, at):
    if type(value) is not dict or set(value) != set(keys.split()):
        raise ValueError(f"{at}: missing or unexpected keys")


def _int(value, lo, hi, at):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{at}: expected integer in [{lo},{hi}]")
    return value


def _id(value, at):
    if type(value) is not str or not ID.fullmatch(value):
        raise ValueError(f"{at}: expected opaque identifier")
    return value


def _rows(value, maximum, at):
    if type(value) is not list or len(value) > maximum:
        raise ValueError(f"{at}: expected array with at most {maximum} entries")
    return value


def _ids(values, at, valid):
    seen = set()
    for value in _rows(values, MAX_CLIPS, at):
        value = _id(value, at)
        if value in seen or value not in valid:
            raise ValueError(f"{at}: duplicate or unknown clip ID")
        seen.add(value)
    return seen


def _bounds(row, duration, at):
    lo = _int(row["start_ms"], 0, duration - 1, at + ".start_ms")
    hi = _int(row["end_ms"], lo + 1, duration, at + ".end_ms")
    return lo, hi


def _union(intervals):
    merged = []
    for lo, hi in sorted(intervals):
        if not merged or merged[-1][1] < lo:
            merged.append((lo, hi))
        elif hi > merged[-1][1]:
            merged[-1] = (merged[-1][0], hi)
    return merged


def _fragments(covered, ends, lo, hi):
    """Yield uncovered components of [lo,hi) against sorted merged bounds."""
    cursor = lo
    for index in range(bisect_right(ends,lo),len(covered)):
        start, end = covered[index]
        if start >= hi:
            break
        if start > cursor:
            yield cursor, start
        cursor = min(hi, end)
        if cursor == hi:
            return
    if cursor < hi:
        yield cursor, hi


def _serialize(subranges):
    return [{"start_ms":lo,"end_ms":hi} for lo, hi in subranges]


def audit(payload):
    """Return exact structural coverage; malformed inputs raise ValueError."""
    _shape(payload, "version duration_ms clips selected_ids forbidden_ids requirements", "request")
    _int(payload["version"], 1, 1, "version")
    duration = _int(payload["duration_ms"],1,MAX_DURATION_MS,"duration_ms")
    clips = {}
    for i, row in enumerate(_rows(payload["clips"],MAX_CLIPS,"clips")):
        at = f"clips[{i}]"
        _shape(row, "id scene_key start_ms end_ms eligible", at)
        ident = _id(row["id"], at+".id")
        key = _id(row["scene_key"],at+".scene_key")
        lo, hi = _bounds(row,duration,at)
        if ident in clips or type(row["eligible"]) is not bool:
            raise ValueError(f"{at}: duplicate ID or non-Boolean eligibility")
        clips[ident] = (key, lo, hi, row["eligible"])
    selected = _ids(payload["selected_ids"],"selected_ids",clips)
    forbidden = _ids(payload["forbidden_ids"],"forbidden_ids",clips)
    required = {}
    for i, row in enumerate(_rows(payload["requirements"],MAX_REQUIREMENTS,"requirements")):
        at = f"requirements[{i}]"
        _shape(row, "id start_ms end_ms", at)
        ident = _id(row["id"], at+".id")
        if ident in required:
            raise ValueError(f"{at}: duplicate requirement ID")
        required[ident] = _bounds(row,duration,at)
    if not required:
        raise ValueError("requirements: at least one requirement is needed")
    scenes = defaultdict(list)
    blocked, intervals = [], []
    for ident in sorted(selected):
        key, lo, hi, eligible = clips[ident]
        reasons = []
        if ident in forbidden:
            reasons.append("FORBIDDEN")
        if not eligible:
            reasons.append("INELIGIBLE")
        if reasons:
            blocked.append({"id":ident,"reasons":reasons})
        else:
            intervals.append((lo,hi))
            scenes[key].append(ident)
    repeated = [{"scene_key":key,"clip_ids":ids}
                for key, ids in sorted(scenes.items()) if len(ids)>1]
    covered = _union(intervals)
    ends = [hi for _, hi in covered]
    all_gaps = 0
    gaps_for_required = []
    trunc = False
    for ident, (lo,hi) in sorted(required.items()):
        amount_uncovered, gap_count = 0, 0
        retained = []
        for a, b in _fragments(covered,ends,lo,hi):
            all_gaps += 1
            gap_count += 1
            amount_uncovered += b-a
            if all_gaps <= MAX_FRAGMENT_REPORTS:
                retained.append((a,b))
            else:
                trunc = True
        gaps_for_required.append({"id":ident,"start_ms":lo,"end_ms":hi,"uncovered_ms":amount_uncovered,
                                 "covered_ms":hi-lo-amount_uncovered,"gap_count":gap_count,
                                 "gaps":_serialize(retained),
                                 "gaps_truncated":gap_count>len(retained)})
    return {"version":1,"status":"BLOCK" if blocked or repeated or all_gaps else "PASS",
            "coverage":_serialize(covered),"covered_ms":sum(hi-lo for lo,hi in covered),
            "excluded_selected":blocked,"repeated_scenes":repeated,
            "requirements":gaps_for_required,"total_gap_fragments":all_gaps,"gaps_truncated":trunc}


def _pairs(rows):
    out = {}
    for key, value in rows:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out


def _constant(value):
    raise ValueError("non-JSON constant")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    args = parser.parse_args(argv)
    try:
        with Path(args.plan).open("rb") as stream:
            raw = stream.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError("input exceeds 2,000,000 bytes")
        plan = json.loads(raw.decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)
        result = audit(plan)
    except (ValueError,OSError,RecursionError) as error:
        print(f"clip-coverage-audit: {error}",file=sys.stderr)
        return 2
    print(json.dumps(result,sort_keys=True,indent=2))
    return 0 if result["status"]=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())
