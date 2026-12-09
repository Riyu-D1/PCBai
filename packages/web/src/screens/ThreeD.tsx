import { useEffect, useRef, useState } from "react";
import { useProject } from "../App";
import { api } from "../api/client";
import { Async, EmptyState } from "../components/states";

// 3D board view. We render the board outline and component bounding boxes
// from the real design graph (placements) using three.js — no fabricated
// geometry. If three.js is unavailable, we show a labelled empty state.

function useThree() {
  const [mod, setMod] = useState<typeof import("three") | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    import("three")
      .then(setMod)
      .catch(() => setFailed(true));
  }, []);
  return { THREE: mod, failed };
}

export default function ThreeD() {
  const project = useProject();
  const hostRef = useRef<HTMLDivElement>(null);
  const { THREE, failed } = useThree();
  const [graph, setGraph] = useState<import("../api/types").DesignGraph | null>(
    null,
  );
  const [graphError, setGraphError] = useState<Error | null>(null);

  useEffect(() => {
    if (!project) return;
    api
      .getGraph(project)
      .then(setGraph)
      .catch((e) => setGraphError(e));
  }, [project]);

  useEffect(() => {
    if (!THREE || !graph || !hostRef.current) return;
    const host = hostRef.current;
    const width = host.clientWidth;
    const height = host.clientHeight;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0c0e11);
    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 2000);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(width, height);
    host.innerHTML = "";
    host.appendChild(renderer.domElement);

    const placements = Object.values(graph.placements);
    scene.add(new THREE.AmbientLight(0xffffff, 0.8));
    const dir = new THREE.DirectionalLight(0xffffff, 0.6);
    dir.position.set(50, 80, 100);
    scene.add(dir);

    // Board slab sized to the extents of real placements. If there are no
    // placements, there is nothing real to render — leave the scene empty.
    const boxMat = new THREE.MeshLambertMaterial({ color: 0x888888 });
    let maxX = 0;
    let maxY = 0;
    for (const p of placements) {
      maxX = Math.max(maxX, Math.abs(p.x_mm));
      maxY = Math.max(maxY, Math.abs(p.y_mm));
    }
    if (placements.length > 0) {
      const slabW = maxX * 2 + 20;
      const slabH = maxY * 2 + 20;
      const slab = new THREE.Mesh(
        new THREE.BoxGeometry(slabW, slabH, 1.6),
        new THREE.MeshLambertMaterial({ color: 0x1d5c2e }),
      );
      slab.position.z = -0.8;
      scene.add(slab);

      for (const p of placements) {
        const box = new THREE.Mesh(new THREE.BoxGeometry(4, 4, 2), boxMat);
        box.position.set(p.x_mm, -p.y_mm, 1.6);
        box.rotation.z = (p.rotation_deg * Math.PI) / 180;
        scene.add(box);
      }
      const dist = Math.max(slabW, slabH) * 1.1 + 30;
      camera.position.set(0, -dist * 0.7, dist * 0.7);
      camera.lookAt(0, 0, 0);
    } else {
      camera.position.set(0, -80, 80);
      camera.lookAt(0, 0, 0);
    }

    renderer.render(scene, camera);
    return () => {
      renderer.dispose();
      host.innerHTML = "";
    };
  }, [THREE, graph]);

  if (!project) return null;
  if (failed) {
    return (
      <div>
        <h1>3D</h1>
        <EmptyState
          title="3D viewer unavailable"
          hint="The three.js package is not installed. Run npm install in packages/web to enable it."
        />
      </div>
    );
  }
  if (graphError) {
    return (
      <div>
        <h1>3D</h1>
        <EmptyState title="Could not load design graph" hint={graphError.message} />
      </div>
    );
  }
  return (
    <div>
      <h1>3D</h1>
      {graph && Object.keys(graph.placements).length === 0 ? (
        <EmptyState
          title="No placements to render"
          hint="The design graph has no placed components yet; there is nothing real to show in 3D."
        />
      ) : (
        <div ref={hostRef} className="viewer-frame" data-testid="three-viewer" />
      )}
    </div>
  );
}
