import * as THREE from "three";

type MaterialDefinition = {
  extensions?: Record<string, unknown>;
};
type Parser = { json: { materials?: MaterialDefinition[] } };

/** Viewer-only approximation of the simulator's glass shader. No source writes. */
export function createPreviewMaterialPlugin(parser: Parser) {
  const glass = (index: number) => {
    const extensions = parser.json.materials?.[index]?.extensions;
    return Boolean(
      extensions &&
        ("ASOBO_material_glass_v2" in extensions ||
          "ASOBO_material_glass" in extensions),
    );
  };
  return {
    name: "UAP_preview_msfs_glass",
    getMaterialType: (index: number) =>
      glass(index) ? THREE.MeshPhysicalMaterial : null,
    extendMaterialParams: (
      index: number,
      params: THREE.MeshPhysicalMaterialParameters,
    ) => {
      if (!glass(index)) return null;
      // GLTFLoader applies alphaMode after calling this hook. Apply our policy
      // asynchronously, before it constructs the material, so BLEND cannot
      // overwrite transmission's required depth/opacity settings.
      return Promise.resolve().then(() => {
        // Retain loader-supplied color, textures, roughness and sidedness.
        params.opacity = 1;
        params.transparent = false;
        params.depthWrite = true;
        params.transmission = 0.7;
        params.ior = 1.5;
        params.thickness = 0.006;
      });
    },
  };
}
