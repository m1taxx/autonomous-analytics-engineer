import { useState } from "react";
import { AlertTriangle, Bot, CheckCircle2, ChevronDown, Copy, Download, ShieldCheck } from "lucide-react";
import { AgentProgress } from "./AgentRuntimeStatus";
import { PlotlyChart } from "./PlotlyChart";
import type { AgentChatMessage, AgentEvidenceRef } from "../types/api";

type Group = { name: string; size: string; rates: (number | null)[] };
type Window = { index: number; label: string };
const percent = (rate: number) => (rate * 100).toFixed(2) + "%";
const validRate = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;

export function retentionComparison(evidence: AgentEvidenceRef[]) {
  const refs = new Map(evidence.map((ref) => [ref.id, ref]));
  const windows: Window[] = evidence.flatMap((ref) => {
    const match = /^ev_ret_win_(\d+)_rate$/.exec(ref.id);
    return match && ref.source === "retention" ? [{
      index: Number(match[1]), label: ref.label.replace(/ retention rate$/, ""),
    }] : [];
  }).sort((a, b) => a.index - b.index);
  const groups: Group[] = evidence.flatMap((ref) => {
    const match = /^ev_ret_cohort_(\d+)_name$/.exec(ref.id);
    if (!match || ref.source !== "retention" || typeof ref.value !== "string" || ref.value === "<missing>") return [];
    const prefix = "ev_ret_cohort_" + match[1];
    const size = refs.get(prefix + "_size");
    if (typeof size?.value !== "number" || !Number.isFinite(size.value) || size.value <= 0) return [];
    return [{
      name: ref.value, size: size.display,
      rates: windows.map((win) => {
        const rate = refs.get(prefix + "_win_" + win.index + "_rate");
        return validRate(rate?.value) ? rate.value : null;
      }),
    }];
  });
  const winners = windows.map((_, i) => {
    const ranked = groups.filter((group) => group.rates[i] !== null);
    if (ranked.length < 2) return [];
    const best = Math.max(...ranked.map((group) => group.rates[i] as number));
    return ranked.filter((group) => group.rates[i] === best).map((group) => group.name);
  });
  return { groups, windows, winners };
}

function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong>
    : part.startsWith("`") && part.endsWith("`") ? <code key={i}>{part.slice(1, -1)}</code>
    : <span key={i}>{part}</span>);
}

function MessageText({ content }: { content: string }) {
  // Old persisted responses may contain malformed internal citations. The
  // original evidence is still available in the disclosure below.
  const clean = content.replace(/\[\[[^\n]*?\]\]/g, "[unresolved evidence]");
  const marker = "**AI Interpretation:**";
  const offset = clean.indexOf(marker);
  const body = offset < 0 ? clean : clean.slice(0, offset);
  const interpretation = offset < 0 ? "" : clean.slice(offset + marker.length).trim();
  const paragraphs = (value: string) => value.split("\n").filter(Boolean).map((line, i) =>
    <p key={i}>{inline(line)}</p>);
  return <div className="aae-rich-text">
    {paragraphs(body)}
    {interpretation && <details className="aae-rich-details">
      <summary>AI interpretation <span>Meaning not independently verified</span></summary>
      <div className="aae-rich-text">{paragraphs(interpretation)}</div>
    </details>}
  </div>;
}

