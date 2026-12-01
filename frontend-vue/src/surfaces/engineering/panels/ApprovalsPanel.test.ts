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

function stubFetch(approvals: unknown, previews: Record<string, unknown> = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      if (String(url).includes('/previews')) {
        return { ok: true, status: 200, json: async () => ({ count: Object.keys(previews).length, items: previews }) };
      }
      return approvals;
    }),
  );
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
  stubFetch(reply([landedItem]));
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  const text = wrapper.text();
  expect(text).toContain("69a7d");
  expect(text).toContain("on main");
  expect(text).toContain("15 commit");
  expect(text).toContain("main ahead 1");
  expect(text).toContain("Every patch is already in main.");
  expect(text).toContain("Start preview");
});

it("offers Open preview when a preview is running", async () => {
  stubFetch(reply([landedItem]), {
    "69a7d": { card: "69a7d", status: "running", url: "http://127.0.0.1:5301/" },
  });
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  await wrapper.findAll("button").find(button => button.text().includes("Open preview"))!.trigger("click");
  const html = wrapper.html();
  expect(html).toContain("Open preview");
  expect(html).toContain("http://127.0.0.1:5301/");
  expect(wrapper.text()).not.toContain("Start preview");
});

it("reconciles a landed review card through the board runtime", async () => {
  const calls: { url: string; init?: RequestInit }[] = [];

  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      if (String(url).includes('/previews')) {
        return { ok: true, status: 200, json: async () => ({ count: 0, items: {} }) };
      }
      if (String(url).endsWith('/round')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ id: 'r1', before: { column: 'review' }, after: { column: 'trash' } }),
        };
      }
      return reply([landedItem]);
    }),
  );
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  const reconcile = wrapper.findAll('button').find((button) => button.text().includes('Reconcile'));
  expect(reconcile).toBeTruthy();
  await reconcile!.trigger('click');
  await wrapper.get('form button[type=submit]').trigger('submit');
  await flushPromises();
  const posted = calls.find((call) => call.url.endsWith('/round'));
  expect(posted).toBeTruthy();
  expect(posted!.init?.headers).toMatchObject({ 'x-ucore-confirm': 'yes' });
  expect(JSON.parse(String(posted!.init?.body))).toEqual({ intent: 'reconcile', reason: '' });
  expect(wrapper.text()).toContain('moved review → trash');
});

it("captures the preview when Annotate is clicked", async () => {
  const calls: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      calls.push(String(url));
      if (String(url).includes('/previews')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ items: { "69a7d": { card: "69a7d", status: "running", url: "http://127.0.0.1:5300/" } } }),
        };
      }
      if (String(url).endsWith('/capture')) {
        return { ok: true, status: 200, json: async () => ({ bytes: 1 }) };
      }
      return reply([landedItem]);
    }),
  );
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  const annotate = wrapper.findAll('button').find((button) => button.text().includes('Annotate'));
  expect(annotate).toBeTruthy();
  await annotate!.trigger('click');
  await flushPromises();
  expect(calls.some((call) => call.endsWith('/capture'))).toBe(true);
});

it("shows an error with a retry when the read fails", async () => {
  stubFetch({ ok: false, status: 500, json: async () => ({}) });
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  expect(wrapper.text()).toContain("Approvals read failed (500)");
  expect(wrapper.text()).toContain("Retry");
});

it("says when there is nothing to approve", async () => {
  stubFetch(reply([]));
  const wrapper = mount(ApprovalsPanel);
  await flushPromises();
  expect(wrapper.text()).toContain("No live cards");
});
