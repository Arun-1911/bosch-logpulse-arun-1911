import type {
  AdvisorAnswer,
  AgentGraphView,
  AdvisorMode,
  AdvisorStatus,
  AnomalyDetail,
  RcaEvaluation,
  RcaRun,
  RecommendationSummary,
  RootCauseDetail,
  RootCausePage,
  RootCauseQuery,
  ForecastPage,
  PredictionEvaluation,
  PredictionRun,
  RiskSeries,
  CorrelationEvaluation,
  RackEvaluation,
  RiskTierRun,
  CorrelationRun,
  IncidentDetail,
  IncidentTimeline,
  IncidentPage,
  IncidentQuery,
  AnomalyPage,
  AnomalyQuery,
  DatasetInfo,
  DetectionEvaluation,
  DetectionRun,
  DatasetOverview,
  Health,
  IngestStats,
  TemplateDetail,
  TemplateEvaluation,
  TemplateMiningRun,
  TemplatePage,
  TemplateSort,
  VolumeSeries,
} from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: { Accept: "application/json", ...init.headers },
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(
      0,
      "Cannot reach the LogPulse API. Is the backend running (logpulse serve)?",
    );
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail =
        typeof body.detail === "string"
          ? body.detail
          : JSON.stringify(body.detail ?? body);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { signal });
}

function postJson<T>(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<T> {
  return request<T>(path, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const api = {
  health: (signal?: AbortSignal) => getJson<Health>("/health", signal),
  datasets: (signal?: AbortSignal) =>
    getJson<DatasetInfo[]>("/datasets", signal),
  ingestion: (datasetId: string, signal?: AbortSignal) =>
    getJson<IngestStats>(`${ds(datasetId)}/ingestion`, signal),
  overview: (datasetId: string, signal?: AbortSignal) =>
    getJson<DatasetOverview>(`${ds(datasetId)}/overview`, signal),
  volume: (datasetId: string, signal?: AbortSignal) =>
    getJson<VolumeSeries>(`${ds(datasetId)}/volume`, signal),
  templateRun: (datasetId: string, signal?: AbortSignal) =>
    getJson<TemplateMiningRun>(`${ds(datasetId)}/template-run`, signal),
  templates: (
    datasetId: string,
    params: {
      q?: string;
      sort?: TemplateSort;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.sort) qs.set("sort", params.sort);
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    return getJson<TemplatePage>(`${ds(datasetId)}/templates?${qs}`, signal);
  },
  template: (datasetId: string, templateId: string, signal?: AbortSignal) =>
    getJson<TemplateDetail>(
      `${ds(datasetId)}/templates/${encodeURIComponent(templateId)}`,
      signal,
    ),
  templateEvaluation: (datasetId: string, signal?: AbortSignal) =>
    getJson<TemplateEvaluation>(
      `${ds(datasetId)}/evaluation/templates`,
      signal,
    ),
  detectionRun: (datasetId: string, signal?: AbortSignal) =>
    getJson<DetectionRun>(`${ds(datasetId)}/detection-run`, signal),
  anomalies: (
    datasetId: string,
    params: AnomalyQuery,
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params))
      if (v !== undefined && v !== "") qs.set(k, String(v));
    return getJson<AnomalyPage>(`${ds(datasetId)}/anomalies?${qs}`, signal);
  },
  anomaly: (datasetId: string, anomalyId: string, signal?: AbortSignal) =>
    getJson<AnomalyDetail>(
      `${ds(datasetId)}/anomalies/${encodeURIComponent(anomalyId)}`,
      signal,
    ),
  detectionEvaluation: (datasetId: string, signal?: AbortSignal) =>
    getJson<DetectionEvaluation>(
      `${ds(datasetId)}/evaluation/detection`,
      signal,
    ),
  correlationRun: (datasetId: string, signal?: AbortSignal) =>
    getJson<CorrelationRun>(`${ds(datasetId)}/correlation-run`, signal),
  incidents: (
    datasetId: string,
    params: IncidentQuery,
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params))
      if (v !== undefined && v !== "") qs.set(k, String(v));
    return getJson<IncidentPage>(`${ds(datasetId)}/incidents?${qs}`, signal);
  },
  incident: (datasetId: string, incidentId: string, signal?: AbortSignal) =>
    getJson<IncidentDetail>(
      `${ds(datasetId)}/incidents/${encodeURIComponent(incidentId)}`,
      signal,
    ),
  incidentTimeline: (
    datasetId: string,
    incidentId: string,
    signal?: AbortSignal,
  ) =>
    getJson<IncidentTimeline>(
      `${ds(datasetId)}/incidents/${encodeURIComponent(incidentId)}/timeline`,
      signal,
    ),
  riskTiers: (datasetId: string, signal?: AbortSignal) =>
    getJson<RiskTierRun>(`${ds(datasetId)}/risk-tiers`, signal),
  rackEvaluation: (datasetId: string, signal?: AbortSignal) =>
    getJson<RackEvaluation>(`${ds(datasetId)}/evaluation/rack`, signal),
  correlationEvaluation: (datasetId: string, signal?: AbortSignal) =>
    getJson<CorrelationEvaluation>(
      `${ds(datasetId)}/evaluation/correlation`,
      signal,
    ),
  predictionRun: (datasetId: string, signal?: AbortSignal) =>
    getJson<PredictionRun>(`${ds(datasetId)}/prediction-run`, signal),
  forecasts: (
    datasetId: string,
    params: { limit: number; offset: number },
    signal?: AbortSignal,
  ) =>
    getJson<ForecastPage>(
      `${ds(datasetId)}/forecasts?limit=${params.limit}&offset=${params.offset}`,
      signal,
    ),
  risk: (datasetId: string, signal?: AbortSignal) =>
    getJson<RiskSeries>(`${ds(datasetId)}/risk`, signal),
  rcaRun: (datasetId: string, signal?: AbortSignal) =>
    getJson<RcaRun>(`${ds(datasetId)}/rca-run`, signal),
  rootCauses: (
    datasetId: string,
    params: RootCauseQuery,
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params))
      if (v !== undefined && v !== "") qs.set(k, String(v));
    return getJson<RootCausePage>(`${ds(datasetId)}/root-causes?${qs}`, signal);
  },
  rootCause: (datasetId: string, incidentId: string, signal?: AbortSignal) =>
    getJson<RootCauseDetail>(
      `${ds(datasetId)}/root-causes/${encodeURIComponent(incidentId)}`,
      signal,
    ),
  recommendations: (datasetId: string, signal?: AbortSignal) =>
    getJson<RecommendationSummary[]>(
      `${ds(datasetId)}/recommendations`,
      signal,
    ),
  agents: (datasetId: string, signal?: AbortSignal) =>
    getJson<AgentGraphView>(`${ds(datasetId)}/agents`, signal),
  advisorStatus: (signal?: AbortSignal) =>
    getJson<AdvisorStatus>("/advisor/status", signal),
  advisorAsk: (datasetId: string, question: string, mode?: AdvisorMode) =>
    postJson<AdvisorAnswer>("/advisor/ask", {
      dataset_id: datasetId,
      question,
      mode,
    }),
  rcaEvaluation: (datasetId: string, signal?: AbortSignal) =>
    getJson<RcaEvaluation>(`${ds(datasetId)}/evaluation/rca`, signal),
  predictionEvaluation: (datasetId: string, signal?: AbortSignal) =>
    getJson<PredictionEvaluation>(
      `${ds(datasetId)}/evaluation/prediction`,
      signal,
    ),
};

function ds(datasetId: string): string {
  return `/datasets/${encodeURIComponent(datasetId)}`;
}
