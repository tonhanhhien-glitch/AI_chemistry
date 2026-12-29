"""Live-LLM evaluation of gated narration (Algorithm 1) plus an unguarded baseline.

Runs the app's own narrator prompt, critic, retry and template fallback
(app/services/ai_explanation_service.py at commit 643c67b) against a live model,
with the deployed LLM client (app/services/llm_client.py from commit defd2fc,
which adds Claude through the Anthropic SDK). Chemistry stays offline
(PubChem, RDKit and live NIST disabled), exactly as in bench.py and faults.py.

Design: 50 of the 76 benchmark species, stratified by AXnEm class with a fixed
seed, each narrated in English and Vietnamese at the intermediate level
(100 narration requests per model). The baseline asks the same model, with no
facts supplied, for the valence-electron count, AXnEm class and both geometries
of the same 50 species (50 short calls per model).

Use run.sh live as described in README.md. Only the temporary client
is patched to expose the API response model for new calls.

Optional switches (the app code itself is never modified):
  EVAL_EXTRA_BODY='{"reasoning_effort": "none"}'  extra JSON fields merged into every chat-completions request of the
      OpenAI-compatible providers (used to switch off a local model's reasoning, which otherwise consumes the app's fixed
      1,000-token cap and returns empty content); recorded in the output file.
  EVAL_SUBSET=25  keep a stratified, seeded subset of the 50 sampled species (nested in the full sample)
"""
import json, os, re, sys, time

sys.path.insert(0, os.getcwd())  # run from AI_chemistry/backend
from app.services import ai_explanation_service as narr
from app.services import llm_client
from app.services.formula_parser import parse_formula
from app.services.molecule_resolver import resolve_molecule
from app.services.structure3d_service import resolve_structure3d
from app.services.bond_angle_service import build_bond_angles
from app.chemistry.vsepr_rules import VSEPR_RULES

# --- optional request-body overlay for OpenAI-compatible providers (harness only) ---
EXTRA_BODY = json.loads(os.environ.get("EVAL_EXTRA_BODY", "{}"))
if EXTRA_BODY:
    import httpx
    _orig_post = httpx.Client.post

    def _post(self, url, **kw):
        if isinstance(kw.get("json"), dict):
            kw["json"] = {**kw["json"], **EXTRA_BODY}
        return _orig_post(self, url, **kw)

    httpx.Client.post = _post

OUT = os.environ.get("EVAL_OUT", "eval_results"); os.makedirs(OUT, exist_ok=True)
from sample import N_SPECIES, SEED, SUPPORTED, stratified_sample
LEVEL = "intermediate"


def record_for(formula):
    _, rec = resolve_molecule(parse_formula(formula))
    rec = dict(rec)
    rec["_bond_angles"] = build_bond_angles(rec, resolve_structure3d(rec).structure).model_dump()
    return rec


def allowed_numbers(rec):
    nums = set(re.findall(r"\d+(?:\.\d+)?", rec["ideal_angle"]))
    for g in rec["_bond_angles"].values():
        if isinstance(g, list):
            for e in g:
                if isinstance(e, dict):
                    nums.update(re.findall(r"\d+(?:\.\d+)?", str(e.get("display_label", ""))))
    return nums


GEO_VI = sorted({r.molecular_geometry_vi for r in VSEPR_RULES.values()} | {r.electron_geometry_vi for r in VSEPR_RULES.values()}, key=len, reverse=True)
QUALIFIER = re.compile(r"(<|~|≈|≤|less than|smaller than|below|slightly|approximately|about|around|nhỏ hơn|bé hơn|dưới|khoảng|xấp xỉ|gần)\s*$", re.I)


