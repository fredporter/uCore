// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import { useWorkflowStore, type WorkflowTask } from "../../../stores/workflow";
import TaskRail from "./TaskRail.vue";
import TaskDelegatorPanel from "./TaskDelegatorPanel.vue";
import TaskEvidencePanel from "./TaskEvidencePanel.vue";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const TASK: WorkflowTask = {
  id: "task-1",
  title: "Draft a watering rota",
  status: "todo",
  priority: "medium",
  board: "garden",
  tags: [],
  description: "Who waters which bed.",
  mission: "mission-garden",
};

function setup() {
  const pinia = createPinia();
  setActivePinia(pinia);
  const wf = useWorkflowStore();
  wf.tasks = [TASK];
  wf.selectTask({ ...TASK });
  return { wf, pinia };
}

function record(kind: string, title: string, detail = "") {
  return { ts: "2026-12-02T10:00:00Z", kind, actor: kind === "user" ? "user" : "system", title, detail };
}

it("shows the newest evidence line on a collapsed rail card", async () => {
  const { wf, pinia } = setup();
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({
    summaries: { "task-1": record("status", "status todo → in-progress") },
  })));

  const wrapper = mount(TaskRail, { global: { plugins: [pinia] } });
  await flushPromises();

  expect(wrapper.text()).toContain("status: status todo → in-progress");
  expect(wf.evidenceLine("task-1")).toBe("status: status todo → in-progress");
  wrapper.unmount();
});

it("opens a task from the rail and exposes its trail controls", async () => {
  const { wf, pinia } = setup();
  const openTask = vi.spyOn(wf, "openTask");
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ summaries: {} })));

  const wrapper = mount(TaskRail, { global: { plugins: [pinia] } });
  await flushPromises();
  await wrapper.get("button.task-rail__card").trigger("click");

  expect(openTask).toHaveBeenCalledWith(expect.objectContaining({ id: "task-1" }));
  expect(wrapper.text()).toContain("Trail");
  expect(wrapper.text()).toContain("Delegator");
  wrapper.unmount();
});

it("renders the evidence trail as a readable document", async () => {
  const { wf, pinia } = setup();
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({
    records: [
      { ...record("user", "Draft the rota"), detail: "Draft the rota" },
      { ...record("synthesis", "Draft the rota", "Monday: Ana. Thursday: Sam."), refs: ["Vault/beds.md"], model: "llama3" },
    ],
  })));

  const wrapper = mount(TaskEvidencePanel, { props: { task: TASK }, global: { plugins: [pinia] } });
  await flushPromises();

  expect(wrapper.text()).toContain("Monday: Ana. Thursday: Sam.");
  expect(wrapper.text()).toContain("Vault/beds.md");
  expect(wrapper.text()).toContain("llama3");
  expect(wf.taskEvidence).toHaveLength(2);
  wrapper.unmount();
});

it("dispatches one instruction and shows the resulting synthesis", async () => {
  const { wf, pinia } = setup();
  const calls: string[] = [];
  const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
    calls.push(`${options?.method || "GET"} ${url}`);
    if (String(url).includes("/delegate")) {
      return Response.json({ status: "ok", run_id: "run-1", provider: "ollama", model: "llama3", content: "Monday: Ana.", refs: [], context: {} });
    }
    if (String(url).includes("evidence-summary")) {
      return Response.json({ summaries: { "task-1": record("synthesis", "Draft the rota") } });
    }
    return Response.json({
      records: [
        record("user", "Draft the rota"),
        { ...record("synthesis", "Draft the rota"), detail: "Monday: Ana." },
      ],
    });
  });
  vi.stubGlobal("fetch", fetchMock);

  const wrapper = mount(TaskDelegatorPanel, { props: { task: TASK }, global: { plugins: [pinia] } });
  await flushPromises();
  await wrapper.get("textarea").setValue("Draft the rota");
  await wrapper.get("form").trigger("submit");
  await flushPromises();

  const post = calls.find(call => call.startsWith("POST"));
  expect(post).toContain("/api/workflow/tasks/task-1/delegate");
  expect(JSON.parse(String((fetchMock.mock.calls.find(call => String(call[0]).includes("/delegate"))![1]!.body)))).toEqual({ instruction: "Draft the rota" });
  expect(wrapper.text()).toContain("Monday: Ana.");
  expect(wrapper.get("textarea").element.value).toBe("");
  expect(wf.delegationError).toBe("");
  wrapper.unmount();
});

it("keeps the instruction and names the gap when a capability refuses", async () => {
  const { wf, pinia } = setup();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (String(url).includes("/delegate")) {
      return Response.json({
        error: "Capability not ready",
        refused: true,
        capabilities: {
          "google.calendar.propose": {
            capability: "google.calendar.propose",
            ready: false,
            repair_required: true,
            repair: [{ kind: "config", id: "capability_requirements", details: "Missing entry", action: "Add capability entry" }],
          },
        },
      }, { status: 409 });
    }
    return Response.json({ records: [] });
  }));

  const wrapper = mount(TaskDelegatorPanel, { props: { task: TASK }, global: { plugins: [pinia] } });
  await flushPromises();
  await wrapper.get("textarea").setValue("Book a slot");
  await wrapper.get("form").trigger("submit");
  await flushPromises();

  expect(wrapper.text()).toContain("Not ready");
  expect(wrapper.text()).toContain("google.calendar.propose");
  expect(wrapper.text()).toContain("Add capability entry");
  expect(wrapper.get("textarea").element.value).toBe("Book a slot");
  expect(wf.delegationError).toContain("Capability not ready");
  wrapper.unmount();
});
