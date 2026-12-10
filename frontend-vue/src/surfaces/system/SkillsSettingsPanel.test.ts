// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import SkillsSettingsPanel from "./SkillsSettingsPanel.vue";

/**
 * The settings detail shows the reviewed manifest (version, provenance,
 * typed arguments, dependencies, uninstall effects) and offers Enable/Disable
 * for optional skills only, surfacing a server refusal verbatim (A06).
 */
function skillRow(overrides: Record<string, unknown> = {}) {
  return {
    id: "summarise_excerpt",
    name: "Summarise excerpt",
    description: "Summarise text.",
    category: "general",
    owner: "uCore",
    lane: "assist",
    risk: "read",
    lifecycle: "active",
    requires_confirmation: false,
    version: "1.0.0",
    provenance: "builtin",
    licence: "Apache-2.0",
    review_status: "reviewed",
    reviewed_at: "2026-12-10",
    requires: { extensions: [], apps: [], capabilities: [], host_tools: ["ollama"] },
    optional: true,
    enabled: true,
    uninstall_effects: "Disabling hides this skill; source retained.",
    output_kind: "result",
    params: [{ name: "excerpt", type: "string", description: "", required: false, default: null }],
    ...overrides,
  };
}

function respond(skill: Record<string, unknown>, toggle: unknown = { success: true, enabled: false }) {
  const fetchMock = vi.fn(async (url: string) => {
    if (String(url).includes("/disable") || String(url).includes("/enable")) {
      return new Response(JSON.stringify(toggle), {
        status: (toggle as { error?: string }).error ? 403 : 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ skills: [skill], count: 1 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows version, provenance, typed arguments, dependencies and effects", async () => {
  respond(skillRow());

  const wrapper = mount(SkillsSettingsPanel);
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();

  const text = wrapper.text();
  expect(text).toContain("1.0.0");
  expect(text).toContain("builtin");
  expect(text).toContain("excerpt (string)");
  expect(text).toContain("Host tool ollama");
  expect(text).toContain("source retained");
});

it("disables an optional skill and reflects the server state", async () => {
  respond(skillRow());

  const wrapper = mount(SkillsSettingsPanel);
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();

  const button = wrapper.get(".skill-detail button");
  expect(button.text()).toContain("Disable skill");
  await button.trigger("click");
  await flushPromises();

  expect(wrapper.text()).toContain("Disabled");
  expect(wrapper.get(".skill-detail button").text()).toContain("Enable skill");
});

it("surfaces a server refusal verbatim", async () => {
  respond(skillRow(), { error: "Enabling or disabling skills requires an administrator profile." });

  const wrapper = mount(SkillsSettingsPanel);
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();
  await wrapper.get(".skill-detail button").trigger("click");
  await flushPromises();

  expect(wrapper.text()).toContain("administrator profile");
});

it("offers no toggle for a core skill", async () => {
  respond(skillRow({ optional: false }));

  const wrapper = mount(SkillsSettingsPanel);
  await flushPromises();
  await wrapper.get(".catalogue-card").trigger("click");
  await flushPromises();

  expect(wrapper.text()).toContain("core (cannot be disabled)");
  expect(wrapper.find(".skill-detail button").exists()).toBe(false);
});
