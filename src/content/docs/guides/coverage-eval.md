---
title: "The Coverage Eval Pattern"
description: "A generalized framework for measuring how well an LLM identifies missing items when reviewing an artifact against a reference corpus."
sidebar:
  order: 2
---

A **coverage eval** answers one question: given a reference corpus of known-correct items, what fraction does the LLM correctly identify as missing from an input artifact?

This pattern shows up across many domains — security requirements missing from a data flow diagram, regulatory requirements absent from a compliance policy, undocumented fields in an API spec, edge cases skipped in a code review. The scoring machinery is identical across all of them. What changes is the corpus, the artifact type, and the prompt.

## The Core Mental Model

Think of a coverage eval as measuring a retrieval problem with a known answer key. You have:

- A **reference corpus** — the complete set of items that *should* apply
- An **input artifact** — the thing under review (a diagram, document, or codebase)
- A **labeled ground truth** — a human-verified set of items that are genuinely missing from the artifact
- An **LLM under test** — the model you're evaluating for gap-detection ability
- A **scoring engine** — the mechanism that compares LLM output against ground truth

The LLM's job is to read the artifact and identify which items from the corpus are absent. Your eval's job is to measure how well it does that, without letting the LLM grade its own work.

## The Two Metrics That Matter Most

**Recall** is your primary metric. It measures the fraction of known-missing items the LLM successfully surfaces:

```
Recall = True Positives / (True Positives + False Negatives)
```

A recall of 0.85 means the LLM found 85% of the gaps a human expert would find. For high-stakes domains (security, compliance), recall is almost always the metric you optimize — missing a real gap is worse than flagging a false one.

**Hallucination rate** is your guard rail. It measures the fraction of the LLM's findings that aren't real gaps:

```
Hallucination Rate = False Positives / Total LLM Findings
```

A model can achieve perfect recall by flagging every item in the corpus as missing — but its hallucination rate would be catastrophic. Both metrics together tell the real story.

**Precision** and **F1** are useful for comparing models or prompt versions when you need a single scalar, but in practice most domain teams care about recall + hallucination rate as separate business concerns.

## Structuring Your Reference Corpus

The corpus is not a runtime dependency — it's a versioned artifact. Structure it as a YAML or JSON file that lives alongside your eval code:

```yaml
# requirements.yaml
version: "1.0.0"
domain: "data_flow_diagram_security"
requirements:
  - id: "REQ-001"
    category: "authentication"
    text: "All data flows crossing a trust boundary must include an authentication mechanism."
    severity: "critical"
  - id: "REQ-002"
    category: "encryption"
    text: "Data at rest containing PII must be encrypted using AES-256 or equivalent."
    severity: "critical"
  - id: "REQ-003"
    category: "logging"
    text: "All administrative actions must produce an audit log entry."
    severity: "high"
  # ... more requirements
```

Keeping severity as a field lets you compute **severity-weighted recall** later — a missed `critical` requirement should count more than a missed `low` one in your aggregate score.

If you're authoring your corpus using a tool like NotebookLM, export the underlying source documents (PDFs, Google Docs) and use them directly in your eval harness. Treat NotebookLM as an authoring aid for generating a first-draft YAML checklist, not as a runtime dependency.

## Building the Ground Truth Dataset

This is the hardest part and the most commonly skipped. The ground truth is a set of labeled `(artifact, missing_requirements)` pairs where a human expert has confirmed what is actually absent.

**Do not let the LLM generate its own ground truth.** The eval becomes circular — you're measuring whether the LLM agrees with itself, not whether it's correct.

A practical starting point for most teams:

1. Gather 10–20 real artifacts from your domain (DFDs, policy docs, code modules)
2. Have a domain expert manually identify which corpus items are missing from each
3. Store the results in a structured format alongside the artifact

```yaml
# ground_truth/dfd_001.yaml
artifact_id: "dfd_001"
artifact_path: "artifacts/dfd_001.png"
missing_requirements:
  - "REQ-001"
  - "REQ-007"
  - "REQ-014"
reviewer: "jane.smith@example.com"
reviewed_at: "2025-03-01"
notes: "Authentication gap on the reporting service egress path."
```

Even 20 labeled pairs is enough to get meaningful recall numbers and to catch major prompt regressions. Grow the dataset over time as you find real-world gaps the model missed.

## Choosing a Scoring Method

How you compare LLM output to ground truth depends on how the model is instructed to respond.

### Structured output matching

The cleanest approach: instruct the LLM to return a JSON array of requirement IDs. Scoring is exact set comparison — no ambiguity, no LLM-as-judge needed.

