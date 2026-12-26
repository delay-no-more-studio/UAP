import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import App from "./App";
import { exportDraft, undoExport } from "./native";
vi.mock("./native", () => ({ exportDraft: vi.fn(), undoExport: vi.fn() }));
vi.mock("./core/assets", () => ({
  inspectAssets: vi.fn(async () => ({
    ready: true,
    files: [],
    title: "Test",
    issues: [],
    previewPath: null,
  })),
}));
vi.mock("./core/airport", () => ({
  analyzeAirport: vi.fn(async () => ({
    ready: true,
    icao: "TEST",
    jetways: [],
    issues: [],
  })),
}));
vi.mock("./core/patch", () => ({
  createPatchDraft: vi.fn(async () => ({
    packageName: "test",
    files: [],
    warnings: [],
  })),
}));
vi.mock("./components/ModelViewer", () => ({ default: () => null }));
vi.mock("./components/ImportPanel", () => ({
  default: ({ onFiles }: { onFiles: (files: File[]) => void }) => (
    <button
      onClick={() =>
        onFiles([
          Object.assign(new File(["data"], "sim.cfg"), {
            arrayBuffer: async () => new ArrayBuffer(4),
          }),
        ])
      }
    >
      Import test asset
    </button>
  ),
}));
vi.mock("./components/AirportPanel", () => ({
  default: ({
    onFile,
    setIcao,
  }: {
    onFile: (file: File) => void;
    setIcao: (s: string) => void;
  }) => (
    <>
      <button
        onClick={() =>
          onFile(
            Object.assign(new File(["xml"], "airport.xml"), {
              text: async () => "<xml/>",
            }),
          )
        }
      >
        Import test airport
      </button>
      <button onClick={() => setIcao("OTHER")}>Change airport identity</button>
    </>
  ),
}));
vi.mock("./components/ReviewPanel", () => ({
  default: ({
    setConfirmed,
    onGenerate,
    onExport,
    draft,
    busy,
  }: {
    setConfirmed: (v: boolean) => void;
    onGenerate: () => void;
    onExport: () => void;
    draft: unknown;
    busy: boolean;
  }) => (
    <>
      <button onClick={() => setConfirmed(true)}>Confirm inventory</button>
      <button onClick={onGenerate}>Generate test draft</button>
      {!!draft && (
        <button disabled={busy} onClick={onExport}>
          Export test draft
        </button>
      )}
    </>
  ),
}));
beforeEach(() => {
  vi.stubGlobal("localStorage", { getItem: () => "en", setItem: vi.fn() });
  vi.mocked(exportDraft).mockReset();
  vi.mocked(undoExport).mockReset();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
async function createDraft() {
  fireEvent.click(screen.getByRole("button", { name: "Import test asset" }));
  await waitFor(() =>
    expect(
      (
        screen.getByRole("button", {
          name: /Choose airport/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: /Choose airport/ }));
  fireEvent.click(screen.getByRole("button", { name: "Import test airport" }));
  await waitFor(() =>
    expect(
      (
        screen.getByRole("button", {
          name: /Review & export/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: /Review & export/ }));
  fireEvent.click(screen.getByRole("button", { name: "Confirm inventory" }));
  fireEvent.click(screen.getByRole("button", { name: "Generate test draft" }));
  await screen.findByRole("button", { name: "Export test draft" });
}
it("retains every receipt across exports and input changes; failed undo retains its receipt", async () => {
  vi.mocked(exportDraft)
    .mockResolvedValueOnce({ path: "/one/source", token: "one" })
    .mockResolvedValueOnce({ path: "/two/source", token: "two" });
  render(<App />);
  await createDraft();
  fireEvent.click(screen.getByRole("button", { name: "Export test draft" }));
  await screen.findByRole("button", {
    name: "Undo source export: /one/source",
  });
  fireEvent.click(screen.getByRole("button", { name: "Export test draft" }));
  await screen.findByRole("button", {
    name: "Undo source export: /two/source",
  });
  fireEvent.click(screen.getByRole("button", { name: /Choose airport/ }));
  fireEvent.click(
    screen.getByRole("button", { name: "Change airport identity" }),
  );
  expect(
    screen.getByRole("button", { name: "Undo source export: /one/source" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Undo source export: /two/source" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Import jetway/ }));
  fireEvent.click(screen.getByRole("button", { name: "Import test asset" }));
  await waitFor(() =>
    expect(
      (
        screen.getByRole("button", {
          name: "Undo source export: /one/source",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false),
  );
  vi.mocked(undoExport)
    .mockRejectedValueOnce(new Error("Changed exported files"))
    .mockResolvedValueOnce(undefined);
  fireEvent.click(
    screen.getByRole("button", { name: "Undo source export: /one/source" }),
  );
  await screen.findByRole("alert");
  expect(
    screen.getByRole("button", { name: "Undo source export: /one/source" }),
  ).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "Undo source export: /one/source" }),
  );
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "Undo source export: /one/source" }),
    ).toBeNull(),
  );
  expect(undoExport).toHaveBeenNthCalledWith(1, "one");
  expect(undoExport).toHaveBeenNthCalledWith(2, "one");
  expect(
    screen.getByRole("button", { name: "Undo source export: /two/source" }),
  ).toBeTruthy();
});
