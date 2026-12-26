import { UapError, type AirportReport, type Placement } from "./types";
import { encode, hash, MAX_SOURCE, parseXml } from "./shared";
const analyses = new WeakMap<AirportReport, string>();
export function assertAirportReport(report: AirportReport) {
  if (analyses.get(report) !== JSON.stringify(report))
    throw new UapError("INPUT_CHANGED");
}
const META = ["displayName", "parentGroupID", "groupIndex"];
const JETWAY_ATTRS = [...META, "gateName", "parkingNumber", "suffix"];
const POSITION_ATTRS = [
  ...META,
  "lat",
  "lon",
  "alt",
  "altType",
  "pitch",
  "bank",
  "heading",
  "altitudeIsAgl",
  "snapToGround",
  "snapToNormal",
  "imageComplexity",
];
function attributesAllowed(el: Element, allowed: string[]) {
  return [...el.attributes].every((a) => allowed.includes(a.name));
}
function numeric(value: string, min = -Infinity, max = Infinity) {
  return (
    /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value) &&
    Number(value) >= min &&
    Number(value) <= max
  );
}
export function targetAirport(doc: Document, icao: string): Element {
  if (doc.documentElement.tagName !== "FSData")
    throw new UapError("XML_INVALID", "Expected FSData");
  const matches = [...doc.getElementsByTagName("Airport")].filter(
    (a) => a.getAttribute("ident")?.toUpperCase() === icao,
  );
  if (!matches.length) throw new UapError("AIRPORT_NOT_FOUND", icao);
  if (matches.length !== 1 || matches[0].parentElement !== doc.documentElement)
    throw new UapError("AIRPORT_AMBIGUOUS", icao);
  return matches[0];
}
export function readPlacement(j: Element): Placement {
  const fail = () => {
    throw new UapError(
      "JETWAY_UNSUPPORTED",
      "Only one complete SceneryObject with a SimObject or LibraryObject reference is supported per Jetway",
    );
  };
  const gate = j.getAttribute("gateName") ?? "",
    number = j.getAttribute("parkingNumber") ?? "";
  if (
    !attributesAllowed(j, JETWAY_ATTRS) ||
    !/^(?:DOCK|GATE(?:_[A-Z])?|(?:N|NE|NW|E|S|SE|SW|W)_PARKING|PARKING|NONE)$/.test(
      gate,
    ) ||
    !/^\d+$/.test(number) ||
    (j.hasAttribute("suffix") &&
      !/^(NONE|GATE_[A-Z])$/.test(j.getAttribute("suffix")!))
  )
    fail();
  const s = j.children[0];
  if (
    j.children.length !== 1 ||
    s.tagName !== "SceneryObject" ||
    !attributesAllowed(s, POSITION_ATTRS)
  )
    fail();
  const attr = (n: string) => s.getAttribute(n) ?? "";
  if (
    !numeric(attr("lat"), -90, 90) ||
    !numeric(attr("lon"), -180, 180) ||
    !numeric(attr("alt").replace(/[FM]$/i, "")) ||
    !numeric(attr("heading"), -360, 360) ||
    !/^(TRUE|FALSE)$/i.test(attr("altitudeIsAgl"))
  )
    fail();
  for (const key of ["pitch", "bank"])
    if (s.hasAttribute(key) && !numeric(attr(key), -360, 360)) fail();
  for (const key of ["snapToGround", "snapToNormal"])
    if (s.hasAttribute(key) && !/^(TRUE|FALSE)$/i.test(attr(key))) fail();
  if (s.hasAttribute("altType") && !/^(GEOID|ELLIPSOID)$/.test(attr("altType")))
    fail();
  const model = s.children[0];
  if (
    s.children.length !== 1 ||
    !["SimObject", "LibraryObject"].includes(model.tagName) ||
    model.children.length
  )
    fail();
  if (
    !attributesAllowed(
      model,
      model.tagName === "SimObject"
        ? ["containerTitle", "scale"]
        : ["name", "scale"],
    )
  )
    fail();
  const title = model.getAttribute(
    model.tagName === "SimObject" ? "containerTitle" : "name",
  );
  if (
    !title ||
    (model.hasAttribute("scale") &&
      (!numeric(model.getAttribute("scale")!) ||
        Number(model.getAttribute("scale")) <= 0))
  )
    fail();
  return {
    id: `${gate}:${number}:${j.getAttribute("suffix") ?? ""}`,
    gate: `${gate} ${number}${j.hasAttribute("suffix") ? " " + j.getAttribute("suffix") : ""}`,
    latitude: attr("lat"),
    longitude: attr("lon"),
    altitude: attr("alt"),
    heading: attr("heading"),
    altitudeIsAgl: attr("altitudeIsAgl"),
    model: title!,
  };
}
export async function analyzeAirport(
  xml: string,
  icao: string,
): Promise<AirportReport> {
  icao = icao.trim().toUpperCase();
  const tooLarge = xml.length > MAX_SOURCE || encode(xml).length > MAX_SOURCE;
  const sourceHash = tooLarge ? "" : await hash(encode(xml));
  const report: AirportReport = {
    icao,
    name: "",
    sourceHash,
    jetways: [],
    issues: [],
    ready: false,
    sourceXml: xml,
  };
  try {
    if (tooLarge) throw new UapError("SOURCE_TOO_LARGE");
    if (!/^[A-Z0-9]{3,8}$/.test(icao)) throw new UapError("AIRPORT_NOT_FOUND");
    const a = targetAirport(parseXml(xml), icao);
    report.name = a.getAttribute("name") ?? icao;
    if (
      !numeric(a.getAttribute("lat") ?? "", -90, 90) ||
      !numeric(a.getAttribute("lon") ?? "", -180, 180) ||
      !numeric((a.getAttribute("alt") ?? "").replace(/[FM]$/i, ""))
    )
      throw new UapError(
        "XML_INVALID",
        "Airport reference position is missing or invalid",
      );
    if (
      (a.hasAttribute("altType") &&
        !/^(GEOID|ELLIPSOID)$/.test(a.getAttribute("altType")!)) ||
      (a.hasAttribute("magvar") &&
        !numeric(a.getAttribute("magvar")!, -360, 360))
    )
      throw new UapError("XML_INVALID", "Invalid airport reference semantics");
    const jets = [...a.getElementsByTagName("Jetway")];
    if (!jets.length) throw new UapError("NO_JETWAYS");
    if (jets.some((j) => j.parentElement !== a))
      throw new UapError("JETWAY_UNSUPPORTED", "Nested jetways");
    report.jetways = jets.map(readPlacement);
    if (new Set(report.jetways.map((j) => j.id)).size !== jets.length)
      throw new UapError("JETWAY_UNSUPPORTED", "Duplicate parking identity");
    report.ready = true;
  } catch (e) {
    if (!(e instanceof UapError)) throw e;
    report.issues.push({ code: e.code, detail: e.detail, severity: "error" });
  }
  analyses.set(report, JSON.stringify(report));
  return report;
}
