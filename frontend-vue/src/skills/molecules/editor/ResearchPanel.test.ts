// @vitest-environment jsdom

import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ResearchPanel from "./ResearchPanel.vue";
import { getEditorSurface } from "../../../composables/useEditorSurface";
import { useToast } from "../../../composables/useToast";
import { useWorkspaceStore } from "../../../stores/workspace";
import type { FileNode } from "../../../stores/workspace";

const research = (title: string) => `---\ntitle: ${title}\ntype: research\n---\n\n# ${title}`;

function tree(): FileNode[] {
  return [
    {
      id: "/research", name: "research", type: "folder", path: "/research",
      children: [
        {
          id: "/research/deep", name: "deep", type: "folder", path: "/research/deep",
          children: [
            { id: "nested", name: "nested.md", type: "file", path: "/research/deep/nested.md", content: research("Nested") },
            { id: "plain", name: "plain.md", type: "file", path: "/research/deep/plain.md", content: "# Plain" },
          ],
        },
        { id: "top", name: "top.md", type: "file", path: "/research/top.md", content: research("Top") },
      ],
    },
  ];
}

function mountPanel() {
  const pinia = createPinia();
  setActivePinia(pinia);
  const ws = useWorkspaceStore();
  ws.tree = tree();
  const wrapper = mount(ResearchPanel, { global: { plugins: [pinia] } });
  return { wrapper, ws };
}

describe("ResearchPanel", () => {
  beforeEach(() => {
    useToast().dismissAll();
    getEditorSurface().closeEditor();
    vi.restoreAllMocks();
  });

  it("lists research docs nested below the first tree level", async () => {
    const { wrapper } = mountPanel();
    await wrapper.vm.$nextTick();
    const text = wrapper.text();
    expect(text).toContain("Nested");
    expect(text).toContain("Top");
    expect(text).not.toContain("Plain");
  });

  it("creates the synthesis in the selected file's folder (single destination)", async () => {
    const { wrapper, ws } = mountPanel();
    ws.selectedId = "top";
    const createFile = vi.spyOn(ws, "createFile").mockResolvedValue(
      { id: "/research/synthesis.md", name: "synthesis.md", type: "file", path: "/research/synthesis.md" } as never,
    );
    vi.spyOn(ws, "updateFileContent").mockImplementation(() => undefined);
    vi.spyOn(ws, "saveFile").mockResolvedValue(true as never);

    const checkbox = wrapper.findAll('input[type="checkbox"]')[0];
    await checkbox.setValue(true);
    const second = wrapper.findAll('input[type="checkbox"]')[1];
    await second.setValue(true);
    await wrapper.get(".research-panel__combine").trigger("click");

    const combine = wrapper.findComponent({ name: "CombineResearchModal" });
    (combine.vm as unknown as { create: () => void }).create();
    await vi.waitFor(() => expect(createFile).toHaveBeenCalled());
    expect(createFile.mock.calls[0][0]).toBe("/research");
  });

  it("copies the open document to Binder through the shared helper", async () => {
    const { wrapper, ws } = mountPanel();
    getEditorSurface().openFile({
      path: "/research/top.md", filename: "top.md", content: research("Top"), extension: "md",
    });
    ws.tree = tree();
    ws.selectedId = "top";
    await wrapper.vm.$nextTick();

    const fetchFn = vi.fn(async () => ({ ok: true }) as Response);
    vi.stubGlobal("fetch", fetchFn);
    const copyButton = wrapper
      .findAll("button")
      .find((b) => b.text().includes("Copy to Binder"));
    expect(copyButton).toBeDefined();
    await copyButton!.trigger("click");
    await vi.waitFor(() => expect(fetchFn).toHaveBeenCalled());
    const [, init] = (fetchFn.mock.calls as unknown as Array<[string, RequestInit]>)[0];
    const body = JSON.parse(String(init.body));
    expect(body).toMatchObject({ title: "top.md", source: "markdown-editor" });
    expect(body.content).toContain("type: research");
    vi.unstubAllGlobals();
  });
});
