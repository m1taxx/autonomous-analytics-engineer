## 1. Models & Validator
- [x] 1.1 Create `src/aae/validation/models.py` with frozen `@dataclass` contracts (`ColumnRule`, `TableSchema`, `ValidationViolation`, `SchemaValidationReport`)
- [x] 1.2 Implement `validate_table_schema` in `src/aae/validation/validator.py` covering missing/unexpected columns, nullability, logical types, bounds, allowed values, and uniqueness
- [x] 1.3 Export public API from `src/aae/validation/__init__.py`

## 2. Verification
- [x] 2.1 Add `tests/unit/test_schema_validation.py` covering valid tables, missing/extra columns, nulls, type mismatch (`bool` vs `int`), bounds, allowed values, duplicates, and Cookie Cats schema contract
- [x] 2.2 Run `ruff check .` and `pytest` and verify all checks pass