function RetentionReport({ comparison, matched }: { comparison: ReturnType<typeof retentionComparison>; matched: string }) {
  const { groups, windows, winners } = comparison;
  const common = winners[0]?.length === 1 && winners.every((names) => names.length === 1 && names[0] === winners[0][0])
    ? winners[0][0] : null;
  return <section className="aae-rich-report" aria-label="Retention comparison">
    <h3>{common ? common + " leads on observed retention" : "Retention by group"}</h3>
    {groups.length === 2 && <div className="aae-rich-metrics">
      {windows.map((win, i) => {
        const first = groups[0].rates[i], second = groups[1].rates[i];
        if (first === null || second === null) return null;
        const diff = Math.abs(first - second) * 100;
        return <div key={win.index} className="aae-rich-metric">
          <small>{win.label} · {winners[i].length === 1 ? winners[i][0] : "Tie"}</small>
          <strong>{diff ? "+" : ""}{diff.toFixed(2)} <small>pp</small></strong>
          <small>{percent(first)} vs {percent(second)}</small>
        </div>;
      })}
    </div>}
    {groups.length <= 4 && <div className="aae-rich-chart">
      {windows.map((win, i) => <div key={win.index} className="aae-rich-window">
        <h4>{win.label}</h4>
        {groups.map((group, j) => {
          const rate = group.rates[i];
          return <div key={j} className="aae-rich-bar-row">
            <span title={group.name}>{group.name}</span>
            <div className="aae-rich-track" aria-hidden="true">
              {rate !== null && <div className={"aae-rich-bar series-" + j} style={{ width: rate * 100 + "%" }} />}
            </div>
            <strong>{rate === null ? "—" : percent(rate)}</strong>
          </div>;
        })}
      </div>)}
      <div className="aae-rich-scale"><span>0%</span><span>50%</span><span>100%</span></div>
    </div>}
    <div className="aae-rich-table-wrap">
      <table className="aae-rich-table">
        <thead><tr><th>Group</th><th>Users</th>{windows.map((win) => <th key={win.index}>{win.label}</th>)}</tr></thead>
        <tbody>{groups.map((group, j) => <tr key={j}><th scope="row">{group.name}</th><td>{group.size}</td>
          {group.rates.map((rate, i) => <td key={i}>{rate === null ? "—" : percent(rate)}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
    <p className="aae-rich-note">{matched ? `A/B tests below cover ${matched}. Other windows are descriptive.` : "Descriptive comparison only. Statistical significance requires a separate test."}</p>
  </section>;
}

function AbReport({ evidence }: { evidence: AgentEvidenceRef[] }) {
  const refs = new Map(evidence.map((ref) => [ref.id, ref]));
  const rows = evidence.flatMap((ref) => {
    const match = /^(ev_ab_prop_\d+)_control$/.exec(ref.id);
    if (!match || !validRate(ref.value)) return [];
    const treatment = refs.get(match[1] + "_treatment");
    if (!validRate(treatment?.value)) return [];
    return [{ metric: ref.label.replace(/ control rate$/, ""), control: ref.value,
      treatment: treatment.value, p: refs.get(match[1] + "_p")?.display ?? "—", status: refs.get(match[1] + "_status")?.display }];
  });
  if (!rows.length) return null;
  return <section className="aae-rich-report" aria-label="A/B comparison">
    <h3>Experiment metrics</h3>
    {rows.length <= 8 && <div className="aae-rich-chart">
      {rows.map((row, i) => <div key={i} className="aae-rich-window">
        <h4>{row.metric}</h4>
        {[["Control", row.control], ["Treatment", row.treatment]].map(([label, rate], j) =>
          <div key={j} className="aae-rich-bar-row"><span>{label}</span>
            <div className="aae-rich-track" aria-hidden="true"><div className={"aae-rich-bar series-" + j} style={{ width: Number(rate) * 100 + "%" }}/></div>
            <strong>{percent(Number(rate))}</strong>
          </div>)}
      </div>)}
      <div className="aae-rich-scale"><span>0%</span><span>50%</span><span>100%</span></div>
    </div>}
    <div className="aae-rich-table-wrap"><table className="aae-rich-table">
      <thead><tr><th>Metric</th><th>Control</th><th>Treatment</th><th>Diff (pp)</th><th>Adjusted p</th><th>Inference</th></tr></thead>
      <tbody>{rows.map((row, i) => <tr key={i}><th scope="row">{row.metric}</th><td>{percent(row.control)}</td>
        <td>{percent(row.treatment)}</td><td>{((row.treatment - row.control) * 100).toFixed(2)}</td><td>{row.p}</td><td>{row.status?.replaceAll("_", " ") ?? "—"}</td></tr>)}</tbody>
    </table></div>
    <p className="aae-rich-note">Holm-adjusted p-values. SRM: {refs.get("ev_ab_srm_status")?.display ?? "not available"}.</p>
  </section>;
}

function fallbackReasonLabel(reason: string): string {
  switch (reason) {
    case "timeout":
      return "Timeout — verified summary shown";
    case "budget_exhausted":
      return "Time budget exhausted — verified summary shown";
    case "provider_error":
      return "Provider error — verified summary shown";
    case "language_mismatch":
      return "Language mismatch — localized summary shown";
    case "malformed_evidence_reference":
      return "Malformed evidence reference";
    case "unknown_evidence_reference":
      return "Unknown evidence reference";
    case "unsupported_number":
      return "Unsupported number";
    case "context_mismatch":
      return "Context / group mismatch";
    case "unsupported_claim":
      return "Unsupported claim";
    case "invalid_statistical_conclusion":
      return "Invalid statistical conclusion";
    case "unverified_claim":
      return "Unverified claim removed";
    case "empty_response":
      return "Empty model response — verified summary shown";
    case "cancelled":
      return "Generation cancelled";
    default:
      return reason.replaceAll("_", " ");
  }
}

export function RichAgentMessage({ message, dark, active, onRetry }: {
  message: AgentChatMessage; dark: boolean; active: boolean; onRetry?: () => void;
}) {
  const [copyStatus, setCopyStatus] = useState("");
  const evidence = message.evidence ?? [];
  const diagnostics = message.meta?.diagnostics ?? [];
  const comparison = retentionComparison(evidence);
  const isBudgetExhausted =
    message.meta?.synthesis_mode === "budget_exhausted" ||
    message.meta?.plan_mode === "budget_exhausted" ||
    message.meta?.fallback_reason === "budget_exhausted";
  const failed =
    !isBudgetExhausted &&
    (message.meta?.validation_ok === false ||
      message.meta?.verified === false ||
      message.validation?.some((c) => c.status === "error"));
  const warned =
    isBudgetExhausted || message.validation?.some((c) => c.status === "warn");
  const done = Boolean(message.meta) && !message.interrupted && !active;
  const isPreliminary = Boolean(message.preliminary && message.content && !done);
  const fallbackReason =
    done && message.meta?.used_fallback && message.meta?.fallback_reason && message.meta.fallback_reason !== "deterministic"
      ? fallbackReasonLabel(message.meta.fallback_reason)
      : isBudgetExhausted
        ? fallbackReasonLabel("budget_exhausted")
        : null;
  const compact = message.meta?.response_mode === "compact";
  const clarification = message.meta?.response_mode === "clarification";
  const rich = done && !failed && !clarification;
  const hasRetention = rich && comparison.groups.length >= 2 && comparison.windows.length > 0 && comparison.winners.some((names) => names.length > 0);
  const onlyRetention = hasRetention && (message.tools ?? []).every((t) => ["profile", "retention", "chart", "charts"].includes(t.tool));
  const recommendation = message.content.split("\n").find((line) => /^(\*\*Recommendation:\*\*|\*\*Рекомендация:\*\*)/.test(line));
  const exportText = () => message.content + (message.meta?.full_reply ? "\n\n## Full analytical response\n\n" + message.meta.full_reply : "") + (evidence.length ? "\n\n## Evidence\n" + evidence.map((ref) => "- " + ref.label + ": " + ref.display).join("\n") : "");
  const download = () => {
    const url = URL.createObjectURL(new Blob([exportText()], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url; link.download = "aae-analysis.md"; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <article className="aae-rich-message" aria-label="Analyst response">
    <header className="aae-rich-header">
      <span className="aae-rich-avatar"><Bot size={19} /></span>
      <div><strong>AAE Analyst</strong>{message.meta?.source_name && <small>{message.meta.source_name}</small>}</div>
      {isPreliminary && <span className="aae-rich-status warning" data-testid="preliminary-badge">
        <AlertTriangle size={13}/>Preliminary · verifying
      </span>}
      {done && (failed || warned || message.meta?.validation_ok === true) && <span className={"aae-rich-status " + (failed ? "error" : warned ? "warning" : "success")}>
        {failed || warned ? <AlertTriangle size={13}/> : <ShieldCheck size={13}/>}
        {failed ? (fallbackReason ?? "Validation failed") : warned ? (fallbackReason ?? "Calculation warning") : "Calculations validated"}
      </span>}
    </header>
    {fallbackReason && <small className="aae-rich-note" data-testid="fallback-reason-note">
      Fallback reason: {fallbackReason}
      {message.meta?.partial_preserved ? " (verified partial statements kept)" : ""}
    </small>}
    {done && message.meta?.has_hypotheses && <small className="aae-rich-note" data-testid="hypothesis-disclaimer">
      Includes analytical hypotheses — marked assumptions are not proven facts.
    </small>}
    {(message.tools ?? []).length > 0 && <div className="aae-rich-tools">
      {(message.tools ?? []).map((tool, i) => {
        const state = ["ok", "done"].includes(tool.status) ? "success" : ["error", "failed"].includes(tool.status) ? "error" : "warning";
        return <span key={i} data-tool-state={state} title={tool.summary}>
          {state === "success" ? <CheckCircle2 size={13}/> : <AlertTriangle size={13}/>} {tool.tool}
        </span>;
      })}
    </div>}
    {message.meta?.cached_tools?.length ? <small className="aae-rich-note">Reused calculations: {message.meta.cached_tools.join(", ")}</small> : null}
    {compact && <MessageText content={message.content}/>}
    {compact && <details className="aae-rich-details"><summary>Full analytical response <ChevronDown size={14}/></summary>
      {hasRetention && <RetentionReport comparison={comparison} matched={evidence.find((ref) => ref.id === "ev_ret_ab_matched")?.display ?? ""}/>}
      {rich && <AbReport evidence={evidence}/>}
      <MessageText content={message.meta?.full_reply ?? ""}/>
    </details>}
    {!compact && rich && recommendation && <MessageText content={recommendation}/>}
    {!compact && hasRetention && <RetentionReport comparison={comparison} matched={evidence.find((ref) => ref.id === "ev_ret_ab_matched")?.display ?? ""}/> }
    {!compact && rich && <AbReport evidence={evidence}/>}
    {!compact && message.content && (onlyRetention ? <details className="aae-rich-details"><summary>Full analytical response <ChevronDown size={14}/></summary><MessageText content={message.content}/></details>
      : <MessageText content={rich && recommendation ? message.content.replace(recommendation, "") : message.content}/>)}
    {rich && !compact && (message.charts ?? []).map((chart) => <details key={chart.id} className="aae-rich-details" open={!hasRetention}>
      <summary>{chart.title}<ChevronDown size={14}/></summary><PlotlyChart figure={chart.figure} dark={dark} height={280}/>
    </details>)}
    {!clarification && diagnostics.length > 0 && <details className="aae-rich-details" data-testid="response-details">
      <summary>Response details ({diagnostics.length})<ChevronDown size={14}/></summary>
      <dl className="aae-rich-evidence">{diagnostics.map((item, idx) => <div key={idx}>
        <dt>
          <span>{item.reason}</span>
          <small>unverified{item.category ? ` · ${item.category}` : ""}</small>
        </dt>
        <dd>
          {item.claim}
          {item.expected ? <small> · Expected: {item.expected}</small> : null}
        </dd>
      </div>)}</dl>
    </details>}
    {!clarification && evidence.length > 0 && <details className="aae-rich-details">
      <summary>Evidence ({evidence.length})<ChevronDown size={14}/></summary>
      <dl className="aae-rich-evidence">{evidence.map((ref) => <div key={ref.id}>
        <dt>{ref.label}<small>{ref.source}</small></dt><dd>{ref.display}</dd>
      </div>)}</dl>
    </details>}
    <footer className="aae-rich-footer">
      <AgentProgress message={message} active={active}/>
      {!active && (done || (message.interrupted && onRetry)) && <div className="aae-rich-actions">
        {done && <><button type="button" title="Copy response" aria-label="Copy response" onClick={async () => {
          try { await navigator.clipboard.writeText(exportText()); setCopyStatus("Copied"); }
          catch { setCopyStatus("Copy unavailable"); }
        }}><Copy size={16}/></button>
        <button type="button" title="Export Markdown" aria-label="Export Markdown" onClick={download}><Download size={16}/></button></>}
        {onRetry && <button type="button" title="Repeat question using the currently selected dataset" onClick={onRetry}>Retry</button>}
        <span role="status">{copyStatus}</span>
      </div>}
    </footer>
  </article>;
}
