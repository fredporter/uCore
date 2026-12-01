import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

for (const width of [1280, 390]) {
  test(`After Hours reviews and exports both pages at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    await page.goto("/ucode/?tab=teletext");
    await page.getByRole("button", { name: "Controls", exact: true }).click();
    await page.getByRole("button", { name: "Graphics", exact: true }).click();
    const matrix = page.getByRole("region", { name: "After Hours approvals matrix" });

    for (const number of [301, 302]) {
      await matrix.getByLabel("Artwork").selectOption(String(number));
      await matrix.getByRole("button", { name: "Generate layers" }).click();
      for (const layer of ["header", "scene", "subject", "all"]) {
        await matrix.getByRole("combobox", { name: "Preview", exact: true }).selectOption(layer);
        const preview = matrix.getByRole("img", { name: `Page ${number} ${layer} preview` });
        await expect(preview.locator("canvas")).toBeVisible();
        const box = await preview.locator("canvas").boundingBox();
        expect(box!.width).toBeLessThanOrEqual(width);
      }
      await test.info().attach(`p${number}-${width}`, { body: await matrix.locator("canvas").screenshot(), contentType: "image/png" });
      const exportButton = matrix.getByRole("button", { name: "Export approved layers" });
      await matrix.getByLabel("header decision").selectOption("revise");
      await matrix.getByLabel("scene decision").selectOption("approved");
      await matrix.getByLabel("subject decision").selectOption("approved");
      await expect(exportButton).toBeDisabled();
      await matrix.getByLabel("header decision").selectOption("approved");
      const [download] = await Promise.all([page.waitForEvent("download"), exportButton.click()]);
      expect(download.suggestedFilename()).toBe(`after-hours-${number}.json`);
      const artifact = JSON.parse(await readFile((await download.path())!, "utf8"));
      expect(artifact).toMatchObject({
        page: number, columns: 80, rows: 24,
        approvals: { header: "approved", scene: "approved", subject: "approved" },
      });
      expect(artifact.layers.map((layer: { id: string }) => layer.id)).toEqual(["header", "scene", "subject"]);
    }
  });
}
