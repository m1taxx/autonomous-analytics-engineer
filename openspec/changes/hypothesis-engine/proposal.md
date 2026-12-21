# Hypothesis Engine and Data Understanding

## Why
The research loop records model-authored hypotheses, but previously did not
evaluate an explicit criterion. Schema metadata also did not distinguish its
sample statistics from full-table facts or suggest possible cross-table keys.

## What changes
- Allow the LLM to declare an optional, exploratory numerical comparison
  alongside an existing analytical tool call.
- Evaluate declared criteria only against independently validated,
  execution-scoped facts. Record met, not met, or inconclusive.
- Provide sample-based role hints and possible same-named join keys.
- Expose the comparison and its evidence in the existing research timeline.

No new provider, model, arbitrary code execution, automatic JOIN, causal
inference, or optimization specific to a local LLM.
