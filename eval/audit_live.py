"""Extra audit of the narrations that passed the critic (candidates for manual reading).

The narrator is given only: formula, charge, valence-electron count, domain counts, AXnEm symbol, both geometry names,
angle labels, a polarity note and a teaching note. Anything beyond that is an invented fact that the critic cannot see.
This script flags four kinds of candidates in live_<label>.json and prints the sentence around each one:

  polarity_uncurated   a polar/nonpolar claim for a species whose polarity note says "not inferred"
  polarity_mismatch    a polar/nonpolar claim that is the opposite of the curated polarity note
  hybridization        any sp/sp2/sp3/sp3d/sp3d2 label or the word hybridization
  numeric_property     bond lengths (Å, pm, nm), dipole moments (D) or energies (kJ, eV) that no fact supplies

Run from AI_chemistry/backend (like live_llm.py):  python ../eval/audit_live.py eval_results/live_trial.json ...
Every flag is a candidate, not a verdict: read the printed sentence and classify it.
"""
import json, os, re, sys

sys.path.insert(0, os.getcwd())
os.environ.setdefault("EVAL_AUDIT", "1")
from app.services.formula_parser import parse_formula
from app.services.molecule_resolver import resolve_molecule

NOT_INFERRED = re.compile(r"not inferred|không tự động suy luận|không suy luận", re.I)
NONPOLAR = re.compile(r"\bnon-?polar\b|\bapolar\b|không phân cực|(?:no|zero) net dipole|net dipole (?:moment )?(?:of|is) zero|dipoles? (?:cancel|sum to zero)|"
                      r"(?<!not )(?<!n't )cancel(?:s|led)? out|(?<!không )(?<!không bị )(?<!chưa )triệt tiêu|(?<!không )bù trừ|moment lưỡng cực bằng 0", re.I)
POLAR = re.compile(r"\bnon-?polar\b|\bapolar\b|không phân cực|(?:no|zero) net dipole|net dipole (?:moment )?(?:of|is) zero|dipoles? (?:cancel|sum to zero)|cancel(?:s|led)? out|triệt tiêu|bù trừ|moment lưỡng cực bằng 0", re.I)
POLAR = re.compile(r"\bpolar\b|phân cực|net dipole|lưỡng cực", re.I)
# sentences that decline to draw a polarity conclusion, or only mention polar bonds / bond dipoles in passing
BENIGN = re.compile(r"polar(?:ity)? (?:is|was|are)? ?not|not (?:state|claim|infer|conclude)|does not (?:claim|infer|state)|"
                    r"do not conclude|no (?:conclusion|claim)|không (?:đủ|cung cấp|xác nhận|dùng|được (?:dùng|suy)|tự|nên|kết luận|nêu|khẳng định|có (?:thông tin|kết luận))|"
                    r"chưa được tuyển chọn|không được tuyển chọn|không đưa ra|không (?:thể )?suy|polar bonds?|liên kết phân cực|ghi chú về độ phân cực|trong dữ liệu|"
                    r"độ phân cực không|không có thông tin|không được dùng", re.I)
HYBRID = re.compile(r"\bsp\d?(?:d\d?)?\b|\bsp[23]\b|hybridi[sz]|lai hóa|lai hoá", re.I)
NUMERIC = re.compile(r"\d\s*(?:Å|angstrom|pm\b|nm\b|kJ|kcal|eV\b|D\b|debye)", re.I)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def reference_polarity(rec, lang):
    note = rec[f"polarity_note_{'en' if lang == 'en' else 'vi'}"] or ""
    if NOT_INFERRED.search(note):
        return None
    return "nonpolar" if NONPOLAR.search(note) else "polar"


def audit(path):
    d = json.load(open(path))
    print(f"\n=== {os.path.basename(path)} ({d['chain']}): {len(d['requests'])} requests")
    flags, shown = [], 0
    cache = {}
    for r in d["requests"]:
        if r["source"] == "deterministic_fallback":
            continue
        shown += 1
        if r["formula"] not in cache:
            cache[r["formula"]] = resolve_molecule(parse_formula(r["formula"]))[1]
        ref = reference_polarity(cache[r["formula"]], r["lang"])
        for s in sentences(r["final_text"]):
            if HYBRID.search(s):
                flags.append((r["formula"], r["lang"], "hybridization", s))
            if NUMERIC.search(s):
                flags.append((r["formula"], r["lang"], "numeric_property", s))
            if BENIGN.search(s) or not (NONPOLAR.search(s) or POLAR.search(s)):
                continue
            claim = "nonpolar" if NONPOLAR.search(s) else "polar"
            if ref is None:
                flags.append((r["formula"], r["lang"], "polarity_uncurated", s))
            elif claim != ref:
                flags.append((r["formula"], r["lang"], "polarity_mismatch", s))
    print(f"narrations audited (not template fallbacks): {shown}; candidates: {len(flags)}")
    for f in flags:
        print(f"  [{f[2]}] {f[0]} {f[1]} ({cache[f[0]]['source']}; ref={reference_polarity(cache[f[0]], f[1])}): {f[3][:260]}")
    return flags


if __name__ == "__main__":
    for p in sys.argv[1:]:
        audit(p)
