import { describe, it, expect } from "vitest";
import { analyzeAirport } from "./airport";
export const syntheticXml = `<FSData version="9.0"><Airport ident="TEST" name="SYNTHETIC — NOT ZSAM" lat="10.000000001" lon="20.000000002" alt="15F"><DeleteAirport deleteAllRunways="TRUE"/><Runway number="01"/><Jetway gateName="GATE_A" parkingNumber="12"><SceneryObject lat="10.000000003" lon="20.000000004" alt="1.250F" heading="91.23456789" altitudeIsAgl="TRUE" pitch="0" bank="0"><SimObject containerTitle="Original" scale="1"/></SceneryObject></Jetway></Airport><Airport ident="OTHER" lat="1" lon="2" alt="0"/></FSData>`;
describe("airport source safety", () => {
  it("retains raw precision and the original source", async () => {
    const a = await analyzeAirport(syntheticXml, "TEST");
    expect(a.ready).toBe(true);
    expect(a.sourceXml).toBe(syntheticXml);
    expect(a.jetways[0].altitude).toBe("1.250F");
    expect(a.jetways[0].heading).toBe("91.23456789");
  });
  it.each([
    "<invalid>",
    '<!DOCTYPE a [<!ENTITY e SYSTEM "file:///tmp/a">]><FSData/>',
  ])("rejects invalid XML", async (xml) =>
    expect((await analyzeAirport(xml, "TEST")).ready).toBe(false),
  );
  it("rejects absent, empty and duplicate airports", async () => {
    expect((await analyzeAirport(syntheticXml, "ZSAM")).issues[0].code).toBe(
      "AIRPORT_NOT_FOUND",
    );
    expect(
      (await analyzeAirport(syntheticXml.replace("OTHER", "TEST"), "TEST"))
        .issues[0].code,
    ).toBe("AIRPORT_AMBIGUOUS");
    expect(
      (
        await analyzeAirport(
          '<FSData><Airport ident="TEST" lat="1" lon="2" alt="0"/></FSData>',
          "TEST",
        )
      ).issues[0].code,
    ).toBe("NO_JETWAYS");
  });
  it.each([
    ['altitudeIsAgl="TRUE"', ""],
    ["<SimObject", "<Unsupported"],
    ["</SceneryObject>", '<SimObject containerTitle="Extra"/></SceneryObject>'],
    ['heading="91.23456789"', 'heading="NaN"'],
    ["<Jetway ", '<Jetway unknown="1" '],
  ])("fails closed on unsupported placement %s", async (from, to) =>
    expect(
      (await analyzeAirport(syntheticXml.replace(from, to), "TEST")).ready,
    ).toBe(false),
  );
});
import {
  inspectAssets,
  HOOD_TEMPLATES,
  IK_NAMES,
  WHEEL_TEMPLATES,
} from "./assets";
import { encode } from "./shared";
import type { SourceFile } from "./types";
export function syntheticAssets(prefix = ""): SourceFile[] {
  const f = (path: string, text: string) => ({
    path: prefix + path,
    bytes: encode(text),
  });
  return [
    f(
      "sim.cfg",
      "[GENERAL]\ncategory=StaticObject\n[fltsim.0]\ntitle=Synthetic UAP Jetway\nmodel=\n",
    ),
    f("model/model.cfg", "[models]\nnormal=jetway.xml"),
    f(
      "model/jetway.xml",
      `<ModelInfo><LODS><LOD ModelFile="jetway.gltf"/></LODS>${IK_NAMES.map((name) => `<IKChain Name="${name}"><Start>start</Start><End>end</End><TranslationSpeed>1</TranslationSpeed><RotationSpeed>10</RotationSpeed></IKChain>`).join("")}${[...HOOD_TEMPLATES, ...WHEEL_TEMPLATES].map((_, i) => `<Animation name="anim${i}" type="Standard"/>`).join("")}<Behaviors><Include Path="Asobo\\Misc\\SimObjects.xml"/>${HOOD_TEMPLATES.map((name, i) => `<UseTemplate Name="${name}"><ANIM_NAME>anim${i}</ANIM_NAME></UseTemplate>`).join("")}<UseTemplate Name="${WHEEL_TEMPLATES[0]}"><ANIM_NAME>anim6</ANIM_NAME><WHEEL_RADIUS>0.68</WHEEL_RADIUS></UseTemplate><UseTemplate Name="${WHEEL_TEMPLATES[1]}"><ANIM_NAME>anim7</ANIM_NAME><MIN_ANGLE>-90</MIN_ANGLE><MAX_ANGLE>90</MAX_ANGLE><MIN_TO_MAX>1</MIN_TO_MAX><SPEED>30</SPEED><SMOOTH_TIME_FACTOR>0.3</SMOOTH_TIME_FACTOR></UseTemplate></Behaviors></ModelInfo>`,
    ),
    f(
      "model/jetway.gltf",
      JSON.stringify({
        asset: { version: "2.0" },
        meshes: [{ primitives: [{}] }],
        nodes: [
          { name: "root", children: [1] },
          { name: "start", children: [2] },
          { name: "end" },
        ],
        animations: [...HOOD_TEMPLATES, ...WHEEL_TEMPLATES].map((_, i) => ({
          name: `anim${i}`,
          channels: [{}],
        })),
        buffers: [{ uri: "jetway.bin", byteLength: 4 }],
      }),
    ),
    { path: prefix + "model/jetway.bin", bytes: new Uint8Array(4) },
  ];
}
describe("asset evidence and safety", () => {
  it("accepts a complete synthetic reference graph and normalizes a folder picker prefix", async () => {
    const a = await inspectAssets(syntheticAssets("SelectedFolder/"));
    expect(a.ready).toBe(true);
    expect(a.previewPath).toBe("model/jetway.gltf");
    expect(a.files.some((f) => f.path === a.previewPath)).toBe(true);
  });
  it("does not execute blend files or treat them as deployable", async () => {
    const a = await inspectAssets([
      { path: "test.blend", bytes: encode("BLENDER-v400anything") },
    ]);
    expect(a.kind).toBe("blend");
    expect(a.ready).toBe(false);
  });
  it.each(["../escape", "/absolute", "a\\b", "A:foo", "CON.xml", "a/%2e%2e/b"])(
    "rejects unsafe path %s",
    async (path) => {
      expect(
        (await inspectAssets([{ path, bytes: new Uint8Array() }])).issues[0]
          .code,
      ).toBe("PATH_UNSAFE");
    },
  );
  it("rejects case collisions", async () => {
    const files = syntheticAssets();
    files.push({ ...files[0], path: "SIM.CFG" });
    expect((await inspectAssets(files)).ready).toBe(false);
  });
  it("rejects missing dependencies", async () =>
    expect((await inspectAssets(syntheticAssets().slice(0, -1))).ready).toBe(
      false,
    ));
  it.each([
    "https://evil.test/a.bin",
    "../../outside.bin",
    "data:application/octet-stream;base64,AAAA",
  ])("rejects external model references", async (uri) => {
    const files = syntheticAssets();
    files[3].bytes = encode(
      JSON.stringify({
        asset: { version: "2.0" },
        buffers: [{ uri, byteLength: 4 }],
      }),
    );
    expect((await inspectAssets(files)).ready).toBe(false);
  });
  it("rejects named chains without their node endpoints", async () => {
    const files = syntheticAssets();
    files[3].bytes = encode('{"asset":{"version":"2.0"},"nodes":[]}');
    expect((await inspectAssets(files)).ready).toBe(false);
  });
});
import { createPatchDraft, createSimObjectOverrideDraft } from "./patch";
import { decode } from "./shared";
describe("source draft generation", () => {
  it("keeps the wheel ground report outside SDK assets", async () => {
    const report = encode('{"wheels":[]}');
    const airport = await analyzeAirport(syntheticXml, "TEST");
    const asset = await inspectAssets([
      ...syntheticAssets(),
      { path: "wheel-ground-report.json", bytes: report },
    ]);
    const draft = await createPatchDraft(airport, asset);
    expect(
      draft.files
        .filter((file) => file.path.endsWith("wheel-ground-report.json"))
        .map((file) => [file.path, decode(file.bytes)]),
    ).toEqual([["validation/wheel-ground-report.json", decode(report)]]);
  });

  it("creates target-only jetways and deletion policy without mutating originals", async () => {
    const a = await analyzeAirport(syntheticXml, "TEST"),
      b = await inspectAssets(syntheticAssets());
    const before = JSON.stringify(b.files);
    const p = await createPatchDraft(a, b);
    const xml = decode(
      p.files.find((f) => f.path.endsWith("test-jetways.xml"))!.bytes,
    );
    const doc = new DOMParser().parseFromString(xml, "application/xml");
    expect(doc.querySelectorAll("Airport")).toHaveLength(1);
    expect(doc.querySelector("Airport")?.getAttribute("ident")).toBe("TEST");
    expect(doc.querySelectorAll("Runway,TaxiwayParking")).toHaveLength(0);
    expect(doc.querySelector("DeleteAirport")?.attributes).toHaveLength(1);
    expect(
      doc.querySelector("DeleteAirport")?.getAttribute("deleteAllJetways"),
    ).toBe("TRUE");
    expect(doc.querySelector("SimObject")?.getAttribute("containerTitle")).toBe(
      b.title,
    );
    expect(doc.querySelector("SceneryObject")?.getAttribute("alt")).toBe(
      "1.250F",
    );
    expect(a.sourceXml).toBe(syntheticXml);
    expect(JSON.stringify(b.files)).toBe(before);
    expect(p.files.some((f) => f.path.endsWith("model/jetway.bin"))).toBe(true);
    expect(
      decode(p.files.find((f) => f.path === "README.md")!.bytes),
    ).toContain("NOT a loadable");
  });
  it.each(["icao", "sourceXml", "ready", "jetways"])(
    "rejects airport report tampering: %s",
    async (key) => {
      const a = await analyzeAirport(syntheticXml, "TEST"),
        b = await inspectAssets(syntheticAssets());
      if (key === "icao") a.icao = "OTHER";
      if (key === "sourceXml") a.sourceXml += " ";
      if (key === "ready") a.ready = false;
      if (key === "jetways") a.jetways[0].altitude = "0";
      await expect(createPatchDraft(a, b)).rejects.toMatchObject({
        code: "INPUT_CHANGED",
      });
    },
  );
  it("rejects mutated asset bytes and title", async () => {
    const a = await analyzeAirport(syntheticXml, "TEST"),
      b = await inspectAssets(syntheticAssets());
    b.files[4].bytes[0] = 5;
    await expect(createPatchDraft(a, b)).rejects.toMatchObject({
      code: "INPUT_CHANGED",
    });
    const c = await inspectAssets(syntheticAssets());
    c.title = "Tampered";
    await expect(createPatchDraft(a, c)).rejects.toMatchObject({
      code: "INPUT_CHANGED",
    });
  });
  it("rejects fabricated ready reports", async () => {
    const a = await analyzeAirport(syntheticXml, "TEST"),
      b = await inspectAssets(syntheticAssets());
    await expect(createPatchDraft({ ...a }, b)).rejects.toMatchObject({
      code: "INPUT_CHANGED",
    });
  });
});
describe("same-title SimObject overlay generation", () => {
  it("keeps optimized game models and DDS intact instead of compiling twice", async () => {
    const files = syntheticAssets("native/");
    const model = files.find(f => f.path.endsWith(".gltf"))!;
    const doc = JSON.parse(decode(model.bytes));
    doc.extensionsUsed = ["ASOBO_asset_optimized", "MSFT_texture_dds"];
    doc.images = [{ uri: "../texture/glass.dds", extras: "ASOBO_image_converted_meta" }];
    model.bytes = encode(JSON.stringify(doc));
    files.push({ path: "native/texture/glass.dds", bytes: new Uint8Array(128) });
    const asset = await inspectAssets(files);
    const target = await inspectAssets(syntheticAssets("target/"));
    const draft = await createSimObjectOverrideDraft(asset, target, "ZGSZ-JETWAY", "Airplanes", "ZGSZ");
    const definition = draft.files.find(f => f.path.startsWith("PackageDefinitions/"))!;
    expect(decode(definition.bytes)).toContain('<Type Version="1">Copy</Type>');
    expect(Array.from(draft.files.find(f => f.path.endsWith("/model/jetway.gltf"))!.bytes)).toEqual(Array.from(model.bytes));
    expect(draft.files.some(f => f.path.endsWith("/texture/glass.dds"))).toBe(true);
    const sourceModel = syntheticAssets("native/").find(f => f.path.endsWith(".gltf"))!;
    sourceModel.path = "native/model/source.gltf";
    const mixed = await inspectAssets([...files, sourceModel]);
    await expect(createSimObjectOverrideDraft(mixed, target, "ZGSZ-JETWAY", "Airplanes", "ZGSZ"))
      .rejects.toMatchObject({ code: "ASSET_INVALID" });
  });

  it("creates a model-only VFS override without changing either input", async () => {
    const replacementFiles = syntheticAssets("replacement/");
    replacementFiles.push({ path: "replacement/material-export-report.json", bytes: encode('{"materials":[]}') });
    const wheelReport = encode('{"wheels":[]}');
    replacementFiles.push({
      path: "replacement/wheel-ground-report.json",
      bytes: wheelReport,
    });
    const replacement = await inspectAssets(replacementFiles);
    const originalFiles = syntheticAssets("ZGSZ-JETWAY/");
    originalFiles[0].bytes = encode(
      "[GENERAL]\ncategory=StaticObject\nDistanceToNotAnimate=2000\n[fltsim.0]\ntitle=ZGSZ_JETWAY\nmodel=\n[Surface]\nIgnoreObjectsCollision=1\n",
    );
    const target = await inspectAssets(originalFiles);
    const targetBefore = JSON.stringify(target.files);
    const draft = await createSimObjectOverrideDraft(
      replacement,
      target,
      "ZGSZ-JETWAY",
      "Airplanes",
      "ZGSZ",
    );
    const simCfg = decode(
      draft.files.find((file) => file.path.endsWith("/sim.cfg"))!.bytes,
    );
    const definition = decode(
      draft.files.find(
        (file) =>
          file.path.endsWith(".xml") &&
          file.path.includes("PackageDefinitions"),
      )!.bytes,
    );
    expect(draft.strategy).toBe("simobject-override");
    expect(draft.jetwayCount).toBeNull();
    expect(draft.packageName.startsWith("zz-uap-zgsz-")).toBe(true);
    expect(simCfg).toContain("title=ZGSZ_JETWAY");
    expect(simCfg).toContain("DistanceToNotAnimate=2000");
    expect(simCfg).toContain("IgnoreObjectsCollision=1");
    expect(simCfg).not.toContain("[UAP]");
    expect(definition).toContain(
      "<PackageOrderHint>CUSTOM_AIRPORT_PATCH</PackageOrderHint>",
    );
    expect(definition).toContain('<Type Version="1">SimObject</Type>');
    expect(draft.files.some(f => f.path === "validation/material-export-report.json")).toBe(true);
    expect(draft.files.some(f => f.path.startsWith("PackageSources/") && f.path.endsWith("material-export-report.json"))).toBe(false);
    expect(
      draft.files
        .filter((file) => file.path.endsWith("wheel-ground-report.json"))
        .map((file) => [file.path, decode(file.bytes)]),
    ).toEqual([["validation/wheel-ground-report.json", decode(wheelReport)]]);
    expect(definition).toContain(
      "<OutputDir>SimObjects\\Airplanes\\ZGSZ-JETWAY\\</OutputDir>",
    );
    expect(
      draft.files.some((file) => file.path.includes("PackageSources/scenery/")),
    ).toBe(false);
    expect(JSON.stringify(target.files)).toBe(targetBefore);
    expect(
      decode(draft.files.find((file) => file.path === "README.md")!.bytes),
    ).toContain("airport BGL and its jetway placement records");
  });

  it("rejects unsafe target paths and title changes", async () => {
    const replacement = await inspectAssets(syntheticAssets("replacement/"));
    const target = await inspectAssets(syntheticAssets("ZGSZ-JETWAY/"));
    await expect(
      createSimObjectOverrideDraft(
        replacement,
        target,
        "../ZGSZ-JETWAY",
        "Airplanes",
        "ZGSZ",
      ),
    ).rejects.toMatchObject({ code: "PATH_UNSAFE" });
    target.files[0].bytes = encode(
      "[GENERAL]\ncategory=StaticObject\n[fltsim.0]\ntitle=Changed\nmodel=\n",
    );
    await expect(
      createSimObjectOverrideDraft(
        replacement,
        target,
        "ZGSZ-JETWAY",
        "Airplanes",
        "ZGSZ",
      ),
    ).rejects.toMatchObject({ code: "INPUT_CHANGED" });
  });
});
it("validates the airport UI fixture with in-memory model assets", async () => {
  const { readFileSync } = await import(/* @vite-ignore */ "node:" + "fs");
  const b = await inspectAssets(syntheticAssets());
  const a = await analyzeAirport(
    readFileSync("tests/fixtures/synthetic-airport.xml", "utf8"),
    "TEST",
  );
  expect(b.ready).toBe(true);
  expect(a.ready).toBe(true);
  expect((await createPatchDraft(a, b)).jetwayCount).toBe(1);
});
it("rejects executable files and external CFG fallback aliases", async () => {
  const files = syntheticAssets();
  files.push({ path: "run.py", bytes: encode("print(1)") });
  expect((await inspectAssets(files)).ready).toBe(false);
  const cfgs = syntheticAssets();
  cfgs.push({
    path: "texture/texture.cfg",
    bytes: encode("[fltsim]\nfallback.1=../../outside"),
  });
  expect((await inspectAssets(cfgs)).ready).toBe(false);
});
it("rejects GLB files whose declared embedded buffers have no BIN chunk", async () => {
  const json = encode(
    JSON.stringify({
      asset: { version: "2.0" },
      buffers: [{ byteLength: 64 }],
    }).padEnd(80, " "),
  );
  const bytes = new Uint8Array(20 + json.length),
    d = new DataView(bytes.buffer);
  d.setUint32(0, 0x46546c67, true);
  d.setUint32(4, 2, true);
  d.setUint32(8, bytes.length, true);
  d.setUint32(12, json.length, true);
  d.setUint32(16, 0x4e4f534a, true);
  bytes.set(json, 20);
  expect(
    (await inspectAssets([{ path: "truncated.glb", bytes }])).issues[0].code,
  ).toBe("ASSET_INCOMPLETE");
});
