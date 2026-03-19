---
title: "Worked Example: Gemini Pro + Security Requirements"
description: "End-to-end implementation of an image-native DFD coverage eval with a pluggable standards loader — start with files, add Confluence or SharePoint later without changing the harness."
sidebar:
  order: 3
---

import { Aside, Steps, FileTree } from '@astrojs/starlight/components';

This page walks through a complete implementation of the [Coverage Eval pattern](/guides/coverage-eval) for DFD security gap detection. Gemini Pro receives DFD images directly and identifies missing security requirements against a structured corpus.

The harness is built around two design decisions that matter for real teams:

**Image-native** — Gemini reads the diagram as a human reviewer would. No text conversion step, no information loss.

**Pluggable standards** — diagramming conventions (what a padlock icon means, what a dashed rectangle means) are loaded through a connector interface. Start with local YAML files extracted from your Confluence pages. Add a Confluence or SharePoint connector later with one config change and no harness code changes.

## Prerequisites

- Python 3.10+
- `GOOGLE_API_KEY` set in your environment
- DFD images in PNG, JPEG, or WebP format
- `pip install google-generativeai mlflow pyyaml Pillow`

## Project Structure

<FileTree>
- eval_config.yaml          — all config in one place
- eval/
  - standards_loader.py     — the connector interface + FileBasedLoader
  - run_coverage_eval.py    — the harness (never edit for connector changes)
- standards/
  - dfd_conventions.yaml    — your diagramming conventions (file-based source)
- corpus/
  - security_requirements_v1.yaml
- ground_truth/
  - dfd_001.yaml
  - dfd_002.yaml
- artifacts/
  - dfd_001.png             — actual DFD images
  - dfd_002.png
- mlruns/                   — MLflow tracking (auto-generated)
</FileTree>

## Step 1 — Configure the Harness

All configuration lives in `eval_config.yaml`. The `standards_loader` key is the only thing you change when switching connectors:

```yaml
# eval_config.yaml
model:          gemini-1.5-pro-latest
prompt_version: v1.0

corpus_path:      corpus/security_requirements_v1.yaml
ground_truth_dir: ground_truth/
artifacts_dir:    artifacts/

# Switch connectors here — no harness code changes needed.
# Currently supported: "file"
# Planned: "confluence", "sharepoint", "notion"
standards_loader: file
standards_path:   standards/dfd_conventions.yaml

recall_threshold: 0.78

severity_weights:
  critical: 3.0
  high:     2.0
  medium:   1.0
  low:      0.5
```

## Step 2 — Extract Your Diagramming Standards

The `standards/dfd_conventions.yaml` file is where your organization's diagramming conventions live for the eval harness. If your standards are currently documented in Confluence, extract the relevant content into this file — it becomes the single source of truth until a Confluence connector is implemented.

Each shape entry tells the model what to look for and what the absence of that element means:

```yaml
# standards/dfd_conventions.yaml
version: "2.1"
notation_name: "OWASP Threat Dragon"

shapes:

  - name: trust_boundary
    visual: "dashed red rectangle enclosing a group of components"
    meaning: >
      Marks a boundary between different trust zones. Data flows crossing
      the rectangle boundary require documented authentication.
    absence_implies: >
      Trust zones are not documented. REQ-001 and REQ-010 cannot be
      verified from the diagram alone.

  - name: encrypted_flow_in_transit
    visual: "padlock icon on a flow arrow, or arrow labeled 'HTTPS', 'TLS', or 'mTLS'"
    meaning: "Data in transit on this flow is encrypted (satisfies REQ-002)."
    absence_implies: "Encryption in transit is not documented. REQ-002 is missing."

  - name: authentication_annotation
    visual: "lock icon on a flow, or label reading 'OAuth2', 'JWT', 'API Key', 'mTLS', 'SAML'"
    meaning: "The flow includes an authentication mechanism (satisfies REQ-001)."
    absence_implies: >
      No authentication is documented on this flow. If it crosses a
      trust boundary, REQ-001 is considered missing.

  - name: audit_logging_component
    visual: "component labeled 'Audit Log', 'SIEM', or 'Log Aggregator' with flows pointing to it"
    meaning: "Audit logging is receiving events from connected components (satisfies REQ-005)."
    absence_implies: "No audit logging component shown. REQ-005 is missing."

  # ... add all conventions from your Confluence page

global_rules:
  - >
    If no trust boundary rectangles are drawn anywhere, REQ-001 and
    REQ-010 cannot be verified — flag both as missing.
  - >
    A requirement is satisfied only if evidence appears in the diagram.
    Do not infer that a control exists because the architecture looks
    standard or familiar.
```

