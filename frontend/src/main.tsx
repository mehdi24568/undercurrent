import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ApiError } from "./api";
import { App } from "./App";
import { applyTheme, readStore, type ThemePref } from "./lib/storage";
import "./styles/app.css";

applyTheme((readStore("uc.theme") as ThemePref) || "dark");

// No default placeholder data: with one, a page for company B shows company A's figures under B's name until B arrives.
// Lists that are filtered or paged ask for keepPreviousData themselves.
const qc = new QueryClient({
  defaultOptions: { queries: { retry: (n, err) => n < 1 && !(err instanceof ApiError && err.status >= 400 && err.status < 500), refetchOnWindowFocus: false } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}><BrowserRouter><App /></BrowserRouter></QueryClientProvider>
  </StrictMode>,
);
