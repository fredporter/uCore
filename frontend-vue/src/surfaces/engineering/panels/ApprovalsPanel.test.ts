// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import ApprovalsPanel from "./ApprovalsPanel.vue";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function reply(items: unknown[]) {
  return { ok: true, status: 200, json: async () => ({ count: items.length, items }) };
}

const landedItem = {
  card: "69a7d",
  board: "ucore",
  title: "AV-02 reference pins",
  column: "review",
  repository: "/Users/x/Code/uCore",
  branch: "sprint/av-02-reference-pins",
  commits: 15,
  applied: 15,
  pending: 0,
  main_ahead: 1,
  age_seconds: 3600,
  state: "landed",
  flags: [{ code: "landed_while_in_review", detail: "Every patch is already in main." }],
  worktree: "/Users/x/.cline/worktrees/69a7d/uCore",
};

it("reports a landed card with its git facts and flags", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => reply([landedItem])));
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  const text = wrapper.text();
  expect(text).toContain("69a7d");
  expect(text).toContain("on main");
  expect(text).toContain("15 commit");
  expect(text).toContain("main ahead 1");
  expect(text).toContain("Every patch is already in main.");
});

it("shows an error with a retry when the read fails", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 500, json: async () => ({}) })));
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  expect(wrapper.text()).toContain("Approvals read failed (500)");
  expect(wrapper.text()).toContain("Retry");
});

it("says when there is nothing to approve", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => reply([])));
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  expect(wrapper.text()).toContain("No live cards");
});
