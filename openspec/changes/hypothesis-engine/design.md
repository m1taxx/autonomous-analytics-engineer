# Design

The planner optionally attaches a hypothesis and hypothesis_test object to
call_tool. A criterion specifies the exact evidence metric, left group, operator
and either a second group or a finite threshold with an explicit raw unit.
Existing decisions without the optional field work unchanged.

The backend binds both operands to a unique validated evidence record from
the same execution, dataset and source step, and rejects incompatible units,
conditions, ambiguous or missing groups. The outcome describes the numerical
criterion, not the truth of the natural-language statement or a significance
test. Thresholds use the raw evidence scale, not formatted percent strings.
All checks are exploratory, including checks selected after inspecting data.
Incomplete criteria remain visible as limitations; no invented numbers.

Data understanding is a bounded, row-free schema extension. The scanner
labels the number of examined rows, possible roles and sample uniqueness.
Same-name, compatible-type columns with sampled overlap and at least one
candidate unique key become candidate joins. This does not establish the
join grain, keys or full-table coverage; the planner must verify those via SQL.
No cell values are added to candidate join hints.

The timeline displays the criterion and current evidence IDs. Final synthesis
may interpret outcomes but must continue using the existing independent
claim validator. No change to external-provider consent or stream validation.
