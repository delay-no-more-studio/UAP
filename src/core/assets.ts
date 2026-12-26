import { UapError, type AssetReport, type SourceFile } from "./types";
import { blendCompression, readBlendHeader } from "./blend";
import {
  decode,
  fingerprint,
  MAX_SOURCE,
  parseXml,
  relativePath,
  safePath,
} from "./shared";
const analyses = new WeakMap<AssetReport, string>();
const identity = (a: AssetReport) =>
  JSON.stringify({
    ...a,
    files: a.files.map((f) => ({ path: f.path, size: f.bytes.length })),
  });
export function assertAssetReport(report: AssetReport) {
  if (analyses.get(report) !== identity(report))
    throw new UapError("INPUT_CHANGED");
}
function finish(report: AssetReport) {
  analyses.set(report, identity(report));
  return report;
}
export const HOOD_TEMPLATES = [
  "Left_Bend",
  "Left_Deployment",
  "Right_Bend",
  "Right_Deployment",
  "Top_Horizontal",
  "Top_Vertical",
].map((n) => "ASOBO_Jetway_Hood_" + n);
export const WHEEL_TEMPLATES = [
  "ASOBO_Jetway_Wheel_Roll",
  "ASOBO_Jetway_Wheel_Orientation",
];
export const IK_NAMES = [
  "IK_MainHandle",
  "IK_SecondaryHandle",
  "IK_WheelsGroundLock",
];
function ini(text: string): Map<string, Map<string, string>> {
  const sections = new Map<string, Map<string, string>>();
  let current: Map<string, string> | undefined;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || /^[;#]/.test(line)) continue;
    const header = line.match(/^\[([^\]]+)\]$/);
    if (header) {
      const key = header[1].toLowerCase();
      if (sections.has(key))
        throw new UapError("ASSET_INVALID", "Duplicate INI section");
      current = new Map();
      sections.set(key, current);
      continue;
    }
    const eq = line.indexOf("=");
    if (!current || eq < 1) throw new UapError("ASSET_INVALID", "Invalid INI");
    const key = line.slice(0, eq).trim().toLowerCase();
    let value = line.slice(eq + 1).trim();
    if (value.startsWith('"') && value.endsWith('"'))
      value = value.slice(1, -1);
    if (current.has(key))
      throw new UapError("ASSET_INVALID", "Duplicate INI key");
    current.set(key, value);
  }
  return sections;
}
export async function inspectAssets(input: SourceFile[]): Promise<AssetReport> {
  const report: AssetReport = {
    kind: "unknown",
    name: "",
    title: null,
    ready: false,
    files: [],
    issues: [],
    previewPath: null,
    fingerprint: "",
  };
  try {
    let total = 0;
    const seen = new Set<string>();
    for (const f of input) {
      safePath(f.path);
      if (
        !/\.(?:cfg|xml|gltf|glb|bin|png|jpg|jpeg|dds|ktx2|json|blend)$/i.test(
          f.path,
        )
      )
        throw new UapError(
          "ASSET_INVALID",
          "Unsupported source file type: " + f.path,
        );
      total += f.bytes.length;
      if (total > 512 * 1024 * 1024) throw new UapError("ASSET_TOO_LARGE");
      const key = f.path.toLowerCase();
      if (seen.has(key))
        throw new UapError(
          "PATH_UNSAFE",
          "Case-insensitive duplicate: " + f.path,
        );
      seen.add(key);
    }
    // Strip the browser folder-picker prefix, retaining a complete SimObjects tree when supplied.
    let files = input.map((f) => ({
      path: f.path,
      bytes: new Uint8Array(f.bytes),
    }));
    while (
      files.length &&
      files.every(
        (f) =>
          f.path.includes("/") &&
          f.path.split("/")[0] === files[0].path.split("/")[0],
      ) &&
      files[0].path.split("/")[0].toLowerCase() !== "simobjects"
    )
      files = files.map((f) => ({
        ...f,
        path: f.path.slice(f.path.indexOf("/") + 1),
      }));
    report.files = files;
    report.fingerprint = await fingerprint(files);
    report.name = files[0]?.path.split("/")[0] ?? "";
    const byPath = new Map(files.map((f) => [f.path.toLowerCase(), f]));
    const get = (path: string, allowUniqueImageName = false) => {
      const f = byPath.get(path.toLowerCase());
      if (!f && allowUniqueImageName) {
        const name = path.split("/").at(-1)!.toLowerCase();
        const matches = files.filter(
          (candidate) =>
            candidate.path.split("/").at(-1)!.toLowerCase() === name,
        );
        if (matches.length === 1) return matches[0];
        if (matches.length > 1)
          throw new UapError(
            "ASSET_INVALID",
            "Ambiguous texture filename " + name,
          );
      }
      if (!f) throw new UapError("ASSET_INCOMPLETE", "Missing " + path);
      return f;
    };
    const text = (f: SourceFile) => {
      if (f.bytes.length > MAX_SOURCE)
        throw new UapError("SOURCE_TOO_LARGE", f.path);
      return decode(f.bytes);
    };
    const blends = files.filter((f) => /\.blend$/i.test(f.path));
    const cfgs = files.filter((f) => /(^|\/)sim\.cfg$/i.test(f.path));
    if (!cfgs.length && blends.length) {
      if (blends.length !== 1) throw new UapError("BLEND_AMBIGUOUS");
      const bytes = blends[0].bytes;
      const header = readBlendHeader(bytes);
      // Blender's legacy header is 12 bytes; format 1 uses 17 bytes.
      // See source/blender/blenloader_core/BLO_core_blend_header.hh.
      const identified =
        header !== null &&
        (/^BLENDER[_-][vV]\d{3}/.test(header) ||
          /^BLENDER17-01v\d{4}$/.test(header));
      if (!identified) {
        const compression = blendCompression(bytes);
        // Compression signatures identify a container, not its contents.
        // Do not claim validation or decompress unbounded scene data here.
        if (compression && header === null) {
          report.issues.push({
            code: "BLEND_COMPRESSED",
            severity: "warning",
            detail: `${compression} header could not be read within inspection limits; contents not verified`,
          });
          return finish(report);
        }
        throw new UapError(
          header?.startsWith("BLENDER")
            ? "BLEND_HEADER_UNSUPPORTED"
            : "BLEND_INVALID",
          "Header bytes: " +
            Array.from(bytes.subarray(0, 17), (byte) =>
              byte.toString(16).padStart(2, "0"),
            ).join(" "),
        );
      }
      report.kind = "blend";
      report.name = blends[0].path;
      report.issues.push({
        code: "BLEND_EXPORT_REQUIRED",
        severity: "warning",
      });
      return finish(report);
    }
    // All selected glTF dependencies must be local and present, including non-preview LODs.
    const gltfs = new Map<string, Record<string, unknown>>();
    for (const f of files.filter((f) => /\.(gltf|glb)$/i.test(f.path))) {
      let json: string;
      let embeddedBytes = 0;
      if (/\.glb$/i.test(f.path)) {
        if (f.bytes.length < 20)
          throw new UapError("ASSET_INVALID", "Truncated GLB");
        const d = new DataView(
          f.bytes.buffer,
          f.bytes.byteOffset,
          f.bytes.byteLength,
        );
        if (
          d.getUint32(0, true) !== 0x46546c67 ||
          d.getUint32(4, true) !== 2 ||
          d.getUint32(8, true) !== f.bytes.length ||
          d.getUint32(16, true) !== 0x4e4f534a ||
          d.getUint32(12, true) > MAX_SOURCE ||
          20 + d.getUint32(12, true) > f.bytes.length
        )
          throw new UapError("ASSET_INVALID", "Invalid GLB header");
        json = decode(f.bytes.slice(20, 20 + d.getUint32(12, true)));
        let offset = 20 + d.getUint32(12, true);
        while (offset < f.bytes.length) {
          if (offset % 4 || offset + 8 > f.bytes.length)
            throw new UapError("ASSET_INVALID", "Invalid GLB chunk");
          const length = d.getUint32(offset, true),
            type = d.getUint32(offset + 4, true);
          if (length % 4 || offset + 8 + length > f.bytes.length)
            throw new UapError("ASSET_INVALID", "Truncated GLB chunk");
          if (type === 0x004e4942) {
            if (embeddedBytes)
              throw new UapError("ASSET_INVALID", "Duplicate GLB BIN");
            embeddedBytes = length;
          }
          offset += 8 + length;
        }
      } else json = text(f);
      const obj = JSON.parse(json) as Record<string, unknown>;
      if ((obj.asset as { version?: string })?.version !== "2.0")
        throw new UapError("ASSET_INVALID", "glTF 2.0 required");
      for (const group of ["buffers", "images"])
        for (const dep of (obj[group] ?? []) as {
          uri?: string;
          byteLength?: number;
        }[]) {
          if (dep.uri !== undefined) {
            if (typeof dep.uri !== "string")
              throw new UapError("ASSET_INVALID");
            const file = get(relativePath(f.path, dep.uri), group === "images");
            if (
              group === "buffers" &&
              (!Number.isInteger(dep.byteLength) ||
                file.bytes.length < dep.byteLength!)
            )
              throw new UapError("ASSET_INCOMPLETE", "Truncated buffer");
          } else if (
            group === "buffers" &&
            (!/\.glb$/i.test(f.path) ||
              !Number.isInteger(dep.byteLength) ||
              dep.byteLength! < 0 ||
              dep.byteLength! > embeddedBytes)
          )
            throw new UapError(
              "ASSET_INCOMPLETE",
              "Missing or truncated embedded buffer",
            );
        }
      gltfs.set(f.path.toLowerCase(), obj);
      if (
        !report.previewPath ||
        /(?:^|\/)jetway(?:_LOD0)?\.gltf$/i.test(f.path)
      )
        report.previewPath = f.path;
    }
    if (!cfgs.length) {
      report.kind = report.previewPath ? "preview" : "unknown";
      throw new UapError(
        report.previewPath ? "PREVIEW_ONLY" : "ASSET_INCOMPLETE",
        "An exported SceneryObject SimObject is required",
      );
    }
    if (cfgs.length !== 1)
      throw new UapError("ASSET_INVALID", "Select exactly one SimObject");
    report.kind = "simobject";
    const cfg = ini(text(cfgs[0]));
    if (cfg.get("uap")?.get("validation") === "experimental")
      report.issues.push({
        code: "BLEND_ADAPTED_UNVERIFIED",
        severity: "warning",
      });
    const variants = [...cfg.keys()].filter((k) => /^fltsim\.\d+$/.test(k));
    if (variants.length !== 1 || variants[0] !== "fltsim.0")
      throw new UapError("ASSET_INVALID", "Exactly one FLTSIM.0 is supported");
    const sim = cfg.get("fltsim.0")!;
    const title = sim.get("title");
    if (
      !title?.trim() ||
      /[\x00-\x1f]/.test(title) ||
      cfg.get("general")?.get("category")?.toLowerCase() !== "staticobject"
    )
      throw new UapError(
        "ASSET_INCOMPLETE",
        "Missing title or General category=StaticObject",
      );
    report.title = title;
    report.name = title;
    if (sim.get("sound") || sim.get("soundai"))
      throw new UapError(
        "ASSET_INCOMPLETE",
        "Sound variants require manual dependency review",
      );
    const model = sim.get("model") ?? "";
    if (model && !/^[a-z0-9_-]+$/i.test(model))
      throw new UapError("PATH_UNSAFE", "Unsupported model variant");
    const modelCfg = get(
      relativePath(cfgs[0].path, `model${model ? "." + model : ""}/model.cfg`),
    );
    for (const f of files.filter(
      (f) => /\.cfg$/i.test(f.path) && f !== cfgs[0] && f !== modelCfg,
    )) {
      const extra = ini(text(f));
      if (
        [...extra.values()].some((section) =>
          [...section.keys()].some((key) => /fallback|alias/i.test(key)),
        )
      )
        throw new UapError(
          "ASSET_INCOMPLETE",
          "External CFG aliases/fallbacks are unsupported",
        );
    }
    const modelSections = ini(text(modelCfg));
    if (
      modelSections.has("models") &&
      [...modelSections.get("models")!.keys()].some((k) => k !== "normal")
    )
      throw new UapError(
        "ASSET_INVALID",
        "Only a normal model reference is supported",
      );
    const normal = modelSections.get("models")?.get("normal");
    if (!normal)
      throw new UapError(
        "ASSET_INCOMPLETE",
        "Missing model.cfg normal reference",
      );
    const modelFile = get(relativePath(modelCfg.path, normal));
    const doc = parseXml(text(modelFile));
    if (doc.documentElement.tagName !== "ModelInfo")
      throw new UapError("ASSET_INVALID", "Expected ModelInfo");
    const lods = [...doc.getElementsByTagName("LOD")];
    if (!lods.length)
      throw new UapError("ASSET_INCOMPLETE", "Missing model LODs");
    for (const include of doc.getElementsByTagName("Include")) {
      const behaviorFile =
        include.getAttribute("ModelBehaviorFile") ??
        include.getAttribute("Path") ??
        "";
      if (!/^Asobo(?:_EX1)?[\\/]|^Asobo\.xml$/i.test(behaviorFile))
        throw new UapError(
          "ASSET_INCOMPLETE",
          "Custom behavior includes require manual SDK review",
        );
    }
    const chains = [...doc.getElementsByTagName("IKChain")];
    const templates = [...doc.getElementsByTagName("UseTemplate")];
    for (const name of IK_NAMES)
      if (chains.filter((c) => c.getAttribute("Name") === name).length !== 1)
        throw new UapError("ASSET_INCOMPLETE", "Missing or ambiguous " + name);
    const animations: string[] = [];
    for (const name of HOOD_TEMPLATES) {
      const t = templates.filter((t) => t.getAttribute("Name") === name);
      const anim = t[0]
        ?.getElementsByTagName("ANIM_NAME")[0]
        ?.textContent?.trim();
      if (t.length !== 1 || !anim)
        throw new UapError("ASSET_INCOMPLETE", "Missing hood behavior " + name);
      animations.push(anim);
    }
    const wheelAnimations: string[] = [];
    for (const name of WHEEL_TEMPLATES) {
      const matches = templates.filter((t) => t.getAttribute("Name") === name);
      const anim = matches[0]
        ?.getElementsByTagName("ANIM_NAME")[0]
        ?.textContent?.trim();
      if (matches.length !== 1 || !anim)
        throw new UapError(
          "ASSET_INCOMPLETE",
          "Missing wheel behavior " + name,
        );
      wheelAnimations.push(anim);
      if (name.endsWith("Wheel_Roll")) {
        const radius = Number(
          matches[0].getElementsByTagName("WHEEL_RADIUS")[0]?.textContent,
        );
        if (!Number.isFinite(radius) || radius <= 0)
          throw new UapError("ASSET_INCOMPLETE", "Invalid wheel radius");
      } else {
        for (const tag of [
          "MIN_ANGLE",
          "MAX_ANGLE",
          "MIN_TO_MAX",
          "SPEED",
          "SMOOTH_TIME_FACTOR",
        ]) {
          const value = Number(
            matches[0].getElementsByTagName(tag)[0]?.textContent,
          );
          if (!Number.isFinite(value))
            throw new UapError(
              "ASSET_INCOMPLETE",
              "Missing wheel orientation " + tag,
            );
        }
      }
    }
    for (const lod of lods) {
      const path = relativePath(
        modelFile.path,
        lod.getAttribute("ModelFile") ?? "",
      );
      get(path);
      const gltf = gltfs.get(path.toLowerCase());
      if (!gltf)
        throw new UapError(
          "ASSET_INCOMPLETE",
          "LOD must reference selected glTF/GLB",
        );
      const nodes = (gltf.nodes ?? []) as {
        name?: string;
        children?: number[];
      }[];
      if (
        !Array.isArray(gltf.meshes) ||
        !(gltf.meshes as { primitives?: unknown[] }[]).some(
          (mesh) => (mesh.primitives?.length ?? 0) > 0,
        )
      )
        throw new UapError(
          "ASSET_INCOMPLETE",
          "LOD glTF contains no renderable mesh geometry",
        );
      for (const chain of chains.filter((c) =>
        IK_NAMES.includes(c.getAttribute("Name") ?? ""),
      )) {
        const value = (tag: string) =>
          chain.getElementsByTagName(tag)[0]?.textContent?.trim();
        const start = value("Start"),
          end = value("End");
        const startIndex = nodes.findIndex((n) => n.name === start),
          endIndex = nodes.findIndex((n) => n.name === end);
        if (
          !start ||
          !end ||
          startIndex < 0 ||
          endIndex < 0 ||
          startIndex === endIndex ||
          !nodes.some((n) => n.children?.includes(startIndex))
        )
          throw new UapError(
            "ASSET_INCOMPLETE",
            "IK endpoints absent or start has no parent",
          );
        for (const tag of ["TranslationSpeed", "RotationSpeed"])
          if (
            !value(tag) ||
            !Number.isFinite(Number(value(tag))) ||
            Number(value(tag)) < 0
          )
            throw new UapError("ASSET_INCOMPLETE", "Missing IK speed");
        const visited = new Set<number>();
        const descendants = [...(nodes[startIndex].children ?? [])];
        while (descendants.length) {
          const index = descendants.pop()!;
          if (visited.has(index)) continue;
          if (!Number.isInteger(index) || index < 0 || index >= nodes.length)
            throw new UapError("ASSET_INVALID", "Invalid node hierarchy");
          visited.add(index);
          descendants.push(...(nodes[index].children ?? []));
        }
        if (!visited.has(endIndex))
          throw new UapError(
            "ASSET_INCOMPLETE",
            "IK end is not a descendant of start",
          );
      }
      for (const name of [...animations, ...wheelAnimations])
        if (
          !(
            (gltf.animations ?? []) as { name?: string; channels?: unknown[] }[]
          ).some((a) => a.name === name && (a.channels?.length ?? 0) > 0)
        )
          throw new UapError(
            "ASSET_INCOMPLETE",
            "Missing or empty hood animation " + name,
          );
      for (const name of [...animations, ...wheelAnimations]) {
        const declarations = [...doc.getElementsByTagName("Animation")].filter(
          (animation) => animation.getAttribute("name") === name,
        );
        if (
          declarations.length !== 1 ||
          declarations[0].getAttribute("type") !== "Standard"
        )
          throw new UapError(
            "ASSET_INCOMPLETE",
            "Missing standard animation declaration " + name,
          );
      }
      report.previewPath ??= get(path).path;
    }
    report.ready = true;
    report.issues.push({
      code: "SDK_UNVERIFIED",
      severity: "warning",
      detail:
        "Static references and named IK/hood evidence checked; SDK compilation and motion are unverified.",
    });
  } catch (e) {
    report.issues.push({
      code: e instanceof UapError ? e.code : "ASSET_INVALID",
      detail: e instanceof UapError ? e.detail : String(e),
      severity: "error",
    });
  }
  return finish(report);
}
