import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { useProject } from "../App";
import { api, ApiError, fetchAuthorized } from "../api/client";
import { EmptyState } from "../components/states";

type Status = "loading" | "ready" | "missing" | "error";

export default function ThreeD() {
  const project = useProject();
  const hostRef = useRef<HTMLDivElement>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState<string | null>(null);
  const [highlightRef, setHighlightRef] = useState("");
  const [highlightMessage, setHighlightMessage] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (!project || !hostRef.current) return;
    let cancelled = false;
    let renderer: THREE.WebGLRenderer | null = null;
    let controls: OrbitControls | null = null;
    let frame = 0;
    setStatus("loading");
    setError(null);

    (async () => {
      try {
        const response = await fetchAuthorized(api.modelUrl(project));
        const buffer = await response.arrayBuffer();
        if (cancelled || !hostRef.current) return;

        const host = hostRef.current;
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
      controls?.dispose();
      renderer?.dispose();
      if (hostRef.current) hostRef.current.innerHTML = "";
    };
  }, [project, reload]);

  function preset(view: "top" | "bottom" | "iso") {
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!camera || !controls) return;
    const target = controls.target.clone();
    const radius = Math.max(60, camera.position.distanceTo(target));
    if (view === "top") camera.position.set(target.x, target.y, target.z + radius);
    if (view === "bottom") camera.position.set(target.x, target.y, target.z - radius);
    if (view === "iso") camera.position.set(target.x + radius * 0.7, target.y - radius * 0.7, target.z + radius * 0.7);
    camera.lookAt(target);
    controls.update();
  }

  function highlight() {
    const scene = sceneRef.current;
    if (!scene || !highlightRef.trim()) return;
    const needle = highlightRef.trim().toLowerCase();
    let matched = 0;
    scene.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      const material = mesh.material as THREE.MeshStandardMaterial;
      if (material?.emissive) material.emissive.setHex(0x000000);
      if (object.name.toLowerCase().includes(needle)) {
        matched += 1;
        if (material?.emissive) material.emissive.setHex(0x444400);
      }
    });
    setHighlightMessage(matched ? `Highlighted ${matched} mesh(es) named for ${highlightRef}.` : `No GLB mesh name contains ${highlightRef}; the exported model does not expose that reference.`);
  }

  async function exportModel() {
    if (!project) return;
    setError(null);
    try {
      await api.export3dModel(project);
      setReload((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "GLB export failed");
    }
  }

  if (!project) return null;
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
        <div>
          <div className="button-row">
            <button type="button" onClick={() => preset("top")}>Top</button>
            <button type="button" onClick={() => preset("bottom")}>Bottom</button>
            <button type="button" onClick={() => preset("iso")}>Iso</button>
            <input aria-label="Highlight reference" value={highlightRef} onChange={(event) => setHighlightRef(event.target.value)} placeholder="Ref, e.g. U1" />
            <button type="button" onClick={highlight}>Highlight</button>
          </div>
          {highlightMessage && <p role="status">{highlightMessage}</p>}
          <div ref={hostRef} className="viewer-frame" data-testid="three-viewer" />
          <p className="muted">Missing 3D model reporting is unavailable because the GLB does not preserve a reliable per-footprint model-source manifest.</p>
        </div>
      )}
    </div>
  );
}
