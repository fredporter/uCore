"""The extension register fails on drift instead of recording a comfortable prose table."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FIELDS = (
    "id",
    "name",
    "kind",
    "version",
    "description",
    "entrypoint",
    "dependencies",
    "optional",
    "api_prefix",
    "route_registrar",
    "platform",
)


def load_check(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def write_spec(path: Path, fields=FIELDS):
    lines = [
        "# Extension Registry Specification",
        "",
        "### Fields",
        "",
        "| Field | Required | Description |",
        "| --- | --- | --- |",
    ]
    lines += [f"| `{field}` | no | {field} |" for field in fields]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_requirements(path: Path, extensions=("uflow",)):
    payload = {"workflow.run": {"extensions": list(extensions), "tools": [], "repos": []}}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def row(ext_id, repo, **overrides):
    cells = {
        "Extension id": f"`{ext_id}`",
        "Repo": repo,
        "Owner": "Product owners",
        "Kind": "`tool`",
        "API prefix": "`/api/tool`",
        "Dependencies": "`ucore-core`",
        "Qualification": "Qualified locally",
        "Lifecycle": "discover, enable, disable, install, repair",
        "Budget": "Per invocation",
        "Removal": "Remove discovery then the package",
        "Disposition": "retained-optional",
        "Evidence": "Manifest",
    }
    cells.update(overrides)
    return cells


def write_register(path: Path, check, rows, pending=()):
    header = "| " + " | ".join(check.COLUMNS) + " |"
    separator = "| " + " | ".join("---" for _ in check.COLUMNS) + " |"
    body = "\n".join(
        "| " + " | ".join(item[column] for column in check.COLUMNS) + " |" for item in rows
    )
    declared = "\n".join(f"- `{ext_id}` — declared" for ext_id in pending)
    text = "\n".join(
        [
            "# Extension Register",
            "",
            check.BEGIN,
            "",
            header,
            separator,
            body,
            "",
            check.END,
            "",
            check.PENDING_BEGIN,
            "",
            declared,
            "",
            check.PENDING_END,
            "",
        ]
    )
    path.write_text(text, encoding="utf-8")
    return path


def write_manifest(repo_root: Path, repo: str, manifest: dict):
    target = repo_root / repo
    target.mkdir(parents=True, exist_ok=True)
    (target / "ucore-extension.json").write_text(json.dumps(manifest), encoding="utf-8")


def manifest(**overrides):
    payload = {
        "id": "widget",
        "name": "Widget",
        "kind": "tool",
        "api_prefix": "/api/tool",
        "dependencies": ["ucore-core"],
    }
    payload.update(overrides)
    return payload


def build(tmp_path, rows, pending=(), extensions=("uflow",), fields=FIELDS):
    check = load_check("check_extension_register")
    register = write_register(tmp_path / "EXTENSION_REGISTER.md", check, rows, pending)
    spec = write_spec(tmp_path / "SPEC.md", fields)
    requirements = write_requirements(tmp_path / "requirements.json", extensions)
    return check, register, spec, requirements


def findings_for(check, register, spec, requirements, repo_root, catalogue_path=None):
    return check.check(
        register_path=register,
        spec_path=spec,
        requirements_path=requirements,
        catalogue_path=catalogue_path,
        repo_root=repo_root,
        discovered={},
    )


def test_register_matching_the_manifest_is_current(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    assert findings_for(check, register, spec, requirements, tmp_path) == []


def test_dependency_drift_is_reported(tmp_path):
    write_manifest(
        tmp_path, "WidgetRepo", manifest(dependencies=["ucore-core", "ucore-secrets"])
    )
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("Dependencies record" in finding for finding in findings)


def test_kind_and_prefix_drift_are_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest(kind="plugin", api_prefix="/api/other"))
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("Kind records" in finding for finding in findings)
    assert any("API prefix records" in finding for finding in findings)


def test_empty_column_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(
        tmp_path, [row("widget", "WidgetRepo", Qualification=" ")]
    )
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("column 'Qualification' is empty" in finding for finding in findings)


def test_undeclared_missing_manifest_is_reported(tmp_path):
    (tmp_path / "WidgetRepo").mkdir()  # present repository that ships no manifest
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("no discoverable manifest" in finding for finding in findings)


def test_repo_absent_from_this_checkout_is_not_a_defect(tmp_path):
    """A partial checkout (CI) lacks sibling repos; an absent repo is not drift."""
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert findings == []


def test_declared_missing_manifest_is_accepted(tmp_path):
    check, register, spec, requirements = build(
        tmp_path, [row("widget", "WidgetRepo")], pending=("widget",)
    )
    assert findings_for(check, register, spec, requirements, tmp_path) == []


def test_stale_pending_entry_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(
        tmp_path, [row("widget", "WidgetRepo")], pending=("widget",)
    )
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("declared as having no manifest" in finding for finding in findings)


def test_unknown_capability_extension_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(
        tmp_path, [row("widget", "WidgetRepo")], extensions=("uflow", "udos-ghost")
    )
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("udos-ghost" in finding for finding in findings)


def test_specification_field_drift_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(
        tmp_path,
        [row("widget", "WidgetRepo")],
        fields=tuple(field for field in FIELDS if field != "platform"),
    )
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("field table drifted" in finding for finding in findings)
    assert any("platform" in finding for finding in findings)


def test_unknown_disposition_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(
        tmp_path, [row("widget", "WidgetRepo", Disposition="legacy")]
    )
    findings = findings_for(check, register, spec, requirements, tmp_path)
    assert any("Disposition 'legacy'" in finding for finding in findings)


def write_catalogue(path: Path, app_ids):
    payload = {
        "entries": [
            {"id": app_id, "type": "application"} for app_id in app_ids
        ]
        + [{"id": "skill-demo", "type": "skill"}]
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_catalogue_application_without_register_row_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    catalogue = write_catalogue(tmp_path / "catalogue.json", ["widget", "ghostapp"])
    findings = findings_for(
        check, register, spec, requirements, tmp_path, catalogue_path=catalogue
    )
    assert any(
        "catalogue application 'ghostapp' has no register row" in finding
        for finding in findings
    )


def test_register_id_without_catalogue_entry_is_reported(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    catalogue = write_catalogue(tmp_path / "catalogue.json", [])
    findings = findings_for(
        check, register, spec, requirements, tmp_path, catalogue_path=catalogue
    )
    assert any(
        "register id 'widget' has no catalogue application" in finding
        for finding in findings
    )


def test_catalogue_alias_is_accepted(tmp_path):
    """Register `sonic` maps to catalogue `sonicscrewdriver` via the alias map."""
    write_manifest(tmp_path, "WidgetRepo", manifest(id="sonic"))
    check, register, spec, requirements = build(
        tmp_path,
        [
            row(
                "sonic",
                "WidgetRepo",
                Kind="`surface`",
                **{"API prefix": "`/api/sonic`"},
            )
        ],
    )
    # The fixture manifest declares kind tool / /api/tool; align it to sonic.
    write_manifest(
        tmp_path,
        "WidgetRepo",
        manifest(id="sonic", kind="surface", api_prefix="/api/sonic"),
    )
    catalogue = write_catalogue(tmp_path / "catalogue.json", ["sonicscrewdriver"])
    findings = findings_for(
        check, register, spec, requirements, tmp_path, catalogue_path=catalogue
    )
    assert findings == []


def test_catalogue_matching_register_is_current(tmp_path):
    write_manifest(tmp_path, "WidgetRepo", manifest())
    check, register, spec, requirements = build(tmp_path, [row("widget", "WidgetRepo")])
    catalogue = write_catalogue(tmp_path / "catalogue.json", ["widget"])
    findings = findings_for(
        check, register, spec, requirements, tmp_path, catalogue_path=catalogue
    )
    assert findings == []


def test_checked_in_register_is_current():
    check = load_check("check_extension_register")
    assert check.check() == []

