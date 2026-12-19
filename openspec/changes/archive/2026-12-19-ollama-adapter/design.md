# Design

## Architectural Approach

Keep the adapter minimal and stdlib-only inside `src/aae/llm/ollama.py`:

- `DEFAULT_OLLAMA_HOST = "127.0.0.1"`
- `DEFAULT_OLLAMA_PORT = 11434`
- `DEFAULT_OLLAMA_MODEL = "qwen2.5"`
- `OllamaProvider`:
  - Attributes: `name = "ollama"`, `model: str`, `base_url: str`, `is_external = False`.
  - Strips trailing `/` from `base_url`, builds `POST {base_url}/api/generate`.
  - Request body: `{"model": self.model, "prompt": full_prompt, "stream": False}` where `full_prompt` combines `request.prompt` and `json.dumps(request.payload, ensure_ascii=False, indent=2)`.
  - Uses `urllib.request.urlopen(req, timeout=request.timeout_s)`.
  - Catches `urllib.error.URLError`, `urllib.error.HTTPError`, `TimeoutError`, and `json.JSONDecodeError`, re-raising `TimeoutError` or `RuntimeError` so `LLMGateway` cleanly triggers deterministic fallback.
  - Validates that `data.get("response")` is a non-empty string after `.strip()`.
  - Reads `prompt_eval_count` and `eval_count` as non-negative `int` (default `0`).
- CLI (`src/aae/cli.py`):
  - Adds `--summarize` (`action="store_true"`), `--ollama-url` (`default=DEFAULT_OLLAMA_URL`), `--model` (`default=DEFAULT_OLLAMA_MODEL`).
  - When `--summarize` is `False`, calls `render_json` / `render_markdown` unchanged.
  - When `--summarize` is `True`:
    - Builds `provider = OllamaProvider(model=args.model, base_url=args.ollama_url)` and calls `LLMGateway(provider).generate_summary(profile_to_dict(profile))`.
    - For `json`: adds `"summary": {"text": ..., "used_fallback": ..., "fallback_reason": ..., "usage": {...}}` to `profile_to_dict(profile)`.
    - For `md`: appends `\n## AI Summary\n\n` (plus a short fallback note if `used_fallback` is `True`) and `result.summary`.

## Non-Goals

- Streaming token output.
- Reading or modifying `src/aae/data/`.
- Adding `httpx`/`requests`/`ollama` SDK dependencies.