<Aside type="tip" title="Extracting from Confluence">
Open your Confluence diagramming standards page, select all content, and paste it into a document. Then ask an LLM to convert it into the YAML shape format above — it's a mechanical transformation that takes minutes. Review the output carefully, especially the `absence_implies` fields, which require judgment about what "not shown" means for each control.
</Aside>

## Step 3 — The Standards Loader Interface

`eval/standards_loader.py` defines the connector protocol and the file-based implementation. The key insight is the `StandardsLoader` protocol — any class with a `load()` method that returns `DiagramStandards` qualifies, with no inheritance required:

```python
# eval/standards_loader.py (excerpt — see full file in the repository)

@runtime_checkable
class StandardsLoader(Protocol):
    """
    Every connector implements exactly this interface.
    One method. One return type. Swap connectors by changing eval_config.yaml.
    """
    def load(self) -> DiagramStandards:
        ...


class FileBasedLoader:
    """
    Loads from a local YAML file or directory of YAML files.
    A directory merges all *.yaml files in alphabetical order —
    useful for splitting standards by diagram type or business unit.
    """
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> DiagramStandards:
        if self.path.is_dir():
            return self._load_directory(self.path)
        return self._load_file(self.path)
```

The `DiagramStandards` object that every loader returns has an `as_prompt_block()` method that renders the conventions into a formatted block the harness injects into the prompt:

```
## Diagramming Conventions (OWASP Threat Dragon 2.1)
Source: standards/dfd_conventions.yaml

### Shape and Annotation Key
- Trust Boundary → dashed red rectangle
  Meaning: Marks a boundary between different trust zones.
  Absence implies: Trust zones are not documented...

- Encrypted Flow In Transit → padlock icon on a flow arrow...

### Global Rules
- If no trust boundary rectangles are drawn anywhere, REQ-001 and REQ-010
  cannot be verified...
```

This block travels alongside the requirements text in every Gemini API call, giving the model your organization's specific visual vocabulary rather than relying on general knowledge of what DFDs look like.

## Step 4 — Build the Ground Truth Dataset

Label each DFD image with which requirements are genuinely missing. A domain expert must do this review against the actual image:

```yaml
# ground_truth/dfd_001.yaml
artifact_id: "dfd_001"
image_path:  "artifacts/dfd_001.png"
missing_requirements:
  - "REQ-001"   # No auth annotation on Admin Panel → Order Service flow
  - "REQ-002"   # No TLS labels on any data flows
  - "REQ-005"   # No audit logging component shown
  - "REQ-009"   # PostgreSQL datastore has no classification label
  - "REQ-010"   # No trust boundary or network control drawn
reviewer:    "security-team"
reviewed_at: "2025-03-01"
```

<Aside type="caution" title="Ground truth quality is everything">
Do not let the LLM generate its own ground truth. Have at least two people review each image independently, then resolve disagreements. Even 5–10 carefully labeled images will produce meaningful recall numbers.
</Aside>

## Step 5 — Run the Eval

```bash
python eval/run_coverage_eval.py
# or with explicit paths:
python eval/run_coverage_eval.py --config eval_config.yaml --output results.json
```

Example output:

