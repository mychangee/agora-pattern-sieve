from __future__ import annotations

import dataclasses
import functools
from pathlib import Path
from typing import Any

from .service_apply import ApplyRequest
from .service_models import ModelsFetchRequest, ModelsRequest
from .service_prompt import CompareRequest, PromptReportRequest, PromptVariantsRequest
from .service_eval import EvalRequest
from .service_doctor import DoctorRequest
from .service_scan import ScanRequest
from .service_triage import (
    CollectRequest,
    ExportLabelsRequest,
    ExportValidationRequest,
    MigrateRequest,
    TriageImportLabelsRequest,
    TriageImportRequest,
    TriageMoveRequest,
    VerifyValidationRequest,
)

REQUEST_SPECS: dict[str, type] = {
    "scan": ScanRequest,
    "eval": EvalRequest,
    "doctor": DoctorRequest,
    "apply": ApplyRequest,
    "models list": ModelsRequest,
    "models fetch": ModelsFetchRequest,
    "models verify": ModelsRequest,
    "collect": CollectRequest,
    "prompt-report": PromptReportRequest,
    "prompt-variants": PromptVariantsRequest,
    "compare": CompareRequest,
    "triage import": TriageImportRequest,
    "triage move": TriageMoveRequest,
    "triage import-labels": TriageImportLabelsRequest,
    "triage export-labels": ExportLabelsRequest,
    "triage export-validation": ExportValidationRequest,
    "triage verify-validation": VerifyValidationRequest,
    "triage migrate-annotation": MigrateRequest,
}

COMMAND_ENDPOINTS: dict[str, str] = {
    "scan": "/api/jobs/scan, /api/scan/config-preview, /api/config/preview",
    "eval": "/api/eval",
    "doctor": "/api/doctor",
    "apply": "/api/apply/preview, /api/apply/commit",
    "models list": "/api/models/list",
    "models fetch": "/api/jobs/models-fetch",
    "models verify": "/api/models/verify",
    "collect": "/api/collect/preview|commit|undo",
    "prompt-report": "/api/jobs/prompt-report, /api/prompt/report",
    "prompt-variants": "/api/prompt/variants",
    "compare": "/api/prompt/compare",
    "triage import": "/api/triage/import",
    "triage move": "/api/triage/move",
    "triage import-labels": "/api/triage/import-labels",
    "triage export-labels": "/api/triage/export-labels",
    "triage export-validation": "/api/triage/export-validation",
    "triage verify-validation": "/api/triage/verify-validation",
    "triage migrate-annotation": "/api/triage/migrate-annotation",
}

COMMAND_PAGES: dict[str, str] = {
    "scan": "scan",
    "eval": "review",
    "doctor": "config",
    "apply": "apply",
    "models list": "models",
    "models fetch": "models",
    "models verify": "models",
    "collect": "collect",
    "prompt-report": "prompt",
    "prompt-variants": "prompt",
    "compare": "prompt",
    "triage import": "review",
    "triage move": "review",
    "triage import-labels": "review",
    "triage export-labels": "review",
    "triage export-validation": "review",
    "triage verify-validation": "review",
    "triage migrate-annotation": "review",
}

