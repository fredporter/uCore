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

function seedConfirmationSkill() {
  const store = useSnackbarOpsStore();
  store.executables = [
    {
      id: "engineering_reconcile",
      name: "Engineering round recovery",
      category: "maintenance",
      description: "Requeue verified abandoned rounds.",
      kind: "skill",
      icon: "extension",
      enabled: true,
      requires_confirmation: true,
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

async function mountSkills() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/", component: { template: "<div />" } }],
  });
  const wrapper = mount(SnackbarSkillsPanel, {
    global: { plugins: [router] },
  });
  await flushPromises();
  return wrapper;
}

function engineeringRow(wrapper: Awaited<ReturnType<typeof mountSkills>>) {
  const row = wrapper.findAll("tbody tr").find((tr) => tr.text().includes("Engineering round recovery"));
  if (!row) throw new Error("engineering row not rendered");
  return row;
}

it("gates a confirmation-required skill behind the in-panel tick (no window.confirm)", async () => {
  seedConfirmationSkill();
  const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);

  const wrapper = await mountSkills();
  const row = engineeringRow(wrapper);
  const runButton = row.findAll("button").find((b) => b.text().trim() === "Run");
  expect(runButton).toBeTruthy();
  expect((runButton!.element as HTMLButtonElement).disabled).toBe(true);

  await row.get(".exe-confirm input").setValue(true);
  expect((runButton!.element as HTMLButtonElement).disabled).toBe(false);
  expect(confirmSpy).not.toHaveBeenCalled();

  // The non-confirmation skill keeps an immediate Run with no tick.
  const plainRow = wrapper.findAll("tbody tr").find((tr) => tr.text().includes("Ask Vault"))!;
  expect(plainRow.find(".exe-confirm").exists()).toBe(false);
});

it("POSTs once with x-ucore-confirm when ticked, then clears the tick", async () => {
  seedConfirmationSkill();
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(JSON.stringify({ success: true }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  );
  vi.stubGlobal("fetch", fetchMock);

  const wrapper = await mountSkills();
  const row = engineeringRow(wrapper);
  await row.get(".exe-confirm input").setValue(true);
  await row.findAll("button").find((b) => b.text().trim() === "Run")!.trigger("click");
  await flushPromises();

  const runCall = fetchMock.mock.calls.find(([url]) =>
    String(url).includes("/api/executables/engineering_reconcile/run"),
  );
  expect(runCall).toBeTruthy();
  const headers = (runCall![1] as RequestInit).headers as Record<string, string>;
  expect(headers["x-ucore-confirm"]).toBe("true");
  expect(
    (row.get(".exe-confirm input").element as HTMLInputElement).checked,
  ).toBe(false);
});

it("surfaces a 409 confirmation refusal verbatim", async () => {
  seedConfirmationSkill();
  const fetchMock = vi.fn(async () =>
    new Response(
      JSON.stringify({ success: false, error: "Confirm this action before running" }),
      { status: 409, headers: { "Content-Type": "application/json" } },
    ),
  );
  vi.stubGlobal("fetch", fetchMock);

  const wrapper = await mountSkills();
  const row = engineeringRow(wrapper);
  await row.get(".exe-confirm input").setValue(true);
  await row.findAll("button").find((b) => b.text().trim() === "Run")!.trigger("click");
  await flushPromises();

  expect(wrapper.get('[role="alert"]').text()).toContain("Confirm this action before running");
});
