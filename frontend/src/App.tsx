import { useCallback, useEffect, useState, type ReactElement } from "react";
import {
  Activity,
  Boxes,
  BrainCircuit,
  FileClock,
  Gauge,
  HelpCircle,
  Menu,
  Moon,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  Workflow,
  X,
} from "lucide-react";
import { fetchHealth, isRequestAbortError, type HealthResponse } from "./lib/api";
import { QuickStartModal } from "./components/QuickStartModal";
import { OverviewPage } from "./pages/OverviewPage";
import { PlaygroundPage, type BackendConnectionStatus } from "./pages/PlaygroundPage";
import { WorkflowPage } from "./pages/WorkflowPage";
import { ModelsPage } from "./pages/ModelsPage";
import { BenchmarksPage } from "./pages/BenchmarksPage";
import { HistoryPage } from "./pages/HistoryPage";
import { ArchitecturePage } from "./pages/ArchitecturePage";

type PageId =
  | "overview"
  | "playground"
  | "workflow"
  | "models"
  | "benchmarks"
  | "history"
  | "architecture";

const nav: Array<{
  id: PageId;
  label: string;
  icon: typeof Gauge;
  group: "WORKSPACE" | "ORCHESTRATION" | "OBSERVABILITY";
}> = [
  { id: "overview", label: "Overview", icon: Gauge, group: "WORKSPACE" },
  { id: "playground", label: "Inference Playground", icon: BrainCircuit, group: "WORKSPACE" },
  { id: "workflow", label: "Workflow Explorer", icon: Workflow, group: "ORCHESTRATION" },
  { id: "models", label: "Model Registry", icon: Boxes, group: "ORCHESTRATION" },
  { id: "benchmarks", label: "Benchmark Lab", icon: Activity, group: "ORCHESTRATION" },
  { id: "history", label: "Execution History", icon: FileClock, group: "OBSERVABILITY" },
  { id: "architecture", label: "Architecture", icon: Network, group: "OBSERVABILITY" },
];

