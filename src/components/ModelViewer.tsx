import { useEffect, useRef, useState } from "react";
import { Box, RotateCcw, Move3D, AlertCircle } from "lucide-react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import type { AssetReport } from "../core/types";
import type { Texts } from "../i18n";
import { createPreviewResources } from "./previewResources";
import { createPreviewMaterialPlugin } from "./previewMaterials";
function release(object: THREE.Object3D) {
  const textures = new Set<THREE.Texture>();
  object.traverse((child) => {
    if (child instanceof THREE.Mesh) {
      child.geometry.dispose();
      const materials = Array.isArray(child.material)
        ? child.material
        : [child.material];
      for (const m of materials) {
        for (const value of Object.values(m))
          if (value instanceof THREE.Texture) textures.add(value);
        m.dispose();
      }
    }
  });
  textures.forEach((t) => t.dispose());
}
export default function ModelViewer({
  asset,
  t,
}: {
  asset: AssetReport | null;
  t: Texts;
}) {
  const host = useRef<HTMLDivElement>(null),
    reset = useRef<() => void>(() => {});
  const [state, setState] = useState<"empty" | "loading" | "ready" | "error">(
    "empty",
  );
  const [detail, setDetail] = useState("");
  const [clips, setClips] = useState<string[]>([]);
  const [clip, setClip] = useState("");
  const [position, setPosition] = useState(50);
  const pose = useRef<(name: string, position: number) => void>(() => {});
  useEffect(() => {
    setClips([]);
    setClip("");
    setPosition(50);
    pose.current = () => {};
    if (!asset?.previewPath || !host.current) {
      setState("empty");
      return;
    }
    const container = host.current;
    let resources: ReturnType<typeof createPreviewResources> | undefined;
    let disposed = false,
      frame = 0;
    let renderer: THREE.WebGLRenderer | null = null,
      controls: OrbitControls | null = null,
      observer: ResizeObserver | null = null;
    const scene = new THREE.Scene();
    let environment: THREE.WebGLRenderTarget | undefined;
    const draw = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!disposed && renderer) renderer.render(scene, camera);
      });
    };
    const camera = new THREE.PerspectiveCamera(38, 1, 0.01, 10000);
    const onKey = (e: KeyboardEvent) => {
      if (!controls) return;
      if (e.key === "Home") {
        e.preventDefault();
        reset.current();
        return;
      }
      const offset = camera.position.clone().sub(controls.target);
      if (["ArrowLeft", "ArrowRight"].includes(e.key))
        offset.applyAxisAngle(
          new THREE.Vector3(0, 1, 0),
          e.key === "ArrowLeft" ? 0.12 : -0.12,
        );
      else if (["ArrowUp", "ArrowDown"].includes(e.key))
        offset.y +=
          e.key === "ArrowUp" ? offset.length() * 0.1 : -offset.length() * 0.1;
      else if (["+", "=", "-"].includes(e.key))
        offset.multiplyScalar(e.key === "-" ? 1.1 : 0.9);
      else return;
      e.preventDefault();
      camera.position.copy(controls.target).add(offset);
      controls.update();
      draw();
    };
    const onLost = (e: Event) => {
      e.preventDefault();
      setDetail("WebGL context lost");
      setState("error");
    };
    setState("loading");
    setDetail("");
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.2;
      const pmrem = new THREE.PMREMGenerator(renderer);
      const room = new RoomEnvironment();
      environment = pmrem.fromScene(room, 0.04);
      scene.environment = environment.texture;
      room.dispose();
      pmrem.dispose();
      container.appendChild(renderer.domElement);
      renderer.domElement.addEventListener("webglcontextlost", onLost);
      controls = new OrbitControls(camera, renderer.domElement);
      controls.addEventListener("change", draw);
      controls.enableDamping = false;
      scene.add(new THREE.HemisphereLight(0xe7f3ff, 0x526071, 2.5));
      const light = new THREE.DirectionalLight(0xffffff, 3);
      light.position.set(12, 20, 10);
      scene.add(light);
      const rim = new THREE.DirectionalLight(0x82c9ff, 2);
      rim.position.set(-12, 6, -8);
      scene.add(rim);
      resources = createPreviewResources(asset.files);
      const preview = resources.get(asset.previewPath);
      const base = preview.path.slice(0, preview.path.lastIndexOf("/") + 1);
      const manager = new THREE.LoadingManager();
      // GLTFLoader already prepends parseAsync's resource path to external URIs.
      manager.setURLModifier((uri) => resources!.resolve(uri));
      const loader = new GLTFLoader(manager);
      loader.register(createPreviewMaterialPlugin);
      const currentResources = resources;
      loader.register((parser) => ({
        name: "UAP_selected_embedded_images",
        beforeRoot: () => currentResources.prepare(parser, base),
      }));
      void loader
        .parseAsync(new Uint8Array(preview.bytes).buffer, base)
        .then((gltf) => {
          if (disposed) {
            release(gltf.scene);
            return;
          }
          scene.add(gltf.scene);
          const mixer = new THREE.AnimationMixer(gltf.scene);
          setClips(gltf.animations.map((animation) => animation.name));
          pose.current = (name, value) => {
            mixer.stopAllAction();
            const animation = gltf.animations.find((a) => a.name === name);
            if (animation) {
              const action = mixer.clipAction(animation);
              action.reset().setLoop(THREE.LoopOnce, 1);
              action.clampWhenFinished = true;
              action.play();
              mixer.setTime((animation.duration * value) / 100);
            }
            draw();
          };
          const bounds = new THREE.Box3().setFromObject(gltf.scene),
            size = bounds.getSize(new THREE.Vector3()),
            center = bounds.getCenter(new THREE.Vector3());
          const length = Math.max(size.x, size.y, size.z, 1);
          if (!Number.isFinite(length) || bounds.isEmpty())
            throw new Error("Empty or invalid geometry");
          const grid = new THREE.GridHelper(
            length * 2.5,
            30,
            0x35475c,
            0x202e40,
          );
          const grounded = asset.files.some((file) =>
            /(^|\/)wheel-ground-report\.json$/i.test(file.path),
          );
          // Calibrated SimObjects use a real zero-elevation apron. Do not move
          // the grid under a floating model and disguise a grounding error.
          grid.position.set(center.x, grounded ? 0 : bounds.min.y - length * 0.003, center.z);
          scene.add(grid);
          reset.current = () => {
            camera.position
              .copy(center)
              .add(
                new THREE.Vector3(length * 1.1, length * 0.6, length * 1.15),
              );
            camera.near = length / 1000;
            camera.far = length * 100;
            camera.updateProjectionMatrix();
            controls!.target.copy(center);
            controls!.update();
            draw();
          };
          reset.current();
          setState("ready");
        })
        .catch((error) => {
          if (!disposed) {
            setDetail(error instanceof Error ? error.message : String(error));
            setState("error");
          }
        });
      observer = new ResizeObserver(() => {
        if (!renderer) return;
        const { width, height } = container.getBoundingClientRect();
        renderer.setSize(Math.max(width, 1), Math.max(height, 1));
        camera.aspect = Math.max(width, 1) / Math.max(height, 1);
        camera.updateProjectionMatrix();
        draw();
      });
      observer.observe(container);
      container.addEventListener("keydown", onKey);
    } catch (error) {
      setDetail(error instanceof Error ? error.message : String(error));
      setState("error");
    }
    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      observer?.disconnect();
      controls?.dispose();
      container.removeEventListener("keydown", onKey);
      release(scene);
      environment?.dispose();
      scene.traverse((o) => {
        if (o instanceof THREE.LineSegments) {
          o.geometry.dispose();
          (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) =>
            m.dispose(),
          );
        }
      });
      if (renderer) {
        renderer.domElement.removeEventListener("webglcontextlost", onLost);
        renderer.dispose();
        renderer.forceContextLoss();
        renderer.domElement.remove();
      }
      resources?.dispose();
      reset.current = () => {};
      pose.current = () => {};
    };
  }, [asset]);
  return (
    <section className="panel viewer-panel">
      <div className="viewer-heading">
        <h2>
          <Box size={17} />
          {t.previewTitle}
        </h2>
        <span className="tag">{t.previewTag}</span>
      </div>
      <div className="viewport-wrap">
        <div
          className="viewport"
          ref={host}
          tabIndex={0}
          aria-label={t.viewportLabel}
        />
        {state !== "ready" && (
          <div className="viewport-overlay">
            {state === "empty" ? (
              <>
                <BridgeIllustration />
                <h3>{t.previewWait}</h3>
                <p>{t.previewHint}</p>
              </>
            ) : state === "loading" ? (
              <>
                <div className="spinner" />
                <p>{t.previewBusy}</p>
              </>
            ) : (
              <>
                <AlertCircle size={32} />
                <h3>{t.previewError}</h3>
                <p className="technical-error">{detail}</p>
              </>
            )}
          </div>
        )}
        <span className="axis-label">
          Y ↑ <span>X / Z</span>
        </span>
      </div>
      <div className="viewer-toolbar">
        <span>
          <Move3D size={14} />
          {t.previewControls}
        </span>
        <button
          className="text-button"
          disabled={state !== "ready"}
          onClick={() => reset.current()}
        >
          <RotateCcw size={14} />
          {t.reset}
        </button>
      </div>
      <p className="viewer-note">{t.previewDisclaimer}</p>
      {state === "ready" && clips.length > 0 && (
        <div className="asset-summary">
          <label>
            {t.animationCheck}
            <select
              value={clip}
              onChange={(e) => {
                setClip(e.target.value);
                setPosition(50);
                pose.current(e.target.value, 50);
              }}
            >
              <option value="">{t.animationRest}</option>
              {clips.map((name) => (
                <option key={name} value={name}>
                  {name.replace(/^UAP_Hood_/, "").replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t.animationPosition} {position}%{" "}
            <input
              type="range"
              min="0"
              max="100"
              value={position}
              disabled={!clip}
              onChange={(e) => {
                const value = Number(e.target.value);
                setPosition(value);
                pose.current(clip, value);
              }}
            />
          </label>
        </div>
      )}
    </section>
  );
}
function BridgeIllustration() {
  return (
    <svg
      className="bridge-illustration"
      viewBox="0 0 460 200"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M35 158 234 190 430 135M35 137 234 169 430 114M55 106 255 138 450 83M77 83 276 115 445 67"
        stroke="#263649"
      />
      <g stroke="#54718c" strokeWidth="1.5">
        <path d="m72 75 240 34 68-34-235-30Z" fill="#152333" />
        <path d="M72 75v56l240 35v-57M312 166l68-37V75" />
        <path d="m84 83 215 30v37L84 121Z" fill="#1a3042" />
        <path d="m128 89 0 38m44-32v38m44-32v38m44-32v38M84 121l44-32 44 44 44-32 44 44 39-32" />
        <path d="m306 104 22 3 52-26m-52 26v57M119 138v31l15 3v-31m134 18v24l17 3v-24" />
        <ellipse cx="126" cy="173" rx="9" ry="12" fill="#101c2b" />
        <ellipse cx="279" cy="186" rx="9" ry="12" fill="#101c2b" />
      </g>
      <path d="m69 71 245 35" stroke="#159fff" strokeWidth="2" />
      <circle cx="314" cy="106" r="3" fill="#159fff" />
    </svg>
  );
}
