// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { useWorkflowStore } from "../../../stores/workflow";
import MissionIntake from "./MissionIntake.vue";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("creates one Binder and mission and resumes scheduled task creation after a failure", async () => {
  setActivePinia(createPinia());
  const wf = useWorkflowStore();
  vi.spyOn(wf, "fetchAll").mockResolvedValue();
  const requests: Array<{ path: string; body: Record<string, unknown> }> = [];
  let failSecondTask = true;
  vi.stubGlobal("fetch", vi.fn(async (path: string, options: RequestInit) => {
    const body = JSON.parse(String(options.body));
    requests.push({ path, body });
    if (path.endsWith("/tasks") && body.intake_position === 1 && failSecondTask) {
      failSecondTask = false;
      return new Response(JSON.stringify({ error: "Temporary write failure" }), { status: 503 });
    }
    return new Response(JSON.stringify({ mission: { id: "mission-1" } }));
  }));
  const wrapper = mount(MissionIntake, { props: { initialQuestion: "How do I plan a garden?" } });
  const advance = () => wrapper.get(".story-wizard__nav-btn--primary").trigger("click");
  await advance();
  await advance();
  await advance();
  await wrapper.findAll("textarea")[0].setValue("A short planting plan");
  await wrapper.findAll("textarea")[1].setValue("Review notes\nDraft a plan");
  await advance();
  await wrapper.get('input[type="date"]').setValue("2026-12-18");
  await advance();
  await flushPromises();
  expect(wrapper.get('[role="alert"]').text()).toBe("Temporary write failure");
  await advance();
  await flushPromises();
  expect(wrapper.emitted("created")).toHaveLength(1);
  expect(requests.filter(entry => entry.path.endsWith("/binder/create"))).toHaveLength(1);
  expect(requests.filter(entry => entry.path.endsWith("/missions"))).toHaveLength(1);
  const tasks = requests.filter(entry => entry.path.endsWith("/tasks")).map(entry => entry.body);
  expect(tasks.map(task => task.intake_position)).toEqual([0, 1, 1]);
  expect(tasks.every(task => task.due === "2026-12-18" && task.mission === "mission-1")).toBe(true);
  wrapper.unmount();
});
