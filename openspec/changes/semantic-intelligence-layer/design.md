# Design

The planner may emit optional `semantic_updates` on existing actions. A bounded server catalog records proposed field roles, metric definitions and candidate relationships, rejects unknown columns and malformed definitions, and warns about non-additive rates, identifier arithmetic, missing denominator and join fan-out. No new LLM call or automatic SQL execution is required. Timeline entries remain unverified and synthesis must treat the catalog as planning context only. Reuse across turns is not automatic; a glossary is not a trusted enterprise semantic model.
