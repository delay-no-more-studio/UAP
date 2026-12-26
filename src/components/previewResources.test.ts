import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPreviewResources } from "./previewResources";
const file = { path: "Model/Texture.PNG", bytes: new Uint8Array([1, 2, 3]) };
beforeEach(() => {
  let id = 0;
  vi.stubGlobal("URL", {
    createObjectURL: vi.fn(() => `blob:owned-${++id}`),
    revokeObjectURL: vi.fn(),
  });
});
afterEach(() => vi.unstubAllGlobals());
describe("selected preview resources", () => {
  it("maps mixed-case dependencies and caches by canonical path", () => {
    const r = createPreviewResources([file]);
    expect(r.get("model/TEXTURE.png")).toBe(file);
    expect(r.resolve("MODEL/texture.png")).toBe(r.resolve(file.path));
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    r.dispose();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:owned-1");
  });
  it("rejects case-insensitive ambiguous imports", () =>
    expect(() =>
      createPreviewResources([file, { ...file, path: "model/texture.png" }]),
    ).toThrow("Ambiguous"));
  it("resolves glTF texture paths relative to the model directory", async () => {
    const texture = { path: "texture/bridge.png", bytes: new Uint8Array([4]) };
    const r = createPreviewResources([
      { path: "model/bridge.gltf", bytes: new Uint8Array() },
      texture,
    ]);
    expect(r.resolve("model/../texture/bridge.png")).toBe(
      r.resolve(texture.path),
    );
    const buffer = {
      path: "SimObject/model/jetway.bin",
      bytes: new Uint8Array([5]),
    };
    const modelDirResource = createPreviewResources([
      { path: "SimObject/model/jetway.gltf", bytes: new Uint8Array() },
      buffer,
    ]);
    expect(modelDirResource.resolve("jetway.bin", "SimObject/model/")).toBe(
      modelDirResource.resolve(buffer.path),
    );
    modelDirResource.dispose();
    await expect(
      r.prepare(
        {
          json: { images: [{ uri: "../texture/bridge.png" }] },
          getDependency: vi.fn(),
        },
        "model/",
      ),
    ).resolves.toBeUndefined();
    r.dispose();
  });
  it.each([
    "blob:untrusted",
    "data:image/png;base64,a",
    "https://example.org/a",
    "../../outside",
    "/absolute",
    "model/%2e%2e/out",
  ])("blocks source URI %s", async (uri) => {
    const r = createPreviewResources([file]);
    expect(() => r.resolve(uri)).toThrow();
    await expect(
      r.prepare({ json: { images: [{ uri }] }, getDependency: vi.fn() }),
    ).rejects.toThrow();
    r.dispose();
  });
  it("allows only owned URLs generated from embedded image bytes", async () => {
    const r = createPreviewResources([]);
    const image: { bufferView?: number; mimeType: string; uri?: string } = {
      bufferView: 0,
      mimeType: "image/png",
    };
    const dependency = vi.fn(async () => new Uint8Array([1, 2]).buffer);
    await r.prepare({ json: { images: [image] }, getDependency: dependency });
    expect(dependency).toHaveBeenCalledWith("bufferView", 0);
    expect(image.bufferView).toBeUndefined();
    expect(r.resolve(image.uri!)).toBe("blob:owned-1");
    expect(() => r.resolve("blob:other")).toThrow();
    r.dispose();
    expect(() => r.resolve(image.uri!)).toThrow("disposed");
  });
  it("does not leak URLs when image extraction finishes after disposal", async () => {
    const r = createPreviewResources([]);
    let finish!: (v: ArrayBuffer) => void;
    const pending = r.prepare({
      json: { images: [{ bufferView: 0, mimeType: "image/png" }] },
      getDependency: () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    });
    r.dispose();
    finish(new ArrayBuffer(1));
    await expect(pending).rejects.toThrow("disposed");
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });
});
