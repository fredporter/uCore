// @vitest-environment jsdom
import { mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { describe, expect, it } from "vitest";
import KnowledgeIndex from "./KnowledgeIndex.vue";
import type {
  KnowledgeDocumentView,
  KnowledgeLayerCounts,
  KnowledgeTopicView,
} from "../documentationNav";

const topics: KnowledgeTopicView[] = [
  { name: "Navigation", path: "global-knowledge/navigation", count: 22, overviewPath: "global-knowledge/navigation/README.md" },
  { name: "Water", path: "global-knowledge/water", count: 26 },
];
const rootDocuments: KnowledgeDocumentView[] = [
  { name: "README.md", title: "Global Knowledge", path: "global-knowledge/README.md", source: "public" },
];
const layerCounts: KnowledgeLayerCounts = { personal: 4, shared: 6, public: 268 };

function mountIndex(advanced = false) {
  return mount(KnowledgeIndex, {
    global: { plugins: [createPinia()] },
    props: {
      topics,
      rootDocuments,
      layerCounts,
      totalDocuments: 268,
      loading: false,
      error: "",
      advanced,
    },
  });
}

describe("KnowledgeIndex", () => {
  it("renders a knowledge index with counts, topics and canon guides", () => {
    const wrapper = mountIndex();
    expect(wrapper.get("h1").text()).toBe("Global Knowledge");
    expect(wrapper.get(".knowledge-index__eyebrow").text()).toBe("Knowledge index");
    expect(wrapper.text()).toContain("2 topics");
    expect(wrapper.text()).toContain("268 documents");
    expect(wrapper.findAll(".knowledge-topic-card")).toHaveLength(2);
    expect(wrapper.get(".knowledge-topic-card").text()).toContain("22 documents");
    expect(wrapper.text()).toContain("Global Knowledge");
    expect(wrapper.find(".wiki-index-browse").exists()).toBe(true);
  });

  it("emits topic, document and zone actions", async () => {
    const wrapper = mountIndex(true);
    await wrapper.get(".knowledge-topic-card").trigger("click");
    expect(wrapper.emitted("openTopic")?.[0]?.[0]).toEqual(topics[0]);

    await wrapper.get(".knowledge-doc-list .usx-btn").trigger("click");
    expect(wrapper.emitted("openDocument")?.[0]?.[0]).toEqual(rootDocuments[0]);

    const personal = wrapper.findAll(".knowledge-layer-card .usx-btn")
      .find((button) => button.text().includes("personal"))!;
    await personal.trigger("click");
    expect(wrapper.emitted("search")?.[0]).toEqual(["personal"]);

    await wrapper.get(".knowledge-index__actions .usx-btn--primary").trigger("click");
    expect(wrapper.emitted("search")?.[1]).toEqual([]);

    await wrapper.get(".wiki-index-browse").trigger("click");
    expect(wrapper.emitted("browse")).toHaveLength(1);
    await wrapper.findAll(".knowledge-index__actions .usx-btn")[2].trigger("click");
    expect(wrapper.emitted("refresh")).toHaveLength(1);

    const federation = wrapper.findAll(".knowledge-index__actions .usx-btn")
      .find((button) => button.text().includes("Knowledge layers"))!;
    await federation.trigger("click");
    expect(wrapper.emitted("federation")).toHaveLength(1);
  });

  it("shows loading and error states truthfully", () => {
    const loading = mount(KnowledgeIndex, {
      global: { plugins: [createPinia()] },
      props: { topics, rootDocuments, layerCounts, totalDocuments: 268, loading: true, error: "", advanced: false },
    });
    expect(loading.get('[role="status"]').text()).toContain("Loading library");

    const error = mount(KnowledgeIndex, {
      global: { plugins: [createPinia()] },
      props: { topics: [], rootDocuments: [], layerCounts, totalDocuments: 0, loading: false, error: "Unavailable", advanced: false },
    });
    expect(error.get('[role="alert"]').text()).toBe("Unavailable");
  });
});
