import { Navigate, Route, Routes } from "react-router-dom";
import { useAppState } from "./api";
import { Frame, LAST_BOOK } from "./app/Frame";
import { BookWorkspace } from "./book/BookWorkspace";
import { setCurrency } from "./book/model";
import { ErrorBox, Loading } from "./components/ui";
import { Import } from "./imports/Import";
import { TablePage, Tables } from "./imports/Tables";
import { BorrowerPage, Borrowers } from "./lenders/Borrowers";
import { Lenders } from "./lenders/Lenders";
import { readStore } from "./lib/storage";
import { Companies } from "./markets/Companies";
import { Live } from "./markets/Live";
import { Markets } from "./markets/Markets";
import { Onchain } from "./markets/Onchain";
import { SettingsPage } from "./settings/Settings";

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Start />} />
      <Route path="/p/:pid/*" element={<BookWorkspace />} />
      <Route path="/*" element={<General />} />
    </Routes>
  );
}

/** Opens the portfolio looked at last. Without any portfolio, the list of lenders is the place to begin. */
function Start() {
  const q = useAppState();
  if (q.data) {
    const last = readStore(LAST_BOOK), b = q.data.portfolios.find((x) => x.id === last) || q.data.portfolios[0];
    return <Navigate to={b ? `/p/${b.id}/overview` : "/lenders"} replace />;
  }
  return <Frame><div className="page">{q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : <><p className="muted" role="status">Opening the records. The first start takes a few seconds longer.</p><Loading lines={6} height={18} /></>}</div></Frame>;
}

/** Pages that belong to no single portfolio. Their amounts are in U.S. dollars, as the filings state them. */
function General() {
  setCurrency("USD");
  return (
    <Frame>
      <Routes>
        <Route path="markets" element={<Markets />} />
        <Route path="markets/companies" element={<Companies />} />
        <Route path="markets/live" element={<Live />} />
        <Route path="markets/onchain" element={<Onchain />} />
        <Route path="lenders" element={<Lenders />} />
        <Route path="borrowers" element={<Borrowers />} />
        <Route path="borrowers/:key" element={<BorrowerPage />} />
        <Route path="import" element={<Import />} />
        <Route path="tables" element={<Tables />} />
        <Route path="tables/:id" element={<TablePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Frame>
  );
}

export function NotFound() {
  return <div className="page"><h1 className="page-title">Not found</h1><p className="lede">This page does not exist. Use Ctrl K to search.</p></div>;
}
