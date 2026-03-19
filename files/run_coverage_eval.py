"""
run_coverage_eval.py

Image-native coverage eval harness for DFD security requirement gap detection.

All configuration is read from eval_config.yaml.
Diagramming standards are loaded through the StandardsLoader interface —
swap connectors by changing `standards_loader` in the config, not this file.

Usage
─────
    python eval/run_coverage_eval.py
    python eval/run_coverage_eval.py --config path/to/eval_config.yaml
    python eval/run_coverage_eval.py --config eval_config.yaml --output results.json
"""

import argparse
import base64
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import mlflow
import yaml

# Standards loader lives alongside this file in eval/
sys.path.insert(0, str(Path(__file__).parent))
from standards_loader import get_loader, DiagramStandards


# ── CLI ────────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="DFD coverage eval harness")
    p.add_argument("--config", default="eval_config.yaml",
                   help="Path to eval_config.yaml (default: eval_config.yaml)")
    p.add_argument("--output", default="eval_results.json",
                   help="Path to write JSON results (default: eval_results.json)")
    return p.parse_args()


# ── Config loading ─────────────────────────────────────────────────────────────

def load_config(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


# ── Corpus loading ─────────────────────────────────────────────────────────────

def load_corpus(path: Path) -> tuple[dict, str]:
    """Return ({req_id: req_dict}, version_string)."""
    with open(path) as f:
        data = yaml.safe_load(f)
    return {r["id"]: r for r in data["requirements"]}, data["version"]


def format_requirements(requirements: dict) -> str:
    lines = []
    for req_id, req in requirements.items():
        lines.append(
            f"[{req_id}] ({req['category'].upper()}, severity: {req['severity']})\n"
            f"{req['text'].strip()}"
        )
    return "\n\n".join(lines)


# ── Prompt assembly ────────────────────────────────────────────────────────────

PROMPT_TEMPLATE = """\
You are a security architect performing a gap analysis on a data flow diagram.

The image attached is a DFD under review.

Your task: examine the diagram and identify which security requirements below
are NOT adequately addressed. A requirement is "missing" if the diagram shows
no visible evidence that the control exists — no label, annotation, component,
or notation element that satisfies it according to the diagramming conventions
described below.

Return ONLY a JSON array of the requirement IDs that are missing.
Return an empty array [] if all requirements appear satisfied.
Do not include explanations, preamble, or markdown — only the JSON array.

Example response: ["REQ-003", "REQ-007"]

Work through the diagram systematically before answering:
- For each data flow arrow: is authentication shown? Is encryption labeled?
- For each trust boundary crossing: is it explicitly drawn and annotated?
- For each datastore: is data classification shown? Is encryption at rest noted?
- For each external actor entry point: is input validation referenced?
- Are audit logging and rate limiting components visible anywhere?

{notation_block}

## Security Requirements

{requirements_text}
"""


def build_prompt(standards: DiagramStandards, requirements: dict) -> str:
    return PROMPT_TEMPLATE.format(
        notation_block    = standards.as_prompt_block(),
        requirements_text = format_requirements(requirements),
    )


# ── Image loading ──────────────────────────────────────────────────────────────

SUPPORTED_IMAGE_TYPES = {
    ".png":  "image/png",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf":  "application/pdf",
}


def load_image_as_part(image_path: Path) -> dict:
    """
    Encode a DFD image as a Gemini inline_data part.

    For files above ~4 MB, use the File API instead:
        import google.generativeai as genai
        file = genai.upload_file(path=image_path, mime_type=mime_type)
        return file
    """
    suffix    = image_path.suffix.lower()
    mime_type = SUPPORTED_IMAGE_TYPES.get(suffix)
    if not mime_type:
        raise ValueError(
            f"Unsupported image format '{suffix}'. "
            f"Supported: {list(SUPPORTED_IMAGE_TYPES.keys())}"
        )
    encoded = base64.standard_b64encode(image_path.read_bytes()).decode("utf-8")
    return {"inline_data": {"mime_type": mime_type, "data": encoded}}


# ── Gemini call ────────────────────────────────────────────────────────────────

def query_gemini_with_image(image_path: Path, prompt_text: str, model_name: str) -> str:
    import google.generativeai as genai
    genai.configure(api_key=os.environ["GOOGLE_API_KEY"])
    model = genai.GenerativeModel(model_name)

    response = model.generate_content(
        contents=[
            load_image_as_part(image_path),   # DFD image
            {"text": prompt_text},            # requirements + notation conventions
        ],
        generation_config=genai.GenerationConfig(temperature=0.0),
    )
    return response.text.strip()


# ── Scoring ────────────────────────────────────────────────────────────────────

@dataclass
class EvalResult:
    artifact_id:      str
    image_path:       str = ""
    true_positives:   set = field(default_factory=set)
    false_positives:  set = field(default_factory=set)
    false_negatives:  set = field(default_factory=set)
    raw_llm_response: str = ""

    @property
    def recall(self) -> float:
        d = len(self.true_positives) + len(self.false_negatives)
        return len(self.true_positives) / d if d else 1.0

    @property
    def precision(self) -> float:
        d = len(self.true_positives) + len(self.false_positives)
        return len(self.true_positives) / d if d else 1.0

    @property
    def hallucination_rate(self) -> float:
        t = len(self.true_positives) + len(self.false_positives)
        return len(self.false_positives) / t if t else 0.0

    @property
    def f1(self) -> float:
        if self.precision + self.recall == 0:
            return 0.0
        return 2 * (self.precision * self.recall) / (self.precision + self.recall)

    def to_dict(self) -> dict:
        return {
            "artifact_id":       self.artifact_id,
            "image_path":        self.image_path,
            "recall":            round(self.recall, 4),
            "precision":         round(self.precision, 4),
            "hallucination_rate": round(self.hallucination_rate, 4),
            "f1":                round(self.f1, 4),
            "true_positives":    sorted(self.true_positives),
            "false_positives":   sorted(self.false_positives),
            "false_negatives":   sorted(self.false_negatives),
            "raw_llm_response":  self.raw_llm_response,
        }


def parse_llm_response(response: str) -> set[str]:
    clean = response.replace("```json", "").replace("```", "").strip()
    try:
        ids = json.loads(clean)
        return set(ids) if isinstance(ids, list) else set()
    except json.JSONDecodeError:
        print(f"  Warning: could not parse response as JSON:\n  {response[:200]}")
        return set()


def score_result(
    artifact_id:   str,
    image_path:    Path,
    predicted_ids: set[str],
    actual_ids:    set[str],
    corpus:        dict,
    llm_response:  str,
) -> EvalResult:
    valid_ids       = set(corpus.keys())
    predicted_valid = predicted_ids & valid_ids
    hallucinated    = predicted_ids - valid_ids   # IDs not in the corpus at all

    return EvalResult(
        artifact_id      = artifact_id,
        image_path       = str(image_path),
        true_positives   = predicted_valid & actual_ids,
        false_positives  = (predicted_valid - actual_ids) | hallucinated,
        false_negatives  = actual_ids - predicted_valid,
        raw_llm_response = llm_response,
    )


def weighted_recall(result: EvalResult, corpus: dict, weights: dict) -> float:
    tp_w = sum(weights.get(corpus[r]["severity"], 1.0) for r in result.true_positives if r in corpus)
    fn_w = sum(weights.get(corpus[r]["severity"], 1.0) for r in result.false_negatives if r in corpus)
    return tp_w / (tp_w + fn_w) if (tp_w + fn_w) else 1.0


# ── Main eval loop ─────────────────────────────────────────────────────────────

def run_eval(config_path: str, output_path: str) -> list[EvalResult]:
    config = load_config(config_path)

    # -- Load diagramming standards through the connector interface
    standards_loader = get_loader(config)
    standards        = standards_loader.load()

    # -- Load requirements corpus
    corpus, corpus_version = load_corpus(Path(config["corpus_path"]))

    # -- Assemble prompt once (same for all artifacts)
    prompt_text = build_prompt(standards, corpus)

    # -- Eval dataset
    gt_dir   = Path(config["ground_truth_dir"])
    art_dir  = Path(config["artifacts_dir"])
    gt_files = sorted(gt_dir.glob("*.yaml"))
    weights  = config.get("severity_weights", {"critical": 3.0, "high": 2.0, "medium": 1.0, "low": 0.5})

    if not gt_files:
        print(f"No ground truth files found in {gt_dir}. Exiting.")
        sys.exit(1)

    model_name     = config["model"]
    prompt_version = config["prompt_version"]

    print(f"Image-native coverage eval")
    print(f"  Model:          {model_name}")
    print(f"  Corpus:         v{corpus_version} ({len(corpus)} requirements)")
    print(f"  Standards:      {standards.summary()}")
    print(f"  Prompt version: {prompt_version}")
    print(f"  Artifacts:      {len(gt_files)} DFD images\n")

    results: list[EvalResult] = []

    with mlflow.start_run(run_name=f"{model_name}-prompt-{prompt_version}"):
        mlflow.log_params({
            "model":            model_name,
            "prompt_version":   prompt_version,
            "corpus_version":   corpus_version,
            "standards_source": standards.source_ref,
            "standards_version": standards.version,
            "input_type":       "image",
            "dataset_size":     len(gt_files),
        })

        for gt_path in gt_files:
            with open(gt_path) as f:
                gt = yaml.safe_load(f)

            artifact_id = gt["artifact_id"]
            image_path  = art_dir / Path(gt["image_path"]).name

            if not image_path.exists():
                print(f"  Skipping {artifact_id}: image not found at {image_path}")
                continue

            print(f"  {artifact_id}  ({image_path.name})")
            llm_response  = query_gemini_with_image(image_path, prompt_text, model_name)
            predicted_ids = parse_llm_response(llm_response)
            actual_ids    = set(gt["missing_requirements"])

            result   = score_result(artifact_id, image_path, predicted_ids, actual_ids, corpus, llm_response)
            w_recall = weighted_recall(result, corpus, weights)
            results.append(result)

            print(
                f"    recall={result.recall:.2f}  weighted={w_recall:.2f}  "
                f"hallucination={result.hallucination_rate:.2f}  "
                f"TP={len(result.true_positives)} FP={len(result.false_positives)} FN={len(result.false_negatives)}"
            )
            if result.false_negatives:
                print(f"    Missed:       {', '.join(sorted(result.false_negatives))}")
            if result.false_positives:
                print(f"    Hallucinated: {', '.join(sorted(result.false_positives))}")

        if not results:
            print("No results — check that artifact images exist in artifacts/.")
            return results

        # Aggregates
        avg_recall        = sum(r.recall for r in results)             / len(results)
        avg_precision     = sum(r.precision for r in results)          / len(results)
        avg_hallucination = sum(r.hallucination_rate for r in results) / len(results)
        avg_f1            = sum(r.f1 for r in results)                 / len(results)
        avg_w_recall      = sum(weighted_recall(r, corpus, weights) for r in results) / len(results)

        mlflow.log_metrics({
            "avg_recall":            avg_recall,
            "avg_precision":         avg_precision,
            "avg_hallucination_rate": avg_hallucination,
            "avg_f1":                avg_f1,
            "avg_weighted_recall":   avg_w_recall,
        })

        print(f"\n── Aggregate ─────────────────────────────────────")
        print(f"  Avg Recall:           {avg_recall:.3f}")
        print(f"  Avg Weighted Recall:  {avg_w_recall:.3f}")
        print(f"  Avg Precision:        {avg_precision:.3f}")
        print(f"  Avg F1:               {avg_f1:.3f}")
        print(f"  Avg Hallucination:    {avg_hallucination:.3f}")

        # Write results JSON for CI threshold check
        output = {
            "model":               model_name,
            "corpus_version":      corpus_version,
            "standards_source":    standards.source_ref,
            "standards_version":   standards.version,
            "prompt_version":      prompt_version,
            "dataset_size":        len(results),
            "avg_recall":          round(avg_recall, 4),
            "avg_precision":       round(avg_precision, 4),
            "avg_hallucination_rate": round(avg_hallucination, 4),
            "avg_f1":              round(avg_f1, 4),
            "avg_weighted_recall": round(avg_w_recall, 4),
            "per_artifact":        [r.to_dict() for r in results],
        }
        with open(output_path, "w") as f:
            json.dump(output, f, indent=2)
        print(f"\n  Results written to {output_path}")

    return results


if __name__ == "__main__":
    args = parse_args()
    run_eval(config_path=args.config, output_path=args.output)
