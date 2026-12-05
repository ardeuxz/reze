import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import "./index.css";
import { AppShell } from "./shell/AppShell";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ProjectPage } from "./pages/ProjectPage";
import { ReviewPage } from "./pages/ReviewPage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { ActivityPage } from "./pages/ActivityPage";
import { SettingsPage } from "./pages/SettingsPage";
import { ClipEditorPage } from "./pages/ClipEditorPage";
import { RendersPage } from "./pages/RendersPage";
import { OperatorPage } from "./pages/OperatorPage";
import { ResearchPage } from "./pages/ResearchPage";
import { BriefsPage } from "./pages/BriefsPage";
import { MemoryPage } from "./pages/MemoryPage";
import { CreatePage } from "./pages/CreatePage";
import { EmptyState } from "./ui";

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } });

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<CreatePage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/briefs" element={<BriefsPage />} />
            <Route path="/projects/:pid" element={<ProjectPage />} />
            <Route path="/projects/:pid/sources/:sid" element={<ReviewPage />} />
            <Route path="/clips/:clipId" element={<ClipEditorPage />} />
            <Route path="/renders" element={<RendersPage />} />
            <Route path="/operator" element={<OperatorPage />} />
            <Route path="/research" element={<ResearchPage />} />
            <Route path="/evaluations/:eid" element={<EvaluationPage />} />
            <Route path="/activity" element={<ActivityPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/memory" element={<MemoryPage />} />
            <Route path="*" element={<EmptyState title="Page not found" />} />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
