import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Box,
  CircuitBoard,
  ClipboardCheck,
  FileCheck,
  FileText,
  LayoutDashboard,
  Moon,
  Package,
  Play,
  Settings as SettingsIcon,
  ShieldCheck,
  Sun,
  Undo2,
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
import BrowserPanel from "./components/BrowserPanel";
import BottomPanel from "./components/BottomPanel";
import { api, desktopBridge } from "./api/client";
import type { Project } from "./api/types";
import { Button } from "./ui/Button";
import { Select } from "./ui/controls";
import { Pill, statusTone } from "./ui/Pill";
import { useProjectEvents } from "./useProjectEvents";
import { WorkspaceSelectionContext, type WorkspaceSelection } from "./workspaceSelection";
import { AutosaveContext, useAutosaveState } from "./useAutosave";

export const ProjectContext = createContext<string | null>(null);

export function useProject(): string | null {
  return useContext(ProjectContext);
}

if (typeof document !== "undefined") {
  document.documentElement.dataset.theme = initialTheme();
}

const WORKSPACE_TABS = [
  { to: "schematic", label: "Schematic", icon: FileText, key: "1" },
  { to: "board", label: "PCB", icon: CircuitBoard, key: "2" },
  { to: "3d", label: "3D", icon: Box, key: "3" },
  { to: "bom", label: "Parts", icon: Package, key: "4" },
  { to: "gate", label: "Manufacture", icon: ShieldCheck, key: "5" },
];