export default function App(): ReactElement {
  const [page, setPage] = useState<PageId>("playground");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [guideOpen, setGuideOpen] = useState(false);
  const [draftQuery, setDraftQuery] = useState<string>("");
  const [draftNonce, setDraftNonce] = useState<number>(0);
  const [selectedWorkflowRunId, setSelectedWorkflowRunId] = useState<string | null>(null);
  const [backendStatus, setBackendStatus] = useState<BackendConnectionStatus>("checking");
  const [backendHealth, setBackendHealth] = useState<HealthResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const handleHealthUpdate = useCallback((health: HealthResponse | null, healthError: string | null) => {
    if (health) {
      setBackendHealth(health);
      setBackendError(null);
      setBackendStatus(health.database_ready === false ? "degraded" : "connected");
      return;
    }
    setBackendHealth(null);
    setBackendError(healthError);
    setBackendStatus("unreachable");
  }, []);

  useEffect(() => {
    let activeController: AbortController | null = null;
    const probeHealth = () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      void fetchHealth(controller.signal)
        .then((health) => {
          if (controller.signal.aborted) return;
          setBackendHealth(health);
          setBackendError(null);
          setBackendStatus(health.database_ready === false ? "degraded" : "connected");
        })
        .catch((err) => {
          if (isRequestAbortError(err) || controller.signal.aborted) return;
          setBackendHealth(null);
          setBackendError(err instanceof Error ? err.message : "Backend health endpoint unreachable.");
          setBackendStatus("unreachable");
        });
    };

    probeHealth();
    const timer = window.setInterval(probeHealth, 30_000);
    return () => {
      window.clearInterval(timer);
      activeController?.abort();
    };
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem("neuro-route-theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("light", theme === "light");
    window.localStorage.setItem("neuro-route-theme", theme);
  }, [theme]);

  const navigate = (next: PageId) => {
    setPage(next);
    setMobileOpen(false);
  };

  const inspectWorkflowRun = (runId: string) => {
    setSelectedWorkflowRunId(runId);
    navigate("workflow");
  };

  const loadSafeArithmeticDemo = () => {
    setDraftQuery("Calculate 247 * 36");
    setDraftNonce((value) => value + 1);
    setGuideOpen(false);
    navigate("playground");
  };

  const statusDotClass =
    backendStatus === "connected"
      ? "status-dot"
      : backendStatus === "degraded"
      ? "status-dot status-dot--degraded"
      : backendStatus === "unreachable"
      ? "status-dot status-dot--error"
      : "status-dot status-dot--muted";

  const sidebarStatusCopy =
    backendStatus === "connected" && backendHealth
      ? `Live backend connected · ${backendHealth.configured_slots}/${backendHealth.total_slots} slots`
      : backendStatus === "degraded"
      ? "Backend degraded · DB unavailable"
      : backendStatus === "unreachable"
      ? "Backend unreachable"
      : "Checking backend…";

  const activeNav = nav.find((item) => item.id === page);

  return (
    <div className={`app-shell${collapsed ? " app-shell--collapsed" : ""}`}>
      <aside className={`app-sidebar${mobileOpen ? " app-sidebar--open" : ""}`}>
        <div className="sidebar-brand-row">
          <button
            className="brand-link"
            type="button"
            onClick={() => navigate("overview")}
            title="Go to Overview"
          >
            <svg className="brand-mark" viewBox="0 0 40 40" aria-hidden="true">
              <path d="M8 11h10l5 8h9M8 29h10l5-8h9" />
              <circle cx="8" cy="11" r="3" />
              <circle cx="8" cy="29" r="3" />
              <circle cx="32" cy="19" r="3" />
            </svg>
            <span className="brand-lockup__text">
              <strong className="brand-name">
                Neuro<span>Route</span>
              </strong>
              <small className="brand-caption">Inference Control Plane</small>
            </span>
          </button>

          <button
            className="btn-icon sidebar-collapse-button"
            type="button"
            title={collapsed ? "Expand navigation" : "Collapse navigation"}
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <PanelLeftOpen aria-hidden="true" /> : <PanelLeftClose aria-hidden="true" />}
          </button>

          <button
            className="btn-icon sidebar-mobile-close"
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
          >
            <X aria-hidden="true" />
          </button>
        </div>

        <div className="sidebar-tagline">Smarter routing. Less computation.</div>

        <nav className="sidebar-nav" aria-label="Main navigation">
          {(["WORKSPACE", "ORCHESTRATION", "OBSERVABILITY"] as const).map((group) => (
            <div className="sidebar-nav__group" key={group}>
              {collapsed ? <div className="sidebar-nav__rule" /> : <div className="sidebar-nav__label">{group}</div>}
              {nav
                .filter((item) => item.group === group)
                .map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      aria-label={item.label}
                      className={`sidebar-link${page === item.id ? " is-active" : ""}`}
                      onClick={() => navigate(item.id)}
                      title={collapsed ? item.label : undefined}
                    >
                      <Icon aria-hidden="true" />
                      <span className="sidebar-link__text">{item.label}</span>
                    </button>
                  );
                })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer" title={backendError ?? undefined}>
          <div className="sidebar-status">
            <span className={statusDotClass} />
            <span className="sidebar-status__text">
              <strong>{backendHealth?.service ?? "NeuroRoute AI"}</strong>
              <small>{sidebarStatusCopy}</small>
            </span>
          </div>
        </div>
      </aside>

      {mobileOpen ? (
        <button
          className="mobile-scrim"
          type="button"
          aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}
        />
      ) : null}

      <div className="app-main">
        <header className="topbar">
          <div className="topbar__left">
            <button
              className="btn-icon mobile-menu-btn"
              type="button"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
            >
              <Menu aria-hidden="true" />
            </button>
            <div className="topbar-breadcrumb">
              <strong>NeuroRoute AI</strong>
              <span>/</span>
              <span className="topbar-breadcrumb__current">{activeNav?.label}</span>
            </div>
          </div>

          <div className="topbar__right">
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => setGuideOpen(true)}
            >
              <HelpCircle aria-hidden="true" />
              <span>Quick start</span>
            </button>
            <button
              className="btn-icon"
              type="button"
              aria-label="Toggle theme"
              title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              onClick={() => setTheme((value) => (value === "dark" ? "light" : "dark"))}
            >
              {theme === "dark" ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
            </button>
          </div>
        </header>

        <main className="app-content">
          {page === "overview" ? (
            <OverviewPage
              onHealthUpdate={handleHealthUpdate}
              onNavigatePlayground={() => navigate("playground")}
              onNavigateBenchmarks={() => navigate("benchmarks")}
              onInspectRun={inspectWorkflowRun}
              onOpenGuide={() => setGuideOpen(true)}
            />
          ) : page === "playground" ? (
            <PlaygroundPage
              backendStatus={backendStatus}
              draftQuery={draftQuery}
              draftNonce={draftNonce}
              onOpenWorkflow={inspectWorkflowRun}
              onOpenGuide={() => setGuideOpen(true)}
            />
          ) : page === "workflow" ? (
            <WorkflowPage initialRunId={selectedWorkflowRunId} />
          ) : page === "models" ? (
            <ModelsPage />
          ) : page === "benchmarks" ? (
            <BenchmarksPage />
          ) : page === "history" ? (
            <HistoryPage onInspectRun={inspectWorkflowRun} />
          ) : (
            <ArchitecturePage />
          )}
        </main>
      </div>

      <QuickStartModal
        open={guideOpen}
        onClose={() => setGuideOpen(false)}
        onLoadSafeDemo={loadSafeArithmeticDemo}
        onSelectScenario={(targetPage, prompt) => {
          if (prompt) {
            setDraftQuery(prompt);
            setDraftNonce((value) => value + 1);
          }
          setGuideOpen(false);
          navigate(targetPage);
        }}
      />
    </div>
  );
}
