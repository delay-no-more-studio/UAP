import { describe, expect, it } from "vitest";
import { inspectAssets } from "./assets";
import { encode } from "./shared";
import { gzipSync } from "fflate";
import { readBlendHeader } from "./blend";

// Zstandard-compressed modern header and repetitive synthetic scene payload.
const compressed = new Uint8Array([
  40, 181, 47, 253, 96, 55, 1, 29, 1, 0, 224, 66, 76, 69, 78, 68, 69, 82, 49,
  55, 45, 48, 49, 118, 48, 53, 48, 50, 115, 99, 101, 110, 101, 32, 100, 97, 116,
  97, 32, 1, 0, 96, 112, 85, 156,
]);

const inspect = (bytes: Uint8Array) =>
  inspectAssets([{ path: "ZGGG_T3_full_v08.blend", bytes }]);

describe("Blender source recognition", () => {
  it.each([
    compressed,
    gzipSync(encode("BLENDER17-01v0502" + "scene data ".repeat(50))),
  ])("recognizes a compressed modern Blender header", async (bytes) => {
    const report = await inspect(bytes);
    expect(report.kind).toBe("blend");
    expect(report.issues[0].code).toBe("BLEND_EXPORT_REQUIRED");
    expect(report.ready).toBe(false);
  });
  it("stops at the first frame instead of decoding a following oversized frame", () => {
    const oversized = new Uint8Array([40, 181, 47, 253, 0, 255, 0, 0, 0]);
    expect(readBlendHeader(oversized)).toBeNull();
    const joined = new Uint8Array(compressed.length + oversized.length);
    joined.set(compressed);
    joined.set(oversized, compressed.length);
    expect(readBlendHeader(joined)).toBe("BLENDER17-01v0502");
  });
  it("does not identify arbitrary compressed contents as Blender", async () => {
    const report = await inspect(gzipSync(encode("unrelated data".repeat(30))));
    expect(report.kind).toBe("unknown");
    expect(report.issues[0].code).toBe("BLEND_INVALID");
  });
  it.each([
    "BLENDER-v400",
    "BLENDER_V279",
    "BLENDER17-01v0500",
    "BLENDER17-01v0405",
  ])(
    "recognizes supported header %s without enabling export or preview",
    async (header) => {
      const report = await inspect(encode(header + "scene data"));
      expect(report.kind).toBe("blend");
      expect(report.ready).toBe(false);
      expect(report.previewPath).toBeNull();
      expect(report.issues.map((issue) => issue.code)).toEqual([
        "BLEND_EXPORT_REQUIRED",
      ]);
    },
  );
  it.each([
    [0x1f, 0x8b, 8, 0],
    [0x28, 0xb5, 0x2f, 0xfd],
  ])(
    "distinguishes compression from confirmed Blender contents: %j",
    async (...signature) => {
      const report = await inspect(new Uint8Array(signature));
      expect(report.kind).toBe("unknown");
      expect(report.ready).toBe(false);
      expect(report.issues[0].code).toBe("BLEND_COMPRESSED");
      expect(report.issues[0].severity).toBe("warning");
    },
  );
  it.each([
    "BLENDER",
    "BLENDER17-01v050",
    "BLENDER17-02v0500",
    "BLENDER17-01V0500",
    "BLENDER17-01vABCD",
  ])("does not accept truncated or unsupported header %s", async (header) => {
    const report = await inspect(encode(header));
    expect(report.ready).toBe(false);
    expect(report.issues[0].code).toBe("BLEND_HEADER_UNSUPPORTED");
  });
  it.each(["", "not a blend", "PK archive"])(
    "rejects unrelated contents %s",
    async (data) => {
      expect((await inspect(encode(data))).issues[0].code).toBe(
        "BLEND_INVALID",
      );
    },
  );
  it("reports multiple projects separately from invalid headers", async () => {
    const report = await inspectAssets(
      ["a.blend", "b.blend"].map((path) => ({
        path,
        bytes: encode("BLENDER17-01v0500"),
      })),
    );
    expect(report.issues[0].code).toBe("BLEND_AMBIGUOUS");
  });
});
