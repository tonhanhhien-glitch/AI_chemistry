"""Summarize live_<label>.json files written by live_llm.py.

Usage: python summarize_live.py eval_results/live_trial.json
Prints the metrics reported in the manuscript and writes <file>.audit.txt listing every
critic rejection with the tokens that triggered it, for manual true/false classification.
"""
import collections, json, os, re, statistics, sys

_GEOMETRIES = {"linear", "trigonal planar", "bent", "tetrahedral", "trigonal pyramidal", "trigonal bipyramidal",
               "seesaw", "T-shaped", "octahedral", "square pyramidal", "square planar"}


def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.1f}%)" if b else f"{a}/0"


def q(values, p):
    values = sorted(values)
    if not values:
        return float("nan")
    k = (len(values) - 1) * p
    lo = int(k); hi = min(lo + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def triggers(text, codes):
    """Re-extract the tokens behind each violation code (mirrors validation_service.py)."""
    low = text.casefold(); out = {}
    if "contradictory_ax_en" in codes:
        out["ax"] = sorted(set(re.findall(r"AX\d+(?:E\d*)?", text, flags=re.I)))
    if "contradictory_geometry" in codes:
        out["geo"] = sorted(g for g in _GEOMETRIES if g.casefold() in low)
    if "contradictory_angle" in codes:
        out["angles"] = sorted(set(re.findall(r"(\d+(?:\.\d+)?)\s*°", text)))
    if "missing_or_contradictory_charge" in codes:
        out["charge"] = re.findall(r"(?:điện tích hình thức|formal charges?)[^.\d+-]{0,30}(?:bằng|sum(?:ming)? to)?\s*([+-]?\d+)", low)
    if "missing_or_contradictory_valence_total" in codes:
        out["ve"] = re.findall(r"(\d+)\s+(?:electron hoá trị|valence electrons)", low)
    if "missing_or_contradictory_bonding_domains" in codes:
        out["bd"] = re.findall(r"(\d+)\s+(?:miền liên kết|bonding domains?)", low)
    if "missing_or_contradictory_lone_pair_domains" in codes:
        out["lp"] = re.findall(r"(\d+)\s+(?:miền (?:cặp electron )?tự do|lone-pair domains?)", low)
    return out


def summarize(path):
    d = json.load(open(path))
    reqs = d["requests"]; n = len(reqs)
    print(f"\n=== {os.path.basename(path)}  ({d['chain']}), level={d['level']}, {len(d['species'])} species, {n} requests")
    outcome = collections.Counter()
    first_codes, retry_codes = collections.Counter(), collections.Counter()
    call_lat, req_lat, calls, errors = [], [], 0, collections.Counter()
    by_lang = collections.defaultdict(lambda: [0, 0])
    audit = []
    for r in reqs:
        critic = [e for e in r["events"] if e["kind"] == "critic"]
        llm = [e for e in r["events"] if e["kind"] == "llm"]
        calls += len(llm)
        call_lat += [e["latency_s"] for e in llm if "error" not in e]
        req_lat.append(r["total_s"])
        for e in r["events"]:
            if "error" in e:
                errors[e["error"].split(":")[0]] += 1
        by_lang[r["lang"]][1] += 1
        if r["first_pass"]:
            outcome["pass_first"] += 1; by_lang[r["lang"]][0] += 1
        elif r["source"] != "deterministic_fallback":
            outcome["pass_retry"] += 1
        elif len(critic) == 2:
            outcome["fallback_critic_twice"] += 1
        else:
            outcome["fallback_error"] += 1
        for i, c in enumerate(critic):
            if not c["ok"]:
                (first_codes if i == 0 else retry_codes).update(c["codes"])
                audit.append((r["formula"], r["lang"], i + 1, c["codes"], triggers(c["text"], c["codes"]), c["text"]))
    fb = outcome["fallback_critic_twice"] + outcome["fallback_error"]
    rejected_first = n - outcome["pass_first"] - sum(1 for r in reqs if not [e for e in r["events"] if e["kind"] == "critic"])
    print("pass at first attempt :", pct(outcome["pass_first"], n), " by language:", {k: pct(*v) for k, v in by_lang.items()})
    print("pass after one retry  :", pct(outcome["pass_retry"], n), f" (retry rescued {pct(outcome['pass_retry'], max(rejected_first, 0))} of first-attempt rejections)")
    print("template fallback     :", pct(fb, n), f" critic twice={outcome['fallback_critic_twice']}, format/provider error={outcome['fallback_error']}")
    print("LLM calls             :", calls, " errors:", dict(errors))
    print(f"latency per LLM call  : median {statistics.median(call_lat):.1f} s, p95 {q(call_lat, .95):.1f} s, max {max(call_lat):.1f} s")
    print(f"latency per request   : median {statistics.median(req_lat):.1f} s, p95 {q(req_lat, .95):.1f} s")
    print("codes, first attempts :", dict(first_codes.most_common()))
    print("codes, retries        :", dict(retry_codes.most_common()))
    sec = collections.Counter(); sec_rows = []
    for r in reqs:
        for kind, snippet in r["secondary"]:
            sec[kind] += 1; sec_rows.append((r["formula"], r["lang"], kind, snippet))
    shown = sum(1 for r in reqs if r["source"] != "deterministic_fallback")
    print(f"secondary flags on {shown} narrations that passed:", dict(sec))
    for row in sec_rows:
        print("   ", row)
    b = d["baseline"]; nb = len(b)
    fields = collections.Counter(); wrong = []
    for x in b:
        for k, ok in x["checks"].items():
            fields[k] += ok
        if not x["all_correct"]:
            wrong.append((x["formula"], x["class"], x["answer"], x.get("reference"), x["error"]))
    print("unguarded baseline    : all four correct", pct(sum(x["all_correct"] for x in b), nb),
          {k: f"{v}/{nb}" for k, v in fields.items()},
          f"median latency {statistics.median([x['latency_s'] for x in b]):.1f} s;",
          "JSON-only instruction followed:", pct(sum(x.get("format_ok", True) for x in b), nb))
    for w in wrong:
        print("   ", w)
    with open(os.path.splitext(path)[0] + ".audit.txt", "w") as fh:
        for i, (f, lang, att, codes, trig, text) in enumerate(audit):
            if i:
                fh.write("\n")
            fh.write(f"### {f} {lang} attempt {att} {codes} {trig}\n{text}\n")
    print("audit file:", os.path.splitext(path)[0] + ".audit.txt", f"({len(audit)} rejections)")


for p in sys.argv[1:]:
    summarize(p)
