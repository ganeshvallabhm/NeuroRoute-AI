import { useEffect, useRef, useState, type CSSProperties, type ReactElement } from "react";
import { Download, Play, RefreshCw, RotateCcw, Search, Square } from "lucide-react";
import {
  cancelBenchmark,
  dryRunBenchmark,
  dryRunV2Benchmark,
  fetchBenchmarkDatasets,
  fetchBenchmarkResults,
  fetchBenchmarkSession,
  fetchBenchmarkSessions,
  fetchPhase11Evidence,
  fetchV2Dataset,
  fetchV2LivePlans,
  getBenchmarkExportUrl,
  isRequestAbortError,
  resumeBenchmark,
  runV2DeterministicBenchmark,
  startBenchmark,
  type BenchmarkConfigurationDTO,
  type BenchmarkDatasetDTO,
  type BenchmarkDryRunDTO,
  type BenchmarkPipeline,
  type BenchmarkResultDTO,
  type BenchmarkSessionDTO,
  type BenchmarkSessionStatus,
  type OptimizationPreference,
  type Phase11EvidenceBundleDTO,
  type UpgradedDatasetSummaryDTO,
  type UpgradedDryRunDTO,
  type UpgradedLiveExecutionPlansDTO,
  type UpgradedRunResponseDTO,
} from "../lib/api";
import { Phase11EvidencePanel } from "../components/Phase11EvidencePanel";
import { InlineNotice, MetricTile, PageIntro, Panel, StatePill } from "../components/ui";

const benchmarkPipelines: BenchmarkPipeline[] = [
  "fixed_lightweight",
  "fixed_advanced",
  "adaptive",
];

const benchmarkPipelineLabels: Record<BenchmarkPipeline, string> = {
  fixed_lightweight: "Fixed lightweight",
  fixed_advanced: "Fixed advanced",
  adaptive: "NeuroRoute adaptive",
};

const benchmarkTerminalStatuses = new Set<BenchmarkSessionStatus>([
  "completed",
  "cancelled",
  "failed",
  "resource_limit",
  "quota_exhausted",
]);

const benchmarkCategoryLabels: Record<string, string> = {
  arithmetic: "Arithmetic",
  factual: "Factual",
  document: "Document grounded",
  compound: "Compound reasoning",
  json: "JSON output",
  vision: "Vision",
};

const defaultBenchmarkConfiguration: BenchmarkConfigurationDTO = {
  suite: "smoke",
  dataset_version: "1.0.0",
  max_model_calls: 23,
  max_execution_seconds: 900,
  case_timeout_seconds: 90,
  max_provider_attempts: 2,
  pacing_seconds: 0,
  optimization_preference: "balanced",
};

function benchmarkOutcome(result: BenchmarkResultDTO): string {
  if (result.status === "unsupported") return "Unsupported";
  if (result.status === "partial" || result.status === "insufficient_evidence") return "Partial";
  if (result.status !== "completed") return "Failed";
  return result.grade.passed ? "Correct" : "Incorrect";
}

function benchmarkNumber(value: number | null | undefined, suffix = ""): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? "Unavailable"
    : `${new Intl.NumberFormat().format(value)}${suffix}`;
}

function elapsedLabel(milliseconds: number): string {
  if (!Number.isFinite(milliseconds) || milliseconds < 0) return "Unavailable";
  const seconds = Math.floor(milliseconds / 1000);
  const minutes = Math.floor(seconds / 60);
  return minutes ? `${minutes}m ${String(seconds % 60).padStart(2, "0")}s` : `${seconds}s`;
}

function aggregateNumber(
  rows: BenchmarkResultDTO[],
  read: (result: BenchmarkResultDTO) => number | null,
  zeroWhenNoCalls = false,
): { total: number; reported: number; unknown: number; notApplicable: number } {
  let total = 0;
  let reported = 0;
  let unknown = 0;
  let notApplicable = 0;
  for (const row of rows) {
    const value = read(row);
    if (value !== null) {
      total += value;
      reported += 1;
    } else if (zeroWhenNoCalls && row.status === "completed" && row.logical_model_calls === 0) {
      reported += 1;
    } else if (
      zeroWhenNoCalls
      && row.status === "unsupported"
      && row.logical_model_calls === 0
      && row.cost_status === "not_applicable"
    ) {
      notApplicable += 1;
    } else {
      unknown += 1;
    }
  }
  return { total, reported, unknown, notApplicable };
}

function formatReductionPct(baseline: number | null | undefined, adaptive: number | null | undefined): string | null {
  if (
    baseline === null
    || baseline === undefined
    || adaptive === null
    || adaptive === undefined
    || !Number.isFinite(baseline)
    || !Number.isFinite(adaptive)
    || baseline <= 0
    || adaptive >= baseline
  ) {
    return null;
  }
  return `${((baseline - adaptive) / baseline * 100).toFixed(1).replace(/\.0$/, "")}%`;
}