const AUX_TABS = [
  { to: "overview", label: "Overview", icon: LayoutDashboard },
  { to: "fab-review", label: "Fab review", icon: ClipboardCheck },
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
  const [selection, setSelection] = useState<WorkspaceSelection>({ ref: null, net: null });
  const [browserOpen, setBrowserOpen] = useState(true);
  const [bottomOpen, setBottomOpen] = useState(false);
  const eventVersion = useProjectEvents(name ?? null);
  const currentProject = projectKeyLoaded === name ? project : null;
  const key = currentProject?.id ?? name ?? "";
  const autosave = useAutosaveState(key);
  const flushAutosave = autosave.flush;
  const [externalChange, setExternalChange] = useState(false);
  const localMutationAtRef = useRef(0);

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
    function onLocalMutation() {
      localMutationAtRef.current = Date.now();
    }
    window.addEventListener("pcbai:local-mutation", onLocalMutation);
    return () => window.removeEventListener("pcbai:local-mutation", onLocalMutation);
  }, []);

  useEffect(() => {
    setExternalChange(false);
  }, [key]);

  useEffect(() => {
    if (eventVersion === 0) return;
    if (Date.now() - localMutationAtRef.current < 5000) return;
    setExternalChange(true);
  }, [eventVersion]);

  useEffect(() => {
    if (!autosave.recovery) return;
    const params = new URLSearchParams(location.search);
    if (params.get("restoreRecovery") !== "1") return;
    autosave.restoreRecovery();
    params.delete("restoreRecovery");
    const search = params.toString();
    navigate(`${location.pathname}${search ? `?${search}` : ""}`, { replace: true });
  }, [autosave, location.pathname, location.search, navigate]);

  useEffect(() => {
    return desktopBridge()?.onWorkspace?.((workspace) => {
      navigate(`/project/${encodeURIComponent(key)}/${workspace}`);
    });
  }, [navigate, key]);

  useEffect(() => {
    function editableTarget(target: EventTarget | null): boolean {
      return target instanceof HTMLElement && Boolean(target.closest("input, textarea, select, [contenteditable=true]"));
    }
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        flushAutosave();
        return;
      }
      if (editableTarget(event.target)) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        setBrowserOpen((value) => !value);
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key === "`") {
        event.preventDefault();
        setBottomOpen((value) => !value);
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "j") {
        event.preventDefault();
        const inspectorControl = document.querySelector<HTMLElement>(".side-panel select, .side-panel input, .side-panel button");
        inspectorControl?.focus();
        return;
      }
      if (event.key === "Escape") {
        setSelection({ ref: null, net: null });
        return;
      }
      if ((event.shiftKey && event.key.toLowerCase() === "x") || event.key === "X") {
        event.preventDefault();
        const schematic = !location.pathname.includes("/schematic");
        navigate(`/project/${encodeURIComponent(key)}/${schematic ? "schematic" : "board"}`);
        return;
      }
      const tab = WORKSPACE_TABS.find((item) => item.key === event.key);
      if (tab && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        navigate(`/project/${encodeURIComponent(key)}/${tab.to}`);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate, key, location.pathname, flushAutosave]);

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

  async function runErc() {
    if (!name) return;
    setBusy("erc");
    try {
      const result = await api.runErc(key);
      setToast(
        <span>
          ERC finished with exit {result.exit_code}. <Link to={`/project/${key}/schematic`}>Open Schematic</Link>.
        </span>,
      );
    } catch (exc) {
      setToast(exc instanceof Error ? exc.message : "ERC failed");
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
  const selectionState = {
    selection,
    selectComponent: (ref: string | null) => setSelection({ ref, net: null }),
    selectNet: (net: string | null) => setSelection({ ref: null, net }),
    clearSelection: () => setSelection({ ref: null, net: null }),
  };
  const recoveryAvailable = autosave.recoveryAvailable;
  const saveLabel = externalChange ? "External change" : autosave.savePhase === "saving" ? "Saving…" : recoveryAvailable ? "Recovery available" : "Saved";
  const saveTone = externalChange ? "warning" : autosave.savePhase === "saving" ? "info" : recoveryAvailable ? "warning" : "success";

  return (
    <ProjectContext.Provider value={key}>
      <WorkspaceSelectionContext.Provider value={selectionState}>
        <AutosaveContext.Provider value={autosave}>
        <div className={`app-shell cad-shell${browserOpen ? "" : " browser-collapsed"}`}>
          <aside className="app-rail cad-browser" aria-label="Project browser">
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
            <BrowserPanel projectKey={key} project={currentProject} eventVersion={eventVersion} />
          </aside>
          <main className="app-main cad-main">
            <div className="app-topbar">
              <div className="topbar-title">
                <strong>{currentProject?.name ?? name}</strong>
                <span className="topbar-meta">KiCad {currentProject ? (currentProject.kicad_version ?? "unknown") : "…"}</span>
                <span className="topbar-meta">{currentProject?.git?.present ? `${currentProject.git.branch ?? "git"} · ${currentProject.git.dirty ? "dirty" : currentProject.git.dirty === false ? "clean" : "unknown"}` : currentProject ? "no git repo" : "git …"}</span>
                <Pill tone={statusTone(gateStatus)}>{gateStatus ? gateStatus.replace(/_/g, " ") : "checking gate…"}</Pill>
                <Pill tone={saveTone} data-testid="save-state" title={externalChange ? "Project files changed outside this workspace. PCBai will not overwrite them silently." : undefined}>{saveLabel}</Pill>
              </div>
              <div className="topbar-actions">
                {recoveryAvailable && (
                  <>
                    <Button type="button" size="sm" variant="ghost" onClick={autosave.restoreRecovery}>Restore recovery</Button>
                    <Button type="button" size="sm" variant="ghost" onClick={() => { if (window.confirm("Discard the stored recovery draft for this project?")) autosave.discardRecovery(); }}>Discard</Button>
                  </>
                )}
                <Button type="button" size="sm" variant="ghost" onClick={undo} disabled={busy !== null || !currentProject}><Undo2 aria-hidden /> Undo</Button>
                <Button type="button" size="sm" variant="ghost" onClick={runErc} disabled={busy !== null || !currentProject}><FileCheck aria-hidden /> Run ERC</Button>
                <Button type="button" size="sm" variant="ghost" onClick={runDrc} disabled={busy !== null || !currentProject}><Play aria-hidden /> Run DRC</Button>
                <Button type="button" size="sm" variant="primary" onClick={runGate} disabled={busy !== null || !currentProject}><ShieldCheck aria-hidden /> Run gate</Button>
                <ThemeToggle />
              </div>
            </div>
            <nav className="workspace-tabs" aria-label="CAD workspaces">
              <div className="workspace-primary-tabs">
                {WORKSPACE_TABS.map((item) => {
                  const Icon = item.icon;
                  return <NavLink key={item.to} to={`/project/${key}/${item.to}`} className="workspace-tab"><Icon aria-hidden /><span>{item.label}</span><kbd>{item.key}</kbd></NavLink>;
                })}
              </div>
              <div className="workspace-aux-tabs">
                {viewerRoute && (
                  <button
                    type="button"
                    className="cross-probe-button"
                    onClick={() => navigate(`/project/${encodeURIComponent(key)}/${location.pathname.includes("/schematic") ? "board" : "schematic"}`)}
                    title="Cross-probe the shared selection in the counterpart editor (Shift+X)"
                  >
                    Cross-probe ⇄
                  </button>
                )}
                {(selection.ref || selection.net) && (
                  <button type="button" className="selection-chip" onClick={() => setSelection({ ref: null, net: null })} title="Clear shared selection (Esc)">
                    {selection.ref ?? selection.net}
                  </button>
                )}
                {AUX_TABS.map((item) => {
                  const Icon = item.icon;
                  return <NavLink key={item.to} to={`/project/${key}/${item.to}`} className="workspace-aux-link"><Icon aria-hidden />{item.label}</NavLink>;
                })}
              </div>
            </nav>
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
                <Route path="*" element={<Navigate to="schematic" replace />} />
              </Routes>
            </div>
            <BottomPanel projectKey={key} eventVersion={eventVersion} open={bottomOpen} onToggle={() => setBottomOpen((value) => !value)} />
          </main>
          {toast && <div role="status" className="toast ui-card">{toast}</div>}
        </div>
        </AutosaveContext.Provider>
      </WorkspaceSelectionContext.Provider>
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
