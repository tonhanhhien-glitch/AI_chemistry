"""Offline evaluation benchmark for VSEPR-AI (all external services disabled).

Run from AI_chemistry/backend:  python ../eval/bench.py
"""
import csv, json, sys, time, statistics, os
sys.path.insert(0, os.getcwd())  # run from AI_chemistry/backend
OUT = os.environ.get("EVAL_OUT", "eval_results"); os.makedirs(OUT, exist_ok=True)
from fastapi.testclient import TestClient
from app.main import app
from app.services.formula_parser import parse_formula
from app.services.deterministic_chemistry_service import build_deterministic_record
from app.services.molecule_resolver import curated_records

client = TestClient(app)

from sample import DATA, SUPPORTED
from app.chemistry.vsepr_rules import ax_notation, VSEPR_RULES
with (DATA / "out_of_scope.csv").open() as fh:
    REFUSE = list(csv.DictReader(fh))

def analyze(formula):
    t0=time.perf_counter()
    r = client.post("/api/v1/analyze", json={"formula": formula, "language":"en"})
    return r, time.perf_counter()-t0

rows=[]; lat=[]
for f, ax, geo in SUPPORTED:
    r, dt = analyze(f)
    row={"formula":f,"expected_ax":ax,"expected_geo":geo,"status":r.status_code}
    if r.status_code==200:
        lat.append(dt)
        d=r.json(); v=d["vsepr"]; l=d["lewis"]; s=d["structure3d"]; m=d["molecule"]; ba=d["bond_angles"]
        # invariants
        bond_e = 2*sum(b["order"] for b in l["bonds"]); lp_e = 2*sum(a["lone_pairs"] for a in l["atoms"])
        fc = sum(a["formal_charge"] for a in l["atoms"])
        row.update(ax=v["ax_en"], geo=v["molecular_geometry"], egeo=v["electron_geometry"], source=m["source"],
                   ve=l["total_valence_electrons"], electron_ok=(bond_e+lp_e==l["total_valence_electrons"]),
                   fc_ok=(fc==m["charge"]), resonance=l["resonance_forms"],
                   flags={k:l["exception_flags"][k] for k in ("electron_deficient","expanded_octet","odd_electron")},
                   s3d=s["source"], evidence=s["evidence_type"],
                   angles=[(a["display_label"], a["equivalent_count"], round(a["coordinate_value_deg"],3), a.get("source_value_deg")) for a in s["angle_annotations"]],
                   preferred=[p["display_label"] for p in ba["preferred"]], pref_type=[p["evidence_type"] for p in ba["preferred"]],
                   vsepr_pred=ba["vsepr_prediction"][0]["display_label"],
                   max_angle_dev=s["geometry_evidence"]["max_angle_deviation_deg"] if s.get("geometry_evidence") else None,
                   max_len_dev=s["geometry_evidence"]["max_length_deviation_angstrom"] if s.get("geometry_evidence") else None,
                   lone_pair_domains_3d=sum(1 for e in s["electron_domains"] if e["kind"]=="lone_pair"))
        row["correct"] = (row["ax"] == ax and row["geo"] == geo)
        row["lobes_ok"] = row["lone_pair_domains_3d"] == v["lone_pair_domains"]
        row["class_ok"] = v["ax_en"] == ax_notation(v["bonding_domains"],v["lone_pair_domains"])
        rule = VSEPR_RULES[v["ax_en"]]
        row["table_ok"] = (v["electron_geometry"], v["molecular_geometry"]) == (
            rule.electron_geometry, rule.molecular_geometry)
    else:
        row["error"]=r.json().get("detail", r.json())
        row["correct"]=False
    rows.append(row)

ref_rows=[]
for probe in REFUSE:
    f, why = probe["formula"], probe["reason"]
    r, dt = analyze(f)
    body=r.json()
    code = body.get("detail", {}).get("code") if isinstance(body.get("detail"),dict) else None
    ref_rows.append({**probe, "status":r.status_code, "refused":r.status_code!=200, "code":code})

# deterministic engine vs curated golden records
agree=[]
for rec in curated_records():
    p=parse_formula(rec["formula"])
    try:
        d=build_deterministic_record(p)
        same = {k:(d[k]==rec[k]) for k in ("central_atom","total_valence_electrons","ax_en","electron_geometry","molecular_geometry","bonding_domains","lone_pair_domains")}
        same["bond_orders"]= sorted(d["bond_orders"])==sorted(rec["bond_orders"])
        same["formal_charges"]= sorted(d["formal_charges"])==sorted(rec["formal_charges"])
        same["resonance_forms"]= d["resonance_forms"]==rec["resonance_forms"]
        same["flags"]= d["exception_flags"]==rec["exception_flags"]
        agree.append({"formula":rec["formula"],"ok":all(same.values()),"diff":{k:(d.get(k),rec.get(k)) for k,v in same.items() if not v}})
    except Exception as e:
        agree.append({"formula":rec["formula"],"ok":False,"error":f"{type(e).__name__}: {e}"})

out={"supported":rows,"refuse":ref_rows,"curated_agreement":agree,
     "latency_ms":{"median":statistics.median(lat)*1000,"p95":sorted(lat)[int(0.95*len(lat))-1]*1000,"max":max(lat)*1000,"n":len(lat)}}
json.dump(out, open(os.path.join(OUT, "results.json"),"w"), indent=1, ensure_ascii=False, default=str)
print("supported correct:", sum(r["correct"] for r in rows), "/", len(rows))
for r in rows:
    if not r["correct"]: print("  MISS", r["formula"], r.get("ax"), r.get("geo"), r.get("error"))
print("refused:", sum(r["refused"] for r in ref_rows), "/", len(ref_rows))
for r in ref_rows: print("  ", r["formula"], r["status"], r["code"])
print("curated agreement:", sum(a["ok"] for a in agree), "/", len(agree))
for a in agree:
    if not a["ok"]: print("  DIFF", a)
print(out["latency_ms"])

expected_curated = {row["formula"] for row in csv.DictReader((DATA / "benchmark.csv").open()) if row["curated"] == "1"}
assert {r["formula"] for r in rows if r["source"] == "curated"} == expected_curated
observed = [r for r in rows if r.get("evidence") == "experimental"]
print("RQ2 n, max angle (degrees), max length (angstrom):", len(observed),
      max(r["max_angle_dev"] for r in observed), max(r["max_len_dev"] for r in observed))
assert len(rows) == 76 and all(r["correct"] and r["electron_ok"] and r["fc_ok"]
                                and r["class_ok"] and r["table_ok"] and r["lobes_ok"] for r in rows)
assert len(ref_rows) == 20 and all(r["refused"] and r["code"] == r["expected_code"] for r in ref_rows)
assert {r["formula"] for r in observed} == {
    r["identity"]["formula"] for r in json.loads((DATA / "experimental_geometries.json").read_text())["records"]
}
assert len(observed) == 15 and all(r["max_angle_dev"] < .02 and r["max_len_dev"] < .005 for r in observed)
