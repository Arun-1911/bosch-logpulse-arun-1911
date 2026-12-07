import { NavLink, Route, Routes } from "react-router";
import { AnomaliesPage } from "./pages/AnomaliesPage";
import { IncidentsPage } from "./pages/IncidentsPage";
import { DatasetsPage } from "./pages/DatasetsPage";
import { ExplorePage } from "./pages/ExplorePage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlannedPage } from "./pages/PlannedPage";
import { PredictionPage } from "./pages/PredictionPage";
import { RecommendationsPage } from "./pages/RecommendationsPage";
import { RootCausePage } from "./pages/RootCausePage";

const planned = [
  {
    path: "advisor",
    title: "AI advisor",
    phase: "Phase 4",
    description: "Questions answered from stored analysis results.",
  },
];

const nav = [
  { path: "/", title: "Overview" },
  { path: "/datasets", title: "Datasets" },
  { path: "/explore", title: "Explore" },
  { path: "/anomalies", title: "Anomalies" },
  { path: "/incidents", title: "Incidents & correlation" },
  { path: "/risk", title: "Prediction & risk" },
  { path: "/root-cause", title: "Root cause" },
  { path: "/recommendations", title: "Recommendations" },
  ...planned.map((p) => ({ path: `/${p.path}`, title: p.title })),
];

export function App() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-800 md:flex-row">
      <aside className="shrink-0 border-b border-slate-200 bg-white md:w-60 md:border-r md:border-b-0">
        <div className="px-4 pt-4 pb-2 md:px-5 md:py-5">
          <p className="text-lg font-bold text-slate-900">
            Log<span className="text-sky-600">Pulse</span>
          </p>
          <p className="text-xs text-slate-500">
            Predictive incident intelligence
          </p>
        </div>
        <nav
          aria-label="Main"
          className="flex gap-1 overflow-x-auto px-3 pb-2 md:block md:space-y-0.5 md:pb-0"
        >
          {nav.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === "/"}
              className={({ isActive }) =>
                `block whitespace-nowrap rounded-md px-3 py-2 text-sm ${isActive ? "bg-sky-50 font-medium text-sky-700" : "text-slate-600 hover:bg-slate-100"}`
              }
            >
              {item.title}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-8">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/datasets" element={<DatasetsPage />} />
          <Route path="/explore" element={<ExplorePage />} />
          <Route path="/anomalies" element={<AnomaliesPage />} />
          <Route path="/incidents" element={<IncidentsPage />} />
          <Route path="/risk" element={<PredictionPage />} />
          <Route path="/root-cause" element={<RootCausePage />} />
          <Route path="/recommendations" element={<RecommendationsPage />} />
          {planned.map((p) => (
            <Route
              key={p.path}
              path={`/${p.path}`}
              element={<PlannedPage {...p} />}
            />
          ))}
          <Route
            path="*"
            element={
              <PlannedPage
                title="Page not found"
                phase="404"
                description="This page does not exist."
              />
            }
          />
        </Routes>
      </main>
    </div>
  );
}
