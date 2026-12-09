import { useProject } from "../App";
import { api } from "../api/client";
import KiCanvasEmbed from "../components/KiCanvasEmbed";

export default function Board() {
  const project = useProject();
  if (!project) return null;
  return (
    <div>
      <h1>Board</h1>
      <KiCanvasEmbed kind="board" src={api.boardUrl(project)} />
    </div>
  );
}
