import { useEffect, useState, type ReactNode } from "react";
import {
  Box,
  CircuitBoard,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  Moon,
  Package,
  Play,
  ScrollText,
  Settings as SettingsIcon,
  ShieldCheck,
  Sun,
  Undo2,
  Users,
} from "lucide-react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { createContext, useContext } from "react";
import Projects from "./screens/Projects";
import Overview from "./screens/Overview";
import Schematic from "./screens/Schematic";
import Board from "./screens/Board";
import ThreeD from "./screens/ThreeD";
import BomParts from "./screens/BomParts";
import OrderGate from "./screens/OrderGate";
import FabReview from "./screens/FabReview";
import Journal from "./screens/Journal";
import Agents from "./screens/Agents";
import Settings from "./screens/Settings";
import AuthGate from "./components/AuthGate";
import CommandPalette from "./components/CommandPalette";
import { api, desktopBridge } from "./api/client";
import type { Project } from "./api/types";
import { Button } from "./ui/Button";
import { Select } from "./ui/controls";
import { Pill, statusTone } from "./ui/Pill";
import { useProjectEvents } from "./useProjectEvents";

export const ProjectContext = createContext<string | null>(null);

export function useProject(): string | null {
  return useContext(ProjectContext);
}

if (typeof document !== "undefined") {
  document.documentElement.dataset.theme = initialTheme();
}

const NAV = [
  { to: "overview", label: "Overview", icon: LayoutDashboard },
  { to: "schematic", label: "Schematic", icon: FileText },
  { to: "board", label: "Board", icon: CircuitBoard },
  { to: "3d", label: "3D", icon: Box },
  { to: "bom", label: "Parts", icon: Package },
  { to: "gate", label: "Gate", icon: ShieldCheck },
  { to: "agents", label: "Agents", icon: Users },
  { to: "journal", label: "Journal", icon: ScrollText },
  { to: "settings", label: "Settings", icon: SettingsIcon },
];

type ThemeMode = "light" | "dark";

function initialTheme(): ThemeMode {
  const stored = window.localStorage.getItem("pcbai-theme");
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function ThemeToggle() {
  const [theme, setTheme] = useState<ThemeMode>(initialTheme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("pcbai-theme", theme);
  }, [theme]);
  const Icon = theme === "dark" ? Sun : Moon;
  return (
    <Button type="button" size="sm" variant="ghost" aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
      <Icon aria-hidden />
    </Button>
  );
}

