import { UapError, type SourceFile } from "./types";
export const MAX_SOURCE = 10 * 1024 * 1024;
export const encode = (text: string) => new TextEncoder().encode(text);
export const decode = (bytes: Uint8Array) =>
  new TextDecoder("utf-8", { fatal: true }).decode(bytes);
export async function hash(bytes: Uint8Array): Promise<string> {
  return Array.from(
    new Uint8Array(
      await crypto.subtle.digest("SHA-256", new Uint8Array(bytes).buffer),
    ),
    (b) => b.toString(16).padStart(2, "0"),
  ).join("");
}
export async function fingerprint(files: SourceFile[]) {
  const entries = await Promise.all(
    [...files]
      .sort((a, b) => a.path.localeCompare(b.path))
      .map(async (f) => [f.path, f.bytes.length, await hash(f.bytes)]),
  );
  return hash(encode(JSON.stringify(entries)));
}
export function parseXml(text: string): Document {
  if (encode(text).length > MAX_SOURCE) throw new UapError("SOURCE_TOO_LARGE");
  if (/<!DOCTYPE|<!ENTITY/i.test(text))
    throw new UapError(
      "XML_INVALID",
      "DTD and entity declarations are unsupported",
    );
  const doc = new DOMParser().parseFromString(text, "application/xml");
  if (
    doc.querySelector("parsererror") ||
    !doc.documentElement ||
    [...doc.getElementsByTagName("*")].some((e) => e.namespaceURI)
  )
    throw new UapError("XML_INVALID");
  return doc;
}
export function safePath(path: string): string {
  if (
    !path ||
    path.includes("\\") ||
    /[\x00-\x1f<>:"|?*%]/.test(path) ||
    path
      .split("/")
      .some(
        (p) =>
          !p ||
          p === "." ||
          p === ".." ||
          /[. ]$/.test(p) ||
          /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)/i.test(p),
      )
  )
    throw new UapError("PATH_UNSAFE", path);
  return path;
}
export function relativePath(base: string, ref: string) {
  safePath(base);
  if (
    !ref ||
    ref.startsWith("/") ||
    ref.includes(":") ||
    ref.includes("?") ||
    ref.includes("#")
  )
    throw new UapError("PATH_UNSAFE", ref);
  const resolved = base.split("/").slice(0, -1);
  for (const segment of ref.replaceAll("\\", "/").split("/")) {
    if (!segment || segment === ".") continue;
    if (segment === "..") {
      if (resolved.length === 0) throw new UapError("PATH_UNSAFE", ref);
      resolved.pop();
      continue;
    }
    safePath(segment);
    resolved.push(segment);
  }
  if (resolved.length === 0) throw new UapError("PATH_UNSAFE", ref);
  return resolved.join("/");
}
export const xmlEscape = (s: string) =>
  s
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
