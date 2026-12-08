import { NavLink, Route, Routes, useLocation } from "react-router";
import { PulseMark } from "./components/PulseMark";
import { AdvisorPage } from "./pages/AdvisorPage";
import { AgentsPage } from "./pages/AgentsPage";
import { AnomaliesPage } from "./pages/AnomaliesPage";
import { DatasetsPage } from "./pages/DatasetsPage";
import { ExplorePage } from "./pages/ExplorePage";
import { IncidentsPage } from "./pages/IncidentsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlannedPage } from "./pages/PlannedPage";
import { PredictionPage } from "./pages/PredictionPage";
import { RecommendationsPage } from "./pages/RecommendationsPage";
import { RootCausePage } from "./pages/RootCausePage";

const nav = [
  { path: "/", title: "Overview" },
  { path: "/explore", title: "Explore" },
  { path: "/anomalies", title: "Anomalies" },
  { path: "/incidents", title: "Incidents" },
  { path: "/risk", title: "Risk" },
  { path: "/root-cause", title: "Root cause" },
  { path: "/recommendations", title: "Actions" },
  { path: "/advisor", title: "AI advisor" },
  { path: "/agents", title: "Agents" },
  { path: "/datasets", title: "Datasets" },
];

export function App() {
  const { search } = useLocation();
  // keep the selected dataset (?ds=) when moving between views
  const ds = new URLSearchParams(search).get("ds");
  const keep = ds ? `?ds=${encodeURIComponent(ds)}` : "";
  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-40 border-b border-line bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-8 px-4 md:px-8">
          <NavLink to={`/${keep}`} className="flex shrink-0 items-center gap-2.5" aria-label="LogPulse home">
            <PulseMark />
            <span className="leading-none">
              <span className="block font-display text-[17px] font-semibold tracking-[-0.02em]">
                LogPulse
              </span>
              <span className="mt-0.5 hidden text-[10px] font-medium tracking-[0.08em] text-neutral-400 uppercase sm:block">
                Incident intelligence
              </span>
            </span>
          </NavLink>
          <nav
            aria-label="Main"
            className="-mb-px flex h-full min-w-0 flex-1 items-stretch gap-1 overflow-x-auto [scrollbar-width:none]"
          >
            {nav.map((item) => (
              <NavLink
                key={item.path}
                to={`${item.path}${keep}`}
                end={item.path === "/"}
                className={({ isActive }) =>
                  `relative flex items-center px-3 text-[13.5px] whitespace-nowrap transition-colors after:absolute after:inset-x-3 after:bottom-0 after:h-[2px] after:rounded-full after:transition-transform after:duration-300 ${
                    isActive
                      ? "font-medium text-ink after:scale-x-100 after:bg-brand-600"
                      : "text-neutral-500 after:scale-x-0 after:bg-neutral-300 hover:text-ink hover:after:scale-x-100"
                  }`
                }
              >
                {item.title}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-[1440px] px-4 py-8 md:px-8 md:py-10">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/datasets" element={<DatasetsPage />} />
          <Route path="/explore" element={<ExplorePage />} />
          <Route path="/anomalies" element={<AnomaliesPage />} />
          <Route path="/incidents" element={<IncidentsPage />} />
          <Route path="/risk" element={<PredictionPage />} />
          <Route path="/root-cause" element={<RootCausePage />} />
          <Route path="/recommendations" element={<RecommendationsPage />} />
          <Route path="/advisor" element={<AdvisorPage />} />
          <Route path="/agents" element={<AgentsPage />} />
          <Route
            path="*"
            element={<PlannedPage title="Page not found" phase="404" description="This page does not exist." />}
          />
        </Routes>
      </main>
    </div>
  );
}
