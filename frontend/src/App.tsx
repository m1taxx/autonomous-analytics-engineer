import { Suspense, lazy, useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  BookOpen,
  Database,
  FlaskConical,
  FolderOpen,
  LineChart,
  Menu,
  MessageSquare,
  Moon,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  X,
} from "lucide-react";
import {
  fetchHealth,
  runABTest,
  runAutonomous,
  runProfile,
  runRetention,
  runValidate,
} from "./api/client";
import { FileDropzone } from "./components/FileDropzone";
import { GlassOptics } from "./components/GlassOptics";
import { LoadingBanner } from "./components/StatusBanner";
import { trackGlassLight, releaseGlassLight } from "./components/glassInteraction";
import type {
  ABResponse,
  AutonomousResponse,
  HealthResponse,
  ProfileResponse,
  RetentionResponse,
  ValidationResponse,
} from "./types/api";
import {
  abToMarkdown,
  autonomousToMarkdown,
  profileToMarkdown,
  retentionToMarkdown,
  validationToMarkdown,
} from "./utils/export";
import {
  clearWorkspaceHistory,
  deleteAnalysisRecord,
  extractABMetrics,
  extractAutonomousMetrics,
  extractProfileMetrics,
  extractRetentionMetrics,
  extractValidationMetrics,
  loadWorkspaceHistory,
  saveAnalysisRecord,
  type SavedAnalysisRecord,
} from "./utils/workspace";
import { ABTestView, type ABFormState } from "./views/ABTestView";
import { AutonomousAnalysisView } from "./views/AutonomousAnalysisView";
import { ProfileView } from "./views/ProfileView";
import { RetentionView } from "./views/RetentionView";
import { DEFAULT_SCHEMA_JSON, ValidateView } from "./views/ValidateView";

const SqlEditorView = lazy(() =>
  import("./views/SqlEditorView").then((m) => ({ default: m.SqlEditorView })),
);
const WorkspaceView = lazy(() =>
  import("./views/WorkspaceView").then((m) => ({ default: m.WorkspaceView })),
);
const AiAnalystView = lazy(() =>
  import("./views/AiAnalystView").then((m) => ({ default: m.AiAnalystView })),
);
const AnalyticsWorkspaceView = lazy(() =>
  import("./views/AnalyticsWorkspaceView").then((m) => ({
    default: m.AnalyticsWorkspaceView,
  })),
);
const AiSettingsView = lazy(() =>
  import("./views/AiSettingsView").then((m) => ({
    default: m.AiSettingsView,
  })),
);

type TabId =
  | "analytics_workspace"
  | "profile"
  | "validate"
  | "ab"
  | "retention"
  | "autonomous"
  | "chat"
  | "workspace"
  | "sql"
  | "ai_settings";

const NAV_ITEMS: Array<{ id: TabId; label: string; icon: typeof BarChart3 }> = [
  { id: "analytics_workspace", label: "Analytics Workspace", icon: Sparkles },
  { id: "profile", label: "Dataset Profile", icon: BarChart3 },
  { id: "validate", label: "Schema Validation", icon: ShieldCheck },
  { id: "ab", label: "A/B Experiment", icon: FlaskConical },
  { id: "retention", label: "Retention", icon: LineChart },
  { id: "autonomous", label: "Autonomous Analysis", icon: Sparkles },
  { id: "chat", label: "AI Analyst", icon: MessageSquare },
  { id: "workspace", label: "Workspace", icon: FolderOpen },
  { id: "sql", label: "SQL Editor", icon: Database },
  { id: "ai_settings", label: "AI Settings", icon: Settings },
];

function getInitialDark(): boolean {
  try {
    const stored = window.localStorage.getItem("aae-theme");
    if (stored === "dark") return true;
    if (stored === "light") return false;
  } catch {
    // ignore storage errors
  }
  return true;
}

