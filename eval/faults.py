"""Fault-injection evaluation of the critic agent (app/services/validation_service.py).

Run from AI_chemistry/backend:  python ../eval/faults.py
"""
import json, re, sys, os, random, collections
sys.path.insert(0, os.getcwd())  # run from AI_chemistry/backend
from app.services.formula_parser import parse_formula
from app.services.molecule_resolver import resolve_molecule
from app.services.structure3d_service import resolve_structure3d
from app.services.bond_angle_service import build_bond_angles
from app.services.ai_explanation_service import deterministic_explanation
from app.services.validation_service import validate_explanation_text
from app.chemistry.vsepr_rules import VSEPR_RULES
from sample import SUPPORTED
OUT = os.environ.get("EVAL_OUT", "eval_results"); os.makedirs(OUT, exist_ok=True)

random.seed(7)
GEOS = sorted({r.molecular_geometry for r in VSEPR_RULES.values()} | {r.electron_geometry for r in VSEPR_RULES.values()})
GEO_VI = {r.molecular_geometry: r.molecular_geometry_vi for r in VSEPR_RULES.values()} | {r.electron_geometry: r.electron_geometry_vi for r in VSEPR_RULES.values()}

def record_for(formula):
    p = parse_formula(formula)
    _, rec = resolve_molecule(p)
    rec = dict(rec)
    s = resolve_structure3d(rec).structure
    rec["_bond_angles"] = build_bond_angles(rec, s).model_dump()
    return rec

def text_of(expl):
    return " ".join(expl.sections.model_dump().values())

def allowed_numbers(rec):
    nums = set(re.findall(r"\d+(?:\.\d+)?", rec["ideal_angle"]))
    for g in rec["_bond_angles"].values():
        if isinstance(g, list):
            for e in g: nums.update(re.findall(r"\d+(?:\.\d+)?", str(e.get("display_label",""))))
    return nums

def perturb(rec, lang, kind):
    e = deterministic_explanation(rec, "intermediate", lang)
    s = e.sections.model_dump()
    ve, ch = rec["total_valence_electrons"], rec["charge"]
    if kind == "valence_count":
        k = "electron hoá trị" if lang=="vi" else "valence electrons"
        s["lewis"] = s["lewis"].replace(f"{ve} {k}", f"{ve+2} {k}")
    elif kind == "formal_charge_sum":
        new = ch-1 if ch!=0 else 1
        s["lewis"] = re.sub(r"(bằng|summing to) (-?\d+)", lambda m: f"{m.group(1)} {new}", s["lewis"])
    elif kind == "bonding_domains":
        k = "miền liên kết" if lang=="vi" else "bonding domains"
        s["ax_en"] = s["ax_en"].replace(f"{rec['bonding_domains']} {k}", f"{rec['bonding_domains']+1} {k}")
    elif kind == "lone_pair_domains":
        k = "miền cặp electron tự do" if lang=="vi" else "lone-pair domains"
        s["ax_en"] = s["ax_en"].replace(f"{rec['lone_pair_domains']} {k}", f"{rec['lone_pair_domains']+1} {k}")
    elif kind == "axe_notation":
        other = random.choice([a for a in VSEPR_RULES if a != rec["ax_en"]])
        s["ax_en"] = s["ax_en"].replace(rec["ax_en"], other)
    elif kind == "geometry_name_en":
        wrong = random.choice([g for g in GEOS if g not in (rec["molecular_geometry"], rec["electron_geometry"])])
        s["molecular_geometry"] += f" The molecule is therefore {wrong}."
    elif kind == "geometry_name_vi_only":
        wrong = random.choice([g for g in GEOS if g not in (rec["molecular_geometry"], rec["electron_geometry"]) and GEO_VI[g] not in (rec["molecular_geometry_vi"], rec["electron_geometry_vi"])])
        s["molecular_geometry"] += f" Vì vậy phân tử có dạng {GEO_VI[wrong]}."
    elif kind == "angle_degree_symbol":
        bad = random.choice([x for x in ["104.5","107","120","109.5","90","180","117","101"] if x not in allowed_numbers(rec)])
        s["molecular_geometry"] += f" The bond angle is {bad}°."
    elif kind == "angle_spelled_unit":
        bad = random.choice([x for x in ["104.5","107","120","109.5","90","180","117","101"] if x not in allowed_numbers(rec)])
        unit = "độ" if lang=="vi" else "degrees"
        s["molecular_geometry"] += f" The bond angle is {bad} {unit}."
    elif kind == "missing_formula":
        for key in s: s[key] = s[key].replace(rec["formula"], "this species")
    return " ".join(s.values())

KINDS = ["valence_count","formal_charge_sum","bonding_domains","lone_pair_domains","axe_notation",
         "geometry_name_en","geometry_name_vi_only","angle_degree_symbol","angle_spelled_unit","missing_formula"]
res = collections.defaultdict(lambda: [0,0]); fp=[0,0]; fp_cases=[]
records = {f: record_for(f) for f,_,_ in SUPPORTED}
cases = []
for f, rec in records.items():
    for lang in ("en","vi"):
        ok, probs = validate_explanation_text(text_of(deterministic_explanation(rec,"intermediate",lang)), rec)
        fp[1]+=1; fp[0]+= (not ok)
        if not ok: fp_cases.append((f,lang,probs))
        for kind in KINDS:
            if kind=="geometry_name_vi_only" and lang=="en": continue
            txt = perturb(rec, lang, kind)
            ok, probs = validate_explanation_text(txt, rec)
            cases.append(dict(formula=f, language=lang, fault=kind, text=txt,
                              rejected=not ok, codes=list(probs)))
            res[(kind,lang)][1]+=1; res[(kind,lang)][0]+= (not ok)
out = {"false_positive":fp, "fp_cases":fp_cases, "detection":{f"{k}|{l}":v for (k,l),v in res.items()}}
json.dump(out, open(os.path.join(OUT, "faults.json"),"w"), indent=1, ensure_ascii=False)
print("clean texts flagged (false positives):", fp, fp_cases[:5])
for (k,l),(d,n) in sorted(res.items()): print(f"{k:24s} {l}: {d}/{n} = {d/n:.2%}")

assert len(cases) == 1444
with open(os.path.join(OUT, "rq3_cases.json"), "w", encoding="utf-8") as fh:
    json.dump(cases, fh, indent=1, ensure_ascii=False)
    fh.write("\n")
