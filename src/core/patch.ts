import {
  SIMOBJECT_CATEGORIES,
  UapError,
  type AirportReport,
  type AssetReport,
  type PatchDraft,
  type SimObjectCategory,
  type SourceFile,
} from "./types";
import { analyzeAirport, assertAirportReport, targetAirport } from "./airport";
import { assertAssetReport, inspectAssets } from "./assets";
import {
  encode,
  fingerprint,
  parseXml,
  relativePath,
  xmlEscape,
} from "./shared";

// Optimized game models must keep their encoded geometry and compiled textures.
// Running these through SimObject again can convert DDS without updating its URI.
function simObjectAssetType(files: SourceFile[]): "Copy" | "SimObject" {
  const models = files.filter((file) => /\.gltf$/i.test(file.path));
  const compiled = models.map((file) => {
    const doc = JSON.parse(new TextDecoder().decode(file.bytes));
    return (doc.extensionsUsed ?? []).includes("ASOBO_asset_optimized");
  });
  if (compiled.some(Boolean) && !compiled.every(Boolean)) {
    throw new UapError("ASSET_INVALID", "Mixed compiled and source models: import a consistent SimObject directory");
  }
  return compiled.length > 0 && compiled.every(Boolean) ? "Copy" : "SimObject";
}

function normalizeTextureUris(
  file: SourceFile,
  allFiles: SourceFile[],
): Uint8Array {
  if (!/\.gltf$/i.test(file.path)) return new Uint8Array(file.bytes);
  const document = JSON.parse(new TextDecoder().decode(file.bytes)) as {
    images?: { uri?: string }[];
  };
  let changed = false;
  for (const image of document.images ?? []) {
    if (!image.uri) continue;
    const resolved = relativePath(file.path, image.uri);
    if (
      allFiles.some(
        (candidate) => candidate.path.toLowerCase() === resolved.toLowerCase(),
      )
    )
      continue;
    const basename = resolved.split("/").at(-1)!.toLowerCase();
    const matches = allFiles.filter(
      (candidate) =>
        candidate.path.split("/").at(-1)!.toLowerCase() === basename,
    );
    if (matches.length !== 1)
      throw new UapError(
        "ASSET_INCOMPLETE",
        matches.length
          ? "Ambiguous texture filename " + basename
          : "Missing " + resolved,
      );
    const target = matches[0].path.split("/");
    const sourceDirectory = file.path.split("/").slice(0, -1);
    let common = 0;
    while (
      common < sourceDirectory.length &&
      common < target.length &&
      sourceDirectory[common].toLowerCase() === target[common].toLowerCase()
    )
      common++;
    image.uri = [
      ...Array(sourceDirectory.length - common).fill(".."),
      ...target.slice(common),
    ].join("/");
    changed = true;
  }
  return changed
    ? encode(JSON.stringify(document))
    : new Uint8Array(file.bytes);
}

function validationReport(file: SourceFile): SourceFile | undefined {
  const name = file.path.split("/").at(-1)?.toLowerCase();
  if (
    name === "material-export-report.json" || name === "wheel-ground-report.json"
  ) {
    return { path: `validation/${name}`, bytes: new Uint8Array(file.bytes) };
  }
}