MANUAL_ROWS: list[dict[str, Any]] = [
    {"command": "--version", "option": "version", "service_field": "about.version", "api_endpoint": "/api/about", "ui_page": "config", "ui_control": "about", "startup_only": False},
    {"command": "triage serve", "option": "root", "service_field": "startup", "api_endpoint": "", "ui_page": "startup", "ui_control": "serve", "startup_only": True},
    {"command": "triage serve", "option": "labels", "service_field": "startup", "api_endpoint": "", "ui_page": "startup", "ui_control": "serve", "startup_only": True},
    {"command": "triage serve", "option": "port", "service_field": "startup", "api_endpoint": "", "ui_page": "startup", "ui_control": "serve", "startup_only": True},
    {"command": "triage serve", "option": "allow_root", "service_field": "startup", "api_endpoint": "", "ui_page": "startup", "ui_control": "serve", "startup_only": True},
    {"command": "triage serve", "option": "thumb_cache_max_mb", "service_field": "startup", "api_endpoint": "", "ui_page": "startup", "ui_control": "serve", "startup_only": True},
    {"command": "triage label", "option": "root", "service_field": "served_root", "api_endpoint": "/api/action", "ui_page": "review", "ui_control": "review-label", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage label", "option": "filenames", "service_field": "filenames", "api_endpoint": "/api/action", "ui_page": "review", "ui_control": "review-label", "startup_only": False},
    {"command": "triage label", "option": "label", "service_field": "label", "api_endpoint": "/api/action", "ui_page": "review", "ui_control": "review-label", "startup_only": False},
    {"command": "triage label", "option": "note", "service_field": "note", "api_endpoint": "/api/action", "ui_page": "review", "ui_control": "review-label", "startup_only": False},
    {"command": "triage label", "option": "revision", "service_field": "revision", "api_endpoint": "/api/action", "ui_page": "review", "ui_control": "review-label", "startup_only": False},
    {"command": "triage conflicts", "option": "root", "service_field": "served_root", "api_endpoint": "/api/conflicts", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage conflicts", "option": "action", "service_field": "resolution", "api_endpoint": "/api/conflicts/resolve", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False},
    {"command": "triage conflicts", "option": "show_ignored", "service_field": "show_ignored", "api_endpoint": "/api/conflicts", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False},
    {"command": "triage conflicts", "option": "resolve", "service_field": "conflict_id", "api_endpoint": "/api/conflicts/resolve", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False},
    {"command": "triage conflicts", "option": "resolution", "service_field": "resolution", "api_endpoint": "/api/conflicts/resolve", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False},
    {"command": "triage conflicts", "option": "revision", "service_field": "revision", "api_endpoint": "/api/conflicts/resolve", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False},
    {"command": "triage conflicts", "option": "yes", "service_field": "confirm", "api_endpoint": "/api/conflicts/resolve", "ui_page": "review", "ui_control": "review-conflicts", "startup_only": False},
    {"command": "triage undo", "option": "root", "service_field": "served_root", "api_endpoint": "/api/triage/undo", "ui_page": "review", "ui_control": "triage-undo", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage undo", "option": "action_id", "service_field": "action_id", "api_endpoint": "/api/triage/undo", "ui_page": "review", "ui_control": "triage-undo", "startup_only": False},
    {"command": "triage import", "option": "workdir", "service_field": "served_root", "api_endpoint": "/api/triage/import", "ui_page": "review", "ui_control": "triage-import", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage move", "option": "root", "service_field": "served_root", "api_endpoint": "/api/triage/move", "ui_page": "review", "ui_control": "triage-move", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage import-labels", "option": "root", "service_field": "served_root", "api_endpoint": "/api/triage/import-labels", "ui_page": "review", "ui_control": "triage-import-labels", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage export-labels", "option": "root", "service_field": "served_root", "api_endpoint": "/api/triage/export-labels", "ui_page": "review", "ui_control": "triage-export-labels", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage export-validation", "option": "root", "service_field": "served_root", "api_endpoint": "/api/triage/export-validation", "ui_page": "review", "ui_control": "triage-export-validation", "startup_only": False, "behavior_note": "ui_uses_served_root"},
    {"command": "triage migrate-annotation", "option": "root", "service_field": "served_root", "api_endpoint": "/api/triage/migrate-annotation", "ui_page": "review", "ui_control": "triage-migrate-annotation", "startup_only": False, "behavior_note": "ui_uses_served_root"},
]


def _canonical_option(cli: Any, default_name: str) -> str:
    if not cli:
        return default_name
    if isinstance(cli, (tuple, list)):
        for item in cli:
            if str(item).startswith("--"):
                return str(item).lstrip("-").replace("-", "_")
        return str(cli[0]).lstrip("-").replace("-", "_")
    text = str(cli)
    return text.lstrip("-").replace("-", "_") if text.startswith("-") else text


def _jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return list(value)
    return value


def coverage_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for command, cls in REQUEST_SPECS.items():
        hints = {}
        for field in dataclasses.fields(cls):
            cli = field.metadata.get("cli")
            api_only = cli is None and field.name not in ("reports", "before", "after", "root")
            option = _canonical_option(cli, field.name)
            page = COMMAND_PAGES.get(command, "scan")
            rows.append(
                {
                    "command": command,
                    "option": option,
                    "service_field": field.name,
                    "api_endpoint": COMMAND_ENDPOINTS.get(command, ""),
                    "ui_page": page,
                    "ui_control": field.name,
                    "startup_only": False,
                    "api_only": api_only,
                    "behavior_note": "ui_preview_without_root" if command == "scan" and field.name == "print_config" else "",
                    "help": field.metadata.get("help", ""),
                    "default": _jsonable(field.default) if field.default is not dataclasses.MISSING else None,
                    "advanced": bool(field.metadata.get("advanced", False)),
                    "danger": bool(field.metadata.get("danger", False)),
                    "path": bool(field.metadata.get("path", False)),
                }
            )
    rows.extend(MANUAL_ROWS)
    return rows


@functools.lru_cache(maxsize=1)
def command_schema_summary() -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in coverage_rows():
        grouped.setdefault(row["command"], []).append(
            {
                "option": row["option"],
                "field": row["service_field"],
                "help": row.get("help", ""),
                "default": row.get("default"),
                "advanced": row.get("advanced", False),
                "danger": row.get("danger", False),
                "startup_only": row.get("startup_only", False),
                "behavior_note": row.get("behavior_note", ""),
            }
        )
    return [{"command": command, "options": options} for command, options in grouped.items()]
