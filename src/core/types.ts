export type Issue = {
  code: string;
  severity: "info" | "warning" | "error";
  detail?: string;
};
export type SourceFile = { path: string; bytes: Uint8Array };
export type AssetReport = {
  kind: "blend" | "simobject" | "preview" | "unknown";
  name: string;
  title: string | null;
  ready: boolean;
  files: SourceFile[];
  issues: Issue[];
  previewPath: string | null;
  fingerprint: string;
};
export type Placement = {
  id: string;
  gate: string;
  latitude: string;
  longitude: string;
  altitude: string;
  heading: string;
  model: string;
  altitudeIsAgl: string;
};
export type AirportReport = {
  icao: string;
  name: string;
  sourceHash: string;
  jetways: Placement[];
  issues: Issue[];
  ready: boolean;
  sourceXml: string;
};
export type PatchDraft = {
  packageName: string;
  icao: string;
  jetwayCount: number | null;
  sourceHash: string;
  assetHash: string;
  strategy: "airport-xml" | "simobject-override";
  files: SourceFile[];
  warnings: Issue[];
};
export const SIMOBJECT_CATEGORIES = [
  "Airplanes",
  "Animals",
  "Boats",
  "GroundVehicles",
  "Humans",
  "Landmarks",
  "Misc",
  "ProceduralCharacters",
] as const;
export type SimObjectCategory = (typeof SIMOBJECT_CATEGORIES)[number];
export class UapError extends Error {
  constructor(
    public code: string,
    public detail?: string,
  ) {
    super(code);
    this.name = "UapError";
  }
}