export async function createPatchDraft(
  airport: AirportReport,
  asset: AssetReport,
): Promise<PatchDraft> {
  assertAirportReport(airport);
  assertAssetReport(asset);
  if (!airport.ready || !asset.ready) throw new UapError("INPUT_NOT_READY");
  // Re-read the original sources: UI flags and mutable arrays never authorize an export.
  const [checkedAirport, checkedAsset, assetHash] = await Promise.all([
    analyzeAirport(airport.sourceXml, airport.icao),
    inspectAssets(asset.files),
    fingerprint(asset.files),
  ]);
  if (
    !checkedAirport.ready ||
    !checkedAsset.ready ||
    assetHash !== asset.fingerprint ||
    checkedAirport.sourceHash !== airport.sourceHash ||
    checkedAsset.title !== asset.title
  )
    throw new UapError("INPUT_CHANGED");
  if (airport.jetways.some((j) => j.model === asset.title))
    throw new UapError(
      "ASSET_INVALID",
      "Replacement container title must differ from the original jetway title",
    );
  const source = targetAirport(parseXml(airport.sourceXml), airport.icao);
  const output = parseXml('<FSData version="9.0"/>');
  const a = output.createElement("Airport");
  // Only identity/reference-point fields belong in the additive override. Never copy flattening or airport deletion policy.
  for (const key of ["ident", "name", "lat", "lon", "alt", "altType", "magvar"])
    if (source.hasAttribute(key))
      a.setAttribute(key, source.getAttribute(key)!);
  const deletion = output.createElement("DeleteAirport");
  deletion.setAttribute("deleteAllJetways", "TRUE");
  a.append(deletion);
  for (const j of [...source.children].filter((j) => j.tagName === "Jetway")) {
    const copy = output.importNode(j, true) as Element;
    const scenery = copy.children[0];
    const original = scenery.children[0];
    const replacement = output.createElement("SimObject");
    replacement.setAttribute("containerTitle", checkedAsset.title!);
    if (original.hasAttribute("scale"))
      replacement.setAttribute("scale", original.getAttribute("scale")!);
    scenery.replaceChild(replacement, original);
    a.append(copy);
  }
  output.documentElement.append(a);
  const packageName = `uap-${airport.icao.toLowerCase()}-${airport.sourceHash.slice(0, 8)}-${assetHash.slice(0, 8)}`;
  const textFile = (path: string, text: string): SourceFile => ({
    path,
    bytes: encode(text),
  });
  const packageXml = `<?xml version="1.0" encoding="utf-8"?>
<AssetPackage Version="0.1.0">
  <ItemSettings><ContentType>SCENERY</ContentType><Title>${xmlEscape("UAP " + airport.icao + " Jetway source")}</Title><Manufacturer>UAP</Manufacturer><Creator>UAP</Creator></ItemSettings>
  <Flags><VisibleInStore>false</VisibleInStore><CanBeReferenced>false</CanBeReferenced></Flags>
  <PackageOrderHint>CUSTOM_AIRPORT_PATCH</PackageOrderHint>
  <AssetGroups>
    <AssetGroup Name="JetwayPlacement"><Type>BGL</Type><Flags><FSXCompatibility>false</FSXCompatibility></Flags><AssetDir>PackageSources\\scenery\\</AssetDir><OutputDir>scenery\\world\\scenery\\</OutputDir></AssetGroup>
    <AssetGroup Name="JetwaySimObject"><Type Version="1">${simObjectAssetType(checkedAsset.files)}</Type><Flags><FSXCompatibility>false</FSXCompatibility></Flags><AssetDir>PackageSources\\SimObjects\\Misc\\${packageName}\\</AssetDir><OutputDir>SimObjects\\Misc\\${packageName}\\</OutputDir></AssetGroup>
  </AssetGroups>
</AssetPackage>
`;
  const files = [
    textFile(
      "UAP.xml",
      `<?xml version="1.0" encoding="utf-8"?>\n<Project Version="2" Name="${packageName}" FolderName="Packages" MetadataFolderName="PackagesMetadata"><OutputDirectory>.</OutputDirectory><TemporaryOutputDirectory>_PackageInt</TemporaryOutputDirectory><Packages><Package>PackageDefinitions\\${packageName}.xml</Package></Packages></Project>\n`,
    ),
    textFile(`PackageDefinitions/${packageName}.xml`, packageXml),
    textFile(
      `PackageSources/scenery/${airport.icao.toLowerCase()}-jetways.xml`,
      '<?xml version="1.0" encoding="utf-8"?>\n' +
        new XMLSerializer().serializeToString(output) +
        "\n",
    ),
  ];
  const cfg = checkedAsset.files.find((f) => /(^|\/)sim\.cfg$/i.test(f.path))!;
  const root = cfg.path.slice(0, cfg.path.length - "sim.cfg".length);
  for (const f of checkedAsset.files) {
    if (!f.path.startsWith(root))
      throw new UapError(
        "ASSET_INVALID",
        "Select only the SimObject source folder",
      );
    if (/\.blend$/i.test(f.path)) continue; // Blender is never a simulator build input.
    const report = validationReport(f);
    if (report) {
      files.push(report);
      continue;
    }
    files.push({
      path: `PackageSources/SimObjects/Misc/${packageName}/${f.path.slice(root.length)}`,
      bytes: normalizeTextureUris(f, checkedAsset.files),
    });
  }
  const warnings = [
    ...checkedAsset.issues.filter(
      (issue) => issue.code === "BLEND_ADAPTED_UNVERIFIED",
    ),
    {
      code: "SDK_UNVERIFIED",
      severity: "warning" as const,
      detail:
        "Source project only. Not compiled, installed, or tested in MSFS.",
    },
  ];
  files.push(
    textFile(
      "README.md",
      `# UAP ${airport.icao} — uncompiled source project\n\nThis is an SDK source draft, NOT a loadable Community package. No simulator installation or game verification has occurred. Open UAP.xml in the matching MSFS SDK Project Editor, review asset groups and resolve compiler diagnostics before any separate test deployment. Package/project schema compatibility still requires SDK compilation.\n\nThe source XML must represent the complete target airport jetway inventory. UAP cannot prove that an arbitrary supplied XML includes all active jetways from installed scenery. The override deletes ALL jetways at ${airport.icao} and recreates the ${airport.jetways.length} supported source placements. Existing runways, taxiways, parking, aprons and jetway links are not copied or deleted. Package ordering and compatibility with the original scenery must be tested manually.\n\nThe SimObject container title is ${asset.title}. Ensure this title is unique among installed SimObjects. Static checks found local model references, three named IK chains, endpoint hierarchy, six named hood behaviors/animations and wheel roll/orientation animations. This does not validate rig constraints, animation geometry, ground contact, doors, textures at runtime, or SDK compatibility. Existing source scale is preserved; non-unit jetway scaling does not scale IK bones in the simulator.\n\nAirport SHA-256: ${airport.sourceHash}\nAsset-set SHA-256: ${assetHash}\n\nOriginal source files are never edited. Blender sources are not copied into SDK assets. The optional experimental desktop adapter runs a built-in script with source auto-execution disabled; adapted rigs and materials require manual SDK and game validation. Delete this exported directory to remove the draft; this does not restore or modify a simulator installation.\n\nSDK references:\n- https://docs.flightsimulator.com/msfs2024/html/5_Content_Configuration/Environment/Airports_And_Facilities/Airport_XML_Properties.htm (Jetway and DeleteAirport)\n- https://docs.flightsimulator.com/msfs2024/html/5_Content_Configuration/Environment/Scenery_Objects/Scenery_XML_Properties.htm (SimObject containerTitle and scale)\n- https://docs.flightsimulator.com/msfs2024/html/5_Content_Configuration/Models/Model_XML_Properties.htm (IKChain)\n`,
    ),
  );
  return {
    packageName,
    icao: airport.icao,
    jetwayCount: airport.jetways.length,
    sourceHash: airport.sourceHash,
    assetHash,
    strategy: "airport-xml",
    files,
    warnings,
  };
}