def secondary_checks(text, rec, lang):
    """Contradictions outside the critic's design, used to audit narrations that passed it."""
    flags = []
    allowed = allowed_numbers(rec)
    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(?:degrees?\b|độ\b)", text, re.I):
        if m.group(1).replace(",", ".") not in allowed:
            flags.append(("spelled_unit_angle", m.group(0)))
    if lang == "vi":
        # "lưỡng chóp tam giác" is a common synonym of the rule table's "lưỡng tháp tam giác"
        # (trigonal bipyramidal); without this it would be misread as "chóp tam giác" (trigonal pyramidal).
        rest = text.casefold().replace("lưỡng chóp tam giác", "lưỡng tháp tam giác")
        ok_vi = {rec["electron_geometry_vi"].casefold(), rec["molecular_geometry_vi"].casefold()}
        for name in GEO_VI:
            n = name.casefold()
            if n in rest:
                if n not in ok_vi:
                    flags.append(("vi_geometry_name", name))
                rest = rest.replace(n, " ")
    labels = []
    for g in rec["_bond_angles"].values():
        if isinstance(g, list):
            labels += [str(e.get("display_label", "")) for e in g if isinstance(e, dict)]
    labels.append(rec["ideal_angle"])
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*°", text):
        num = m.group(1)
        hits = [lab for lab in labels if re.search(rf"(?<![\d.]){re.escape(num)}(?![\d.])", lab)]
        if hits and all(re.search(rf"[<~]\s*{re.escape(num)}", lab) for lab in hits):
            if not QUALIFIER.search(text[max(0, m.start() - 20):m.start()]):
                flags.append(("qualifier_dropped", text[max(0, m.start() - 25):m.end()]))
    for m in re.finditer(r"\d+,\d+\s*°", text):
        flags.append(("decimal_comma_angle", m.group(0)))
    return flags


# --- instrumentation around the unmodified app code ---------------------------------
EVENTS = []
_orig_complete, _orig_call, _orig_validate = llm_client.complete, narr._call_llm, narr.validate_explanation_text


def _complete(system, messages, temperature, max_tokens):
    t0 = time.perf_counter()
    try:
        out = _orig_complete(system, messages, temperature, max_tokens)
        EVENTS.append({"kind": "llm", "latency_s": time.perf_counter() - t0, "provider": out.provider,
                       "returned_model": out.returned_model, "raw": out.text})
        return out
    except Exception as exc:
        EVENTS.append({"kind": "llm", "latency_s": time.perf_counter() - t0, "error": str(exc)})
        raise


