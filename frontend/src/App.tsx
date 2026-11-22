import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { Shell } from "./components/Shell";
import { Loading } from "./components/ui";
import { Book } from "./pages/Book";
import { CaseDetail, Cases } from "./pages/Cases";
import { ChartPage } from "./pages/ChartPage";
import { DataPage } from "./pages/DataPage";
import { Dossier } from "./pages/Dossier";
import { Login } from "./pages/Login";
import { Models } from "./pages/Models";
import { Signals } from "./pages/Signals";
import { Stress } from "./pages/Stress";

export function App() {
  const { user, ready } = useAuth();
  if (!ready) return <div className="page"><Loading /></div>;
  if (!user) return <Login />;
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Navigate to="/book" replace />} />
        <Route path="/book" element={<Book />} />
        <Route path="/signals" element={<Signals />} />
        <Route path="/obligor/:id" element={<Dossier />} />
        <Route path="/chart" element={<ChartPage />} />
        <Route path="/stress" element={<Stress />} />
        <Route path="/cases" element={<Cases />} />
        <Route path="/cases/:id" element={<CaseDetail />} />
        <Route path="/data" element={<DataPage />} />
        <Route path="/models" element={<Models />} />
        <Route path="*" element={<div className="page"><h1 className="page-title">Not found</h1><p className="lede">This page does not exist. Use Ctrl K to search.</p></div>} />
      </Routes>
    </Shell>
  );
}