function ProjectLayout() {
  const { name } = useParams<{ name: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const [project, setProject] = useState<Project | null>(null);
  const [projectKeyLoaded, setProjectKeyLoaded] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [gateStatus, setGateStatus] = useState<string | null>(null);
  const [toast, setToast] = useState<ReactNode>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const eventVersion = useProjectEvents(name ?? null);
  const currentProject = projectKeyLoaded === name ? project : null;
  const key = currentProject?.id ?? name ?? "";

  useEffect(() => {
    if (!name) return;
    let cancelled = false;
    api.getProject(name).catch(() => null).then((current) => {
      if (cancelled) return;
      setProject(current);
      setProjectKeyLoaded(current ? name : null);
    });
    api.listProjects().catch(() => []).then((all) => {
      if (!cancelled) setProjects(all);
    });
    api.getGateStatus(name).catch(() => ({ status: "unknown", signed_off: false, invalidated_by: null })).then((gate) => {
      if (!cancelled) setGateStatus(gate.status);
    });
    return () => {
      cancelled = true;
    };
  }, [name, eventVersion]);

  useEffect(() => {
    if (!toast) return;
    const handle = window.setTimeout(() => setToast(null), 5000);
    return () => window.clearTimeout(handle);
  }, [toast]);

  useEffect(() => {
    return desktopBridge()?.onWorkspace?.((workspace) => {
      navigate(`/project/${encodeURIComponent(key)}/${workspace}`);
    });
  }, [navigate, key]);

  useEffect(() => {
    if (!name || !currentProject?.id || currentProject.id === name) return;
    const suffix = location.pathname.split("/").slice(3).join("/") || "overview";
    navigate(`/project/${encodeURIComponent(currentProject.id)}/${suffix}${location.search}${location.hash}`, { replace: true });
  }, [currentProject?.id, name, location.pathname, location.search, location.hash, navigate]);

  if (!name) return <Navigate to="/projects" replace />;

  async function undo() {
    setBusy("undo");
    try {
      const result = await api.undo(key);
      window.dispatchEvent(new CustomEvent("pcbai:journal-undo", { detail: { project: key } }));
      setToast(`Undid ${result.entries.length} command${result.entries.length === 1 ? "" : "s"}.`);
    } catch (exc) {
      setToast(exc instanceof Error ? exc.message : "Undo failed");
    } finally {
      setBusy(null);
    }
  }

  async function runDrc() {
    if (!name) return;
    setBusy("drc");
    try {
      const result = await api.runDrc(key);
      setToast(
        <span>
          DRC finished with exit {result.exit_code}. <Link to={`/project/${key}/board`}>Open Board findings</Link>.
        </span>,
      );
    } catch (exc) {
      setToast(exc instanceof Error ? exc.message : "DRC failed");
    } finally {
      setBusy(null);
    }
  }

  async function runGate() {
    if (!name) return;
    setBusy("gate");
    try {
      const result = await api.runGate(key);
      setGateStatus(result.status);
      setToast(`Gate finished: ${result.status.replace(/_/g, " ")}.`);
    } catch (exc) {
      setToast(exc instanceof Error ? exc.message : "Gate failed");
    } finally {
      setBusy(null);
    }
  }

  const viewerRoute = /\/(schematic|board|3d)(?:\/|$)/.test(location.pathname);
  return (
    <ProjectContext.Provider value={key}>
      <div className="app-shell">
        <aside className="app-rail" aria-label="Project navigation">
          <NavLink to="/projects" className="rail-brand">
            <span className="brand-mark">P</span>
            <span>PCBai</span>
          </NavLink>
          <div className="rail-section">
            <div className="rail-section-label">Project</div>
            <Select aria-label="Project switcher" value={key} onChange={(event) => navigate(`/project/${encodeURIComponent(event.target.value)}/overview`)}>
              {!projects.some((item) => (item.id ?? item.name) === key) && <option value={key}>{currentProject?.name ?? name}</option>}
              {projects.map((item) => {
                const key = item.id ?? item.name;
                return <option key={key} value={key}>{item.name}</option>;
              })}
            </Select>
          </div>
          <CommandPalette project={key} />
          <nav className="rail-nav">
            {NAV.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink key={item.to} to={`/project/${key}/${item.to}`} className="rail-nav-link" aria-label={item.label}>
                  <Icon aria-hidden />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
            <NavLink to={`/project/${key}/fab-review`} className="rail-nav-link" aria-label="Fab review">
              <ClipboardCheck aria-hidden />
              <span>Fab review</span>
            </NavLink>
          </nav>
          <div className="rail-footer">
            <span className="small-muted">Local-first · no accounts</span>
          </div>
        </aside>
        <main className="app-main">
          <div className="app-topbar">
            <div className="topbar-title">
              <strong>{currentProject?.name ?? name}</strong>
              <span className="topbar-meta">KiCad {currentProject ? (currentProject.kicad_version ?? "unknown") : "…"}</span>
              <span className="topbar-meta">{currentProject?.git?.present ? `${currentProject.git.branch ?? "git"} · ${currentProject.git.dirty ? "dirty" : currentProject.git.dirty === false ? "clean" : "unknown"}` : currentProject ? "no git repo" : "git …"}</span>
              <Pill tone={statusTone(gateStatus)}>{gateStatus ? gateStatus.replace(/_/g, " ") : "checking gate…"}</Pill>
            </div>
            <div className="topbar-actions">
              <Button type="button" size="sm" variant="ghost" onClick={undo} disabled={busy !== null || !currentProject}><Undo2 aria-hidden /> Undo</Button>
              <Button type="button" size="sm" variant="ghost" onClick={runDrc} disabled={busy !== null || !currentProject}><Play aria-hidden /> Run DRC</Button>
              <Button type="button" size="sm" variant="primary" onClick={runGate} disabled={busy !== null || !currentProject}><ShieldCheck aria-hidden /> Run gate</Button>
              <ThemeToggle />
            </div>
          </div>
          <div className={`app-workspace${viewerRoute ? " app-workspace--viewer" : ""}`}>
            <Routes>
              <Route path="overview" element={<Overview />} />
              <Route path="schematic" element={<Schematic />} />
              <Route path="board" element={<Board />} />
              <Route path="3d" element={<ThreeD />} />
              <Route path="bom" element={<BomParts />} />
              <Route path="gate" element={<OrderGate />} />
              <Route path="fab-review" element={<FabReview />} />
              <Route path="journal" element={<Journal />} />
              <Route path="agents" element={<Agents />} />
              <Route path="settings" element={<Settings />} />
              <Route path="*" element={<Navigate to="overview" replace />} />
            </Routes>
          </div>
        </main>
        {toast && <div role="status" className="toast ui-card">{toast}</div>}
      </div>
    </ProjectContext.Provider>
  );
}

export default function App() {
  useEffect(() => {
    document.documentElement.dataset.theme = initialTheme();
  }, []);
  return (
    <AuthGate>
      <Routes>
        <Route path="/projects" element={<Projects />} />
        <Route path="/project/:name/*" element={<ProjectLayout />} />
        <Route path="*" element={<Navigate to="/projects" replace />} />
      </Routes>
    </AuthGate>
  );
}
