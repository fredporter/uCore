// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import AdvancedToolsPanel from "./AdvancedToolsPanel.vue";

/**
 * The K13 catalogue panel shows explicit capability/effect/status
 * labels, links only to owning surfaces, and never offers an action
 * for reference/retired entries (K13).
 */
function entryRow(overrides: Record<string, unknown> = {}) {
  return {
    id: "workflow:retired-execution",
    kind: "workflow",
    title: "Arbitrary development execution (retired)",
    description: "Generic host shell.",
    owner: "External development",
    capability: "open_hood",
    effect: "none",
    status: "retired",
    destination: null,
    detail: "Retired: POST /api/exec answers 410.",
    provenance: "F04 retirement (410)",
    available: true,
    ...overrides,
  };
}

function respond(entries: unknown[]) {
  const fetchMock = vi.fn(async () => new Response(
    JSON.stringify({ schema: "ucore.advanced-tools/1", entries, counts: { total: entries.length } }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  ));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function mountPanel() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/", component: { template: "<div/>" } }],
  });
  await router.push("/");
  await router.isReady();
  return mount(AdvancedToolsPanel, { global: { plugins: [router] } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("labels a retired entry and offers no in-app action", async () => {
  respond([entryRow()]);
  const wrapper = await mountPanel();
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();
  const text = wrapper.text();
  expect(text).toContain("retired");
  expect(text).toContain("External development");
  expect(text).toContain("410");
  expect(wrapper.find(".advanced-tools__detail a").exists()).toBe(false);
  expect(text).toContain("No in-app action");
});

it("shows capability, effect and status and links runnable entries to their owner", async () => {
  respond([
    entryRow({
      id: "skill:summarise_excerpt",
      kind: "skill",
      title: "Summarise excerpt",
      description: "Summarise text.",
      owner: "uCore",
      capability: "authenticated-user",
      effect: "read",
      status: "runnable",
      destination: "/system?tab=skills",
      detail: "Runs through the governed skills registry.",
      provenance: "builtin · v1.0.0 · reviewed",
    }),
  ]);
  const wrapper = await mountPanel();
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();
  const text = wrapper.text();
  expect(text).toContain("authenticated-user");
  expect(text).toContain("read");
  expect(text).toContain("runnable");
  const link = wrapper.get(".advanced-tools__detail a");
  expect(link.attributes("href")).toBe("/system?tab=skills");
});

it("marks a runnable row whose capability this profile lacks", async () => {
  respond([
    entryRow({
      id: "app:ollama",
      kind: "application",
      title: "Ollama",
      capability: "manage_applications",
      effect: "none",
      status: "runnable",
      destination: "/snackbar?tab=apps",
      available: false,
    }),
  ]);
  const wrapper = await mountPanel();
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();
  const text = wrapper.text();
  expect(text).toContain("manage_applications");
  expect(text).toContain("not held by this profile");
  expect(text).toContain("Runnable — capability not held");
});

it("reports an unavailable catalogue instead of an empty claim", async () => {
  const fetchMock = vi.fn(async () => new Response("no", { status: 503 }));
  vi.stubGlobal("fetch", fetchMock);
  const wrapper = await mountPanel();
  await flushPromises();
  expect(wrapper.text()).toContain("Could not load the advanced tools catalogue");
});