function replaceSimObjectTitle(
  bytes: Uint8Array,
  expectedTitle: string,
  targetTitle: string,
): Uint8Array {
  const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  const lines = text.split(/\r?\n/);
  let section = "";
  let replaced = 0;
  const updated = lines.map((line) => {
    const heading = line.trim().match(/^\[([^\]]+)\]$/);
    if (heading) section = heading[1].toLowerCase();
    if (section !== "fltsim.0") return line;
    const title = line.match(/^(\s*title\s*=\s*)(.*?)(\s*(?:[;#].*)?)$/i);
    if (!title) return line;
    const value = title[2].replace(/^"|"$/g, "");
    if (value !== expectedTitle)
      throw new UapError("ASSET_INVALID", "Target SimObject title changed");
    replaced++;
    return `${title[1]}${targetTitle}${title[3]}`;
  });
  if (replaced !== 1)
    throw new UapError(
      "ASSET_INVALID",
      "Expected one title in [fltsim.0] of sim.cfg",
    );
  return encode(updated.join("\n"));
}

type IniBlock = { section: string | null; lines: string[] };

function parseIniBlocks(text: string): IniBlock[] {
  const blocks: IniBlock[] = [];
  for (const line of text.split(/\r?\n/)) {
    const match = line.trim().match(/^\[([^\]]+)\]$/);
    if (match) blocks.push({ section: match[1].toLowerCase(), lines: [line] });
    else if (blocks.length) blocks.at(-1)!.lines.push(line);
    else blocks.push({ section: null, lines: [line] });
  }
  return blocks;
}

function mergeSimObjectConfig(
  replacementBytes: Uint8Array,
  targetBytes: Uint8Array,
  replacementTitle: string,
  targetTitle: string,
): Uint8Array {
  const decoder = new TextDecoder("utf-8", { fatal: true });
  const replacement = parseIniBlocks(
    decoder.decode(
      replaceSimObjectTitle(replacementBytes, replacementTitle, targetTitle),
    ),
  ).filter((block) => block.section !== "uap");
  const target = parseIniBlocks(decoder.decode(targetBytes)).filter(
    (block) => block.section !== "uap",
  );
  const sectionBlocks = new Map(
    replacement
      .filter((block) => block.section)
      .map((block) => [block.section!, block]),
  );
  for (const targetBlock of target) {
    if (!targetBlock.section) continue;
    const replacementBlock = sectionBlocks.get(targetBlock.section);
    if (!replacementBlock) {
      replacement.push(targetBlock);
      sectionBlocks.set(targetBlock.section, targetBlock);
      continue;
    }
    const keys = new Set(
      replacementBlock.lines
        .slice(1)
        .map((line) =>
          line
            .match(/^\s*([^=;#]+?)\s*=/)?.[1]
            ?.trim()
            .toLowerCase(),
        )
        .filter((key): key is string => !!key),
    );
    for (const line of targetBlock.lines.slice(1)) {
      const key = line
        .match(/^\s*([^=;#]+?)\s*=/)?.[1]
        ?.trim()
        .toLowerCase();
      if (!key || keys.has(key)) continue;
      replacementBlock.lines.push(line);
      keys.add(key);
    }
  }
  return encode(replacement.map((block) => block.lines.join("\n")).join("\n"));
}

/**
 * Build a model-only VFS overlay for an existing airport SimObject. This keeps
 * the airport's BGL placement and title references intact; runtime precedence
 * still has to be verified in MSFS for the target scenery.
 */
export async function createSimObjectOverrideDraft(
  asset: AssetReport,
  target: AssetReport,
  targetFolder: string,
  category: SimObjectCategory,
  icao: string,
): Promise<PatchDraft> {
  assertAssetReport(asset);
  assertAssetReport(target);
  if (!asset.ready || !target.ready) throw new UapError("INPUT_NOT_READY");
  if (!SIMOBJECT_CATEGORIES.includes(category)) {
    throw new UapError("PATH_UNSAFE", "Invalid target SimObject category");
  }
  const safeFolder = targetFolder.trim();
  if (
    !/^[A-Za-z0-9_.-]{1,80}$/.test(safeFolder) ||
    safeFolder === "." ||
    safeFolder === ".."
  )
    throw new UapError("PATH_UNSAFE", "Invalid target SimObject folder");
  if (!/^[A-Z0-9]{3,8}$/.test(icao))
    throw new UapError("AIRPORT_NOT_FOUND", "Invalid airport code");

  const [checkedAsset, checkedTarget, assetHash, targetHash] =
    await Promise.all([
      inspectAssets(asset.files),
      inspectAssets(target.files),
      fingerprint(asset.files),
      fingerprint(target.files),
    ]);
  if (
    !checkedAsset.ready ||
    !checkedTarget.ready ||
    assetHash !== asset.fingerprint ||
    targetHash !== target.fingerprint ||
    checkedAsset.title !== asset.title ||
    checkedTarget.title !== target.title
  )
    throw new UapError("INPUT_CHANGED");
  const cfg = checkedAsset.files.find((f) => /(^|\/)sim\.cfg$/i.test(f.path));
  const targetCfg = checkedTarget.files.find((f) =>
    /(^|\/)sim\.cfg$/i.test(f.path),
  );
  if (!cfg || !targetCfg || !checkedAsset.title || !checkedTarget.title)
    throw new UapError("ASSET_INCOMPLETE");

  const packageName = `zz-uap-${icao.toLowerCase()}-simobject-${targetHash.slice(0, 8)}-${assetHash.slice(0, 8)}`;
  const outputRoot = `PackageSources/SimObjects/${category}/${safeFolder}`;
  const textFile = (path: string, text: string): SourceFile => ({
    path,
    bytes: encode(text),
  });
  const packageXml = `<?xml version="1.0" encoding="utf-8"?>
<AssetPackage Version="0.1.0">
  <ItemSettings><ContentType>SCENERY</ContentType><Title>${xmlEscape("UAP " + icao + " Jetway SimObject override")}</Title><Manufacturer>UAP</Manufacturer><Creator>UAP</Creator></ItemSettings>
  <Flags><VisibleInStore>false</VisibleInStore><CanBeReferenced>false</CanBeReferenced></Flags>
  <PackageOrderHint>CUSTOM_AIRPORT_PATCH</PackageOrderHint>
  <AssetGroups>
    <AssetGroup Name="JetwaySimObject"><Type Version="1">${simObjectAssetType(checkedAsset.files)}</Type><Flags><FSXCompatibility>false</FSXCompatibility></Flags><AssetDir>${outputRoot.replaceAll("/", "\\")}\\</AssetDir><OutputDir>SimObjects\\${category}\\${safeFolder}\\</OutputDir></AssetGroup>
  </AssetGroups>
</AssetPackage>
`;
  const files: SourceFile[] = [
    textFile(
      "UAP.xml",
      `<?xml version="1.0" encoding="utf-8"?>\n<Project Version="2" Name="${packageName}" FolderName="Packages" MetadataFolderName="PackagesMetadata"><OutputDirectory>.</OutputDirectory><TemporaryOutputDirectory>_PackageInt</TemporaryOutputDirectory><Packages><Package>PackageDefinitions\\${packageName}.xml</Package></Packages></Project>\n`,
    ),
    textFile(`PackageDefinitions/${packageName}.xml`, packageXml),
  ];
  const cfgPath = cfg.path;
  const root = cfgPath.slice(0, cfgPath.length - "sim.cfg".length);
  for (const file of checkedAsset.files) {
    if (!file.path.startsWith(root))
      throw new UapError("ASSET_INVALID", "Select exactly one SimObject");
    if (/\.blend$/i.test(file.path)) continue;
    const report = validationReport(file);
    if (report) {
      files.push(report);
      continue;
    }
    files.push({
      path: `${outputRoot}/${file.path.slice(root.length)}`,
      bytes:
        file === cfg
          ? mergeSimObjectConfig(
              file.bytes,
              targetCfg.bytes,
              checkedAsset.title,
              checkedTarget.title,
            )
          : normalizeTextureUris(file, checkedAsset.files),
    });
  }

  const warnings = [
    ...checkedAsset.issues.filter(
      (issue) => issue.code === "BLEND_ADAPTED_UNVERIFIED",
    ),
    {
      code: "VFS_OVERRIDE_UNVERIFIED",
      severity: "warning" as const,
      detail:
        "The project overlays the selected SimObject path and container title. SDK compilation, package priority, airport resolution and in-game GSX behavior remain unverified.",
    },
  ];
  files.push(
    textFile(
      "README.md",
      `# UAP ${icao} SimObject override — source project\n\nThis package is intended to replace the files mounted at \`SimObjects/${category}/${safeFolder}\` while preserving the existing airport BGL and its jetway placement records. It registers the same SimObject container title, \`${checkedTarget.title}\`, as the selected airport asset. Every existing airport placement that references this exact container title can resolve to the replacement; the overlay does not add, move, or remove gate placements. Placements using another container title are outside this overlay. The package uses the \`CUSTOM_AIRPORT_PATCH\` order hint and a \`zz-uap-\` package name so that the SDK VFS priority rules can place it after the ZGSZ airport package.\n\nThis is a source project, not a compiled or installed package. Do not use the standalone source SimObject title \`${checkedAsset.title}\` as the airport overlay; this project rewrites it to the selected target title. The SDK Package Tool must compile it, then the VFS Projector and an in-game ZGSZ test must confirm that the replacement model wins resolution and that GSX still operates the existing jetway. The compiled BGL, airport package, GSX files and selected source SimObject are not modified by this project.\n\nTarget container title: ${checkedTarget.title}\nTarget VFS folder: SimObjects/${category}/${safeFolder}\nReplacement source title: ${checkedAsset.title}\n\nThe Blender file is not a simulator build input. The model's IK, animations, textures, door compatibility and GSX behavior still require SDK and game validation.\n`,
    ),
  );
  return {
    packageName,
    icao,
    jetwayCount: null,
    sourceHash: targetHash,
    assetHash,
    strategy: "simobject-override",
    files,
    warnings,
  };
}
