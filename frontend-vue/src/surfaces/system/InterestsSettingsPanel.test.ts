// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import InterestsSettingsPanel from "./InterestsSettingsPanel.vue";

/**
 * K01/C13: the panel loads validated prefs + plan, shows pause-all and
 * budgets, saves through PUT, and runs the digest through POST (which
 * the server re-plans — no client-side crawl).
 */
const PREFS = {
  enabled: true, paused: false, cadence: "manual", relevance_threshold: 50,
  keywords: ["#garden"],
  sources: [{ url: "https://example.com/garden", label: "Garden notes", enabled: true, keywords: ["#garden"] }],
  binder: "", vault_layer: "user",
  budgets: { max_items_per_run: 5, max_time_seconds_per_run: 120, max_storage_bytes: 1048576, max_network_bytes_per_run: 1048576 },
  last_run_at: null, last_run_job_ids: [],
};
const READY = { state: "ready", reason: "", items: [{ url: "https://example.com/garden", label: "Garden notes", relevance: 80, tags: ["#garden"] }], skipped: [] };

function respond(overrides: Record<string, any> = {}) {
  const fetchMock = vi.fn(async (url: string, options?: any) => {
    const target = String(url);
    const reply = (body: any, status = 200) => ({ ok: status < 400, status, json: async () => body });
    if (target.includes("/api/profile/interests/pause")) return reply({ preferences: { ...PREFS, paused: true }, plan: { state: "paused", reason: "paused", items: [], skipped: [] } });
    if (target.includes("/api/profile/interests/run")) return reply({ enqueued: ["job-1"], plan: READY, preferences: { ...PREFS, last_run_at: "2026-12-11T00:00:00Z", last_run_job_ids: ["job-1"] } }, 202);
    if (target.includes("/api/profile/interests") && options?.method === "PUT") {
      const sent = JSON.parse(options.body).preferences;
      if (sent.surprise) return reply({ error: "preferences: unknown key(s): surprise" }, 400);
      return reply({ preferences: sent, plan: READY });
    }
    if (target.includes("/api/profile/interests")) return reply({ preferences: PREFS, plan: READY, limits: { cadences: ["manual", "daily", "weekly"], max_sources: 25, max_keywords: 20, budgets: PREFS.budgets } });
    return reply({});
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

it("loads prefs, plan and sources", async () => {
  respond();
  const wrapper = mount(InterestsSettingsPanel);
  await flushPromises();
  const text = wrapper.text();
  expect(text).toContain("Interest digest");
  expect(text).toContain("Garden notes");
  expect(text).toContain("relevance 80");
  expect(text).toContain("1 item(s) ready");
  expect(text).toContain("Pause all");
  expect(text).toContain("Max items");
  wrapper.unmount();
});

it("runs the digest via POST and reports queued jobs", async () => {
  const fetchMock = respond();
  const wrapper = mount(InterestsSettingsPanel);
  await flushPromises();
  const run = wrapper.findAll("button").find(b => b.text().includes("Run digest now"));
  expect(run).toBeTruthy();
  await run!.trigger("click");
  await flushPromises();
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/api/profile/interests/run"))).toBe(true);
  expect(wrapper.text()).toContain("Queued 1 research job");
  wrapper.unmount();
});

it("pause-all flips the server switch", async () => {
  const fetchMock = respond();
  const wrapper = mount(InterestsSettingsPanel);
  await flushPromises();
  const boxes = wrapper.findAll('input[type="checkbox"]');
  // [0] digest on, [1] pause all
  await boxes[1].setValue(true);
  await flushPromises();
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/api/profile/interests/pause"))).toBe(true);
  expect(wrapper.text()).toContain("paused (pause all)");
  wrapper.unmount();
});
