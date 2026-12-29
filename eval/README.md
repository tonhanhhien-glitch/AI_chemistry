# VSEPR-AI evaluation materials

This directory contains the inputs, scripts and results for RQ1–RQ5 and the student survey. For Table 5, use **runs B and C**. Their archived configurations differ from the model names reported by the authors. See [Model identification](#model-identification) before attributing the results to specific models.

## Reproduce the analysis

Use a full Git clone with the history of the `dev` branch. The runner extracts the study version into a temporary directory so the application in your checkout stays unchanged. From the repository root, using Bash, Git, Python 3.12, Node.js and npm, run the following commands.

```sh
git fetch origin dev
python -m venv .venv
source .venv/bin/activate
python -m pip install -r eval/requirements.txt
bash eval/run.sh
```

The default run uses no AI credentials or live chemistry services. npm downloads the locked dependencies for the front-end tests. Results go to `eval/generated/`. The offline engine and tests use commit `643c67b761ece5ff705d96e2e74a278d06f123a4`. The archived live evaluation used the client, configuration and explanation/chat schemas from `defd2fc735cb6cba39979af508a6990cc9bc9437`. The dependency pins describe the verification environment. Timings depend on the host.

| Study component | Inputs | Analysis and results |
|---|---|---|
| RQ1 | [76 labels](data/benchmark.csv), [19 curated records](data/curated_molecules.json), [20 probes with expected codes](data/out_of_scope.csv) | [bench.py](bench.py) checks the labels and refusals. The `curated` flag separates 19 records from the other 57. |
| RQ2 | [15 NIST CCCBDB records](data/experimental_geometries.json) | [RQ1 and RQ2 rerun](results/rq1_rq2_rerun.json) includes angles and deviations. Select rows with `evidence` equal to `experimental`. |
| RQ3 | 76 species × two languages, seed 7 | [faults.py](faults.py) regenerated the [1,444 texts and decisions](results/rq3_cases.json) and [summary](results/rq3_summary.json). Nine fault types apply to all 152 texts and one to the 76 Vietnamese texts. |
| RQ4 | Study source and dependency lockfile | [run.sh](run.sh) runs pytest and Vitest. The verification run passed 748 back-end and 291 front-end tests. The benchmark also times 76 analysis requests. |
| RQ5 | [50 sampled species](data/rq5_sample.csv) | [sample.py](sample.py) uses stratified sampling by class with seed 7. [summarize_live.py](summarize_live.py) computes metrics and rejection reports. [audit_live.py](audit_live.py) flags accepted text for review. |
| Table 4 | [23 anonymous response rows](data/survey.csv) | [survey.py](survey.py) computes item and dimension statistics, reliability and Spearman correlations. |

The RQ1–RQ3 result files are regenerated outputs. The RQ5 files contain archived responses. To reproduce the sample or the survey independently, run `python eval/sample.py` or `python eval/survey.py`.

## Model identification

The `label` and `label_type` fields reflect the authors’ subsequent identification of the models. The original `chain`, provider, source, response text, critic decisions and timing fields are preserved. The historical client recorded the configured chain but did not save the model ID returned by each API response. The two sets of names therefore remain unreconciled. The results below identify runs by letter.

| Run | Author-reported name | Recorded configuration | First pass | Retry pass | Fallback | Baseline correct |
|---|---|---|---:|---:|---:|---:|
| [A](results/rq5_run_a.json), additional run | GPT-4o | `anthropic:claude-haiku-5-5` | 95 | 5 | 0 | 49/50 |
| [B](results/rq5_run_b.json), Table 5, first column of results | GPT-4o | `anthropic:claude-haiku-5-5` | 93 | 5 | 2 | 50/50 |
| [C](results/rq5_run_c.json), Table 5, second column of results | Gemma 4 | `openrouter:qwen3.8:27b` | 94 | 1 | 5 | 42/50 |

The run notes describe a local Ollama endpoint for C with `reasoning_effort=none`. The `openrouter` prefix identifies the adapter and does not establish the hosting service. Runs B and C each contain 50 English and 50 Vietnamese intermediate-level requests, plus 50 formula-and-charge baselines. The 200 narration requests produced 213 calls including retries. In `requests[].events`, each `llm` event records raw output and latency in seconds. The following `critic` event contains the decision and codes. The next pair, when present, represents the retry. The final `source` identifies template fallbacks. Each `baseline` entry contains the raw response, reference, checks and latency.

The [B](results/rq5_run_b.audit.txt) and [C](results/rq5_run_c.audit.txt) reports list all 20 rejected attempts. The automated checks and a separate LLM reader found no factual or lexical contradictions in the 193 accepted narrations. No chemistry expert assessed their semantic accuracy. Run A is retained separately for transparency. The reader flagged five explanations in A involving NF3, H3O+ and XeF4.

### Optional new live run

Live calls require a provider account and may incur charges. Choose exactly one provider, set its API key in the shell and supply the desired model ID. For example, with `OPENAI_API_KEY` set, run the following command after setting `MODEL_ID`.

```sh
ENABLE_OPENAI=1 OPENAI_MODEL="${MODEL_ID:?set MODEL_ID}" bash eval/run.sh live replication_1
```

The [client patch](capture_model.patch) applies only to the temporary checkout. It exposes the API's response model in `returned_model` for new narrations and baselines. A missing ID remains null. New runs do not reconstruct missing metadata in the archive. Live outputs and latencies can vary.

## Survey coding

The rows are shuffled and contain only numeric answers. Timestamps, response IDs and free text are excluded. Prior understanding and overall usefulness range from 1 to 5. AI use is coded 1 for sometimes, 2 for often and 3 for very often. U1–U3, C1–C6, R1 and I1–I2 follow Table 4 in order and use 1 for strongly disagree through 5 for strongly agree. The seven remaining fields indicate selected features (1 selected, 0 otherwise). The survey interface offered the optional Tutor chat and lacked the Narrator panel. The AI-explanations item therefore describes the pilot interface only.
