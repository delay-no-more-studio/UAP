import { it, expect } from "vitest";
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import {
  dirname,
  isAbsolute,
  join,
  posix,
  relative,
  resolve,
  sep,
} from "node:path";
import { inspectAssets } from "./assets";
import { analyzeAirport } from "./airport";
import { createPatchDraft, createSimObjectOverrideDraft } from "./patch";
import { relativePath } from "./shared";
import type { SourceFile } from "./types";

const directory = process.env.UAP_ASSET_DIR;
const zgszDirectory = process.env.UAP_ZGSZ_ASSET_DIR;
const draftOutput = process.env.UAP_DRAFT_OUTPUT;
const overrideDraftOutput = process.env.UAP_OVERRIDE_DRAFT_OUTPUT;
const zsamSource = process.env.UAP_ZSAM_ASSET_DIR;
const zsamPrepared = process.env.UAP_ZSAM_PREPARED_ROOT;
const alternatePreview = process.env.UAP_UNRIGGED_BLEND_OUTPUT;
const alternateRig = process.env.UAP_RIGGED_BLEND_OUTPUT;

it.skipIf(!alternatePreview || !alternateRig || !zgszDirectory)(
  "imports non-J19 geometry and builds an override draft for a non-J19 native rig",
  async () => {
    function readAssets(root: string, subfolder = ""): SourceFile[] {
      return readdirSync(join(root, subfolder), {
        withFileTypes: true,
      }).flatMap((entry) => {
        const path = subfolder ? `${subfolder}/${entry.name}` : entry.name;
        return entry.isDirectory()
          ? readAssets(root, path)
          : [{ path, bytes: new Uint8Array(readFileSync(join(root, path))) }];
      });
    }
    const [preview, rigged, target] = await Promise.all([
      inspectAssets(readAssets(alternatePreview!)),
      inspectAssets(readAssets(alternateRig!)),
      inspectAssets(readAssets(zgszDirectory!)),
    ]);
    expect(preview).toMatchObject({
      kind: "preview",
      previewPath: "jetway.glb",
      ready: false,
    });
    expect(rigged.ready, JSON.stringify(rigged.issues)).toBe(true);
    const draft = await createSimObjectOverrideDraft(
      rigged,
      target,
      "ZGSZ-JETWAY",
      "Airplanes",
      "ZGSZ",
    );
    expect(
      draft.files.some(({ path }) => path.endsWith("/model/jetway.gltf")),
    ).toBe(true);
  },
);

