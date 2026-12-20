import { useEffect, useState } from "react";
import { fetchLLMProviders, updateLLMSettings } from "../api/client";
import type { LLMProviderInfo } from "../types/api";

export function ProviderSwitcher() {
  const [providers, setProviders] = useState<LLMProviderInfo[]>([]);
  const [activeProvider, setActiveProvider] = useState<string>("");
  const [activeModel, setActiveModel] = useState<string>("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let mounted = true;
    void fetchLLMProviders()
      .then((res) => {
        if (!mounted) return;
        setProviders(res.providers);
        setActiveProvider(res.active_provider);
        setActiveModel(res.active_model);
      })
      .catch(() => {
        // Keep switcher silent when LLM endpoint is mocked out in isolated tests.
      });
    return () => {
      mounted = false;
    };
  }, []);

  if (providers.length === 0) return null;

  const handleChange = async (providerId: string) => {
    const selected = providers.find((p) => p.id === providerId);
    const nextModel = selected?.model || activeModel;
    setSaving(true);
    try {
      const updated = await updateLLMSettings({
        active_provider: providerId,
        active_model: nextModel,
      });
      setActiveProvider(updated.active_provider);
      setActiveModel(updated.active_model);
    } catch {
      // ignore transient switch error here; full details are in AI Settings
    } finally {
      setSaving(false);
    }
  };

  return (
    <select
      aria-label="Active AI provider"
      disabled={saving}
      value={activeProvider}
      onChange={(e) => void handleChange(e.target.value)}
      className="max-w-[180px] rounded-full border border-[var(--aae-border)] bg-black/20 px-2.5 py-0.5 text-xs text-[var(--aae-text)] outline-none focus:border-violet-400 disabled:opacity-50"
      title={activeModel ? `${activeProvider} · ${activeModel}` : activeProvider}
    >
      {providers.map((p) => (
        <option key={p.id} value={p.id} className="bg-zinc-900 text-zinc-100">
          {p.display_name}
        </option>
      ))}
    </select>
  );
}