def _call(record, level, language, correction=None):
    try:
        return _orig_call(record, level, language, correction)
    except Exception as exc:
        EVENTS.append({"kind": "call_error", "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        raise


def _validate(text, record):
    ok, problems = _orig_validate(text, record)
    EVENTS.append({"kind": "critic", "ok": ok, "codes": list(problems), "text": text})
    return ok, problems


llm_client.complete = _complete
narr._call_llm = _call
narr.validate_explanation_text = _validate

sample = stratified_sample(SUPPORTED, N_SPECIES, SEED)
if os.environ.get("EVAL_SUBSET"):
    sample = stratified_sample(sample, int(os.environ["EVAL_SUBSET"]), SEED)
if os.environ.get("SMOKE"):
    sample = sample[: int(os.environ["SMOKE"])]
fingerprint = llm_client.model_fingerprint()
LABEL = sys.argv[1] if len(sys.argv) > 1 else "model"
print(f"[{LABEL}] chain={fingerprint} species={len(sample)} requests={2 * len(sample)}", flush=True)
if not fingerprint or "," in fingerprint:
    sys.exit("Enable exactly one provider for a live run.")
if not re.fullmatch(r"[A-Za-z0-9._-]+", LABEL):
    sys.exit("Use a filename-safe run label.")
if os.path.exists(os.path.join(OUT, f"live_{LABEL}.json")):
    sys.exit("Choose a new label to preserve the existing run.")

requests = []
for formula, ax, geo in sample:
    rec = record_for(formula)
    for lang in ("en", "vi"):
        narr._CACHE.clear(); EVENTS.clear()
        t0 = time.perf_counter()
        res = narr.generate_explanation(rec, LEVEL, lang)
        total = time.perf_counter() - t0
        critic = [e for e in EVENTS if e["kind"] == "critic"]
        text = " ".join(res.sections.model_dump().values())
        row = {"formula": formula, "class": ax, "lang": lang, "source": res.source, "total_s": total,
               "events": list(EVENTS), "final_text": text,
               "first_pass": bool(critic) and critic[0]["ok"],
               "secondary": secondary_checks(text, rec, lang) if res.source != "deterministic_fallback" else []}
        requests.append(row)
        print(f"  {formula:8s} {lang} source={res.source:22s} critic={[(c['ok'], c['codes']) for c in critic]} "
              f"errors={[e['error'] for e in EVENTS if 'error' in e]} {total:.1f}s", flush=True)

# --- unguarded baseline: same model, formula only ----------------------------------
RAW_SYSTEM = ("You are a general chemistry tutor. Answer with ONLY a JSON object with the keys "
              "valence_electrons (integer), ax_en (the VSEPR AXnEm class of the central atom, e.g. AX3E), "
              "electron_geometry, and molecular_geometry. Do not add other text.")


def norm_geo(s):
    s = re.sub(r"[-_]", " ", str(s).casefold()).strip()
    s = re.sub(r"\s+", " ", s)
    table = {"see saw": "seesaw", "t shaped": "t shaped", "t shape": "t shaped", "square based pyramidal": "square pyramidal",
             "square pyramid": "square pyramidal", "trigonal bipyramid": "trigonal bipyramidal", "angular": "bent",
             "v shaped": "bent", "tetrahedron": "tetrahedral", "octahedron": "octahedral", "trigonal pyramid": "trigonal pyramidal",
             "trigonal plane": "trigonal planar"}
    return table.get(s, s)


def norm_ax(s):
    s = re.sub(r"[^A-Za-z0-9]", "", str(s)).upper()
    s = re.sub(r"E1$", "E", s)
    return re.sub(r"E0$", "", s)


def parse_answer(raw):
    """Strict JSON first (format compliance); otherwise the last JSON object in the reply (content scoring)."""
    try:
        return json.loads(narr._strip_code_fence(raw)), True
    except ValueError:
        pass
    for obj in reversed(re.findall(r"\{[^{}]*\}", raw or "", flags=re.S)):
        try:
            return json.loads(obj), False
        except ValueError:
            continue
    return None, False


baseline = []
for formula, ax, geo in sample:
    rec = record_for(formula)
    charge = rec["charge"]
    user = f"Species: {formula} (net charge {charge:+d})." if charge else f"Species: {formula} (neutral)."
    t0 = time.perf_counter()
    try:
        reply = _orig_complete(RAW_SYSTEM, [{"role": "user", "content": user}], 0, 300)
        raw, provider, returned_model = reply.text, reply.provider, reply.returned_model
        err = None
    except Exception as exc:
        raw, err, provider, returned_model = "", str(exc), None, None
    dt = time.perf_counter() - t0
    ans, format_ok = parse_answer(raw)
    if raw and ans is None:
        err = err or "no_json_object"
    ans = ans or {}
    checks = {
        "valence_electrons": str(ans.get("valence_electrons")) == str(rec["total_valence_electrons"]),
        "ax_en": norm_ax(ans.get("ax_en", "")) == norm_ax(rec["ax_en"]),
        "electron_geometry": norm_geo(ans.get("electron_geometry", "")) == norm_geo(rec["electron_geometry"]),
        "molecular_geometry": norm_geo(ans.get("molecular_geometry", "")) == norm_geo(rec["molecular_geometry"]),
    }
    reference = {k: rec[k] for k in ("total_valence_electrons", "ax_en", "electron_geometry", "molecular_geometry")}
    baseline.append({"formula": formula, "class": ax, "answer": ans, "raw": raw,
                     "provider": provider, "returned_model": returned_model, "error": err, "latency_s": dt,
                     "format_ok": format_ok, "reference": reference,
                     "checks": checks, "all_correct": all(checks.values())})
    print(f"  raw {formula:8s} {'OK ' if all(checks.values()) else 'ERR'} {ans} {err or ''} {dt:.1f}s", flush=True)

out = {"label": LABEL, "chain": fingerprint, "extra_body": EXTRA_BODY, "level": LEVEL, "seed": SEED, "species": [s[0] for s in sample],
       "requests": requests, "baseline": baseline}
path = os.path.join(OUT, f"live_{LABEL}.json")
json.dump(out, open(path, "x"), indent=1, ensure_ascii=False)
print("wrote", path)
