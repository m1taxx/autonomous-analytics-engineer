"""LLM-proposed business glossary bound to real schema, never to evidence."""

from __future__ import annotations

from typing import Any

_ROLES = ("measure", "dimension", "identifier", "time", "flag", "rate", "unknown")
_AGGS = ("sum", "mean", "count", "distinct_count", "ratio_of_sums", "share_true")
_CARDINALITIES = ("one_to_one", "one_to_many", "many_to_one", "many_to_many", "unknown")
_MAX_ITEMS = 8


def _object(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object", "properties": properties, "required": required,
        "additionalProperties": False,
    }


def _text(limit: int = 120) -> dict[str, Any]:
    return {"type": "string", "minLength": 1, "maxLength": limit}


def _enum(values: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def _items(item: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "maxItems": 4, "items": item}


SEMANTIC_UPDATE_SCHEMA = _object({
    "fields": _items(_object({
        "table": _text(), "column": _text(), "role": _enum(_ROLES),
        "meaning": _text(160),
    }, ["table", "column", "role", "meaning"])),
    "metrics": _items(_object({
        "name": _text(), "table": _text(), "column": _text(),
        "aggregation": _enum(_AGGS), "denominator": _text(),
        "grain": _text(160),
    }, ["name", "table", "column", "aggregation", "grain"])),
    "joins": _items(_object({
        "left_table": _text(), "left_column": _text(),
        "right_table": _text(), "right_column": _text(),
        "cardinality": _enum(_CARDINALITIES),
    }, ["left_table", "left_column", "right_table", "right_column", "cardinality"])),
}, [])


def _clean(item: Any, keys: set[str], required: set[str]) -> dict[str, str] | None:
    if not isinstance(item, dict) or set(item) - keys or not required <= set(item):
        return None
    if any(
        not isinstance(value, str) or not value.strip() or len(value) > 160
        for value in item.values()
    ):
        return None
    return {key: value.strip() for key, value in item.items()}


def update_semantic_catalog(
    current: dict[str, Any],
    updates: Any,
    tables_schema: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    """Accept schema-bound proposals; warn, never infer business truth or execute."""
    catalog = {
        kind: list(current.get(kind, []))[-_MAX_ITEMS:]
        for kind in ("fields", "metrics", "joins")
    }
    warnings: list[str] = []
    if not isinstance(updates, dict) or set(updates) - set(catalog):
        return catalog, ["Invalid semantic update; ignored."]
    schema = {
        (table, col["name"]): col
        for table, meta in tables_schema.items()
        for col in meta.get("columns", [])
        if isinstance(col, dict) and isinstance(col.get("name"), str)
    }

    def put(kind: str, entry: dict[str, Any], key_fields: tuple[str, ...]) -> None:
        identity = tuple(entry[k] for k in key_fields)
        catalog[kind] = [
            old for old in catalog[kind]
            if tuple(old.get(k) for k in key_fields) != identity
        ]
        catalog[kind].append({**entry, "status": "proposed_unverified"})
        catalog[kind] = catalog[kind][-_MAX_ITEMS:]

    def submitted(kind: str) -> list[Any]:
        value = updates.get(kind, [])
        if not isinstance(value, list) or len(value) > 4:
            warnings.append(f"Invalid or oversized {kind} list; ignored.")
            return []
        return value

    field_keys = {"table", "column", "role", "meaning"}
    for raw in submitted("fields"):
        item = _clean(raw, field_keys, field_keys)
        if (
            item is None or (item["table"], item["column"]) not in schema
            or item["role"] not in _ROLES
        ):
            warnings.append("Rejected semantic field: unknown column or role.")
            continue
        put("fields", item, ("table", "column"))

    roles = {(f["table"], f["column"]): f["role"] for f in catalog["fields"]}
    metric_keys = {"name", "table", "column", "aggregation", "grain"}
    for raw in submitted("metrics"):
        item = _clean(raw, metric_keys | {"denominator"}, metric_keys)
        if item is None:
            warnings.append("Rejected malformed metric definition.")
            continue
        key = (item["table"], item["column"])
        agg = item["aggregation"]
        if key not in schema or agg not in _AGGS:
            warnings.append("Rejected metric: unknown column or aggregation.")
            continue
        if agg == "ratio_of_sums":
            if (item["table"], item.get("denominator")) not in schema:
                warnings.append("Rejected ratio: denominator column is missing.")
                continue
        elif "denominator" in item:
            warnings.append("Rejected metric: denominator requires ratio_of_sums.")
            continue
        issues = []
        role = roles.get(key)
        col_type = schema[key].get("type")
        if agg in {"sum", "mean", "ratio_of_sums"} and (
            role == "identifier" or col_type in {"categorical", "temporal", "empty"}
        ):
            issues.append(
                "Arithmetic may be invalid for this identifier or field type."
            )
        if agg == "sum" and role == "rate":
            issues.append("Rates are non-additive; check the appropriate weighting.")
        if agg == "share_true" and col_type not in {"binary"}:
            issues.append("A true-share requires verified binary semantics.")
        if agg == "ratio_of_sums":
            den = schema[(item["table"], item["denominator"])]
            if den.get("type") not in {"numeric", "binary"}:
                issues.append("The denominator is not sampled as numeric.")
            issues.append("Check zero denominators and matching aggregation grain.")
        if role is None:
            issues.append("Confirm the proposed business meaning and grain.")
        warnings.extend(f"{item['name']}: {issue}" for issue in issues)
        put("metrics", {**item, "checks": issues}, ("table", "name"))

    join_keys = {
        "left_table", "left_column", "right_table", "right_column", "cardinality",
    }
    for raw in submitted("joins"):
        item = _clean(raw, join_keys, join_keys)
        if item is None or item["cardinality"] not in _CARDINALITIES:
            warnings.append("Rejected malformed proposed join.")
            continue
        left = (item["left_table"], item["left_column"])
        right = (item["right_table"], item["right_column"])
        if left not in schema or right not in schema or left == right:
            warnings.append("Rejected join: unknown or identical field references.")
            continue
        checks = [
            "Verify key uniqueness, unmatched keys and fan-out before aggregation."
        ]
        if schema[left].get("type") != schema[right].get("type"):
            checks.append("Sampled column types differ; check key compatibility.")
        if item["cardinality"] == "many_to_many":
            checks.append("Many-to-many joins may multiply rows and inflate metrics.")
        warnings.extend(checks)
        put("joins", {**item, "checks": checks}, (
            "left_table", "left_column", "right_table", "right_column",
        ))

    return catalog, warnings[:12]