function BenchmarkBars({
  title,
  values,
  suffix = "",
}: {
  title: string;
  values: Array<{ label: string; value: number | null; detail: string; tone?: "primary" | "info" }>;
  suffix?: string;
}): ReactElement {
  const max = Math.max(1, ...values.flatMap((item) => (item.value === null ? [] : [item.value])));
  const hasMeasurements = values.some((item) => item.value !== null);
  return (
    <Panel title={title}>
      {hasMeasurements ? (
        <div className="benchmark-bars" role="img" aria-label={`${title} using matched benchmark cases`}>
          {values.map((item) => (
            <div className="benchmark-bar-row" key={item.label}>
              <div className="benchmark-bar-row__head">
                <span style={{ fontWeight: 500, color: "var(--text-primary)" }}>{item.label}</span>
                <strong className="mono">
                  {item.value === null ? "Unavailable" : `${benchmarkNumber(item.value)}${suffix}`}
                </strong>
              </div>
              <div className="benchmark-bar-track">
                <span
                  className={`benchmark-bar-fill${item.tone ? ` benchmark-bar-fill--${item.tone}` : ""}`}
                  style={{ width: item.value === null ? "0%" : `${Math.max(2, (item.value / max) * 100)}%` } satisfies CSSProperties}
                />
              </div>
              <small>{item.detail}</small>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty-state">
          <h3>No comparable measurements</h3>
          <p>Charts remain empty until all three pipelines have recorded the same cases.</p>
        </div>
      )}
    </Panel>
  );
}

export function BenchmarksPage(): ReactElement {
  const [datasets, setDatasets] = useState<BenchmarkDatasetDTO[]>([]);
  const [sessions, setSessions] = useState<BenchmarkSessionDTO[]>([]);
  const [selectedSuite, setSelectedSuite] = useState<"smoke" | "full" | "upgraded_v2">("smoke");
  const [v2Dataset, setV2Dataset] = useState<UpgradedDatasetSummaryDTO | null>(null);
  const [v2DryRun, setV2DryRun] = useState<UpgradedDryRunDTO | null>(null);
  const [v2LivePlans, setV2LivePlans] = useState<UpgradedLiveExecutionPlansDTO | null>(null);
  const [v2DetRun, setV2DetRun] = useState<UpgradedRunResponseDTO | null>(null);
  const [v2DetRunning, setV2DetRunning] = useState(false);
  const [phase11Evidence, setPhase11Evidence] = useState<Phase11EvidenceBundleDTO | null>(null);
  const [phase11Loading, setPhase11Loading] = useState(true);
  const [configuration, setConfiguration] = useState<BenchmarkConfigurationDTO>(defaultBenchmarkConfiguration);
  const [dryRun, setDryRun] = useState<BenchmarkDryRunDTO | null>(null);
  const [dryRunSignature, setDryRunSignature] = useState<string | null>(null);
  const [selectedSessionId, setSelectedSessionId] = useState("");
  const [session, setSession] = useState<BenchmarkSessionDTO | null>(null);
  const [results, setResults] = useState<BenchmarkResultDTO[]>([]);
  const [pageError, setPageError] = useState<string | null>(null);
  const [sessionError, setSessionError] = useState<string | null>(null);
  const [sessionPollRevision, setSessionPollRevision] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [datasetLoading, setDatasetLoading] = useState(true);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [dryRunLoading, setDryRunLoading] = useState(false);
  const [starting, setStarting] = useState(false);
  const [canceling, setCanceling] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [confirmingStart, setConfirmingStart] = useState(false);
  const [startConfirmed, setStartConfirmed] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [pipelineFilter, setPipelineFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [outcomeFilter, setOutcomeFilter] = useState("all");
  const [inspectedResult, setInspectedResult] = useState<BenchmarkResultDTO | null>(null);
  const startLock = useRef(false);
  const userSelectedSuiteRef = useRef(false);

  const isV2Suite = selectedSuite === "upgraded_v2";
  const v1Suite: "smoke" | "full" = isV2Suite ? "smoke" : selectedSuite;
  const dataset = datasets.find((item) => item.suite === v1Suite);
  const requestConfiguration: BenchmarkConfigurationDTO = {
    ...configuration,
    suite: v1Suite,
    dataset_version: dataset?.version ?? configuration.dataset_version,
  };
  const requestSignature = JSON.stringify(requestConfiguration);
  const estimateIsCurrent = dryRun !== null && dryRunSignature === requestSignature;

  useEffect(() => {
    const controller = new AbortController();
    void fetchBenchmarkDatasets(controller.signal)
      .then((value) => {
        setDatasets(value);
        if (!value.some((item) => item.suite === selectedSuite) && value[0]) {
          setSelectedSuite(value[0].suite);
        }
        setDatasetLoading(false);
      })
      .catch((error: unknown) => {
        if (!isRequestAbortError(error)) {
          setPageError(error instanceof Error ? error.message : "Benchmark datasets could not be loaded.");
          setDatasetLoading(false);
        }
      });

    void fetchBenchmarkSessions(100, 0, controller.signal)
      .then((value) => {
        setSessions(value.sessions);
        if (value.sessions[0]) {
          setSelectedSessionId((current) => current || value.sessions[0].session_id);
        }
      })
      .catch((error: unknown) => {
        if (!isRequestAbortError(error)) {
          setPageError(error instanceof Error ? error.message : "Previous sessions could not be loaded.");
        }
      });

    void Promise.all([
      fetchV2Dataset(controller.signal).then(setV2Dataset).catch(() => undefined),
      fetchV2LivePlans(controller.signal).then(setV2LivePlans).catch(() => undefined),
      fetchPhase11Evidence(controller.signal)
        .then(setPhase11Evidence)
        .catch(() => undefined)
        .finally(() => setPhase11Loading(false)),
    ]);

    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedSessionId) {
      setSession(null);
      setResults([]);
      setSessionLoading(false);
      return;
    }
    let disposed = false;
    let timer: number | undefined;
    let failureCount = 0;
    let firstLoad = true;
    const controller = new AbortController();
    setSessionLoading(true);
    setSessionError(null);

    const refresh = async () => {
      let shouldContinue = true;
      try {
        const latest = await fetchBenchmarkSession(selectedSessionId, controller.signal);
        if (disposed) return;
        setSession(latest);
        shouldContinue = !benchmarkTerminalStatuses.has(latest.status);
        if (firstLoad) {
          if (!userSelectedSuiteRef.current) {
            setSelectedSuite(latest.suite);
          }
          const stored = latest.configuration;
          const preference = stored.optimization_preference;
          setConfiguration({
            suite: latest.suite,
            dataset_version: latest.dataset_version,
            max_model_calls:
              typeof stored.max_model_calls === "number"
                ? stored.max_model_calls
                : defaultBenchmarkConfiguration.max_model_calls,
            max_execution_seconds:
              typeof stored.max_execution_seconds === "number"
                ? stored.max_execution_seconds
                : defaultBenchmarkConfiguration.max_execution_seconds,
            case_timeout_seconds:
              typeof stored.case_timeout_seconds === "number"
                ? stored.case_timeout_seconds
                : defaultBenchmarkConfiguration.case_timeout_seconds,
            max_provider_attempts:
              typeof stored.max_provider_attempts === "number"
                ? stored.max_provider_attempts
                : defaultBenchmarkConfiguration.max_provider_attempts,
            pacing_seconds:
              typeof stored.pacing_seconds === "number"
                ? stored.pacing_seconds
                : defaultBenchmarkConfiguration.pacing_seconds,
            optimization_preference:
              preference === "speed" || preference === "cost_efficiency" || preference === "reliability"
                ? preference
                : "balanced",
          });
          setDryRun(null);
          setDryRunSignature(null);
        }
        const latestResults = await fetchBenchmarkResults(selectedSessionId, controller.signal);
        if (disposed) return;
        setResults(latestResults);
        setSessionError(null);
        failureCount = 0;
      } catch (error) {
        if (!isRequestAbortError(error) && !disposed) {
          setSessionError(error instanceof Error ? error.message : "Session refresh failed.");
        }
        failureCount += 1;
        if (failureCount >= 5) {
          shouldContinue = false;
          if (!disposed) {
            setSessionError(
              (current) =>
                current ??
                "Automatic refresh paused after repeated errors. Select the session again or refresh to retry.",
            );
          }
        }
      } finally {
        firstLoad = false;
        if (!disposed) setSessionLoading(false);
        if (!disposed && shouldContinue) {
          const delay = Math.min(8000, 1800 * 2 ** Math.min(failureCount, 2));
          timer = window.setTimeout(() => void refresh(), delay);
        }
      }
    };

    void refresh();
    return () => {
      disposed = true;
      if (timer !== undefined) window.clearTimeout(timer);
      controller.abort();
    };
  }, [selectedSessionId, sessionPollRevision]);

  const updateConfiguration = (patch: Partial<BenchmarkConfigurationDTO>) => {
    setConfiguration((current) => ({ ...current, ...patch }));
    setDryRun(null);
    setDryRunSignature(null);
    setV2DryRun(null);
    setConfirmingStart(false);
    setStartConfirmed(false);
  };

  const runDryRun = async () => {
    setDryRunLoading(true);
    setPageError(null);
    try {
      if (isV2Suite) {
        const v2Estimate = await dryRunV2Benchmark(configuration.optimization_preference);
        setV2DryRun(v2Estimate);
        setNotice("V2 dry run complete. No provider requests were made.");
      } else {
        const estimate = await dryRunBenchmark(requestConfiguration);
        setDryRun(estimate);
        setDryRunSignature(requestSignature);
        setNotice("Dry run complete. No provider requests were made.");
      }
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Dry run failed.");
      setDryRun(null);
      setDryRunSignature(null);
      setV2DryRun(null);
    } finally {
      setDryRunLoading(false);
    }
  };

  const runDeterministicV2 = async () => {
    setV2DetRunning(true);
    setPageError(null);
    setNotice(null);
    try {
      const result = await runV2DeterministicBenchmark(configuration.optimization_preference);
      setV2DetRun(result);
      setNotice("Deterministic V2 subset completed with 0 external model calls.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Deterministic V2 run failed.");
    } finally {
      setV2DetRunning(false);
    }
  };

  const startRealBenchmark = async () => {
    if (startLock.current || starting || !startConfirmed || !estimateIsCurrent) return;
    startLock.current = true;
    setStarting(true);
    setPageError(null);
    setNotice(null);
    try {
      const created = await startBenchmark(requestConfiguration);
      setSessions((current) => [created, ...current.filter((item) => item.session_id !== created.session_id)]);
      setSession(created);
      setResults([]);
      setSelectedSessionId(created.session_id);
      setConfirmingStart(false);
      setStartConfirmed(false);
      setNotice("Benchmark started. This confirmed action may send real provider requests.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Benchmark could not be started.");
    } finally {
      startLock.current = false;
      setStarting(false);
    }
  };

  const cancelCurrentBenchmark = async () => {
    if (!session || canceling) return;
    setCanceling(true);
    setPageError(null);
    try {
      const updated = await cancelBenchmark(session.session_id);
      setSession(updated);
      setNotice("Cancellation requested. The bounded in-flight case will finish before the runner stops.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Cancellation request failed.");
    } finally {
      setCanceling(false);
    }
  };

  const resumeCurrentBenchmark = async () => {
    if (!session || resuming) return;
    setResuming(true);
    setPageError(null);
    try {
      const updated = await resumeBenchmark(session.session_id, {
        max_model_calls: configuration.max_model_calls,
        max_execution_seconds: configuration.max_execution_seconds,
      });
      setSession(updated);
      setNotice("Resume requested. Previously persisted case/pipeline pairs will not be rerun.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Benchmark could not be resumed.");
    } finally {
      setResuming(false);
    }
  };

  const refreshSessions = async () => {
    try {
      const latest = await fetchBenchmarkSessions(100, 0);
      setSessions(latest.sessions);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Previous sessions could not be refreshed.");
    }
  };

  const actualCalls = aggregateNumber(results, (row) => row.logical_model_calls);
  const actualAttempts = aggregateNumber(results, (row) => row.http_attempts, true);
  const reservedCalls = results.reduce((sum, row) => sum + row.budget_model_calls_reserved, 0);
  const seenCaseIds = Array.from(new Set(results.map((row) => row.case_id)));
  const allRecordedCaseIds = seenCaseIds.filter((caseId) =>
    benchmarkPipelines.every((pipeline) => results.some((row) => row.case_id === caseId && row.pipeline === pipeline)),
  );
  const unsupportedModalityCaseIds = allRecordedCaseIds.filter((caseId) =>
    results.some((row) => row.case_id === caseId && row.status === "unsupported"),
  );
  const matchedCaseIds = allRecordedCaseIds.filter((caseId) => !unsupportedModalityCaseIds.includes(caseId));
  const unmatchedCount = seenCaseIds.length - allRecordedCaseIds.length;
  const matchedRows = results.filter((row) => matchedCaseIds.includes(row.case_id));
  const unsupportedModalityRows = results.filter((row) => unsupportedModalityCaseIds.includes(row.case_id));
  const commonCount = matchedCaseIds.length;
  const failedPairCount = results.filter((row) => row.status === "failed" || row.status === "budget_exhausted").length;
  const completedPairCount = results.filter((row) => row.status === "completed").length;
  const unsupportedPairCount = results.filter((row) => row.status === "unsupported").length;
  const hasUnreachableProviderError = results.some((row) => row.error_category === "unreachable");
  const matchedCategories = Array.from(new Set(matchedRows.map((row) => row.category))).sort((a, b) => a.localeCompare(b));

  const filteredResults = results.filter((row) => {
    const query = searchText.trim().toLowerCase();
    const matchesText =
      !query
      || row.case_id.toLowerCase().includes(query)
      || (row.answer ?? "").toLowerCase().includes(query)
      || (row.error_message ?? "").toLowerCase().includes(query);
    return (
      matchesText
      && (pipelineFilter === "all" || row.pipeline === pipelineFilter)
      && (categoryFilter === "all" || row.category === categoryFilter)
      && (outcomeFilter === "all" || benchmarkOutcome(row).toLowerCase() === outcomeFilter)
    );
  });

  const metricRows = benchmarkPipelines.map((pipeline) => {
    const rows = matchedRows.filter((row) => row.pipeline === pipeline);
    const passed = rows.filter((row) => row.grade.passed).length;
    const completed = rows.filter((row) => row.status === "completed").length;
    const latencies = rows
      .filter((row) => row.status === "completed" && row.latency_ms !== null)
      .map((row) => row.latency_ms as number)
      .sort((a, b) => a - b);
    const p95Index = Math.max(0, Math.ceil(0.95 * latencies.length) - 1);
    const tokenInputs = aggregateNumber(rows, (row) => row.input_tokens, true);
    const tokenOutputs = aggregateNumber(rows, (row) => row.output_tokens, true);
    const tokenThinking = aggregateNumber(rows, (row) => row.thinking_tokens, true);
    const tokenTotal = aggregateNumber(rows, (row) => row.provider_total_tokens, true);
    const calls = aggregateNumber(rows, (row) => row.logical_model_calls);
    const attempts = aggregateNumber(rows, (row) => row.http_attempts, true);
    const escalations = aggregateNumber(rows, (row) => row.escalations, true);
    const modelCallTotal = rows.length > 0 && calls.unknown === 0 ? calls.total : null;
    const allCallsKnown = calls.unknown === 0;
    const pricedCalls = rows.reduce((sum, row) => {
      const callCount = row.logical_model_calls ?? 0;
      if (
        callCount <= 0
        || row.status !== "completed"
        || row.cost_status === "unknown"
        || row.cost_status === "not_applicable"
      ) {
        return sum;
      }
      return row.actual_billed_cost_usd !== null || row.estimated_equivalent_cost_usd !== null
        ? sum + callCount
        : sum;
    }, 0);
    const costCoverage = allCallsKnown && modelCallTotal !== null && modelCallTotal > 0 ? pricedCalls / modelCallTotal : null;
    const costStatuses = Array.from(
      new Set(
        rows.map((row) => (row.cost_status === "free_tier" ? "free_tier (configured assumption)" : row.cost_status)),
      ),
    );
    const showSum = (value: { total: number; reported: number; unknown: number; notApplicable: number }) =>
      !rows.length
        ? "Unavailable"
        : value.unknown
        ? `${value.reported ? `${benchmarkNumber(value.total)} known` : "Unavailable"} · ${value.reported}/${rows.length} reported`
        : value.reported === 0 && value.notApplicable > 0
        ? "Not applicable"
        : value.notApplicable > 0
        ? `${benchmarkNumber(value.total)} · ${value.notApplicable} not applicable`
        : benchmarkNumber(value.total);
    const medianVal = latencies.length
      ? latencies.length % 2
        ? latencies[(latencies.length - 1) / 2]
        : (latencies[latencies.length / 2 - 1] + latencies[latencies.length / 2]) / 2
      : null;

    return {
      pipeline,
      rows,
      accuracy: commonCount ? `${passed}/${commonCount} · ${Math.round((passed / commonCount) * 100)}%` : "—",
      completion: commonCount ? `${completed}/${commonCount} · ${Math.round((completed / commonCount) * 100)}%` : "—",
      median: medianVal !== null ? benchmarkNumber(Number(medianVal.toFixed(2)), " ms") : "Unavailable",
      p95: latencies.length ? benchmarkNumber(latencies[p95Index], " ms") : "Unavailable",
      latencyCoverage: `${latencies.length}/${rows.length} completed`,
      calls: !rows.length
        ? "Unavailable"
        : allCallsKnown
        ? benchmarkNumber(calls.total)
        : `${benchmarkNumber(calls.total)} known · ${calls.unknown} unknown`,
      attempts: !rows.length
        ? "Unavailable"
        : attempts.unknown
        ? `${benchmarkNumber(attempts.total)} known · ${attempts.unknown} unknown`
        : benchmarkNumber(attempts.total),
      inputTokens: showSum(tokenInputs),
      outputTokens: showSum(tokenOutputs),
      thinkingTokens: showSum(tokenThinking),
      totalTokens: showSum(tokenTotal),
      escalations: !rows.length
        ? "Unavailable"
        : escalations.unknown
        ? `${benchmarkNumber(escalations.total)} known · ${escalations.unknown} unknown`
        : benchmarkNumber(escalations.total),
      costCoverage: costCoverage === null ? "Unavailable" : `${Math.round(costCoverage * 100)}% · ${pricedCalls}/${modelCallTotal} calls`,
      costStatuses: costStatuses.length ? costStatuses.join(", ") : "Unavailable",
      accuracyValue: commonCount ? (passed / commonCount) * 100 : null,
      medianValue: medianVal,
      p95Value: latencies.length ? latencies[p95Index] : null,
      callsValue: modelCallTotal,
      tokenValue: rows.length > 0 && tokenTotal.unknown === 0 && tokenTotal.reported > 0 ? tokenTotal.total : null,
      tokenReportedCount: tokenTotal.reported,
      passed,
      completed,
    };
  });

  const overallRows = benchmarkPipelines.map((pipeline) => {
    const pRows = results.filter((row) => allRecordedCaseIds.includes(row.case_id) && row.pipeline === pipeline);
    const totalCases = allRecordedCaseIds.length;
    return {
      pipeline,
      totalCases,
      passed: pRows.filter((row) => row.grade.passed).length,
      completed: pRows.filter((row) => row.status === "completed").length,
      unsupported: pRows.filter((row) => row.status === "unsupported").length,
    };
  });

  const lightMetrics = metricRows.find((row) => row.pipeline === "fixed_lightweight");
  const advMetrics = metricRows.find((row) => row.pipeline === "fixed_advanced");
  const adaptiveMetrics = metricRows.find((row) => row.pipeline === "adaptive");

  const callsSavedVsLight = formatReductionPct(lightMetrics?.callsValue, adaptiveMetrics?.callsValue);
  const tokensSavedVsLight = formatReductionPct(lightMetrics?.tokenValue, adaptiveMetrics?.tokenValue);
  const tokensSavedVsAdv = formatReductionPct(advMetrics?.tokenValue, adaptiveMetrics?.tokenValue);
  const latencySavedVsLight = formatReductionPct(lightMetrics?.medianValue, adaptiveMetrics?.medianValue);
  const latencySavedVsAdv = formatReductionPct(advMetrics?.medianValue, adaptiveMetrics?.medianValue);
  const matchedLabelScope =
    matchedCategories.length === 1 && matchedCategories[0] === "arithmetic"
      ? `${commonCount} matched arithmetic case${commonCount === 1 ? "" : "s"}`
      : `${commonCount} matched supported case${commonCount === 1 ? "" : "s"}`;

  const tradeoffSummaryParts: string[] = [];
  if (adaptiveMetrics && commonCount > 0) {
    if (
      adaptiveMetrics.medianValue !== null
      && ((lightMetrics?.medianValue !== null && lightMetrics?.medianValue !== undefined && adaptiveMetrics.medianValue > lightMetrics.medianValue)
        || (advMetrics?.medianValue !== null && advMetrics?.medianValue !== undefined && adaptiveMetrics.medianValue > advMetrics.medianValue))
    ) {
      tradeoffSummaryParts.push(
        `Matched-case median latency for NeuroRoute adaptive (${benchmarkNumber(Number(adaptiveMetrics.medianValue.toFixed(2)), " ms")}) was slower than fixed baselines (${benchmarkNumber(lightMetrics?.medianValue ? Number(lightMetrics.medianValue.toFixed(2)) : null, " ms")} lightweight, ${benchmarkNumber(advMetrics?.medianValue ? Number(advMetrics.medianValue.toFixed(2)) : null, " ms")} advanced).`,
      );
    }
    if (
      adaptiveMetrics.tokenValue !== null
      && ((lightMetrics?.tokenValue !== null && lightMetrics?.tokenValue !== undefined && adaptiveMetrics.tokenValue > lightMetrics.tokenValue)
        || (advMetrics?.tokenValue !== null && advMetrics?.tokenValue !== undefined && adaptiveMetrics.tokenValue > advMetrics.tokenValue))
    ) {
      tradeoffSummaryParts.push(
        `Adaptive consumed ${benchmarkNumber(adaptiveMetrics.tokenValue)} matched tokens across ${adaptiveMetrics.calls} logical calls due to verification/escalation steps.`,
      );
    }
  }

  const isActive = session !== null && (session.status === "queued" || session.status === "running");
  const resumeDisallowed =
    session?.status === "quota_exhausted"
    || (session?.status === "failed" && /429|quota/i.test(session.error_message ?? ""));
  const canResume =
    session !== null
    && ["cancelled", "resource_limit", "failed"].includes(session.status)
    && !resumeDisallowed;
  const remainingPairs = session ? Math.max(0, session.progress_total - session.progress_completed) : 0;
  const progressPercent = session && session.progress_total ? Math.min(100, (session.progress_completed / session.progress_total) * 100) : 0;
  const outcomeOptions = ["Correct", "Incorrect", "Partial", "Unsupported", "Failed"];

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="BENCHMARK SUITE · MATCHED-COHORT EVALUATION"
        title="Benchmark Lab"
        description="Compare fixed model baselines against NeuroRoute using versioned offline-graded cases and persisted SQLite evidence."
        action={<span className="badge-tag badge-tag--amber">NO AUTO-RUN</span>}
      />

      {pageError ? <InlineNotice tone="warning" role="alert">{pageError}</InlineNotice> : null}
      {notice ? <InlineNotice tone="success">{notice}</InlineNotice> : null}

      <div className="metric-grid metric-grid--3">
        <Panel title="1. Fixed lightweight" subtitle="Single direct model call (text only)">
          <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
            Routes every text case directly to the lightweight slot with full context text. Cannot invoke local tools, verifiers, or vision inputs.
          </p>
        </Panel>
        <Panel title="2. Fixed advanced" subtitle="Single reasoning model call (text only)">
          <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
            Routes every text case directly to the advanced reasoning slot. Strong accuracy, but higher latency and hidden thinking-token usage.
          </p>
        </Panel>
        <Panel title="3. NeuroRoute adaptive" subtitle="Dynamic DAG orchestration + verification">
          <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
            Routes symbolic math locally (0 calls), uses TF-IDF retrieval for documents, validates JSON, supports vision, and escalates cleanly within budget.
          </p>
        </Panel>
      </div>

      <Panel
        title="Dataset & resource configuration"
        subtitle="Dry run estimates demand locally without contacting external providers; live start requires explicit confirmation."
      >
        <div className="benchmark-config-grid">
          <label className="form-field">
            <span className="form-field__label">Evaluation dataset</span>
            <select
              className="select-control"
              aria-label="Evaluation dataset"
              value={selectedSuite}
              onChange={(event) => {
                const suite = event.target.value as "smoke" | "full" | "upgraded_v2";
                userSelectedSuiteRef.current = true;
                setSelectedSuite(suite);
                if (suite === "upgraded_v2") {
                  setDryRun(null);
                  setDryRunSignature(null);
                  setConfirmingStart(false);
                  setStartConfirmed(false);
                } else {
                  updateConfiguration({
                    suite,
                    dataset_version: datasets.find((item) => item.suite === suite)?.version ?? "1.0.0",
                  });
                }
              }}
            >
              {datasets.map((item) => (
                <option value={item.suite} key={item.dataset_id}>
                  {item.suite === "smoke" ? "Smoke · 6 cases" : "Full · 20 cases"} · v{item.version}
                </option>
              ))}
              {!datasets.length ? <option value="smoke">{datasetLoading ? "Loading datasets…" : "Smoke · 6 cases"}</option> : null}
              <option value="upgraded_v2">
                {v2Dataset
                  ? `Upgraded V2 · ${v2Dataset.case_count} cases · 11 categories · v${v2Dataset.version}`
                  : "Upgraded V2 · 22 cases · 11 categories"}
              </option>
            </select>
          </label>

          <label className="form-field">
            <span className="form-field__label">Maximum logical model calls</span>
            <input
              className="text-input"
              aria-label="Maximum logical model calls"
              type="number"
              min={1}
              max={500}
              value={configuration.max_model_calls}
              onChange={(event) => updateConfiguration({ max_model_calls: Math.min(500, Math.max(1, Number(event.target.value))) })}
            />
          </label>

          <label className="form-field">
            <span className="form-field__label">Maximum execution duration (s)</span>
            <input
              className="text-input"
              aria-label="Maximum execution duration"
              type="number"
              min={1}
              max={3600}
              value={configuration.max_execution_seconds}
              onChange={(event) => updateConfiguration({ max_execution_seconds: Math.min(3600, Math.max(1, Number(event.target.value))) })}
            />
          </label>

          <label className="form-field">
            <span className="form-field__label">HTTP attempts per model call</span>
            <input
              className="text-input"
              aria-label="HTTP attempts per model call"
              type="number"
              min={1}
              max={4}
              value={configuration.max_provider_attempts}
              onChange={(event) => updateConfiguration({ max_provider_attempts: Math.min(4, Math.max(1, Number(event.target.value))) })}
            />
          </label>

          <label className="form-field">
            <span className="form-field__label">Case timeout (seconds)</span>
            <input
              className="text-input"
              aria-label="Case timeout seconds"
              type="number"
              min={2}
              max={120}
              value={configuration.case_timeout_seconds}
              onChange={(event) => updateConfiguration({ case_timeout_seconds: Math.min(120, Math.max(2, Number(event.target.value))) })}
            />
          </label>

          <label className="form-field">
            <span className="form-field__label">Pacing between pairs (seconds)</span>
            <input
              className="text-input"
              aria-label="Pacing between pairs"
              type="number"
              min={0}
              max={60}
              step={0.5}
              value={configuration.pacing_seconds}
              onChange={(event) => updateConfiguration({ pacing_seconds: Math.min(60, Math.max(0, Number(event.target.value))) })}
            />
          </label>

          <label className="form-field">
            <span className="form-field__label">Adaptive routing preference</span>
            <select
              className="select-control"
              aria-label="Adaptive routing preference"
              value={configuration.optimization_preference}
              onChange={(event) => updateConfiguration({ optimization_preference: event.target.value as OptimizationPreference })}
            >
              <option value="balanced">Balanced</option>
              <option value="speed">Speed</option>
              <option value="cost_efficiency">Cost efficiency</option>
              <option value="reliability">Reliability</option>
            </select>
          </label>

          <div style={{ display: "flex", alignItems: "flex-end", gap: "10px", gridColumn: "span 2", flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void runDryRun()}
              disabled={dryRunLoading || (isV2Suite ? !v2Dataset : datasetLoading || !dataset)}
            >
              {dryRunLoading ? <span className="button-spinner" /> : <RefreshCw aria-hidden="true" />}
              {dryRunLoading ? "Estimating…" : "Run dry run"}
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={isV2Suite || !estimateIsCurrent || starting || isActive}
              onClick={() => {
                setConfirmingStart(true);
                setStartConfirmed(false);
              }}
            >
              <Play aria-hidden="true" />
              Review benchmark start
            </button>
          </div>
        </div>

        {isV2Suite && v2Dataset ? (
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px", marginTop: "16px", paddingTop: "14px", borderTop: "1px solid var(--border-subtle)" }}>
            <span className="eyebrow">{v2Dataset.dataset_id} · {v2Dataset.case_count} cases</span>
            {Object.entries(v2Dataset.evaluation_mode_counts ?? {}).map(([mode, count]) => (
              <span className="badge-tag badge-tag--teal" key={mode}>
                {mode}: <strong>{count}</strong>
              </span>
            ))}
            {Object.entries(v2Dataset.category_counts ?? {}).map(([category, count]) => (
              <span className="badge-tag" key={category}>
                {category}: <strong>{count}</strong>
              </span>
            ))}
          </div>
        ) : dataset ? (
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px", marginTop: "16px", paddingTop: "14px", borderTop: "1px solid var(--border-subtle)" }}>
            <span className="eyebrow">{dataset.dataset_id} · {dataset.case_count} cases</span>
            {Object.entries(dataset.category_counts).map(([category, count]) => (
              <span className="badge-tag" key={category}>
                {benchmarkCategoryLabels[category] ?? category}: <strong>{count}</strong>
              </span>
            ))}
          </div>
        ) : (
          <div className="empty-state" style={{ marginTop: "16px" }}>
            <h3>{datasetLoading ? "Loading benchmark datasets" : "Dataset metadata unavailable"}</h3>
            <p>{datasetLoading ? "Requesting versioned suite metadata once on load." : "Check the backend connection and refresh."}</p>
          </div>
        )}

        {isV2Suite && v2DryRun ? (
          <div className="stack-md" style={{ marginTop: "16px" }} aria-label="V2 dry-run estimate">
            <div className="metric-grid metric-grid--3">
              <MetricTile label="Estimated total V2 calls" value={benchmarkNumber(v2DryRun.estimated_total_model_calls)} detail="Planning estimate only (0 calls made)" tone="teal" />
              <MetricTile label="Adaptive calls saved vs advanced" value={benchmarkNumber(v2DryRun.estimated_adaptive_calls_saved_vs_fixed_advanced)} detail={`${v2DryRun.estimated_text_subset_calls_saved_vs_fixed_advanced} saved on text subset`} tone="indigo" />
              <MetricTile label="Execution pairs" value={benchmarkNumber(v2DryRun.execution_pairs)} detail={`${v2DryRun.case_count} cases × 3 pipelines`} />
            </div>
            <InlineNotice tone="info">
              <strong>No live auto-run:</strong> To run V2 deterministically (0 calls) or inspect quota-capped live plans Plan A/B/C, use the Phase 11 V2 controls below.
            </InlineNotice>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Pipeline</th>
                    <th>Provider / model</th>
                    <th>Zero-call deterministic</th>
                    <th>Estimated calls</th>
                    <th>Unsupported cases</th>
                  </tr>
                </thead>
                <tbody>
                  {v2DryRun.pipelines.map((item) => (
                    <tr key={item.pipeline}>
                      <td>{benchmarkPipelineLabels[item.pipeline]}</td>
                      <td>{item.model_provider && item.model_id ? `${item.model_provider} · ${item.model_id}` : "Multiple adaptive slots"}</td>
                      <td className="mono">{item.deterministic_zero_call_cases}</td>
                      <td className="mono">{item.estimated_model_calls}</td>
                      <td>{item.unsupported_cases.length ? item.unsupported_cases.join(", ") : "None"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)" }}>{v2DryRun.methodology_note}</p>
          </div>
        ) : dryRun && !isV2Suite ? (
          <div className="stack-md" style={{ marginTop: "16px" }} aria-label="Dry-run estimate">
            <div className="metric-grid metric-grid--3">
              <MetricTile label="Estimated logical calls" value={benchmarkNumber(dryRun.estimated_model_calls)} detail="Planning estimate only" tone="teal" />
              <MetricTile label="Maximum permitted calls" value={benchmarkNumber(dryRun.maximum_permitted_model_calls)} detail="Enforced session cap" tone="indigo" />
              <MetricTile label="Execution pairs" value={benchmarkNumber(dryRun.execution_pairs)} detail={`${dryRun.case_count} cases × 3 pipelines`} />
            </div>
            {!dryRun.no_provider_requests_made ? (
              <InlineNotice tone="warning" role="alert">
                The backend did not confirm a provider-free dry run. Starting is disabled.
              </InlineNotice>
            ) : null}
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Pipeline</th>
                    <th>Provider / model</th>
                    <th>Configured</th>
                    <th>Estimated calls</th>
                    <th>Unsupported cases</th>
                  </tr>
                </thead>
                <tbody>
                  {dryRun.pipelines.map((item) => (
                    <tr key={item.pipeline}>
                      <td>{benchmarkPipelineLabels[item.pipeline]}</td>
                      <td>{item.model_provider && item.model_id ? `${item.model_provider} · ${item.model_id}` : "Multiple adaptive slots"}</td>
                      <td>{item.model_configured === null ? "Per-slot configuration" : item.model_configured ? "Yes" : "No"}</td>
                      <td className="mono">{item.estimated_model_calls}</td>
                      <td>{item.unsupported_cases.length ? item.unsupported_cases.join(", ") : "None"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)" }}>{dryRun.estimate_methodology}</p>
          </div>
        ) : (
          <div className="empty-state" style={{ marginTop: "16px" }}>
            <h3>No dry-run estimate yet</h3>
            <p>Click <strong>Run dry run</strong> to inspect planned calls and unsupported modalities with zero provider requests.</p>
          </div>
        )}

        {confirmingStart ? (
          <div
            role="group"
            aria-label="Confirm real benchmark"
            style={{
              marginTop: "16px",
              padding: "16px",
              borderRadius: "6px",
              border: "1px solid var(--status-warning)",
              background: "color-mix(in srgb, var(--status-warning) 10%, var(--bg-surface))",
              display: "flex",
              flexDirection: "column",
              gap: "12px",
            }}
          >
            <div>
              <strong style={{ color: "var(--status-warning)" }}>Real provider requests may be sent.</strong>
              <p style={{ margin: "4px 0 0", fontSize: "13px", color: "var(--text-secondary)" }}>
                This starts a live benchmark against configured model providers and may consume quota or incur cost.
                Estimated calls: {dryRun?.estimated_model_calls ?? "Unavailable"}; maximum permitted:{" "}
                {dryRun?.maximum_permitted_model_calls ?? "Unavailable"}.
              </p>
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "14px" }}>
              <input
                type="checkbox"
                checked={startConfirmed}
                onChange={(event) => setStartConfirmed(event.target.checked)}
              />
              I understand this action can send real model requests.
            </label>
            <div style={{ display: "flex", gap: "10px", justifyContent: "flex-end", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setConfirmingStart(false);
                  setStartConfirmed(false);
                }}
              >
                Back
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={!startConfirmed || !estimateIsCurrent || !dryRun?.no_provider_requests_made || starting}
                onClick={() => void startRealBenchmark()}
              >
                {starting ? <span className="button-spinner" /> : <Play aria-hidden="true" />}
                {starting ? "Starting…" : "Start real benchmark"}
              </button>
            </div>
          </div>
        ) : null}
      </Panel>

      <Panel
        title="Previous benchmark sessions"
        subtitle={`${sessions.length} persisted session${sessions.length === 1 ? "" : "s"} in isolated benchmark storage`}
        action={(
          <button
            type="button"
            className="btn-icon"
            aria-label="Refresh previous sessions"
            onClick={() => void refreshSessions()}
          >
            <RefreshCw aria-hidden="true" />
          </button>
        )}
      >
        <label className="form-field" style={{ maxWidth: "580px", marginBottom: "16px" }}>
          <span className="form-field__label">Select a persisted session</span>
          <select
            className="select-control"
            aria-label="Previous benchmark session"
            value={selectedSessionId}
            onChange={(event) => {
              const nextId = event.target.value;
              if (nextId === selectedSessionId) return;
              setSelectedSessionId(nextId);
              setSession(null);
              setResults([]);
              setSessionError(null);
            }}
          >
            <option value="">No session selected</option>
            {sessions.map((item) => (
              <option value={item.session_id} key={item.session_id}>
                {item.suite} · {item.status} · {item.progress_completed}/{item.progress_total} · {new Date(item.created_at).toLocaleString()} · {item.session_id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>

        {sessionError ? (
          <InlineNotice tone="warning" role="alert">
            {sessionError}{" "}
            <button
              type="button"
              className="btn-secondary btn-sm"
              style={{ marginLeft: "8px" }}
              onClick={() => setSessionPollRevision((value) => value + 1)}
            >
              Retry session updates
            </button>
          </InlineNotice>
        ) : null}

        {session ? (
          <div className="stack-md">
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "12px",
                padding: "14px",
                borderRadius: "6px",
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-elevated)",
              }}
            >
              <div>
                <div className="eyebrow">SESSION ID</div>
                <code style={{ fontSize: "14px", fontWeight: 600 }}>{session.session_id}</code>
                <div style={{ fontSize: "13px", color: "var(--text-secondary)", marginTop: "2px" }}>
                  {session.dataset_id} · v{session.dataset_version} · {session.suite}
                </div>
              </div>
              <StatePill state={session.status} />
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "13px", marginBottom: "6px" }}>
                <strong>{session.progress_completed}/{session.progress_total} pairs persisted</strong>
                <span style={{ color: "var(--text-secondary)" }}>{remainingPairs} remaining</span>
              </div>
              <div
                className="utilization-item__track"
                role="progressbar"
                aria-label="Benchmark progress"
                aria-valuenow={session.progress_completed}
                aria-valuemin={0}
                aria-valuemax={session.progress_total}
              >
                <span className="utilization-item__fill" style={{ width: `${progressPercent}%` }} />
              </div>
            </div>

            <div className="metric-grid">
              <MetricTile
                label="Actual logical model calls"
                value={actualCalls.unknown ? `${actualCalls.total} + ?` : benchmarkNumber(actualCalls.total)}
                detail={`${actualCalls.reported}/${results.length} results reported`}
                tone="indigo"
              />
              <MetricTile
                label="HTTP attempts"
                value={actualAttempts.unknown ? `${actualAttempts.total} + ?` : benchmarkNumber(actualAttempts.total)}
                detail="Recorded adapter attempts"
                tone="teal"
              />
              <MetricTile
                label="Reserved call budget"
                value={`${reservedCalls}/${session.maximum_model_calls}`}
                detail="Session reservation cap"
                tone="indigo"
              />
              <MetricTile
                label="Elapsed duration"
                value={elapsedLabel(session.elapsed_execution_ms)}
                detail="Monotonic session clock"
              />
            </div>

            {session.status === "quota_exhausted" ? (
              <InlineNotice tone="warning" role="alert">
                <strong>Provider quota/rate limit reached (HTTP 429):</strong> Execution stopped safely at{" "}
                {session.progress_completed}/{session.progress_total} pairs without automatic retry or resume. Results shown below
                cover only the completed persisted pairs, not full-suite completion.
              </InlineNotice>
            ) : null}

            {session.status === "completed" && failedPairCount > 0 ? (
              <InlineNotice tone="warning" role="alert">
                Session execution finished ({completedPairCount} completed, {failedPairCount} failed, {unsupportedPairCount} unsupported).
                A completed session indicates all scheduled pairs finished, not that provider inference succeeded.
                {hasUnreachableProviderError ? " Provider connectivity/DNS failure affected external model requests." : ""}
              </InlineNotice>
            ) : null}

            {session.error_message ? <InlineNotice tone="warning" role="alert">{session.error_message}</InlineNotice> : null}

            <div style={{ display: "flex", flexWrap: "wrap", gap: "10px" }}>
              {isActive ? (
                <button
                  type="button"
                  className="btn-secondary btn-danger"
                  disabled={canceling}
                  onClick={() => void cancelCurrentBenchmark()}
                >
                  <Square aria-hidden="true" />
                  {canceling ? "Requesting…" : "Cancel at safe boundary"}
                </button>
              ) : null}
              {canResume ? (
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={resuming || configuration.max_model_calls < reservedCalls}
                  onClick={() => void resumeCurrentBenchmark()}
                >
                  <RotateCcw aria-hidden="true" />
                  {resuming ? "Resuming…" : "Resume session"}
                </button>
              ) : null}
              {results.length > 0 ? (
                <>
                  <a className="btn-secondary" href={getBenchmarkExportUrl(session.session_id, "json")} download>
                    <Download aria-hidden="true" />
                    Export JSON
                  </a>
                  <a className="btn-secondary" href={getBenchmarkExportUrl(session.session_id, "csv")} download>
                    <Download aria-hidden="true" />
                    Export CSV
                  </a>
                </>
              ) : null}
            </div>

            {results.some((item) => item.error_category || item.status === "unsupported") ? (
              <div
                style={{
                  padding: "12px 14px",
                  borderRadius: "6px",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-elevated)",
                  fontSize: "13px",
                }}
              >
                <strong style={{ display: "block", marginBottom: "8px", color: "var(--status-warning)" }}>
                  Provider & modality notices
                </strong>
                {results
                  .filter((item) => item.error_category || item.status === "unsupported")
                  .slice(0, 6)
                  .map((item) => (
                    <div key={item.result_id} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px", marginBottom: "6px" }}>
                      <StatePill state={item.status} />
                      <code>{item.case_id}</code>
                      <span>{benchmarkPipelineLabels[item.pipeline]}</span>
                      <span style={{ color: "var(--text-secondary)" }}>
                        {item.error_message ?? item.error_category ?? "Unsupported modality"}
                      </span>
                    </div>
                  ))}
              </div>
            ) : null}
          </div>
        ) : selectedSessionId ? (
          <div className="empty-state">
            <h3>{sessionLoading ? "Loading session results…" : "Session data unavailable"}</h3>
            <p>{sessionLoading ? "Fetching persisted benchmark records." : "Refresh the session list or check backend status."}</p>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No benchmark session selected</h3>
            <p>Select a persisted historical session above or run a provider-free dry run.</p>
          </div>
        )}
      </Panel>

      <Panel
        title="Three-pipeline comparison"
        subtitle={
          commonCount
            ? `Matched supported cohort: ${commonCount} case${commonCount === 1 ? "" : "s"} recorded across all three pipelines${unsupportedModalityCaseIds.length ? ` · ${unsupportedModalityCaseIds.length} unsupported-modality case reported separately` : ""}${unmatchedCount ? ` · ${unmatchedCount} unmatched case IDs excluded` : ""}.`
            : "Only cases supported and recorded across all three pipelines are compared."
        }
      >
        {commonCount ? (
          <div className="stack-md">
            {(callsSavedVsLight || tokensSavedVsLight || tokensSavedVsAdv || latencySavedVsLight || latencySavedVsAdv) ? (
              <div
                style={{
                  padding: "14px 16px",
                  borderRadius: "6px",
                  border: "1px solid color-mix(in srgb, var(--accent-primary) 40%, var(--border-subtle))",
                  background: "color-mix(in srgb, var(--accent-primary) 8%, var(--bg-elevated))",
                }}
              >
                <div className="eyebrow" style={{ marginBottom: "6px" }}>
                  DERIVED FROM {matchedLabelScope.toUpperCase()} ONLY (NEVER UNIVERSAL CLAIMS)
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", fontSize: "14px" }}>
                  {callsSavedVsLight ? (
                    <span className="badge-tag badge-tag--teal">{callsSavedVsLight} fewer model calls vs fixed baselines</span>
                  ) : null}
                  {tokensSavedVsLight ? (
                    <span className="badge-tag badge-tag--teal">{tokensSavedVsLight} fewer tokens vs lightweight</span>
                  ) : null}
                  {tokensSavedVsAdv ? (
                    <span className="badge-tag badge-tag--indigo">{tokensSavedVsAdv} fewer tokens vs advanced</span>
                  ) : null}
                  {latencySavedVsLight ? (
                    <span className="badge-tag badge-tag--teal">{latencySavedVsLight} lower median latency vs lightweight</span>
                  ) : null}
                  {latencySavedVsAdv ? (
                    <span className="badge-tag badge-tag--indigo">{latencySavedVsAdv} lower median latency vs advanced</span>
                  ) : null}
                </div>
              </div>
            ) : null}

            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Measured metric</th>
                    {metricRows.map((item) => (
                      <th key={item.pipeline}>
                        {benchmarkPipelineLabels[item.pipeline]}
                        <small>N={item.rows.length}</small>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  <tr><th>Correctness</th>{metricRows.map((item) => <td key={item.pipeline}>{item.accuracy}</td>)}</tr>
                  <tr><th>Task completion</th>{metricRows.map((item) => <td key={item.pipeline}>{item.completion}</td>)}</tr>
                  <tr><th>Completed-case median latency</th>{metricRows.map((item) => <td key={item.pipeline}>{item.median}<small>{item.latencyCoverage}</small></td>)}</tr>
                  <tr><th>Completed-case P95 latency</th>{metricRows.map((item) => <td key={item.pipeline}>{item.p95}<small>{item.latencyCoverage}</small></td>)}</tr>
                  <tr><th>Logical model calls</th>{metricRows.map((item) => <td key={item.pipeline}>{item.calls}</td>)}</tr>
                  <tr><th>Provider HTTP attempts</th>{metricRows.map((item) => <td key={item.pipeline}>{item.attempts}</td>)}</tr>
                  <tr><th>Input tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.inputTokens}</td>)}</tr>
                  <tr><th>Output tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.outputTokens}</td>)}</tr>
                  <tr><th>Thinking tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.thinkingTokens}</td>)}</tr>
                  <tr><th>Provider-reported total tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.totalTokens}</td>)}</tr>
                  <tr><th>Escalations</th>{metricRows.map((item) => <td key={item.pipeline}>{item.escalations}</td>)}</tr>
                  <tr><th>Cost status / coverage</th>{metricRows.map((item) => <td key={item.pipeline}>{item.costStatuses}<small>{item.costCoverage}</small></td>)}</tr>
                </tbody>
              </table>
            </div>

            <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)" }}>
              Accuracy and completion use the exact same matched-case denominator. Missing telemetry stays explicit; deterministic
              zero-call runs count as 0 provider tokens; no monetary savings are fabricated.
            </p>

            {tradeoffSummaryParts.length > 0 ? (
              <InlineNotice tone="warning">
                <strong>Measured trade-offs:</strong> {tradeoffSummaryParts.join(" ")}
              </InlineNotice>
            ) : null}

            {session && (session.suite === "smoke" || commonCount < 20) ? (
              <InlineNotice tone="info">
                <strong>Small-sample limitation:</strong> Matched comparison covers N={commonCount} case{commonCount === 1 ? "" : "s"}
                {session.status === "quota_exhausted"
                  ? ` (${session.progress_completed}/${session.progress_total} pairs before HTTP 429 quota exhaustion)`
                  : ""}; evaluate on a complete held-out suite before generalizing across all task types.
              </InlineNotice>
            ) : null}
          </div>
        ) : (
          <div className="empty-state">
            <h3>No matched benchmark results</h3>
            <p>Comparison tables stay empty until the same case IDs have persisted records across all three pipelines.</p>
          </div>
        )}
      </Panel>

      <div className="balanced-grid">
        <BenchmarkBars
          title="Accuracy · matched cases"
          suffix="%"
          values={metricRows.map((item) => ({
            label: benchmarkPipelineLabels[item.pipeline],
            value: item.accuracyValue,
            detail: `${item.passed}/${commonCount} correct`,
            tone: item.pipeline === "adaptive" ? "primary" : undefined,
          }))}
        />
        <BenchmarkBars
          title="Completed-case latency · median and P95"
          suffix=" ms"
          values={metricRows.flatMap((item) => [
            {
              label: `${benchmarkPipelineLabels[item.pipeline]} · median`,
              value: item.medianValue,
              detail: item.latencyCoverage,
              tone: item.pipeline === "adaptive" ? "primary" : undefined,
            },
            {
              label: `${benchmarkPipelineLabels[item.pipeline]} · P95`,
              value: item.p95Value,
              detail: item.latencyCoverage,
              tone: "info",
            },
          ])}
        />
        <BenchmarkBars
          title="Logical model calls"
          values={metricRows.map((item) => ({
            label: benchmarkPipelineLabels[item.pipeline],
            value: item.callsValue,
            detail: `${item.rows.length} matched cases`,
            tone: item.pipeline === "adaptive" ? "primary" : undefined,
          }))}
        />
        <BenchmarkBars
          title="Provider-reported total tokens"
          values={metricRows.map((item) => ({
            label: benchmarkPipelineLabels[item.pipeline],
            value: item.tokenValue,
            detail: `${item.tokenReportedCount}/${item.rows.length} cases reported`,
            tone: item.pipeline === "adaptive" ? "primary" : undefined,
          }))}
        />
      </div>

      {unsupportedModalityCaseIds.length > 0 ? (
        <Panel
          title="Adaptive-only modality coverage"
          subtitle="Vision cases unsupported by fixed text-only baselines are reported separately alongside overall suite counts"
        >
          <div className="metric-grid metric-grid--3" style={{ marginBottom: "16px" }}>
            {overallRows.map((item) => (
              <MetricTile
                key={item.pipeline}
                label={`${benchmarkPipelineLabels[item.pipeline]} (N=${item.totalCases} overall)`}
                value={`${item.passed}/${item.totalCases} correct (${item.totalCases ? Math.round((item.passed / item.totalCases) * 100) : 0}%)`}
                detail={`${item.completed}/${item.totalCases} complete · ${item.unsupported} unsupported`}
                tone={item.pipeline === "adaptive" ? "teal" : "indigo"}
              />
            ))}
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Case ID</th>
                  <th>Category</th>
                  <th>Fixed lightweight</th>
                  <th>Fixed advanced</th>
                  <th>NeuroRoute adaptive</th>
                  <th>Adaptive calls / latency</th>
                </tr>
              </thead>
              <tbody>
                {unsupportedModalityCaseIds.map((caseId) => {
                  const rows = unsupportedModalityRows.filter((row) => row.case_id === caseId);
                  const light = rows.find((row) => row.pipeline === "fixed_lightweight");
                  const adv = rows.find((row) => row.pipeline === "fixed_advanced");
                  const adapt = rows.find((row) => row.pipeline === "adaptive");
                  return (
                    <tr key={caseId}>
                      <td><code>{caseId}</code></td>
                      <td>{adapt ? (benchmarkCategoryLabels[adapt.category] ?? adapt.category) : "Vision"}</td>
                      <td><StatePill state={light ? benchmarkOutcome(light).toLowerCase() : "unsupported"} /></td>
                      <td><StatePill state={adv ? benchmarkOutcome(adv).toLowerCase() : "unsupported"} /></td>
                      <td><StatePill state={adapt ? benchmarkOutcome(adapt).toLowerCase() : "failed"} /></td>
                      <td className="mono">
                        {adapt
                          ? `${adapt.logical_model_calls ?? "Unknown"} calls · ${adapt.status === "completed" ? benchmarkNumber(adapt.latency_ms, " ms") : "No completed latency"}`
                          : "Unavailable"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}

      <Panel title="Task-category performance" subtitle="Grading and completion counts over matched case IDs">
        {commonCount ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Category</th>
                  <th>Matched cases</th>
                  {benchmarkPipelines.map((pipeline) => (
                    <th key={pipeline}>{benchmarkPipelineLabels[pipeline]} · correct / complete</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {matchedCategories.map((category) => {
                  const caseIds = matchedCaseIds.filter((caseId) =>
                    matchedRows.some((row) => row.case_id === caseId && row.category === category),
                  );
                  return (
                    <tr key={category}>
                      <td>{benchmarkCategoryLabels[category] ?? category}</td>
                      <td className="mono">{caseIds.length}</td>
                      {benchmarkPipelines.map((pipeline) => {
                        const rows = caseIds
                          .map((caseId) => matchedRows.find((row) => row.case_id === caseId && row.pipeline === pipeline))
                          .filter((row): row is BenchmarkResultDTO => row !== undefined);
                        return (
                          <td key={pipeline} className="mono">
                            {rows.filter((row) => row.grade.passed).length}/{caseIds.length} correct ·{" "}
                            {rows.filter((row) => row.status === "completed").length}/{caseIds.length} complete
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No category results yet</h3>
            <p>Task-category comparisons appear once matched pipeline records exist.</p>
          </div>
        )}
      </Panel>

      <Panel
        title="Per-case result explorer"
        subtitle={`${filteredResults.length} of ${results.length} persisted result records`}
      >
        {results.length > 0 ? (
          <div className="stack-md">
            <div className="benchmark-config-grid">
              <label className="search-box">
                <Search aria-hidden="true" />
                <input
                  aria-label="Search benchmark results"
                  value={searchText}
                  onChange={(event) => setSearchText(event.target.value)}
                  placeholder="Search case ID, response, or error"
                />
              </label>
              <select
                className="select-control"
                aria-label="Filter by pipeline"
                value={pipelineFilter}
                onChange={(event) => setPipelineFilter(event.target.value)}
              >
                <option value="all">All pipelines</option>
                {benchmarkPipelines.map((pipeline) => (
                  <option key={pipeline} value={pipeline}>
                    {benchmarkPipelineLabels[pipeline]}
                  </option>
                ))}
              </select>
              <div style={{ display: "flex", gap: "10px" }}>
                <select
                  className="select-control"
                  aria-label="Filter by category"
                  value={categoryFilter}
                  onChange={(event) => setCategoryFilter(event.target.value)}
                >
                  <option value="all">All categories</option>
                  {Array.from(new Set(results.map((row) => row.category))).map((category) => (
                    <option key={category} value={category}>
                      {benchmarkCategoryLabels[category] ?? category}
                    </option>
                  ))}
                </select>
                <select
                  className="select-control"
                  aria-label="Filter by outcome"
                  value={outcomeFilter}
                  onChange={(event) => setOutcomeFilter(event.target.value)}
                >
                  <option value="all">All outcomes</option>
                  {outcomeOptions.map((outcome) => (
                    <option key={outcome} value={outcome.toLowerCase()}>
                      {outcome}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="table-scroll" style={{ maxHeight: "540px" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Case ID</th>
                    <th>Category</th>
                    <th>Pipeline</th>
                    <th>Outcome</th>
                    <th>Expected answer</th>
                    <th>Actual response</th>
                    <th>Latency</th>
                    <th>Calls / tokens</th>
                    <th>Status / cost</th>
                    <th>Inspect</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredResults.map((row) => (
                    <tr key={row.result_id}>
                      <td><code>{row.case_id}</code></td>
                      <td>{benchmarkCategoryLabels[row.category] ?? row.category}</td>
                      <td>{benchmarkPipelineLabels[row.pipeline]}</td>
                      <td><StatePill state={benchmarkOutcome(row).toLowerCase()} /></td>
                      <td>Not exposed by API</td>
                      <td style={{ maxWidth: "280px", overflowWrap: "anywhere" }}>
                        {row.answer ?? "No response recorded"}
                      </td>
                      <td className="mono">{benchmarkNumber(row.latency_ms, " ms")}</td>
                      <td>
                        {row.logical_model_calls === null ? "Calls unknown" : `${row.logical_model_calls} calls`}
                        <small>
                          {row.status === "unsupported"
                            ? "not applicable (unsupported)"
                            : row.provider_total_tokens !== null
                            ? `${row.provider_total_tokens} tokens`
                            : row.status === "completed" && row.logical_model_calls === 0
                            ? "0 tokens (no model call)"
                            : "tokens unknown"}
                        </small>
                      </td>
                      <td>
                        <StatePill state={row.status} />
                        <small>{row.cost_status}</small>
                      </td>
                      <td>
                        <button
                          className="btn-secondary btn-sm"
                          type="button"
                          onClick={() => setInspectedResult(row)}
                        >
                          Details
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No benchmark results yet</h3>
            <p>Select a persisted historical session above to explore individual case/pipeline metrics.</p>
          </div>
        )}
      </Panel>

      <Phase11EvidencePanel
        evidence={phase11Evidence}
        loading={phase11Loading}
        v2LivePlans={v2LivePlans}
        v2DetRun={v2DetRun}
        v2DetRunning={v2DetRunning}
        onRunDeterministicV2={() => void runDeterministicV2()}
      />

      <Panel title="Methodology & interpretation" subtitle="Deterministic evaluation rules with zero synthetic claims">
        <div className="balanced-grid">
          <div style={{ fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.6 }}>
            <strong style={{ color: "var(--text-primary)" }}>Equivalent inputs & offline grading:</strong> Fixed pipelines
            receive the full synthetic document text directly; adaptive receives the same isolated TF-IDF corpus. Numeric
            matching, accepted phrases, evidence strings, and exact raw JSON structures are graded offline without an LLM judge.
          </div>
          <div style={{ fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.6 }}>
            <strong style={{ color: "var(--text-primary)" }}>Matched cohorts & safe stops:</strong> Fixed text baselines exclude
            vision cases separately. HTTP <code>429</code> stops immediately with zero retries and disables resume to protect
            provider quota.
          </div>
        </div>
      </Panel>

      {inspectedResult ? (
        <div className="drawer-layer" role="dialog" aria-modal="true" aria-label={`Benchmark result ${inspectedResult.case_id}`}>
          <button
            className="drawer-scrim"
            type="button"
            aria-label="Close result details"
            onClick={() => setInspectedResult(null)}
          />
          <aside className="side-drawer">
            <header className="side-drawer__header">
              <div>
                <div className="eyebrow">EVALUATION RECORD</div>
                <h2>{inspectedResult.case_id}</h2>
              </div>
              <button type="button" className="btn-icon" aria-label="Close result details" onClick={() => setInspectedResult(null)}>
                ×
              </button>
            </header>
            <div className="side-drawer__content" style={{ fontSize: "14px" }}>
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                <StatePill state={benchmarkOutcome(inspectedResult).toLowerCase()} />
                <StatePill state={inspectedResult.status} />
              </div>
              <p style={{ margin: 0 }}><strong>Pipeline:</strong> {benchmarkPipelineLabels[inspectedResult.pipeline]}</p>
              <p style={{ margin: 0 }}><strong>Category:</strong> {benchmarkCategoryLabels[inspectedResult.category] ?? inspectedResult.category}</p>
              <p style={{ margin: 0 }}><strong>Expected answer:</strong> not exposed by the benchmark API.</p>
              <div>
                <strong>Actual response:</strong>
                <pre
                  style={{
                    marginTop: "6px",
                    padding: "12px",
                    borderRadius: "6px",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-canvas)",
                    whiteSpace: "pre-wrap",
                    overflow: "auto",
                    fontSize: "13px",
                  }}
                >
                  {inspectedResult.answer ?? "No response recorded"}
                </pre>
              </div>
              <div>
                <strong>Evaluation checks:</strong>
                <ul style={{ margin: "6px 0 0", paddingLeft: "18px" }}>
                  {Object.entries(inspectedResult.grade.checks).map(([name, passed]) => (
                    <li key={name}><code>{name}</code>: {passed ? "passed" : "failed"}</li>
                  ))}
                </ul>
              </div>
              {inspectedResult.grade.failure_reason ? (
                <p style={{ margin: 0 }}><strong>Grading:</strong> {inspectedResult.grade.failure_reason}</p>
              ) : null}
              <p style={{ margin: 0 }}><strong>Latency:</strong> {benchmarkNumber(inspectedResult.latency_ms, " ms")}</p>
              <p style={{ margin: 0 }}><strong>Logical model calls:</strong> {benchmarkNumber(inspectedResult.logical_model_calls)}</p>
              <p style={{ margin: 0 }}><strong>HTTP attempts:</strong> {benchmarkNumber(inspectedResult.http_attempts)}</p>
              <p style={{ margin: 0 }}>
                <strong>Tokens (in / out / thinking / total):</strong>{" "}
                {benchmarkNumber(inspectedResult.input_tokens)} / {benchmarkNumber(inspectedResult.output_tokens)} /{" "}
                {benchmarkNumber(inspectedResult.thinking_tokens)} / {benchmarkNumber(inspectedResult.provider_total_tokens)}
              </p>
              <p style={{ margin: 0 }}><strong>Escalations:</strong> {benchmarkNumber(inspectedResult.escalations)}</p>
              <p style={{ margin: 0 }}>
                <strong>Cost:</strong> {inspectedResult.cost_status} · billed {benchmarkNumber(inspectedResult.actual_billed_cost_usd, " USD")} ·{" "}
                estimated {benchmarkNumber(inspectedResult.estimated_equivalent_cost_usd, " USD")}
              </p>
              {inspectedResult.error_category || inspectedResult.error_message ? (
                <InlineNotice tone="warning" role="alert">
                  {inspectedResult.error_category}: {inspectedResult.error_message}
                </InlineNotice>
              ) : null}
              <p style={{ margin: 0, fontSize: "12px", color: "var(--text-muted)" }}>
                A separate workflow trace link is not exposed for benchmark records by the current API.
              </p>
            </div>
          </aside>
        </div>
      ) : null}
    </div>
  );
}
