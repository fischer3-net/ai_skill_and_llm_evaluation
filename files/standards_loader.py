"""
standards_loader.py

Pluggable interface for loading DFD diagramming standards into the eval harness.

The `StandardsLoader` protocol defines what every connector must return.
Swap connectors by changing one line in your config — the harness is unaffected.

Implemented connectors
──────────────────────
  FileBasedLoader      loads from a local YAML standards library (default)

Planned connectors (implement StandardsLoader to add)
──────────────────────────────────────────────────────
  ConfluenceLoader     reads from Atlassian Confluence pages via REST API
  SharePointLoader     reads from Microsoft SharePoint / Teams wiki
  NotionLoader         reads from Notion databases
  GitLoader            reads from a Git repo (e.g. standards in a docs/ folder)
"""

from __future__ import annotations

import glob
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

import yaml


# ── Domain model ───────────────────────────────────────────────────────────────

@dataclass
class ShapeConvention:
    """One shape or annotation type in the diagramming standard."""
    name:        str          # e.g. "trust_boundary"
    visual:      str          # e.g. "dashed red rectangle"
    meaning:     str          # e.g. "Marks a boundary between trust zones"
    absence_implies: str = "" # e.g. "Trust boundary is undocumented"


@dataclass
class DiagramStandards:
    """
    Structured diagramming conventions loaded from any source.

    This is the object the eval harness consumes. Every connector must
    produce a DiagramStandards instance — the harness never reads raw
    YAML or API responses directly.
    """
    source_name:   str                        # human-readable label for the source
    source_ref:    str                        # path, URL, or page ID
    version:       str                        # version string from the source
    notation_name: str                        # e.g. "OWASP Threat Dragon"
    shapes:        list[ShapeConvention] = field(default_factory=list)
    global_rules:  list[str]            = field(default_factory=list)
    raw_metadata:  dict                 = field(default_factory=dict)

    def as_prompt_block(self) -> str:
        """
        Render the standards as a formatted block ready to inject into a prompt.

        Example output:
            ## Diagramming Conventions (OWASP Threat Dragon v2.1)
            Source: standards/dfd_conventions.yaml

            ### Shape and Annotation Key
            - Trust boundary → dashed red rectangle
              Absence implies: Trust boundary is undocumented

            ### Global Rules
            - All external actors must be placed outside trust boundaries.
        """
        lines = [
            f"## Diagramming Conventions ({self.notation_name} {self.version})",
            f"Source: {self.source_ref}",
            "",
            "### Shape and Annotation Key",
        ]

        for shape in self.shapes:
            lines.append(f"- {shape.name.replace('_', ' ').title()} → {shape.visual}")
            lines.append(f"  Meaning: {shape.meaning}")
            if shape.absence_implies:
                lines.append(f"  Absence implies: {shape.absence_implies}")

        if self.global_rules:
            lines.append("")
            lines.append("### Global Rules")
            for rule in self.global_rules:
                lines.append(f"- {rule}")

        return "\n".join(lines)

    def summary(self) -> str:
        return (
            f"Standards: {self.notation_name} v{self.version} "
            f"({len(self.shapes)} shape conventions, "
            f"{len(self.global_rules)} global rules) "
            f"← {self.source_ref}"
        )


# ── Loader protocol ────────────────────────────────────────────────────────────

@runtime_checkable
class StandardsLoader(Protocol):
    """
    Interface every connector must implement.

    A connector is any object with a `load()` method that returns
    DiagramStandards. That's it. No base class required — Python's
    structural subtyping means any class with this method qualifies.

    To add a new connector:
      1. Create a class with `def load(self) -> DiagramStandards`
      2. Register it in LOADER_REGISTRY below
      3. Set `standards_loader` in your config YAML to the registry key
    """

    def load(self) -> DiagramStandards:
        ...


# ── File-based loader ──────────────────────────────────────────────────────────

