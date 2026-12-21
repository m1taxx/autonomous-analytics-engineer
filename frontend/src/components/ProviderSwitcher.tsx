import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { fetchLLMProviders, updateLLMSettings } from "../api/client";
import type { LLMProviderInfo } from "../types/api";

const PROVIDER_LABELS: Record<string, string> = {
  ollama: "Ollama", lm_studio: "LM Studio", openai: "OpenAI",
  anthropic: "Anthropic", gemini: "Gemini", openrouter: "OpenRouter",
  custom_openai: "Custom API", disabled: "Disabled",
};

export function ProviderSwitcher({ enabled = true, onEnabledChange, disabled = false }: {
  enabled?: boolean;
  onEnabledChange?: (enabled: boolean) => void;
  disabled?: boolean;
}) {
  const [providers, setProviders] = useState<LLMProviderInfo[]>([]);
  const [activeProvider, setActiveProvider] = useState("");
  const [activeModel, setActiveModel] = useState("");
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  useEffect(() => {
    let mounted = true;
    void fetchLLMProviders().then((res) => {
      if (!mounted) return;
      setProviders(Array.isArray(res.providers) ? res.providers : []);
      setActiveProvider(res.active_provider ?? "");
      setActiveModel(res.active_model ?? "");
    }).catch(() => { if (mounted) setStatus("unavailable"); });
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    if (!enabled || !activeProvider) return;
    const controller = new AbortController();
    setStatus("loading");
    fetch("/api/v1/llm/status", { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Status unavailable");
        return response.json();
      })
      .then((data) => { if (!controller.signal.aborted) setStatus(data.status ?? "unavailable"); })
      .catch(() => { if (!controller.signal.aborted) setStatus("unavailable"); });
    return () => controller.abort();
  }, [enabled, activeProvider, activeModel]);

  const handleChange = async (providerId: string) => {
    setError("");
    if (providerId === "__deterministic") {
      onEnabledChange?.(false);
      return;
    }
    if (providerId === activeProvider) {
      onEnabledChange?.(true);
      return;
    }
    const selected = providers.find((p) => p.id === providerId);
    setSaving(true);
    try {
      const updated = await updateLLMSettings({
        active_provider: providerId,
        active_model: selected?.model ?? "",
      });
      setActiveProvider(updated.active_provider);
      setActiveModel(updated.active_model);
      onEnabledChange?.(true);
    } catch {
      setError("Could not switch AI provider. Check AI Settings.");
    } finally {
      setSaving(false);
    }
  };

  const current = enabled ? activeProvider : "__deterministic";
  const statusLabel = !enabled ? "Deterministic mode" : status === "ready"
    ? "Connected" : status === "loading" ? "Checking connection" : "Connection unavailable — check AI Settings";

  return (
    <div className="aae-workspace-provider" title={statusLabel}>
      <span aria-label={statusLabel} className={`aae-provider-dot ${!enabled ? "is-off" : status === "ready" ? "is-ready" : ""}`} />
      <select aria-label="Active AI provider" disabled={saving || disabled} value={current}
        onChange={(e) => void handleChange(e.target.value)}>
        {onEnabledChange && <option value="__deterministic">Deterministic</option>}
        {!activeProvider || !providers.some(p => p.id === activeProvider) ?
          <option value={activeProvider}>{activeProvider ? PROVIDER_LABELS[activeProvider] ?? activeProvider : "Select AI provider"}</option> : null}
        {providers.map((p) => (
          <option key={p.id} value={p.id}>
            {PROVIDER_LABELS[p.id] ?? p.display_name}{(p.id === activeProvider ? activeModel : p.model) ? ` · ${p.id === activeProvider ? activeModel : p.model}` : ""}
          </option>
        ))}
      </select>
      <ChevronDown size={15} aria-hidden="true" />
      {error && <span role="alert" className="aae-provider-error">{error}</span>}
    </div>
  );
}