```
Image-native coverage eval
  Model:          gemini-1.5-pro-latest
  Corpus:         v1.0.0 (10 requirements)
  Standards:      OWASP Threat Dragon v2.1 (12 shape conventions, 6 global rules) ← standards/dfd_conventions.yaml
  Prompt version: v1.0
  Artifacts:      5 DFD images

  dfd_001  (dfd_001.png)
    recall=0.80  weighted=0.91  hallucination=0.00  TP=4 FP=0 FN=1
    Missed:       REQ-009
  dfd_002  (dfd_002.png)
    recall=0.67  weighted=0.78  hallucination=0.17  TP=4 FP=1 FN=2
    Missed:       REQ-005, REQ-010
    Hallucinated: REQ-007

── Aggregate ─────────────────────────────────────
  Avg Recall:           0.74
  Avg Weighted Recall:  0.84
  Avg Precision:        0.89
  Avg F1:               0.81
  Avg Hallucination:    0.08

  Results written to eval_results.json
```

## Step 6 — Adding a New Connector

When you're ready to pull standards from Confluence instead of a local file, the change is isolated to two places:

**1. Implement the loader** in `eval/standards_loader.py`:

```python
class ConfluenceLoader:
    def __init__(self, base_url, space_key, page_title, api_token, username):
        self.base_url   = base_url
        self.space_key  = space_key
        self.page_title = page_title
        self.api_token  = api_token
        self.username   = username

    def load(self) -> DiagramStandards:
        import requests
        # GET /wiki/rest/api/content?spaceKey=...&title=...&expand=body.storage
        # Parse the Confluence storage format into ShapeConvention objects
        # Return DiagramStandards(source_name="Confluence", ...)
        ...
```

**2. Register it and update the config:**

```python
# In standards_loader.py
LOADER_REGISTRY = {
    "file":       FileBasedLoader,
    "confluence": ConfluenceLoader,   # add this line
}
```

```yaml
# In eval_config.yaml — the only change in your workflow
standards_loader: confluence
confluence:
  base_url:   https://yourorg.atlassian.net
  space_key:  ARCH
  page_title: DFD Diagramming Standards
  username:   user@example.com
  api_token:  ${CONFLUENCE_API_TOKEN}
```

The harness, the prompt assembly, the scoring, and the MLflow logging are all unchanged. The `DiagramStandards.as_prompt_block()` output is identical regardless of where the standards came from.

## Step 7 — CI/CD Regression Gate

```yaml
# .github/workflows/coverage-eval.yml
name: Coverage Eval Regression
on:
  pull_request:
    paths: ["eval/**", "corpus/**", "standards/**", "eval_config.yaml"]
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install google-generativeai mlflow pyyaml Pillow
      - run: python eval/run_coverage_eval.py --output results.json
        env:
          GOOGLE_API_KEY: ${{ secrets.GOOGLE_API_KEY }}
      - name: Check recall threshold
        run: |
          python - <<'EOF'
          import json, sys, yaml
          with open("eval_results.json") as f: r = json.load(f)
          with open("eval_config.yaml")   as f: cfg = yaml.safe_load(f)
          threshold = cfg.get("recall_threshold", 0.78)
          score     = r["avg_weighted_recall"]
          if score < threshold:
              print(f"FAIL: weighted recall {score:.3f} < threshold {threshold}")
              sys.exit(1)
          print(f"PASS: weighted recall {score:.3f} >= {threshold}")
          EOF
```

Note that `standards/**` is in the path filter — a change to your diagramming conventions file triggers the eval automatically, catching cases where a standards update changes what the model sees and degrades recall.

## What to Build Next

- **Variance analysis** — run the same images 10–15 times to measure consistency (Layer 4). Notation-rich prompts can shift recall between runs.
- **Edge case testing** — low-resolution exports, whiteboard photos, ambiguous or non-standard notations (Layer 5).
- **Model comparison** — swap `model` in `eval_config.yaml` to `claude-opus-4-6` (also multimodal) and run the same harness for a direct recall comparison.
- **Confluence connector** — implement `ConfluenceLoader` so standards stay live-synced to your Confluence page without a manual YAML update step.

## Further Reading

- [Coverage Eval Pattern](/guides/coverage-eval) — the generalized version of this example
- [Output Quality](/eval-layers/output-quality) — the parent eval layer
- [Regression Testing](/eval-layers/regression-testing) — operationalizing the CI/CD gate
- [Variance Analysis](/eval-layers/variance-analysis) — the natural next layer to add
