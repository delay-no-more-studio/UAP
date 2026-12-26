import type { SourceFile } from "../core/types";
import { safePath } from "../core/shared";
type ImageSource = { uri?: string; bufferView?: number; mimeType?: string };
type PreviewParser = {
  json: { images?: ImageSource[] };
  getDependency: (type: string, index: number) => Promise<unknown>;
};
/** Own every URL we permit; selected resources follow the core's case-insensitive path rules. */
export function createPreviewResources(files: SourceFile[]) {
  const selected = new Map<string, SourceFile>(),
    owned = new Set<string>(),
    cache = new Map<string, string>();
  let disposed = false;
  for (const file of files) {
    const key = safePath(file.path).toLowerCase();
    if (selected.has(key))
      throw new Error("Ambiguous case-insensitive resource path");
    selected.set(key, file);
  }
  // glTF image URIs are relative to the model file, so `../texture/x.png` is
  // valid when the model lives in a subdirectory. Normalize within the selected
  // asset set while refusing paths that escape its root.
  const validateResourceUri = (uri: string) => {
    if (
      !uri ||
      uri.startsWith("/") ||
      uri.includes("\\") ||
      /[\x00-\x1f<>:\"|?*%#]/.test(uri)
    )
      throw new Error("Invalid resource URI");
    for (const segment of uri.split("/"))
      if (segment && segment !== "." && segment !== "..") safePath(segment);
  };
  const canonicalResourcePath = (uri: string, basePath = "") => {
    validateResourceUri(uri);
    const segments = basePath
      .split("/")
      .filter((segment) => segment && segment !== ".");
    for (const segment of uri.split("/")) {
      if (!segment || segment === ".") continue;
      if (segment === "..") {
        if (!segments.length) throw new Error("Resource path escapes asset");
        segments.pop();
      } else {
        safePath(segment);
        segments.push(segment);
      }
    }
    if (!segments.length) throw new Error("Invalid resource URI");
    return segments.join("/");
  };
  const get = (path: string) => {
    const file = selected.get(safePath(path).toLowerCase());
    if (!file) throw new Error(`Missing local resource: ${path}`);
    return file;
  };
  const makeUrl = (bytes: Uint8Array, type?: string) => {
    if (disposed) throw new Error("Preview was disposed");
    const url = URL.createObjectURL(
      new Blob([new Uint8Array(bytes)], { type }),
    );
    owned.add(url);
    return url;
  };
  const resolve = (uri: string, basePath = "") => {
    if (disposed) throw new Error("Preview was disposed");
    if (owned.has(uri)) return uri;
    const file = get(canonicalResourcePath(uri, basePath)),
      key = file.path.toLowerCase();
    let url = cache.get(key);
    if (!url) {
      url = makeUrl(file.bytes);
      cache.set(key, url);
    }
    return url;
  };
  const prepare = async (parser: PreviewParser, basePath = "") => {
    // Reject source-provided URL schemes before resolving any dependencies. A blob URL
    // can only enter the parser below, from the selected file's embedded image bytes.
    const validate = (value: unknown): void => {
      if (!value || typeof value !== "object") return;
      for (const [key, child] of Object.entries(value)) {
        if (key === "uri") {
          if (typeof child !== "string")
            throw new Error("Invalid resource URI");
          canonicalResourcePath(child, basePath);
        } else validate(child);
      }
    };
    validate(parser.json);
    for (const image of parser.json.images ?? [])
      if (image.bufferView !== undefined) {
        if (
          image.uri !== undefined ||
          !Number.isInteger(image.bufferView) ||
          image.bufferView < 0 ||
          !/^image\/(png|jpeg|webp|ktx2)$/.test(image.mimeType ?? "")
        )
          throw new Error("Invalid embedded image");
        const buffer = await parser.getDependency(
          "bufferView",
          image.bufferView,
        );
        if (!(buffer instanceof ArrayBuffer))
          throw new Error("Invalid embedded image buffer");
        image.uri = makeUrl(new Uint8Array(buffer), image.mimeType);
        delete image.bufferView;
      }
  };
  return {
    get,
    resolve,
    prepare,
    dispose: () => {
      disposed = true;
      owned.forEach((url) => URL.revokeObjectURL(url));
      owned.clear();
      cache.clear();
    },
  };
}
