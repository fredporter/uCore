// @vitest-environment jsdom

import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import FrontmatterPills from "./FrontmatterPills.vue";
import { parseDocument, serializeDocument } from "../../../utils/frontmatterParser";

describe("FrontmatterPills", () => {
  it("renders metadata cells and emits typed updates on inline edit", async () => {
    const wrapper = mount(FrontmatterPills, {
      props: { modelValue: { title: "Draft", tags: ["alpha", "beta"], rank: 3 } },
    });
    expect(wrapper.text()).toContain("title");
    expect(wrapper.text()).toContain("Draft");
    expect(wrapper.text()).toContain("alpha");

    const editButtons = wrapper.findAll('button[title="Edit field"]');
    await editButtons[1].trigger("click"); // tags cell
    const input = wrapper.get(".frontmatter-pills__input");
    await input.setValue("alpha, gamma");
    await input.trigger("keydown.enter");

    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual([
      { title: "Draft", tags: ["alpha", "gamma"], rank: 3 },
    ]);
  });

  it("round-trips an edit through serializeDocument without body loss", async () => {
    const wrapper = mount(FrontmatterPills, {
      props: { modelValue: { title: "Before", status: "draft" } },
    });
    await wrapper.findAll('button[title="Edit field"]')[0].trigger("click");
    const input = wrapper.get(".frontmatter-pills__input");
    await input.setValue("After");
    await input.trigger("keydown.enter");

    const updated = wrapper.emitted("update:modelValue")?.at(-1)?.[0] as Record<string, unknown>;
    const serialized = serializeDocument("# Body\n\nKeep me.", updated);
    const reparsed = parseDocument(serialized);
    expect(reparsed.frontmatter).toEqual({ title: "After", status: "draft" });
    expect(reparsed.body).toBe("\n# Body\n\nKeep me.");
  });

  it("removes a field and hides actions when read-only", async () => {
    const wrapper = mount(FrontmatterPills, {
      props: { modelValue: { title: "Keep", status: "draft" } },
    });
    const removeButtons = wrapper.findAll('button[title="Remove field"]');
    await removeButtons[1].trigger("click");
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual([{ title: "Keep" }]);

    const readOnly = mount(FrontmatterPills, {
      props: { modelValue: { title: "Keep" }, canEdit: false },
    });
    expect(readOnly.findAll('button[title="Edit field"]')).toHaveLength(0);
    expect(readOnly.findAll('button[title="Remove field"]')).toHaveLength(0);
  });
});
