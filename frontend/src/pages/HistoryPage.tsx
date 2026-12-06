import { useEffect, useState, type ReactElement } from "react";
import { Search, Workflow } from "lucide-react";
import { fetchTelemetryRuns, isRequestAbortError, type TelemetryRunDTO } from "../lib/api";
import { InlineNotice, PageIntro, Panel, StatePill } from "../components/ui";

export function HistoryPage({
  onInspectRun,
}: {
  onInspectRun?: (runId: string) => void;
}): ReactElement {
  const [runs, setRuns] = useState<TelemetryRunDTO[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [searchText, setSearchText] = useState("");
  const [endpointFilter, setEndpointFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  useEffect(() => {
    const controller = new AbortController();
    void fetchTelemetryRuns(100, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setRuns(response.runs);
        setError(null);
      })
      .catch((err) => {
        if (!isRequestAbortError(err) && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Unable to load history.");
        }
      });
    return () => controller.abort();
  }, []);

  const endpoints = Array.from(new Set(runs.map((run) => run.endpoint))).sort();
  const statuses = Array.from(new Set(runs.map((run) => run.status))).sort();

  const filteredRuns = runs.filter((run) => {
    const q = searchText.trim().toLowerCase();
    const matchesSearch =
      !q
      || run.run_id.toLowerCase().includes(q)
      || run.request_summary.toLowerCase().includes(q);
    return (
      matchesSearch
      && (endpointFilter === "all" || run.endpoint === endpointFilter)
      && (statusFilter === "all" || run.status === statusFilter)
    );
  });

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="AUDIT LOG · PERSISTED TELEMETRY"
        title="Execution History"
        description="Search and inspect recent inference, tool, document ingestion, and complexity estimation records from SQLite."
      />

      {error ? <InlineNotice tone="warning" role="alert">{error}</InlineNotice> : null}

      <Panel
        title="Recent runs"
        subtitle={`Showing ${filteredRuns.length} of ${runs.length} persisted run(s); missing provider tokens stay Unknown rather than 0`}
      >
        {runs.length > 0 ? (
          <div className="stack-md">
            <div className="benchmark-config-grid">
              <label className="search-box">
                <Search aria-hidden="true" />
                <input
                  aria-label="Search execution history"
                  value={searchText}
                  onChange={(event) => setSearchText(event.target.value)}
                  placeholder="Filter by run ID or prompt summary"
                />
              </label>
              <select
                className="select-control"
                aria-label="Filter history by endpoint"
                value={endpointFilter}
                onChange={(event) => setEndpointFilter(event.target.value)}
              >
                <option value="all">All endpoints</option>
                {endpoints.map((endpoint) => (
                  <option key={endpoint} value={endpoint}>Endpoint: {endpoint}</option>
                ))}
              </select>
              <select
                className="select-control"
                aria-label="Filter history by status"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="all">All statuses</option>
                {statuses.map((st) => (
                  <option key={st} value={st}>Status: {st}</option>
                ))}
              </select>
            </div>

            {filteredRuns.length > 0 ? (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Run ID</th>
                      <th>Endpoint & Request</th>
                      <th>Status</th>
                      <th>Latency</th>
                      <th>Tokens</th>
                      <th>Cost status</th>
                      <th>Workflow</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredRuns.map((run) => (
                      <tr key={run.run_id}>
                        <td><code>{run.run_id.slice(0, 12)}</code></td>
                        <td style={{ maxWidth: "360px", overflowWrap: "anywhere" }}>
                          <code>{run.endpoint}</code>
                          <small>{run.request_summary || "No summary"}</small>
                        </td>
                        <td><StatePill state={run.status} /></td>
                        <td className="mono">
                          {run.total_latency_ms === null ? "Unknown" : `${Math.round(run.total_latency_ms)} ms`}
                        </td>
                        <td className="mono">
                          {run.total_tokens === null ? "Unknown" : run.total_tokens}
                        </td>
                        <td className="mono">{run.cost_status}</td>
                        <td>
                          {run.endpoint === "/api/v1/infer" && onInspectRun ? (
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => onInspectRun(run.run_id)}
                            >
                              <Workflow aria-hidden="true" />
                              Inspect DAG
                            </button>
                          ) : (
                            <span style={{ fontSize: "12px", color: "var(--text-muted)" }}>—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-state">
                <h3>No matching runs</h3>
                <p>Adjust your search text or endpoint/status filters to inspect persisted runs.</p>
              </div>
            )}
          </div>
        ) : error ? (
          <div className="empty-state">
            <h3>Execution history unavailable</h3>
            <p>{error}</p>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No execution history</h3>
            <p>Persisted records appear after running a safe arithmetic or tool request.</p>
          </div>
        )}
      </Panel>
    </div>
  );
}