```python
PROMPT_TEMPLATE = """
You are a security requirements reviewer. Given the data flow diagram description 
below and the list of security requirements, identify which requirements are NOT 
addressed by the diagram.

Return ONLY a JSON array of requirement IDs. Example: ["REQ-003", "REQ-011"]

Requirements:
{requirements}

Diagram description:
{artifact}
"""
```

Scoring then becomes:
```python
predicted = set(llm_response_ids)
actual    = set(ground_truth_ids)

true_positives  = len(predicted & actual)
false_positives = len(predicted - actual)
false_negatives = len(actual - predicted)

recall     = true_positives / len(actual) if actual else 1.0
precision  = true_positives / len(predicted) if predicted else 1.0
hallucination_rate = false_positives / len(predicted) if predicted else 0.0
```

### Semantic matching with LLM-as-judge

When the LLM responds in natural language, you need a judge model to compare its findings against the ground truth. Use this when you want richer, more explanatory output from the model under test.

```python
JUDGE_PROMPT = """
The following is a security reviewer's finding:
"{finding}"

Does this finding correspond to the following requirement?
"{requirement}"

Answer YES or NO only.
"""
```

Semantic matching catches paraphrases — the LLM saying "no authentication on the egress path" should match `REQ-001`. It adds latency and cost but produces more forgiving scores and richer output.

### Fuzzy string matching

A lightweight middle ground using tools like `rapidfuzz`. Useful for early experimentation but tends to produce noisy results when requirement language is technical and precise. Not recommended for production evals.

## Severity Weighting

Once you have per-requirement scores, severity weighting gives you a more meaningful aggregate:

```python
SEVERITY_WEIGHTS = {"critical": 3.0, "high": 2.0, "medium": 1.0, "low": 0.5}

def weighted_recall(true_positives, false_negatives, requirements):
    tp_weight = sum(
        SEVERITY_WEIGHTS.get(requirements[r]["severity"], 1.0)
        for r in true_positives
    )
    fn_weight = sum(
        SEVERITY_WEIGHTS.get(requirements[r]["severity"], 1.0)
        for r in false_negatives
    )
    return tp_weight / (tp_weight + fn_weight) if (tp_weight + fn_weight) > 0 else 1.0
```

A model that misses only `low`-severity requirements is meaningfully better than one that misses `critical` ones, even if their raw recall scores are identical.

## Tracking Results Across Runs

Use MLflow or a similar experiment tracker to record every eval run with its full parameters:

```python
import mlflow

with mlflow.start_run(run_name=f"gemini-pro-{prompt_version}"):
    mlflow.log_param("model", model_name)
    mlflow.log_param("prompt_version", prompt_version)
    mlflow.log_param("corpus_version", corpus_version)
    mlflow.log_param("dataset_size", len(ground_truth))
    
    mlflow.log_metric("recall", recall)
    mlflow.log_metric("precision", precision)
    mlflow.log_metric("hallucination_rate", hallucination_rate)
    mlflow.log_metric("weighted_recall", weighted_recall_score)
    mlflow.log_metric("f1", f1)
```

This creates a queryable history so you can answer: "Did the recall improve when I switched from Gemini Pro 1.0 to 1.5?" or "Did last week's prompt change hurt precision?"

## Generalizing to Other Domains

The corpus → artifact → ground truth → scoring pipeline is domain-agnostic. Here are common instantiations:

| Domain | Corpus | Artifact | Primary Metric |
|---|---|---|---|
| Security review | Security requirements checklist | Data flow diagram | Weighted recall |
| Regulatory compliance | GDPR / HIPAA / SOC 2 controls | Policy document | Recall |
| API documentation | OpenAPI spec | README or developer guide | Recall |
| Code review | Bug pattern library | Pull request diff | Precision + recall |
| Threat modeling | STRIDE threat catalog | Architecture diagram | Weighted recall |

The prompt template, ground truth format, and scoring code change slightly for each domain, but the eval harness structure stays the same. Build it once, parameterize the domain-specific parts.

## Adding Coverage Evals to Your Pipeline

Coverage evals slot naturally into Layer 2 (Output Quality) as a specialized sub-type, and into Layer 3 (Regression Testing) once you have a stable ground truth dataset.

Run them:

- **During development** — when tuning your review prompt, to measure which version surfaces the most gaps
- **On model changes** — when switching from one model version to another, to measure whether recall degrades
- **On corpus updates** — when your requirements checklist changes, to ensure the model still handles the new items
- **In CI/CD** — as a regression gate before deploying a new prompt version (see the worked example for a GitHub Actions setup)

## Further Reading

- [Output Quality deep dive](/eval-layers/output-quality) — the parent layer this pattern lives in
- [Regression Testing](/eval-layers/regression-testing) — how to turn coverage eval results into a regression suite
- [Worked Example: Gemini Pro + Security Requirements](/guides/gemini-security-requirements) — end-to-end implementation
