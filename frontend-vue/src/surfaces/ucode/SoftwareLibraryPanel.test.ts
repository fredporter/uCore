// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SoftwareLibraryPanel from "./SoftwareLibraryPanel.vue";

const title = {
  id: "basic-lab",
  title: "BBC BASIC Lab",
  summary: "A redistributable learning capsule.",
  year: 2026,
  platform: "uCode / BBC BASIC",
  status: "verified",
  treatment: "authentic",
  runtime: "bbc-console",
  entry: "programs/basic-lab/src/basic_lab.bbc",
  mediaPolicy: "catalogue-owned",
  lensCoverage: "input-aware",
  skins: ["teletext-classic"],
  controls: ["keyboard"],
  available: true,
  launchable: true,
};

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.includes("/api/ucode/info")) {
      return {
        status: 200,
        ok: true,
        json: async () => ({
          format: "ucode-runtime/1",
          capabilities: ["software-library.title-detail"],
        }),
      };
    }
    if (url.includes("/api/ucode/library/basic-lab")) {
      return {
        status: 200,
        ok: true,
        json: async () => ({
          format: "ucode-library-title/1",
          title,
          source: {
            path: "programs/basic-lab/src/basic_lab.bbc",
            available: true,
            text: '10 PRINT "HELLO"\n20 END',
          },
          learning: [],
          evidence: null,
          media: { policy: "catalogue-owned", state: "ready" },
        }),
      };
    }
    if (url.includes("/api/ucode/library")) {
      return { status: 200, ok: true, json: async () => ({ format: "ucode-library/1", titles: [title] }) };
    }
    throw new Error(`Unexpected request: ${url}`);
  }));
  Object.defineProperty(Element.prototype, "scrollTo", { configurable: true, value: vi.fn() });
});

describe("SoftwareLibraryPanel reading", () => {
  it("opens a BBC BASIC resource source in the shared sidebar reader", async () => {
    const wrapper = mount(SoftwareLibraryPanel);
    try {
      await flushPromises();
      await flushPromises();
      const read = wrapper.findAll("button").find((button) => button.text().includes("Read source in reader"));
      expect(read).toBeTruthy();
      await read!.trigger("click");
      await flushPromises();

      const drawer = wrapper.get('[aria-label="Reading view"]');
      expect(drawer.text()).toContain("BBC BASIC Lab · Source");
      expect(drawer.get("pre code").text()).toContain('10 PRINT "HELLO"');
      expect(drawer.get('[aria-label="Reading location"]').text()).toContain("uCode Software Library");

      await drawer.get('[aria-label="Return to library"]').trigger("click");
      await flushPromises();
      expect(wrapper.find('[aria-label="Reading view"]').exists()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });
});
