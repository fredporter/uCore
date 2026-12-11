// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, expect, it, vi } from "vitest";
import DashboardSurface from "./DashboardSurface.vue";

/**
 * Installed UI-hub card visibility (S4): an invalid or conflicting card is
 * shown with its named reason instead of silently absent — the exact fault
 * ("visual preview shows the dashboard, no Social card appears") this fixes.
 * Bare `/social` routing is unchanged by design: the local social-connect
 * picker keeps precedence (D4 recorded in the handover).
 */
vi.mock("../../api/uiHubCards", async () => {
  const actual = await vi.importActual<typeof import("../../api/uiHubCards")>(
    "../../api/uiHubCards",
  );
  return { ...actual, fetchUiHubCards: vi.fn() };
});

vi.mock("../../api/client", () => ({ ucoreApi: { get: vi.fn() } }));
vi.mock("../browserui/ApiBridge", () => ({
  listResearchGaps: vi.fn(async () => []),
  listResearchJobs: vi.fn(async () => []),
}));

import { fetchUiHubCards } from "../../api/uiHubCards";

const socialCard = {
  schema: "udos.ui-hub-card/1",
  id: "udos-social",
  title: "Social",
  icon: "campaign",
  kind: "external" as const,
  route: "/social",
  target: "https://usocialfeed.example.workers.dev",
};

function mockFetch(raw: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, _init?: unknown) =>
      new Response(JSON.stringify(raw), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
}

async function mountDashboard() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/", component: DashboardSurface }],
  });
  await router.push("/");
  await router.isReady();
  const wrapper = mount(DashboardSurface, {
    global: {
      plugins: [createPinia(), router],
      stubs: { RouterLink: true, SurfaceTabNav: true },
    },
  });
  await flushPromises();
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(fetchUiHubCards).mockReset();
});

it("names an invalid Social card instead of silently omitting it", async () => {
  vi.mocked(fetchUiHubCards).mockResolvedValue({
    cards: [],
    invalid: [
      {
        file: "udos-social.json",
        problems: ["target must be an https origin"],
      },
    ],
    conflicts: [],
  });
  mockFetch({ setup: { completed: true } });

  const wrapper = await mountDashboard();

  expect(wrapper.text()).toContain("Cards that need attention");
  expect(wrapper.text()).toContain("udos-social.json");
  expect(wrapper.text()).toContain("target must be an https origin");
});

it("names a conflicting card and its holder", async () => {
  vi.mocked(fetchUiHubCards).mockResolvedValue({
    cards: [],
    invalid: [],
    conflicts: [{ id: "udos-social", route: "/social", held_by: "other-social.json" }],
  });
  mockFetch({ setup: { completed: true } });

  const wrapper = await mountDashboard();

  expect(wrapper.text()).toContain("is held by other-social.json");
});

it("renders a valid card and shows no notice when the report is clean", async () => {
  vi.mocked(fetchUiHubCards).mockResolvedValue({
    cards: [socialCard],
    invalid: [],
    conflicts: [],
  });
  mockFetch({ setup: { completed: true } });

  const wrapper = await mountDashboard();

  expect(wrapper.text()).toContain("Social");
  expect(wrapper.text()).not.toContain("Cards that need attention");
});

it("names an unavailable card report instead of silently showing built-ins only", async () => {
  vi.mocked(fetchUiHubCards).mockResolvedValue({
    cards: [],
    invalid: [],
    conflicts: [],
    unavailable: true,
  });
  mockFetch({ setup: { completed: true } });

  const wrapper = await mountDashboard();

  expect(wrapper.text()).toContain("Cards that need attention");
  expect(wrapper.text()).toContain("Installed cards unavailable");
  expect(wrapper.text()).toContain("/api/ui-hub/cards");
});

it("shows no unavailable notice when the backend answered with an empty lane", async () => {
  vi.mocked(fetchUiHubCards).mockResolvedValue({
    cards: [],
    invalid: [],
    conflicts: [],
    unavailable: false,
  });
  mockFetch({ setup: { completed: true } });

  const wrapper = await mountDashboard();

  expect(wrapper.text()).not.toContain("Cards that need attention");
  expect(wrapper.text()).not.toContain("Installed cards unavailable");
});

it("keeps Sonic and BitChat visible in normal (non-advanced) mode", async () => {
  // K13: Sonic Screwdriver and BitChat are ordinary user surfaces. With
  // advancedView off (the settings default) their cards must still
  // appear; only snackbar/banana sit behind the display preference.
  vi.mocked(fetchUiHubCards).mockResolvedValue({
    cards: [],
    invalid: [],
    conflicts: [],
    unavailable: false,
  });
  mockFetch({ setup: { completed: true } });

  const wrapper = await mountDashboard();
  const text = wrapper.text();
  expect(text).toContain("Sonic");
  expect(text).toContain("BitChat");
  expect(text).toContain("Prepare bootable USB drives");
  expect(text).toContain("Nearby messaging");
});