it.skipIf(!zsamSource || !zsamPrepared).each([1, 2, 3])(
  "packages ZSAM jetway %i under its existing Landmarks path",
  async (number) => {
    function readAssets(root: string, subfolder = ""): SourceFile[] {
      return readdirSync(join(root, subfolder), {
        withFileTypes: true,
      }).flatMap((entry) => {
        const path = subfolder ? `${subfolder}/${entry.name}` : entry.name;
        return entry.isDirectory()
          ? readAssets(root, path)
          : [{ path, bytes: new Uint8Array(readFileSync(join(root, path))) }];
      });
    }
    const name = `xm_jetway${number}`;
    const [replacement, target] = await Promise.all([
      inspectAssets(
        readAssets(join(zsamPrepared!, `prepared-${number}`, "SimObject")),
      ),
      inspectAssets(readAssets(join(zsamSource!, name))),
    ]);
    for (const asset of [replacement, target]) {
      expect(asset.ready, JSON.stringify(asset.issues)).toBe(true);
    }
    const draft = await createSimObjectOverrideDraft(
      replacement,
      target,
      name,
      "Landmarks",
      "ZSAM",
    );
    const decoder = new TextDecoder();
    const config = draft.files.find(
      ({ path }) =>
        path === `PackageSources/SimObjects/Landmarks/${name}/sim.cfg`,
    );
    expect(config).toBeDefined();
    expect(decoder.decode(config!.bytes)).toContain(`title=${target.title}`);
    const definition = draft.files.find(
      ({ path }) => path === `PackageDefinitions/${draft.packageName}.xml`,
    );
    expect(decoder.decode(definition!.bytes)).toContain(
      `<OutputDir>SimObjects\\Landmarks\\${name}\\</OutputDir>`,
    );
  },
);
it.skipIf(!directory)(
  "imports the real J19 model and generates an SDK source project",
  async () => {
    const files: SourceFile[] = [];
    function walk(relative: string) {
      for (const entry of readdirSync(join(directory!, relative), {
        withFileTypes: true,
      })) {
        const path = relative ? `${relative}/${entry.name}` : entry.name;
        if (entry.isDirectory()) walk(path);
        else
          files.push({
            path,
            bytes: new Uint8Array(readFileSync(join(directory!, path))),
          });
      }
    }
    walk("");
    const asset = await inspectAssets(files);
    expect(asset.issues.filter((i) => i.severity === "error")).toEqual([]);
    expect(asset.ready).toBe(true);
    expect(asset.previewPath).toBe("model/jetway.gltf");
    expect(
      asset.issues.some((i) => i.code === "BLEND_ADAPTED_UNVERIFIED"),
    ).toBe(true);
    const bytes = files.find((f) => f.path === asset.previewPath)!.bytes;
    const gltf = JSON.parse(new TextDecoder().decode(bytes));
    expect(gltf.asset.generator).toContain("Asobo Studio MSFS2024 Blender I/O");
    expect(gltf.buffers[0].uri).toBe("jetway.bin");
    expect(gltf.meshes.length).toBeGreaterThan(0);
    expect(gltf.images.length).toBeGreaterThan(0);
    expect(gltf.textures.length).toBeGreaterThan(0);
    expect(gltf.materials.length).toBeGreaterThan(0);
    for (const material of gltf.materials) {
      expect(material.pbrMetallicRoughness?.baseColorFactor).toHaveLength(4);
      expect(material.pbrMetallicRoughness).toHaveProperty("metallicFactor");
      expect(material.pbrMetallicRoughness).toHaveProperty("roughnessFactor");
    }
    const simulatorRoot = gltf.nodes.find(
      (node: { name: string }) => node.name === "UAP_Root",
    );
    // Native IK controls are reframed to +X; source yaw is baked into children.
    expect(simulatorRoot).toBeDefined();
    expect(simulatorRoot.rotation ?? [0, 0, 0, 1]).toEqual([0, 0, 0, 1]);
    expect(simulatorRoot.scale ?? [1, 1, 1]).toEqual([1, 1, 1]);
    expect(gltf.skins.length).toBeGreaterThan(0);
    const hasServiceDoor = gltf.nodes.some(
      (node: { name: string }) => node.name === "UAP_BoardingDoor_Outer",
    );
    const clipCount = hasServiceDoor ? 9 : 8;
    expect(gltf.animations).toHaveLength(clipCount);
    expect(gltf.nodes.some((node: { name: string }) =>
      /^UAP_(PCA|GPU)_(Line|Feed|Socket|Ready|Rig|Spindle)$/.test(node.name),
    )).toBe(false);
    expect(
      gltf.animations.some(
        (clip: { name: string }) => clip.name === "UAP_Z_Linkage_Actuation",
      ),
    ).toBe(false);
    const stageTwo = gltf.nodes.find(
      (node: { name: string }) => node.name === "UAP_Telescope2",
    );
    for (const name of ["UAP_Z_Linkage_Arm_A", "UAP_Z_Linkage_LowerRail"]) {
      expect(
        stageTwo?.children?.some(
          (index: number) => gltf.nodes[index].name === name,
        ),
      ).toBe(true);
    }
    if (hasServiceDoor) {
      const door = gltf.animations.find(
        (clip: { name: string }) => clip.name === "UAP_BoardingDoor",
      );
      expect(door?.channels).toHaveLength(2);
      expect(
        gltf.nodes.filter((node: { name: string }) =>
          node.name.startsWith("UAP_Light_Tunnel"),
        ).length,
      ).toBeGreaterThan(5);
    }
    expect(
      gltf.animations.map((clip: { name: string }) => clip.name),
    ).toContain("UAP_Wheel_Rotation");
    expect(
      gltf.animations.map((clip: { name: string }) => clip.name),
    ).toContain("UAP_Wheel_Orientation");
    for (const clip of gltf.animations) {
      expect(clip.channels.length).toBeGreaterThan(0);
      if (clip.name.startsWith("UAP_Hood_")) {
        for (const channel of clip.channels) {
          expect(
            gltf.skins.some((skin: { joints: number[] }) =>
              skin.joints.includes(channel.target.node),
            ),
          ).toBe(true);
        }
      }
    }
    expect(
      gltf.nodes.some((n: { name: string }) =>
        /Gallery_J19|T3_Ground|Bay_J19_Overall/.test(n.name),
      ),
    ).toBe(false);
    const airport = await analyzeAirport(
      readFileSync("tests/fixtures/synthetic-airport.xml", "utf8"),
      "TEST",
    );
    const draft = await createPatchDraft(airport, asset);
    if (draftOutput) {
      const outputRoot = resolve(draftOutput);
      for (const file of draft.files) {
        const destination = resolve(outputRoot, file.path);
        const fromRoot = relative(outputRoot, destination);
        if (
          fromRoot === ".." ||
          fromRoot.startsWith(`..${sep}`) ||
          isAbsolute(fromRoot)
        ) {
          throw new Error(
            `SDK draft path escapes its output directory: ${file.path}`,
          );
        }
        mkdirSync(dirname(destination), { recursive: true });
        writeFileSync(destination, file.bytes);
      }
    }
    const text = (path: string) =>
      new TextDecoder().decode(draft.files.find((f) => f.path === path)!.bytes);
    expect(text("UAP.xml")).toContain("PackageDefinitions\\");
    expect(text("PackageDefinitions/" + draft.packageName + ".xml")).toContain(
      '<Type Version="1">SimObject</Type>',
    );
    expect(draft.files.some((f) => f.path.endsWith("/model/jetway.gltf"))).toBe(
      true,
    );
    expect(draft.files.some((f) => f.path.endsWith("/model/jetway.bin"))).toBe(
      true,
    );
    for (const lod of ["LOD1", "LOD2", "LOD3", "LOD4", "LOD5"]) {
      expect(
        draft.files.some((f) => f.path.endsWith(`/model/jetway_${lod}.gltf`)),
      ).toBe(true);
      expect(
        draft.files.some((f) => f.path.endsWith(`/model/jetway_${lod}.bin`)),
      ).toBe(true);
    }
    for (const image of gltf.images ?? []) {
      const assetPath = posix.normalize(
        `PackageSources/SimObjects/Misc/${draft.packageName}/model/${image.uri}`,
      );
      expect(draft.files.some((f) => f.path === assetPath)).toBe(true);
    }
    const modelInfo = text(
      `PackageSources/SimObjects/Misc/${draft.packageName}/model/jetway.xml`,
    );
    for (const [level, budget] of [[4, 2500], [5, 1000]]) {
      const far = JSON.parse(
        text(`PackageSources/SimObjects/Misc/${draft.packageName}/model/jetway_LOD${level}.gltf`),
      );
      let vertices = 0;
      const ids = new Set<string>();
      for (const node of far.nodes) {
        const id = node.extensions?.ASOBO_unique_id?.id;
        expect(id).toEqual(expect.any(String));
        expect(ids.has(id)).toBe(false);
        ids.add(id);
        if (node.mesh === undefined) continue;
        for (const primitive of far.meshes[node.mesh].primitives) {
          vertices += far.accessors[primitive.attributes.POSITION].count;
        }
      }
      expect(vertices).toBeGreaterThan(0);
      expect(vertices).toBeLessThanOrEqual(budget);
      expect(far.animations.map(({ name }: { name: string }) => name)).toEqual(
        gltf.animations.map(({ name }: { name: string }) => name),
      );
    }
    expect(modelInfo).toMatch(
      /<LOD MinSize="0" ModelFile="jetway_LOD5\.gltf"\s*\/>/,
    );
    expect(modelInfo).toMatch(
      /<IKChain Name="IK_WheelsGroundLock">[\s\S]*?<TranslationSpeed>10<\/TranslationSpeed>[\s\S]*?<RotationSpeed>90<\/RotationSpeed>/,
    );
    expect(modelInfo).toContain(
      'ModelBehaviorFile="Asobo\\Misc\\SimObjects.xml"',
    );
    expect(modelInfo.match(/type="Standard"/g)).toHaveLength(clipCount);
    expect(modelInfo).not.toMatch(/UAP_(GPU|PCA)_Connect/);
    expect(modelInfo).not.toContain("UAP_Z_Linkage_Actuation");
    expect(modelInfo).toContain("ASOBO_Jetway_Wheel_Roll");
    expect(modelInfo).toContain("ASOBO_Jetway_Wheel_Orientation");
    expect(text("UAP.xml")).toContain(`Name="${draft.packageName}"`);
    const packageDefinition = text(
      `PackageDefinitions/${draft.packageName}.xml`,
    );
    expect(packageDefinition).toContain(
      "<PackageOrderHint>CUSTOM_AIRPORT_PATCH</PackageOrderHint>",
    );
    expect(packageDefinition).toContain(
      `PackageSources\\SimObjects\\Misc\\${draft.packageName}\\`,
    );
    expect(draft.jetwayCount).toBe(airport.jetways.length);

    if (zgszDirectory) {
      const targetFiles: SourceFile[] = [];
      function walkTarget(relative: string) {
        for (const entry of readdirSync(join(zgszDirectory!, relative), {
          withFileTypes: true,
        })) {
          const path = relative ? `${relative}/${entry.name}` : entry.name;
          if (entry.isDirectory()) walkTarget(path);
          else
            targetFiles.push({
              path,
              bytes: new Uint8Array(readFileSync(join(zgszDirectory!, path))),
            });
        }
      }
      walkTarget("");
      const targetAsset = await inspectAssets(targetFiles);
      expect(targetAsset.ready, JSON.stringify(targetAsset.issues)).toBe(true);
      const override = await createSimObjectOverrideDraft(
        asset,
        targetAsset,
        "ZGSZ-JETWAY",
        "Airplanes",
        "ZGSZ",
      );
      const overrideCfg = new TextDecoder().decode(
        override.files.find((file) => file.path.endsWith("/sim.cfg"))!.bytes,
      );
      expect(overrideCfg).toContain("title=ZGSZ_JETWAY");
      expect(overrideCfg).toContain("DistanceToNotAnimate=2000");
      expect(overrideCfg).toContain("IgnoreObjectsCollision=1");
      const overrideDefinition = new TextDecoder().decode(
        override.files.find((file) =>
          file.path.endsWith(`${override.packageName}.xml`),
        )!.bytes,
      );
      expect(overrideCfg).toContain("title=ZGSZ_JETWAY");
      expect(overrideDefinition).toContain(
        "<OutputDir>SimObjects\\Airplanes\\ZGSZ-JETWAY\\</OutputDir>",
      );
      expect(
        override.files.some((file) => file.path.includes("/scenery/")),
      ).toBe(false);
      expect(override.strategy).toBe("simobject-override");
      if (overrideDraftOutput) {
        const outputRoot = resolve(overrideDraftOutput);
        for (const file of override.files) {
          const destination = resolve(outputRoot, file.path);
          const fromRoot = relative(outputRoot, destination);
          if (
            fromRoot === ".." ||
            fromRoot.startsWith(`..${sep}`) ||
            isAbsolute(fromRoot)
          )
            throw new Error(
              `SDK draft path escapes its output directory: ${file.path}`,
            );
          mkdirSync(dirname(destination), { recursive: true });
          writeFileSync(destination, file.bytes);
        }
      }
    }
  },
);

