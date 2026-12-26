import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { createPreviewMaterialPlugin } from "./previewMaterials";

describe("MSFS preview glass", () => {
  it("survives the real loader's alphaMode processing", async () => {
    const document = {
      asset: { version: "2.0" },
      scene: 0,
      scenes: [{ nodes: [] }],
      nodes: [],
      materials: [
        {
          alphaMode: "BLEND",
          pbrMetallicRoughness: {
            baseColorFactor: [0.115, 0.255, 0.365, 0.01],
            roughnessFactor: 0.055,
            metallicFactor: 0,
          },
          extensions: { ASOBO_material_glass_v2: {} },
        },
      ],
    };
    const bytes = JSON.stringify(document);
    const loader = new GLTFLoader();
    loader.register(createPreviewMaterialPlugin);
    const gltf = await loader.parseAsync(bytes, "");
    const material = await gltf.parser.getDependency("material", 0);
    expect(material).toBeInstanceOf(THREE.MeshPhysicalMaterial);
    expect(material).toMatchObject({
      opacity: 1,
      transparent: false,
      depthWrite: true,
      transmission: 0.7,
      roughness: 0.055,
    });
    expect(JSON.stringify(document)).toBe(bytes);
    material.dispose();
  });
  it("interprets custom glass without changing imported material data", async () => {
    const json = {
      materials: [{ extensions: { ASOBO_material_glass_v2: {} } }],
    };
    const before = JSON.stringify(json);
    const plugin = createPreviewMaterialPlugin({ json });
    const params = {
      opacity: 0.01,
      roughness: 0.055,
      color: new THREE.Color(0.115, 0.255, 0.365),
    };
    const color = params.color.clone();
    const completion = plugin.extendMaterialParams(0, params);
    Object.assign(params, { transparent: true, depthWrite: false });
    await completion;
    expect(plugin.getMaterialType(0)).toBe(THREE.MeshPhysicalMaterial);
    expect(params.opacity).toBe(1);
    expect(params).toMatchObject({ transparent: false, depthWrite: true });
    expect(params.roughness).toBe(0.055);
    expect(params.color.equals(color)).toBe(true);
    expect(JSON.stringify(json)).toBe(before);
  });
  it("leaves ordinary opaque and rubber materials unchanged", () => {
    const plugin = createPreviewMaterialPlugin({ json: { materials: [{}] } });
    const params = { opacity: 1, roughness: 0.9, metalness: 0 };
    plugin.extendMaterialParams(0, params);
    expect(plugin.getMaterialType(0)).toBeNull();
    expect(params).toEqual({ opacity: 1, roughness: 0.9, metalness: 0 });
  });
});
