// @vitest-environment jsdom
import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import TeletextGenerationMatrix from "./TeletextGenerationMatrix.vue";

vi.mock("../../grid-core/gridui-canvas", () => ({
  createGridUICanvas: () => Object.assign(document.createElement("div"), {
    setBuffer: vi.fn(),
    refit: vi.fn(),
  }),
}));

it("requires explicit approval of every layer for each generated draft", async () => {
  const matrix = mount(TeletextGenerationMatrix);
  await matrix.get("button").trigger("click");
  const exportButton = () => matrix.get("button:last-of-type");
  expect(exportButton().attributes("disabled")).toBeDefined();

  for (const layer of ["header", "scene", "subject"]) {
    await matrix.get(`[aria-label="${layer} decision"]`).setValue("approved");
  }
  expect(exportButton().attributes("disabled")).toBeUndefined();

  await matrix.get('[aria-label="scene decision"]').setValue("revise");
  expect(exportButton().attributes("disabled")).toBeDefined();

  await matrix.get("button").trigger("click");
  expect(matrix.get<HTMLSelectElement>('[aria-label="header decision"]').element.value).toBe("pending");
  expect(exportButton().attributes("disabled")).toBeDefined();
  matrix.unmount();
});
