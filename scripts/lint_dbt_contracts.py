"""POP_T_181 AST (sqlglot) & ODCS/dbt contract coverage gate for dbt_project/."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

DEFAULT_DBT_DIR = Path(__file__).resolve().parents[1] / "dbt_project"
_JINJA_CONFIG_RE = re.compile(r"\{\{\s*config\([^)]*\)\s*\}\}", re.DOTALL)
_JINJA_REF_RE = re.compile(r"\{\{\s*ref\(['\"]([^'\"]+)['\"]\)\s*\}\}")
_JINJA_VAR_RE = re.compile(r"\{\{\s*var\(['\"]([^'\"]+)['\"](?:,\s*([^)]+))?\)\s*\}\}")
_JINJA_EXPR_RE = re.compile(r"\{\{.*?\}\}", re.DOTALL)


def _strip_jinja_for_ast(sql_text: str) -> str:
    cleaned = _JINJA_CONFIG_RE.sub("", sql_text)
    cleaned = _JINJA_REF_RE.sub(r"\1", cleaned)
    cleaned = _JINJA_VAR_RE.sub(lambda m: m.group(2) if m.group(2) else "180", cleaned)
    return _JINJA_EXPR_RE.sub("0", cleaned).strip()


def _check_yaml_contracts(dbt_dir: Path) -> list[str]:
    violations: list[str] = []
    models_dir = dbt_dir / "models"
    layer_files = {
        "staging": models_dir / "staging" / "_staging.yml",
        "intermediate": models_dir / "intermediate" / "_intermediate.yml",
        "marts": models_dir / "marts" / "_marts.yml",
    }
    for layer, yml_path in layer_files.items():
        if not yml_path.exists():
            violations.append(f"Missing schema YAML: {yml_path}")
            continue
        doc = yaml.safe_load(yml_path.read_text(encoding="utf-8")) or {}
        declared = {m["name"]: m for m in doc.get("models", [])}
        for sql_file in sorted((models_dir / layer).glob("*.sql")):
            name = sql_file.stem
            if name not in declared:
                violations.append(f"{layer}/{name}: missing entry in {yml_path.name}")
                continue
            model_meta = declared[name]
            if not str(model_meta.get("description", "")).strip():
                violations.append(f"{layer}/{name}: missing model description")
            if layer == "marts":
                if not model_meta.get("config", {}).get("contract", {}).get("enforced"):
                    violations.append(f"marts/{name}: contract.enforced must be true")
                for col in model_meta.get("columns", []):
                    if not str(col.get("description", "")).strip() or not str(col.get("data_type", "")).strip():
                        violations.append(f"marts/{name}.{col.get('name')}: missing description or data_type")
    return violations


def _check_sql_ast(dbt_dir: Path) -> list[str]:
    violations: list[str] = []
    for sql_file in sorted((dbt_dir / "models").rglob("*.sql")):
        layer = sql_file.parent.name
        stripped = _strip_jinja_for_ast(sql_file.read_text(encoding="utf-8"))
        try:
            tree = sqlglot.parse_one(stripped, read="duckdb")
        except sqlglot.errors.ParseError as exc:
            violations.append(f"{layer}/{sql_file.name}: sqlglot parse error: {exc}")
            continue

        if layer == "marts":
            if isinstance(tree, exp.Select) and any(
                isinstance(proj, exp.Star) for proj in tree.expressions
            ):
                violations.append(f"marts/{sql_file.name}: SELECT * prohibited in Gold marts")
            if sql_file.stem.startswith("fct_"):
                for anon in tree.find_all(exp.Anonymous):
                    if anon.name.lower() in {"read_parquet", "read_csv_auto"}:
                        violations.append(f"marts/{sql_file.name}: direct {anon.name} prohibited in fct_ marts")
        for alias in tree.find_all(exp.Alias):
            if alias.alias.endswith("_brl"):
                for cast in alias.find_all(exp.Cast):
                    if cast.to and cast.to.this in {exp.DataType.Type.FLOAT, exp.DataType.Type.DOUBLE}:
                        violations.append(f"{layer}/{sql_file.name}: float/double cast prohibited on {alias.alias}")
    return violations


def lint_dbt_project(dbt_dir: Path | None = None) -> list[str]:
    """Run POP_T_181 YAML contract coverage and sqlglot AST audit on dbt_project/."""
    target = (dbt_dir or DEFAULT_DBT_DIR).resolve()
    return _check_yaml_contracts(target) + _check_sql_ast(target)


def main() -> int:
    """CLI entry point returning 0 on clean pass and 1 on violations."""
    violations = lint_dbt_project()
    if violations:
        for v in violations:
            print(f"VIOLATION: {v}", file=sys.stderr)
        return 1
    print("dbt AST & ODCS contract audit passed (0 violations).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
