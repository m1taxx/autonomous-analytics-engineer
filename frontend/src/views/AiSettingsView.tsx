import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  KeyRound,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  fetchLLMModels,
  fetchLLMProviders,
  fetchLLMSettings,
  fetchLLMUsage,
  testLLMConnection,
  updateLLMSettings,
} from "../api/client";
import type {
  LLMConnectionTestResponse,
  LLMModelItem,
  LLMProviderInfo,
  LLMSettingsResponse,
  LLMUsageSummary,
} from "../types/api";

export function AiSettingsView() {
  const [providers, setProviders] = useState<LLMProviderInfo[]>([]);
  const [settings, setSettings] = useState<LLMSettingsResponse | null>(null);
  const [usage, setUsage] = useState<LLMUsageSummary | null>(null);
  const [selectedProvider, setSelectedProvider] = useState("ollama");
  const [model, setModel] = useState("");
  const [endpoint, setEndpoint] = useState("");
  // API key stays strictly in component memory for form submission; never persisted in browser storage.
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [allowExternal, setAllowExternal] = useState(false);
  const [fastBudget, setFastBudget] = useState("90");
  const [deepBudget, setDeepBudget] = useState("120");
  const [timeoutS, setTimeoutS] = useState("90");
  const [maxOutputTokens, setMaxOutputTokens] = useState("");
  const [maxCostUsd, setMaxCostUsd] = useState("");
  const [models, setModels] = useState<LLMModelItem[]>([]);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<LLMConnectionTestResponse | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const [provRes, cfgRes, usageRes] = await Promise.all([
        fetchLLMProviders(),
        fetchLLMSettings(),
        fetchLLMUsage(),
      ]);
      setProviders(provRes.providers);
      setSettings(cfgRes);
      setUsage(usageRes);
      const pid = cfgRes.active_provider || "ollama";
      setSelectedProvider(pid);
      setModel(cfgRes.active_model || cfgRes.models[pid] || "");
      setEndpoint(cfgRes.endpoints[pid] || "");
      setAllowExternal(cfgRes.allow_external);
      setFastBudget(String(cfgRes.fast_budget_s));
      setDeepBudget(String(cfgRes.deep_budget_s));
      setTimeoutS(String(cfgRes.timeout_s));
      setMaxOutputTokens(
        cfgRes.max_output_tokens ? String(cfgRes.max_output_tokens) : "",
      );
      setMaxCostUsd(
        cfgRes.max_cost_usd_per_request ? String(cfgRes.max_cost_usd_per_request) : "",
      );
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Failed to load AI Gateway settings.",
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const currentProvider = providers.find((p) => p.id === selectedProvider) ?? null;

  const handleProviderChange = (nextId: string) => {
    setSelectedProvider(nextId);
    setTestResult(null);
    setModels([]);
    setModelsError(null);
    setApiKeyInput("");
    const meta = providers.find((p) => p.id === nextId);
    setModel(settings?.models[nextId] || meta?.model || "");
    setEndpoint(settings?.endpoints[nextId] || meta?.default_url || "");
  };

  const handleRefreshModels = async () => {
    setModelsError(null);
    try {
      const res = await fetchLLMModels(selectedProvider);
      setModels(res.models);
      if (res.error) setModelsError(res.error);
    } catch (err) {
      setModelsError(err instanceof Error ? err.message : "Failed to list models.");
    }
  };

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    setErrorMessage(null);
    try {
      const res = await testLLMConnection({
        provider_id: selectedProvider,
        model: model.trim(),
        endpoint: endpoint.trim() || undefined,
        api_key: apiKeyInput.trim() || undefined,
      });
      setTestResult(res);
      if (res.models.length > 0) {
        setModels(res.models.map((id) => ({ id, name: id, context_length: null })));
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Connection test failed.");
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      const updated = await updateLLMSettings({
        active_provider: selectedProvider,
        active_model: model.trim(),
        provider_id: selectedProvider,
        endpoint: endpoint.trim() || undefined,
        api_key: apiKeyInput.trim() || undefined,
        allow_external: allowExternal,
        fast_budget_s: Number(fastBudget) || 90,
        deep_budget_s: Number(deepBudget) || 120,
        timeout_s: Number(timeoutS) || 90,
        max_output_tokens: maxOutputTokens.trim() ? Number(maxOutputTokens) : 0,
        max_cost_usd_per_request: maxCostUsd.trim() ? Number(maxCostUsd) : 0,
      });
      setSettings(updated);
      setApiKeyInput("");
      const provRes = await fetchLLMProviders();
      setProviders(provRes.providers);
      setStatusMessage("AI Gateway settings saved on server (API keys stay in memory only).");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const formatCost = (val: number | null, known: boolean) =>
    known && val !== null ? `$${val.toFixed(6)}` : "N/A";

  const formatTokens = (val: number | null) =>
    val !== null && val !== undefined ? val.toLocaleString() : "N/A";

  if (loading) {
    return (
      <div className="glass-panel rounded-2xl p-6 text-sm text-zinc-400">
        Loading AI Gateway settings...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-2xl border border-violet-500/20 bg-zinc-900/70 p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="flex items-center gap-2 text-lg font-semibold text-zinc-100">
              <Sparkles className="h-5 w-5 text-violet-400" />
              AI Gateway Settings
            </h2>
            <p className="mt-1 text-xs text-zinc-400">
              Switch between local and cloud LLM providers without rebuilding Docker.
              API keys remain strictly server-side.
            </p>
          </div>
          {testResult && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                testResult.ok
                  ? "bg-emerald-500/15 text-emerald-300"
                  : "bg-rose-500/15 text-rose-300"
              }`}
            >
              {testResult.ok ? (
                <CheckCircle2 className="h-3.5 w-3.5" />
              ) : (
                <XCircle className="h-3.5 w-3.5" />
              )}
              {testResult.status} ({testResult.latency_ms.toFixed(0)} ms)
            </span>
          )}
        </div>

        {errorMessage && (
          <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-200">
            {errorMessage}
          </div>
        )}
        {statusMessage && (
          <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-200">
            {statusMessage}
          </div>
        )}

        <div className="mt-6 grid gap-4 md:grid-cols-2">
          <label className="space-y-1.5 text-xs">
            <span className="font-medium text-zinc-300">Provider</span>
            <select
              aria-label="Provider"
              value={selectedProvider}
              onChange={(e) => handleProviderChange(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-violet-400"
            >
              {providers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.display_name}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1.5 text-xs">
            <span className="flex items-center justify-between font-medium text-zinc-300">
              <span>Model ID</span>
              <button
                type="button"
                onClick={() => void handleRefreshModels()}
                className="inline-flex items-center gap-1 text-[11px] text-violet-300 hover:text-violet-200"
              >
                <RefreshCw className="h-3 w-3" />
                Load models
              </button>
            </span>
            <input
              type="text"
              list="aae-model-options"
              aria-label="Model ID"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="e.g. qwen2.5:7b, gpt-4o-mini, claude-3-5-sonnet"
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-violet-400"
            />
            <datalist id="aae-model-options">
              {models.map((m) => (
                <option key={m.id} value={m.id} />
              ))}
            </datalist>
            {modelsError && (
              <span className="block text-[11px] text-amber-300">{modelsError}</span>
            )}
          </label>

          <label className="space-y-1.5 text-xs">
            <span className="font-medium text-zinc-300">Allowed Endpoint</span>
            <input
              type="text"
              aria-label="Allowed Endpoint"
              value={endpoint}
              onChange={(e) => setEndpoint(e.target.value)}
              placeholder={currentProvider?.default_url || "https://..."}
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-violet-400"
            />
          </label>

          <label className="space-y-1.5 text-xs">
            <span className="flex items-center justify-between font-medium text-zinc-300">
              <span className="inline-flex items-center gap-1">
                <KeyRound className="h-3.5 w-3.5 text-violet-300" />
                API Key (server memory only)
              </span>
              {currentProvider?.api_key_configured && (
                <span className="text-[11px] text-emerald-300">Configured on server</span>
              )}
            </span>
            <input
              type="password"
              aria-label="API Key"
              autoComplete="off"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder={
                currentProvider?.capabilities.requires_api_key
                  ? "Enter key to set/replace on server"
                  : "Optional for local providers"
              }
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-violet-400"
            />
          </label>
        </div>

        {currentProvider && (
          <div className="mt-4 flex flex-wrap gap-2 text-[11px]">
            <span className="rounded-full bg-white/5 px-2.5 py-1 text-zinc-300">
              <Cpu className="mr-1 inline h-3 w-3 text-violet-300" />
              {currentProvider.capabilities.is_local ? "Local" : "Cloud External"}
            </span>
            <span className="rounded-full bg-white/5 px-2.5 py-1 text-zinc-300">
              Streaming: {currentProvider.capabilities.streaming ? "Yes" : "No"}
            </span>
            <span className="rounded-full bg-white/5 px-2.5 py-1 text-zinc-300">
              Model List: {currentProvider.capabilities.model_listing ? "Yes" : "No"}
            </span>
            <span className="rounded-full bg-white/5 px-2.5 py-1 text-zinc-300">
              Tool Calling: {currentProvider.capabilities.tool_calling ? "Yes" : "No"}
            </span>
            <span className="rounded-full bg-white/5 px-2.5 py-1 text-zinc-300">
              JSON Mode: {currentProvider.capabilities.json_mode ? "Yes" : "No"}
            </span>
          </div>
        )}

        <div className="mt-6 grid gap-4 md:grid-cols-5">
          <label className="space-y-1 text-xs">
            <span className="text-zinc-400">Fast Mode (s)</span>
            <select
              aria-label="Fast Mode Budget"
              value={fastBudget}
              onChange={(e) => setFastBudget(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100"
            >
              <option value="60">60</option>
              <option value="90">90</option>
              <option value="120">120</option>
            </select>
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-zinc-400">Deep Research (s)</span>
            <input
              type="number"
              min={30}
              max={600}
              value={deepBudget}
              onChange={(e) => setDeepBudget(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-zinc-400">Timeout (s)</span>
            <input
              type="number"
              min={5}
              max={600}
              value={timeoutS}
              onChange={(e) => setTimeoutS(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-zinc-400">Max output tokens</span>
            <input
              type="number"
              min={64}
              max={32768}
              value={maxOutputTokens}
              onChange={(e) => setMaxOutputTokens(e.target.value)}
              placeholder="Default"
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-zinc-400">Max cost/req ($)</span>
            <input
              type="number"
              step="0.01"
              min={0}
              value={maxCostUsd}
              onChange={(e) => setMaxCostUsd(e.target.value)}
              placeholder="No limit"
              className="w-full rounded-xl border border-white/10 bg-zinc-950/70 px-3 py-2 text-sm text-zinc-100"
            />
          </label>
        </div>

        <div className="mt-6 rounded-xl border border-amber-500/20 bg-amber-500/5 p-4">
          <label className="flex items-start gap-3 text-xs text-zinc-200">
            <input
              type="checkbox"
              checked={allowExternal}
              onChange={(e) => setAllowExternal(e.target.checked)}
              className="mt-0.5 h-4 w-4 accent-violet-500"
            />
            <span>
              <strong className="inline-flex items-center gap-1 text-amber-200">
                <ShieldAlert className="h-3.5 w-3.5" />
                Allow sending sanitized context to external cloud providers
              </strong>
              <span className="mt-1 block text-zinc-400">
                Transmitted: schema/column names, aggregate metrics, anomalies, evidence IDs, and
                recent question context. Never transmitted: raw rows, local paths, API keys, or
                arbitrary code.
              </span>
            </span>
          </label>
        </div>

        <div className="mt-6 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={testing}
            onClick={() => void handleTestConnection()}
            className="rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-sm font-medium text-zinc-100 transition hover:bg-white/10 disabled:opacity-50"
          >
            {testing ? "Testing..." : "Test Connection"}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSave()}
            className="rounded-xl bg-violet-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-violet-500 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>

        {testResult?.message && (
          <p className="mt-3 text-xs text-zinc-400">{testResult.message}</p>
        )}
      </div>

      <div className="glass-panel rounded-2xl border border-white/10 bg-zinc-900/60 p-6">
        <h3 className="text-sm font-semibold text-zinc-100">Session Usage & Cost</h3>
        <div className="mt-4 grid gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-white/10 bg-zinc-950/50 p-3">
            <div className="text-[11px] text-zinc-400">LLM Calls</div>
            <div className="mt-1 text-base font-semibold text-zinc-100">
              {usage?.llm_calls ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-white/10 bg-zinc-950/50 p-3">
            <div className="text-[11px] text-zinc-400">Input / Output Tokens</div>
            <div className="mt-1 text-base font-semibold text-zinc-100">
              {usage ? `${formatTokens(usage.input_tokens)} / ${formatTokens(usage.output_tokens)}` : "N/A"}
            </div>
          </div>
          <div className="rounded-xl border border-white/10 bg-zinc-950/50 p-3">
            <div className="text-[11px] text-zinc-400">Total Tokens</div>
            <div className="mt-1 text-base font-semibold text-zinc-100">
              {usage ? formatTokens(usage.total_tokens) : "N/A"}
            </div>
          </div>
          <div className="rounded-xl border border-white/10 bg-zinc-950/50 p-3">
            <div className="text-[11px] text-zinc-400">Estimated Cost</div>
            <div className="mt-1 text-base font-semibold text-zinc-100">
              {usage ? formatCost(usage.estimated_cost_usd, usage.cost_known) : "N/A"}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
