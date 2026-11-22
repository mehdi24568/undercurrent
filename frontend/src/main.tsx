import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { AuthProvider } from "./auth";
import { applyTheme, readStore, type ThemePref } from "./lib/storage";
import "./styles/app.css";

applyTheme((readStore("uc.theme") as ThemePref) || "system");

const qc = new QueryClient({
  defaultOptions: { queries: { retry: (n, err: any) => n < 1 && err?.status !== 401 && err?.status !== 404, refetchOnWindowFocus: false, placeholderData: (prev: unknown) => prev } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
