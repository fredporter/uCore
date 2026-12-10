// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createRouter, createMemoryHistory } from "vue-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSnackbarOpsStore } from "../../../stores/snackbarOps";
import SnackbarSkillsPanel from "./SnackbarSkillsPanel.vue";

/**
 * A disabled skill is listed with a Disabled badge and cannot be run (A06):
 * Run is disabled in the row, and the run path refuses before any fetch.
 */
beforeEach(() => {
  setActivePinia(createPinia());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function seedExecutables() {
  const store = useSnackbarOpsStore();
  store.executables = [
    {
      id: "summarise_excerpt",
      name: "Summarise excerpt",
      category: "general",
      description: "Summarise text.",
      kind: "skill",
      icon: "extension",
      enabled: false,
      requires_confirmation: false,
      actions: [],
    },
    {
      id: "ask_vault",
      name: "Ask Vault",
      category: "knowledge",
      description: "Ask the vault.",
      kind: "skill",
      icon: "extension",
      enabled: true,
      requires_confirmation: false,
      actions: [],
    },
  ] as never;
  return store;
}

it("badges a disabled skill and disables its Run button", async () => {
  seedExecutables();
  const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/", component: { template: "<div />" } }],
  });
  const wrapper = mount(SnackbarSkillsPanel, {
    global: { plugins: [router] },
  });
  await flushPromises();

  expect(wrapper.text()).toContain("Disabled");
  const buttons = wrapper.findAll("button");
  const runButtons = buttons.filter((b) => b.text().trim() === "Run");
  expect(runButtons).toHaveLength(2);
  expect(runButtons[0].attributes("disabled")).toBeDefined();
  expect(runButtons[1].attributes("disabled")).toBeUndefined();
  expect(fetchMock).not.toHaveBeenCalled();
});
