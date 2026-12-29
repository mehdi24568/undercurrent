import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { Shell } from "./components/Shell";
import { Loading } from "./components/ui";
import { Analysis } from "./pages/Analysis";
import { CaseDetail, Cases } from "./pages/Cases";
import { ChartPage } from "./pages/ChartPage";
import { Connected } from "./pages/Connected";
import { CrossMarket } from "./pages/CrossMarket";
import { DataPage } from "./pages/DataPage";
import { Dossier } from "./pages/Dossier";
import { Entities } from "./pages/Entities";
import { Exposure } from "./pages/Exposure";
import { Feed } from "./pages/Feed";
import { FundPage } from "./pages/Fund";
import { Investigations } from "./pages/Investigations";
import { Login } from "./pages/Login";
import { Models } from "./pages/Models";
import { Overview } from "./pages/Overview";
import { Portfolio } from "./pages/Portfolio";
import { Relationships } from "./pages/Relationships";
import { Scenarios } from "./pages/Scenarios";
import { SettingsPage } from "./pages/Settings";
import { TimelinePage } from "./pages/Timeline";
import { Value } from "./pages/Value";
import { RealWorkspace } from "./real/RealWorkspace";

// v0.1 paths kept as redirects so bookmarks and exported links still work
function Redirect({ to }: { to: string }) {
  const loc = useLocation();
  return <Navigate to={`${to}${loc.search}`} replace />;
}

/** Two workspaces that share a frame and nothing else. The real one opens first; no address leads from one's data to the other's. */
export function App() {
  const { pathname } = useLocation();
  if (pathname === "/") return <Navigate to="/real" replace />;
  if (/^\/real(\/|$)/.test(pathname)) return <Routes><Route path="/real/*" element={<RealWorkspace />} /></Routes>;
  return <Sandbox />;
}

function Sandbox() {
  const { user, ready } = useAuth();
  if (!ready) return <div className="page"><Loading /></div>;
  if (!user) return <Login />;
  return (
    <Shell>
      <Routes>
        <Route path="/overview" element={<Overview />} />
        <Route path="/feed" element={<Feed />} />
        <Route path="/portfolio" element={<Portfolio />} />
        <Route path="/connected" element={<Connected />} />
        <Route path="/connected/:id" element={<Connected />} />
        <Route path="/exposure" element={<Exposure />} />
        <Route path="/fund/:id" element={<FundPage />} />
        <Route path="/relationships" element={<Relationships />} />
        <Route path="/entities" element={<Entities />} />
        <Route path="/cross-market" element={<CrossMarket />} />
        <Route path="/network" element={<ChartPage />} />
        <Route path="/analysis" element={<Analysis />} />
        <Route path="/analysis/:id" element={<Analysis />} />
        <Route path="/timeline" element={<TimelinePage />} />
        <Route path="/timeline/:id" element={<TimelinePage />} />
        <Route path="/scenarios" element={<Scenarios />} />
        <Route path="/investigations" element={<Investigations />} />
        <Route path="/investigations/:id" element={<Investigations />} />
        <Route path="/cases" element={<Cases />} />
        <Route path="/cases/:id" element={<CaseDetail />} />
        <Route path="/models" element={<Models />} />
        <Route path="/data" element={<DataPage />} />
        <Route path="/value" element={<Value />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/obligor/:id" element={<Dossier />} />
        <Route path="/book" element={<Redirect to="/portfolio" />} />
        <Route path="/signals" element={<Redirect to="/feed?view=queue" />} />
        <Route path="/stress" element={<Redirect to="/scenarios" />} />
        <Route path="/chart" element={<Redirect to="/network" />} />
        <Route path="*" element={<div className="page"><h1 className="page-title">Not found</h1><p className="lede">This page does not exist. Use Ctrl K to search.</p></div>} />
      </Routes>
    </Shell>
  );
}
