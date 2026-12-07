import { NavLink, Route, Routes } from "react-router";
import { DatasetsPage } from "./pages/DatasetsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlannedPage } from "./pages/PlannedPage";

const planned = [
  { path: "anomalies", title: "Anomalies", phase: "Phase 3", description: "Detected anomalies with scores and evidence." },
  { path: "incidents", title: "Incidents & correlation", phase: "Phase 3", description: "Correlated incidents and the evidence graph." },
  { path: "risk", title: "Prediction & risk", phase: "Phase 3", description: "Early warnings, precursors and risk index." },
  { path: "root-cause", title: "Root cause", phase: "Phase 4", description: "Ranked root-cause hypotheses with evidence chains." },
  { path: "recommendations", title: "Recommendations", phase: "Phase 4", description: "Evidence-linked preventive and corrective actions." },
  { path: "advisor", title: "AI advisor", phase: "Phase 4", description: "Questions answered from stored analysis results." },
];

const nav = [{ path: "/", title: "Overview" }, { path: "/datasets", title: "Datasets" }, ...planned.map((p) => ({ path: `/${p.path}`, title: p.title }))];

export function App() {
  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-800">
      <aside className="w-60 shrink-0 border-r border-slate-200 bg-white">
        <div className="px-5 py-5">
          <p className="text-lg font-bold text-slate-900">
            Log<span className="text-sky-600">Pulse</span>
          </p>
          <p className="text-xs text-slate-500">Predictive incident intelligence</p>
        </div>
        <nav aria-label="Main" className="space-y-0.5 px-3">
          {nav.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === "/"}
              className={({ isActive }) =>
                `block rounded-md px-3 py-2 text-sm ${isActive ? "bg-sky-50 font-medium text-sky-700" : "text-slate-600 hover:bg-slate-100"}`
              }
            >
              {item.title}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="flex-1 p-8">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/datasets" element={<DatasetsPage />} />
          {planned.map((p) => (
            <Route key={p.path} path={`/${p.path}`} element={<PlannedPage {...p} />} />
          ))}
          <Route path="*" element={<PlannedPage title="Page not found" phase="404" description="This page does not exist." />} />
        </Routes>
      </main>
    </div>
  );
}