it.skipIf(!zgszDirectory)(
  "loads the installed ZGSZ jetway SimObject with GSX wheel behaviors",
  async () => {
    const files: SourceFile[] = [];
    function walk(relative: string) {
      for (const entry of readdirSync(join(zgszDirectory!, relative), {
        withFileTypes: true,
      })) {
        const path = relative ? `${relative}/${entry.name}` : entry.name;
        if (entry.isDirectory()) walk(path);
        else
          files.push({
            path,
            bytes: new Uint8Array(readFileSync(join(zgszDirectory!, path))),
          });
      }
    }
    walk("");
    const asset = await inspectAssets(files);
    expect(asset.ready, JSON.stringify(asset.issues)).toBe(true);
    const modelInfo = new TextDecoder().decode(
      files.find((file) => /\/WF_ZSSS_Jetway_T1\.xml$/i.test(file.path))!.bytes,
    );
    expect(modelInfo).toContain("ASOBO_Jetway_Wheel_Roll");
    expect(modelInfo).toContain("ASOBO_Jetway_Wheel_Orientation");
    expect(asset.files.some((file) => file.path.endsWith(".json"))).toBe(true);
    const airport = await analyzeAirport(
      readFileSync("tests/fixtures/synthetic-airport.xml", "utf8"),
      "TEST",
    );
    const draft = await createPatchDraft(airport, asset);
    const paths = new Set(draft.files.map((file) => file.path.toLowerCase()));
    for (const file of draft.files.filter((candidate) =>
      /\.gltf$/i.test(candidate.path),
    )) {
      const gltf = JSON.parse(new TextDecoder().decode(file.bytes));
      for (const image of gltf.images ?? []) {
        expect(
          paths.has(relativePath(file.path, image.uri).toLowerCase()),
        ).toBe(true);
      }
    }
  },
);
