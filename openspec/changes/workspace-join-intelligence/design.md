## Design

Discover matching column names with sampled overlap and compatible types. Include repeated ID and key columns. Measure up to 500,000 combined row visits per turn. Compare nonempty string representations without trimming, case folding or casting. Count each matching pair using key frequencies without materializing joined rows. Null and empty keys are unmatched. Cardinality describes nonempty keys across the input tables. Separate repeat flags describe matched rows only. Stop on cancellation or exhaustion and never promote partial counts to full-scan results.

These aggregates support planning only. A SQL engine may cast or compare keys differently. Filters, composite keys, business definitions and unknown relationships require further analysis. The model decides which read-only query to run. Existing provider consent and evidence rules apply.