export default function App() {
  const [dark, setDark] = useState<boolean>(getInitialDark);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<TabId>("profile");
  const [health, setHealth] = useState<HealthResponse | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [sheet, setSheet] = useState("");
  const [summarize, setSummarize] = useState(false);

  const [profileLoading, setProfileLoading] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileReport, setProfileReport] = useState<ProfileResponse | null>(null);

  const [schemaJson, setSchemaJson] = useState(DEFAULT_SCHEMA_JSON);
  const [validateLoading, setValidateLoading] = useState(false);
  const [validateError, setValidateError] = useState<string | null>(null);
  const [validateReport, setValidateReport] = useState<ValidationResponse | null>(null);

  const [abForm, setAbForm] = useState<ABFormState>({
    groupCol: "version",
    control: "control",
    treatment: "treatment",
    propMetrics: "retention_1,retention_7",
    contMetrics: "",
    alpha: "0.05",
    correction: "holm",
  });
  const [abLoading, setAbLoading] = useState(false);
  const [abError, setAbError] = useState<string | null>(null);
  const [abReport, setAbReport] = useState<ABResponse | null>(null);

  const [flagCols, setFlagCols] = useState("D1=retention_1,D7=retention_7");
  const [cohortCol, setCohortCol] = useState("version");
  const [retLoading, setRetLoading] = useState(false);
  const [retError, setRetError] = useState<string | null>(null);
  const [retReport, setRetReport] = useState<RetentionResponse | null>(null);

  const [autoQuestion, setAutoQuestion] = useState("");
  const [autoLoading, setAutoLoading] = useState(false);
  const [autoError, setAutoError] = useState<string | null>(null);
  const [autoReport, setAutoReport] = useState<AutonomousResponse | null>(null);

  const [history, setHistory] = useState<SavedAnalysisRecord[]>(() =>
    loadWorkspaceHistory(),
  );

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try {
      window.localStorage.setItem("aae-theme", dark ? "dark" : "light");
    } catch {
      // ignore storage errors
    }
  }, [dark]);

  useEffect(() => {
    let active = true;
    void fetchHealth()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        if (active) setHealth(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleFileChange = (next: File | null) => {
    setFile(next);
    setProfileReport(null);
    setProfileError(null);
    setValidateReport(null);
    setValidateError(null);
    setAbReport(null);
    setAbError(null);
    setRetReport(null);
    setRetError(null);
    setAutoReport(null);
    setAutoError(null);
  };

  const handleRunProfile = async () => {
    if (!file) return;
    setProfileLoading(true);
    setProfileError(null);
    try {
      const report = await runProfile(file, sheet, summarize);
      setProfileReport(report);
      setHistory((prev) =>
        saveAnalysisRecord(prev, {
          kind: "profile",
          title: `Profile · ${report.info.source_name}`,
          sourceName: report.info.source_name,
          metrics: extractProfileMetrics(report),
          payload: report,
          markdown: profileToMarkdown(report),
        }),
      );
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : String(err));
    } finally {
      setProfileLoading(false);
    }
  };

  const handleRunValidate = async () => {
    if (!file) return;
    setValidateLoading(true);
    setValidateError(null);
    try {
      const report = await runValidate(file, schemaJson, sheet);
      setValidateReport(report);
      setHistory((prev) =>
        saveAnalysisRecord(prev, {
          kind: "validate",
          title: `Validation · ${report.source_name}`,
          sourceName: report.source_name,
          metrics: extractValidationMetrics(report),
          payload: report,
          markdown: validationToMarkdown(report),
        }),
      );
    } catch (err) {
      setValidateError(err instanceof Error ? err.message : String(err));
    } finally {
      setValidateLoading(false);
    }
  };

  const handleRunAB = async () => {
    if (!file) return;
    setAbLoading(true);
    setAbError(null);
    try {
      const report = await runABTest({ file, sheet, summarize, ...abForm });
      setAbReport(report);
      setHistory((prev) =>
        saveAnalysisRecord(prev, {
          kind: "ab",
          title: `A/B · ${report.source_name}`,
          sourceName: report.source_name,
          metrics: extractABMetrics(report),
          payload: report,
          markdown: abToMarkdown(report),
        }),
      );
    } catch (err) {
      setAbError(err instanceof Error ? err.message : String(err));
    } finally {
      setAbLoading(false);
    }
  };

  const handleRunRetention = async () => {
    if (!file) return;
    setRetLoading(true);
    setRetError(null);
    try {
      const report = await runRetention({
        file,
        flagCols,
        cohortCol,
        sheet,
        summarize,
      });
      setRetReport(report);
      setHistory((prev) =>
        saveAnalysisRecord(prev, {
          kind: "retention",
          title: `Retention · ${report.source_name}`,
          sourceName: report.source_name,
          metrics: extractRetentionMetrics(report),
          payload: report,
          markdown: retentionToMarkdown(report),
        }),
      );
    } catch (err) {
      setRetError(err instanceof Error ? err.message : String(err));
    } finally {
      setRetLoading(false);
    }
  };

  const handleRunAutonomous = async () => {
    if (!file) return;
    setAutoLoading(true);
    setAutoError(null);
    try {
      const report = await runAutonomous({
        file,
        question: autoQuestion,
        sheet,
        summarize,
      });
      setAutoReport(report);
      setHistory((prev) =>
        saveAnalysisRecord(prev, {
          kind: "autonomous",
          title: `Autonomous · ${report.source_name}`,
          sourceName: report.source_name,
          metrics: extractAutonomousMetrics(report),
          payload: report,
          markdown: autonomousToMarkdown(report),
        }),
      );
    } catch (err) {
      setAutoError(err instanceof Error ? err.message : String(err));
    } finally {
      setAutoLoading(false);
    }
  };

  const handleOpenSaved = (record: SavedAnalysisRecord) => {
    if (record.kind === "profile") {
      setProfileReport(record.payload as ProfileResponse);
      setActiveTab("profile");
    } else if (record.kind === "validate") {
      setValidateReport(record.payload as ValidationResponse);
      setActiveTab("validate");
    } else if (record.kind === "ab") {
      setAbReport(record.payload as ABResponse);
      setActiveTab("ab");
    } else if (record.kind === "retention") {
      setRetReport(record.payload as RetentionResponse);
      setActiveTab("retention");
    } else if (record.kind === "autonomous") {
      setAutoReport(record.payload as AutonomousResponse);
      setActiveTab("autonomous");
    }
  };

  const sidebarContent = (
    <div className="flex h-full min-h-0 flex-col justify-between gap-6 p-4">
      <div>
        <div className="aae-brand mb-8 px-2">
          <span className="aae-wordmark">AAE</span>
          <span className="aae-brand-name">Autonomous<br />Analytics Engineer</span>
        </div>

        <nav aria-label="Primary navigation" className="space-y-1">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setActiveTab(id);
                  setMobileMenuOpen(false);
                }}
                aria-current={active ? "page" : undefined}
                className={`aae-nav-item flex w-full items-center gap-2.5 px-3 py-3 text-sm font-medium ${
                  active
                    ? "aae-nav-active text-[var(--aae-text)]"
                    : "text-[var(--aae-text-muted)]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {label}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="space-y-2 border-t border-[var(--aae-border)] pt-3">
        <div className="flex items-center justify-between px-2 text-xs text-[var(--aae-text-muted)]">
          <span className="inline-flex items-center gap-1.5">
            <Activity
              className={`h-3.5 w-3.5 ${
                health?.status === "ok" ? "text-emerald-500" : "text-amber-500"
              }`}
            />
            {health?.status === "ok" ? `API v${health.version}` : "API offline"}
          </span>
          <a
            href="/docs"
            className="inline-flex items-center gap-1 hover:text-[var(--aae-accent)]"
          >
            <BookOpen className="h-3.5 w-3.5" />
            Swagger
          </a>
        </div>

        <button
          type="button"
          onClick={() => setDark((prev) => !prev)}
          className="aae-glass flex w-full items-center justify-center gap-2 rounded-lg bg-[var(--aae-bg)] px-3 py-2 text-xs font-medium"
        >
          {dark ? (
            <>
              <Sun className="h-3.5 w-3.5 text-amber-400" />
              Light theme
            </>
          ) : (
            <>
              <Moon className="h-3.5 w-3.5 text-slate-600" />
              Dark theme
            </>
          )}
        </button>
      </div>
    </div>
  );

  return (
    <div className="aae-shell flex min-h-screen text-[var(--aae-text)]" onPointerMove={trackGlassLight} onPointerOut={releaseGlassLight}>
      <GlassOptics />
      <aside className="aae-sidebar hidden w-60 shrink-0 border-r border-[var(--aae-border)] md:block">
        {sidebarContent}
      </aside>

      {mobileMenuOpen ? (
        <div className="aae-mobile-menu fixed inset-0 z-50 flex md:hidden">
          <div className="aae-mobile-drawer flex w-64 flex-col bg-[var(--aae-surface)] shadow-xl">
            <div className="flex justify-end px-3 pt-3">
              <button
                type="button"
                aria-label="Close menu"
                onClick={() => setMobileMenuOpen(false)}
                className="rounded-md p-1 hover:bg-[var(--aae-surface-muted)]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {sidebarContent}
          </div>
          <button
            type="button"
            aria-label="Dismiss navigation"
            className="flex-1 bg-black/40"
            onClick={() => setMobileMenuOpen(false)}
          />
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="aae-glass flex items-center justify-between px-4 py-3 md:hidden">
          <button
            type="button"
            aria-label="Open menu"
            onClick={() => setMobileMenuOpen(true)}
            className="rounded-md p-1 hover:bg-[var(--aae-surface-muted)]"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="aae-wordmark text-2xl">AAE</span>
          <button
            type="button"
            aria-label="Toggle theme"
            onClick={() => setDark((prev) => !prev)}
            className="rounded-md p-1 hover:bg-[var(--aae-surface-muted)]"
          >
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </header>

        <main className={activeTab === "analytics_workspace" ? "aae-main aae-workspace-main" : "aae-main mx-auto w-full max-w-[1440px] flex-1 space-y-6 p-4 md:p-7 lg:p-9"}>
          {activeTab !== "sql" &&
          activeTab !== "workspace" &&
          activeTab !== "analytics_workspace" ? (
            <FileDropzone
              file={file}
              sheet={sheet}
              onFileChange={handleFileChange}
              onSheetChange={setSheet}
            />
          ) : null}

          {activeTab === "analytics_workspace" ? (
            <Suspense
              fallback={<LoadingBanner label="Loading Analytics Workspace..." />}
            >
              <AnalyticsWorkspaceView
                initialFile={file}
                sheet={sheet}
                dark={dark}
                useLlm={summarize}
                onUseLlmChange={setSummarize}
              />
            </Suspense>
          ) : null}

          {activeTab === "profile" ? (
            <ProfileView
              file={file}
              dark={dark}
              summarize={summarize}
              onSummarizeChange={setSummarize}
              loading={profileLoading}
              error={profileError}
              report={profileReport}
              onRun={() => void handleRunProfile()}
            />
          ) : null}

          {activeTab === "validate" ? (
            <ValidateView
              file={file}
              schemaJson={schemaJson}
              onSchemaChange={setSchemaJson}
              loading={validateLoading}
              error={validateError}
              report={validateReport}
              onRun={() => void handleRunValidate()}
            />
          ) : null}

          {activeTab === "ab" ? (
            <ABTestView
              file={file}
              dark={dark}
              summarize={summarize}
              onSummarizeChange={setSummarize}
              form={abForm}
              onFormChange={setAbForm}
              loading={abLoading}
              error={abError}
              report={abReport}
              onRun={() => void handleRunAB()}
            />
          ) : null}

          {activeTab === "retention" ? (
            <RetentionView
              file={file}
              dark={dark}
              summarize={summarize}
              onSummarizeChange={setSummarize}
              flagCols={flagCols}
              cohortCol={cohortCol}
              onFlagColsChange={setFlagCols}
              onCohortColChange={setCohortCol}
              loading={retLoading}
              error={retError}
              report={retReport}
              onRun={() => void handleRunRetention()}
            />
          ) : null}

          {activeTab === "autonomous" ? (
            <AutonomousAnalysisView
              file={file}
              question={autoQuestion}
              onQuestionChange={setAutoQuestion}
              summarize={summarize}
              onSummarizeChange={setSummarize}
              loading={autoLoading}
              error={autoError}
              report={autoReport}
              onRun={() => void handleRunAutonomous()}
            />
          ) : null}

          {activeTab === "chat" ? (
            <Suspense fallback={<LoadingBanner label="Loading AI Analyst..." />}>
              <AiAnalystView
                file={file}
                sheet={sheet}
                dark={dark}
                useLlm={summarize}
                onUseLlmChange={setSummarize}
              />
            </Suspense>
          ) : null}

          {activeTab === "workspace" ? (
            <Suspense fallback={<LoadingBanner label="Loading workspace..." />}>
              <WorkspaceView
                records={history}
                onOpen={handleOpenSaved}
                onDelete={(id) => setHistory((prev) => deleteAnalysisRecord(prev, id))}
                onClearAll={() => setHistory(clearWorkspaceHistory())}
              />
            </Suspense>
          ) : null}

          {activeTab === "sql" ? (
            <Suspense fallback={<LoadingBanner label="Loading SQL editor..." />}>
              <SqlEditorView />
            </Suspense>
          ) : null}

          {activeTab === "ai_settings" ? (
            <Suspense fallback={<LoadingBanner label="Loading AI settings..." />}>
              <AiSettingsView />
            </Suspense>
          ) : null}
        </main>
      </div>
    </div>
  );
}


