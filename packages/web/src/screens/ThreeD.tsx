import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { useProject } from "../App";
import { useWorkspaceSelection } from "../workspaceSelection";
import { api, ApiError, fetchAuthorized } from "../api/client";
import type { FootprintModelReport, Placement } from "../api/types";
import { EmptyState } from "../components/states";

type Status = "loading" | "ready" | "missing" | "error";

export default function ThreeD() {
  const project = useProject();
  const workspaceSelection = useWorkspaceSelection();
  const hostRef = useRef<HTMLDivElement>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const placementsRef = useRef<Record<string, Placement>>({});
  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState<string | null>(null);
  const [highlightRef, setHighlightRef] = useState("");
  const [highlightMessage, setHighlightMessage] = useState<string | null>(null);
  const [modelRows, setModelRows] = useState<FootprintModelReport[]>([]);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (!project) return;
    let cancelled = false;
    Promise.all([api.getGraph(project), api.get3dFootprintModels(project)])
      .then(([graph, rows]) => {
        if (cancelled) return;
        placementsRef.current = graph.placements;
        setModelRows(rows);
        setModelsError(null);
      })
      .catch((exc) => {
        if (!cancelled) setModelsError(exc instanceof Error ? exc.message : "model report failed");
      });
    return () => {
      cancelled = true;
    };
  }, [project, reload]);

  useEffect(() => {
    const hostElement = hostRef.current;
    if (!project || !hostElement) return;
    let cancelled = false;
    let renderer: THREE.WebGLRenderer | null = null;
    let controls: OrbitControls | null = null;
    let resizeObserver: ResizeObserver | null = null;
    let resizeRenderer: (() => void) | null = null;
    let frame = 0;
    setStatus("loading");
    setError(null);

    (async () => {
      try {
        const response = await fetchAuthorized(api.modelUrl(project));
        const buffer = await response.arrayBuffer();
        if (cancelled) return;

        const host = hostElement;
        const width = host.clientWidth || 800;
        const height = host.clientHeight || 480;
        const scene = new THREE.Scene();
        scene.background = new THREE.Color(0x0c0e11);
        // KiCad GLB exports are in metres, so a 90 mm board is only 0.09 units wide.
        const camera = new THREE.PerspectiveCamera(45, width / height, 0.0001, 100);
        renderer = new THREE.WebGLRenderer({ antialias: true });
        renderer.setSize(width, height);
        host.innerHTML = "";
        host.appendChild(renderer.domElement);
        resizeRenderer = () => {
          if (!renderer) return;
          const nextWidth = host.clientWidth;
          const nextHeight = host.clientHeight;
          if (!nextWidth || !nextHeight) return;
          renderer.setSize(nextWidth, nextHeight);
          camera.aspect = nextWidth / nextHeight;
          camera.updateProjectionMatrix();
        };
        if (typeof ResizeObserver !== "undefined") {
          resizeObserver = new ResizeObserver(resizeRenderer);
          resizeObserver.observe(host);
        }
        window.addEventListener("resize", resizeRenderer);
        scene.add(new THREE.AmbientLight(0xffffff, 0.75));
        const directional = new THREE.DirectionalLight(0xffffff, 1.1);
        directional.position.set(60, -80, 120);
        scene.add(directional);

        const loader = new GLTFLoader();
        const gltf = await new Promise<{ scene: THREE.Group }>((resolve, reject) => {
          loader.parse(buffer, "", resolve, reject);
        });
        scene.add(gltf.scene);
        const bounds = new THREE.Box3().setFromObject(gltf.scene);
        const center = bounds.getCenter(new THREE.Vector3());
        const size = bounds.getSize(new THREE.Vector3());
        const radius = Math.max(size.x, size.y, size.z, 0.02);
        camera.position.set(center.x + radius * 0.7, center.y - radius, center.z + radius * 0.8);
        camera.lookAt(center);
        controls = new OrbitControls(camera, renderer.domElement);
        controls.target.copy(center);
        controls.update();
        cameraRef.current = camera;
        controlsRef.current = controls;
        sceneRef.current = scene;

        const animate = () => {
          if (cancelled || !renderer) return;
          controls?.update();
          renderer.render(scene, camera);
          frame = requestAnimationFrame(animate);
        };
        animate();
        setStatus("ready");
      } catch (exc) {
        if (cancelled) return;
        const messageText = exc instanceof Error ? exc.message : "3D model failed to load";
        if ((exc instanceof ApiError && exc.status === 404) || messageText.includes("404")) {
          setStatus("missing");
        } else {
          setStatus("error");
          setError(messageText);
        }
      }
    })();

    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      resizeObserver?.disconnect();
      if (resizeRenderer) window.removeEventListener("resize", resizeRenderer);
      controls?.dispose();
      renderer?.dispose();
      hostElement.innerHTML = "";
    };
  }, [project, reload]);

  function preset(view: "top" | "bottom" | "iso") {
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!camera || !controls) return;
    const target = controls.target.clone();
    const radius = Math.max(0.06, camera.position.distanceTo(target));
    if (view === "top") camera.position.set(target.x, target.y, target.z + radius);
    if (view === "bottom") camera.position.set(target.x, target.y, target.z - radius);
    if (view === "iso") camera.position.set(target.x + radius * 0.7, target.y - radius * 0.7, target.z + radius * 0.7);
    camera.lookAt(target);
    controls.update();
  }

  useEffect(() => {
    const sharedRef = workspaceSelection.selection.ref;
    if (sharedRef && status === "ready") {
      setHighlightRef(sharedRef);
      highlightReference(sharedRef);
    } else if (!sharedRef) {
      setHighlightRef("");
      clearReferenceHighlight();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceSelection.selection.ref, status]);

  function clearReferenceHighlight() {
    const scene = sceneRef.current;
    if (!scene) return;
    const previous = scene.getObjectByName("pcbai-reference-highlight");
    if (previous) scene.remove(previous);
    scene.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      const original = mesh.userData.pcbaiOriginalMaterial as THREE.Material | undefined;
      if (original) {
        mesh.material = original;
        delete mesh.userData.pcbaiOriginalMaterial;
      }
    });
    setHighlightMessage(null);
  }

  function highlightReference(refValue?: string) {
    const scene = sceneRef.current;
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    const ref = (refValue ?? highlightRef).trim();
    if (!scene || !ref) return;
    workspaceSelection.selectComponent(ref);
    const previous = scene.getObjectByName("pcbai-reference-highlight");
    if (previous) scene.remove(previous);

    const needle = ref.toLowerCase();
    let meshMatches = 0;
    const namedNode = scene.getObjectByName(ref);
    scene.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      const original = mesh.userData.pcbaiOriginalMaterial as THREE.Material | undefined;
      if (original) {
        mesh.material = original;
      } else {
        mesh.userData.pcbaiOriginalMaterial = mesh.material;
      }
      let ancestor: THREE.Object3D | null = object;
      let belongsToRef = false;
      while (ancestor) {
        if (ancestor.name.toLowerCase().includes(needle)) {
          belongsToRef = true;
          break;
        }
        ancestor = ancestor.parent;
      }
      if (belongsToRef) {
        meshMatches += 1;
        const material = (mesh.material as THREE.MeshStandardMaterial).clone();
        material.emissive?.setHex(0x554400);
        material.emissiveIntensity = 0.9;
        mesh.material = material;
      }
    });

    const placement = placementsRef.current[ref];
    if (!namedNode && !placement) {
      setHighlightMessage(meshMatches ? `Highlighted ${meshMatches} mesh(es) named for ${ref}.` : `No placement or GLB node is available for ${ref}.`);
      return;
    }

    const position = new THREE.Vector3();
    if (namedNode) {
      namedNode.getWorldPosition(position);
    } else if (placement) {
      // Fallback for GLB exports that omit footprint node names. KiCad writes
      // millimetres while glTF units are metres.
      const z = placement.side === "Bottom" ? -0.0018 : 0.0018;
      position.set(placement.x_mm / 1000, placement.y_mm / 1000, z);
    }
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(0.0018, 24, 16),
      new THREE.MeshBasicMaterial({ color: 0xffe36e, transparent: true, opacity: 0.88 }),
    );
    marker.name = "pcbai-reference-highlight";
    marker.position.copy(position);
    scene.add(marker);
    if (camera && controls) {
      const offset = camera.position.clone().sub(controls.target);
      controls.target.copy(position);
      camera.position.copy(position.clone().add(offset));
      controls.update();
    }
    setHighlightMessage(`Highlighted ${ref} at ${placement.x_mm.toFixed(2)}, ${placement.y_mm.toFixed(2)} mm.`);
  }

  async function exportModel() {
    if (!project) return;
    setError(null);
    try {
      await api.export3dModel(project);
      setStatus("loading");
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "GLB export failed");
    }
  }

  if (!project) return null;
  const missingRows = modelRows.filter((row) => row.missing);
  return (
    <div>
      <h1>3D</h1>
      {status === "missing" ? (
        <div>
          <EmptyState
            title="board.glb is missing"
            hint="No exported GLB artifact exists for this project. Export uses kicad-cli pcb export glb with substituted models, tracks and zones; it is not fabricated by the web app."
          />
          <button type="button" onClick={exportModel}>Export board.glb with kicad-cli</button>
          {error && <p role="alert">{error}</p>}
        </div>
      ) : status === "error" ? (
        <EmptyState title="3D model failed to load" hint={error ?? "unknown loader error"} />
      ) : (
        <div className="split-view">
          <div className="viewer-column">
            <div className="button-row">
              <button type="button" onClick={() => preset("top")}>Top</button>
              <button type="button" onClick={() => preset("bottom")}>Bottom</button>
              <button type="button" onClick={() => preset("iso")}>Iso</button>
              <input aria-label="Highlight reference" value={highlightRef} onChange={(event) => setHighlightRef(event.target.value)} placeholder="Ref, e.g. U1" />
              <button type="button" onClick={() => highlightReference()}>Highlight</button>
            </div>
            {highlightMessage && <p role="status">{highlightMessage}</p>}
            {status === "loading" && <div className="state-box" data-testid="three-loading">Loading 3D model…</div>}
            <div ref={hostRef} className={`viewer-frame${status === "ready" ? "" : " is-hidden"}`} data-testid="three-viewer" />
          </div>
          <aside className="side-panel">
            <h2>Footprint model sources</h2>
            {modelsError && <p role="alert">{modelsError}</p>}
            {missingRows.length === 0 ? (
              <EmptyState title="No missing footprint models" hint="Every footprint either has no declared model requirement or resolves a declared model path." />
            ) : (
              <table data-testid="missing-models">
                <thead>
                  <tr><th>Ref</th><th>Declared model</th><th>Status</th><th /></tr>
                </thead>
                <tbody>
                  {missingRows.map((row) => (
                    <tr key={row.ref}>
                      <td>{row.ref}</td>
                      <td>{row.models.length === 0 ? "no model declared" : row.models.map((model) => model.path).join(", ")}</td>
                      <td>{row.models.length === 0 || row.models.some((model) => !model.exists) ? "missing" : "resolved"}</td>
                      <td><button type="button" onClick={() => { setHighlightRef(row.ref); highlightReference(row.ref); }}>Highlight</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="muted">Model presence is computed from the footprint `model` paths in the KiCad board file, not inferred from exported GLB mesh names.</p>
          </aside>
        </div>
      )}
    </div>
  );
}
