import { useProject } from "../App";
import { api } from "../api/client";
import KiCanvasEmbed from "../components/KiCanvasEmbed";

export default function Schematic() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>Schematic</h1>
      <KiCanvasEmbed kind="schematic" src={api.schematicUrl(project)} />
    </div>
  );
}
