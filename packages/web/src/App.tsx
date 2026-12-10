import { NavLink, Navigate, Route, Routes, useParams } from "react-router-dom";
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
import AuthGate from "./components/AuthGate";
import CommandPalette from "./components/CommandPalette";

export const ProjectContext = createContext<string | null>(null);

export function useProject(): string | null {
  return useContext(ProjectContext);
}

const NAV = [
  { to: "overview", label: "Overview" },
  { to: "schematic", label: "Schematic" },
  { to: "board", label: "Board" },
  { to: "3d", label: "3D" },
  { to: "bom", label: "BOM & Parts" },
  { to: "gate", label: "Order gate" },
  { to: "fab-review", label: "Fab review" },
  { to: "journal", label: "Journal" },
  { to: "agents", label: "Agents" },
];

function ProjectLayout() {
  const { name } = useParams<{ name: string }>();
  if (!name) return <Navigate to="/projects" replace />;
  return (
    <ProjectContext.Provider value={name}>
      <div className="layout">
        <nav>
          <NavLink to="/projects" style={{ fontWeight: 700, color: "#fff" }}>
            PCBai
          </NavLink>
          <div style={{ fontSize: "0.75rem", color: "#667", padding: "0.3rem 0.6rem" }}>
            {name}
          </div>
          <CommandPalette project={name} />
          {NAV.map((item) => (
            <NavLink key={item.to} to={`/project/${name}/${item.to}`}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <main>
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
            <Route path="*" element={<Navigate to="overview" replace />} />
          </Routes>
        </main>
      </div>
    </ProjectContext.Provider>
  );
}

export default function App() {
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
