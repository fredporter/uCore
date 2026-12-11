// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import SnackbarRoutinesPanel from "./SnackbarRoutinesPanel.vue";

/**
 * The Routines approve path (S3): an explicit in-panel confirmation tick
 * gates the run button — the native `window.confirm` dialog it replaced was
 * the reported "tick box not working" fault. A `held-uncertain` job surfaces
 * as actionable instead of button-less, and a 403 refusal shows the
 * administrator message verbatim.
 */
const engineeringJob = {
  skill_id: "engineering_reconcile",
  time: "04:50",
  last_result: { state: "needs_approval" },
};

function respond(runStatus = 200, runBody: unknown = { success: true }) {
  const fetchMock = vi.fn(async (url: string) => {
    const target = String(url);
    if (target.includes("/api/system/maintenance/")) {
      return new Response(JSON.stringify(runBody), {
        status: runStatus,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (target.includes("/api/system/hosts")) {
      return new Response(JSON.stringify({ hosts: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (target.includes("/api/system/ops") || target.includes("/binder/")) {
      return new Response(JSON.stringify({}), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(
      JSON.stringify({ status: "running", jobs: [engineeringJob] }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function mountPanel() {
  const wrapper = mount(SnackbarRoutinesPanel, {
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("keeps Approve & run once disabled until the confirmation tick is set", async () => {
  respond();
  const wrapper = await mountPanel();

  const runButton = wrapper.get(".routine-run");
  expect(runButton.text()).toContain("Approve & run once");
  expect((runButton.element as HTMLButtonElement).disabled).toBe(true);

  await wrapper.get(".routine-confirm input").setValue(true);
  expect((runButton.element as HTMLButtonElement).disabled).toBe(false);
});

it("POSTs the confirmed run once and clears the tick afterwards", async () => {
  const fetchMock = respond();
  const wrapper = await mountPanel();

  await wrapper.get(".routine-confirm input").setValue(true);
  await wrapper.get(".routine-run").trigger("click");
  await flushPromises();

  const runCall = fetchMock.mock.calls.find(([url]) =>
    String(url).includes("/api/system/maintenance/"),
  );
  expect(runCall).toBeTruthy();
  expect(wrapper.text()).toContain("Routine completed.");
  expect(
    (wrapper.get(".routine-confirm input").element as HTMLInputElement).checked,
  ).toBe(false);
});

it("surfaces a held-uncertain job as actionable with an explanation", async () => {
  engineeringJob.last_result = { state: "held-uncertain" };
  respond();
  const wrapper = await mountPanel();

  expect(wrapper.text()).toContain("held for an operator");
  expect(wrapper.get(".routine-run").text()).toContain("Approve & run once");
  engineeringJob.last_result = { state: "needs_approval" };
});

it("shows the administrator message when the server refuses with 403", async () => {
  respond(403, { error: "Forbidden" });
  const wrapper = await mountPanel();

  await wrapper.get(".routine-confirm input").setValue(true);
  await wrapper.get(".routine-run").trigger("click");
  await flushPromises();

  expect(wrapper.text()).toContain("Choose a local administrator profile");
});