class FileBasedLoader:
    """
    Loads diagramming standards from a local YAML file or directory.

    Supports two modes:
      - Single file:  path points to one standards YAML
      - Directory:    path points to a folder; all *.yaml files are merged
                      in alphabetical order (useful for splitting standards
                      by diagram type or business unit)

    Expected YAML schema
    ────────────────────
    version: "2.1"
    notation_name: "OWASP Threat Dragon"
    shapes:
      - name: trust_boundary
        visual: "dashed red rectangle"
        meaning: "Marks a boundary between different trust zones"
        absence_implies: "Trust boundary is not documented"
      - name: encrypted_flow
        visual: "padlock icon on a flow arrow"
        meaning: "Data in transit is encrypted (TLS 1.2+)"
        absence_implies: "Encryption in transit is not documented"
    global_rules:
      - "All external actors must be placed outside trust boundaries."
      - "Arrow direction indicates data flow direction, not control flow."
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> DiagramStandards:
        if self.path.is_dir():
            return self._load_directory(self.path)
        return self._load_file(self.path)

    def _load_file(self, file_path: Path) -> DiagramStandards:
        with open(file_path) as f:
            raw = yaml.safe_load(f)
        return self._parse(raw, source_ref=str(file_path))

    def _load_directory(self, dir_path: Path) -> DiagramStandards:
        """Merge all *.yaml files in a directory into one DiagramStandards."""
        files = sorted(dir_path.glob("*.yaml"))
        if not files:
            raise FileNotFoundError(f"No YAML files found in {dir_path}")

        merged_shapes:       list[ShapeConvention] = []
        merged_global_rules: list[str]             = []
        first_raw:           dict                  = {}

        for file_path in files:
            with open(file_path) as f:
                raw = yaml.safe_load(f)
            if not first_raw:
                first_raw = raw

            for shape_data in raw.get("shapes", []):
                merged_shapes.append(ShapeConvention(**shape_data))

            merged_global_rules.extend(raw.get("global_rules", []))

        standards = self._parse(first_raw, source_ref=str(dir_path))
        standards.shapes       = merged_shapes
        standards.global_rules = merged_global_rules
        return standards

    def _parse(self, raw: dict, source_ref: str) -> DiagramStandards:
        shapes = [
            ShapeConvention(**s)
            for s in raw.get("shapes", [])
        ]
        return DiagramStandards(
            source_name   = "File",
            source_ref    = source_ref,
            version       = str(raw.get("version", "unversioned")),
            notation_name = raw.get("notation_name", "Custom"),
            shapes        = shapes,
            global_rules  = raw.get("global_rules", []),
            raw_metadata  = raw,
        )


# ── Planned connector stubs ────────────────────────────────────────────────────
# Uncomment and implement when ready. Each class only needs `load() -> DiagramStandards`.

# class ConfluenceLoader:
#     """Loads standards from an Atlassian Confluence page or space."""
#     def __init__(self, base_url: str, space_key: str, page_title: str,
#                  api_token: str, username: str):
#         self.base_url   = base_url
#         self.space_key  = space_key
#         self.page_title = page_title
#         self.api_token  = api_token
#         self.username   = username
#
#     def load(self) -> DiagramStandards:
#         import requests
#         from bs4 import BeautifulSoup
#         # 1. GET /wiki/rest/api/content?spaceKey=...&title=...&expand=body.storage
#         # 2. Parse the storage-format HTML into shape conventions
#         # 3. Return DiagramStandards(source_name="Confluence", ...)
#         raise NotImplementedError


# class SharePointLoader:
#     """Loads standards from a SharePoint wiki page via Microsoft Graph API."""
#     def __init__(self, site_url: str, page_path: str, access_token: str):
#         ...
#     def load(self) -> DiagramStandards:
#         raise NotImplementedError


# class NotionLoader:
#     """Loads standards from a Notion database or page."""
#     def __init__(self, page_id: str, notion_token: str):
#         ...
#     def load(self) -> DiagramStandards:
#         raise NotImplementedError


# ── Loader registry ────────────────────────────────────────────────────────────

LOADER_REGISTRY: dict[str, type] = {
    "file": FileBasedLoader,
    # "confluence":  ConfluenceLoader,
    # "sharepoint":  SharePointLoader,
    # "notion":      NotionLoader,
}


def get_loader(config: dict) -> StandardsLoader:
    """
    Instantiate the correct loader from a config dict.

    Config shape:
        standards_loader: file
        standards_path: standards/dfd_conventions.yaml

    Or for future connectors:
        standards_loader: confluence
        confluence_base_url: https://myorg.atlassian.net
        confluence_space_key: ARCH
        confluence_page_title: DFD Diagramming Standards
        confluence_api_token: ${CONFLUENCE_API_TOKEN}
        confluence_username: user@example.com

    Raises KeyError if the loader name is not in the registry.
    """
    loader_name = config.get("standards_loader", "file")

    if loader_name not in LOADER_REGISTRY:
        available = ", ".join(LOADER_REGISTRY.keys())
        raise KeyError(
            f"Unknown standards loader '{loader_name}'. "
            f"Available: {available}"
        )

    loader_class = LOADER_REGISTRY[loader_name]

    # Route constructor arguments by loader type
    if loader_name == "file":
        path = config.get("standards_path", "standards/")
        return loader_class(path=path)

    # Future: add elif branches for each new connector
    # elif loader_name == "confluence":
    #     return loader_class(
    #         base_url   = config["confluence_base_url"],
    #         space_key  = config["confluence_space_key"],
    #         page_title = config["confluence_page_title"],
    #         api_token  = os.environ[config["confluence_api_token"].lstrip("${").rstrip("}")],
    #         username   = config["confluence_username"],
    #     )

    raise NotImplementedError(f"Loader '{loader_name}' is registered but not wired up yet.")
