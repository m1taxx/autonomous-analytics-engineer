# Tasks

## 1. Ollama Provider Adapter
- [x] Create `src/aae/llm/ollama.py` with `DEFAULT_OLLAMA_URL`, `DEFAULT_OLLAMA_MODEL`, and `OllamaProvider` implementing `LLMProvider` (`is_external = False`, stdlib `urllib.request`, explicit timeout, strict JSON/response validation).
- [x] Re-export `OllamaProvider`, `DEFAULT_OLLAMA_URL`, and `DEFAULT_OLLAMA_MODEL` in `src/aae/llm/__init__.py`.

## 2. CLI Integration
- [x] Add `--summarize`, `--ollama-url`, and `--model` flags to `aae profile` in `src/aae/cli.py`.
- [x] Keep output byte-for-byte identical when `--summarize` is omitted; embed summary + fallback status when `--summarize` is passed.

## 3. Testing and Verification
- [x] Create `tests/unit/test_ollama_provider.py` using mocked `urllib.request.urlopen` covering:
  - Successful HTTP 200 JSON response with `response`, `prompt_eval_count`, `eval_count`, `estimated_cost_usd = 0.0`.
  - Connection error (`URLError`) falling back deterministically via `LLMGateway`.
  - Timeout (`TimeoutError`) falling back deterministically via `LLMGateway`.
  - Malformed JSON or empty/missing `response` raising `RuntimeError` and triggering fallback.
- [x] Extend `tests/unit/test_cli.py` covering:
  - Default output unchanged without `--summarize`.
  - `--format json --summarize` includes `summary` object.
  - `--format md --summarize` appends `## AI Summary` section (tested with unreachable local URL to verify fallback without requiring a running Ollama daemon).
- [x] Run `.venv\Scripts\ruff.exe check .` and `.venv\Scripts\pytest.exe`.
