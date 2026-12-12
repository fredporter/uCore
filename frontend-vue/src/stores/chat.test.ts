// @vitest-environment jsdom
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { streamChat, useChatStore } from "./chat";

describe("chat history persistence", () => {
  beforeEach(() => {
    localStorage.clear();
    setActivePinia(createPinia());
  });

  it("restores the newest server conversation", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ conversations: [{ id: "one", title: "Saved", model: "auto", createdAt: "2026-01-01", updatedAt: "2026-01-02", messages: [{ id: "m", role: "user", content: "restored", timestamp: "2026-01-01" }] }] }) }));
    const store = useChatStore();
    await store.restoreHistory();
    expect(store.activeConversation).toBe("one");
    expect(store.messages[0].content).toBe("restored");
    expect(store.historySynced).toBe(true);
  });

  it("clears local and server history", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    const store = useChatStore();
    await store.clearHistory();
    expect(store.conversations).toEqual([]);
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/api/chat/history"), expect.objectContaining({ method: "DELETE" }));
  });

  it("isolates history per profile and passes X-Udos-Profile header", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        conversations: [{ id: "alice-1", title: "Alice chat", model: "auto", createdAt: "2026-01-01", updatedAt: "2026-01-02", messages: [] }],
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const store = useChatStore();
    await store.restoreHistory();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/chat/history?profile="),
      expect.objectContaining({
        headers: expect.objectContaining({ "X-Udos-Profile": "default" }),
      }),
    );
  });
});

describe("streamChat empty-stream handling", () => {
  function sseResponse(body: string) {
    const encoder = new TextEncoder();
    return {
      ok: true,
      body: {
        getReader: () => {
          let sent = false;
          return {
            read: async () => {
              if (sent) return { done: true, value: undefined };
              sent = true;
              return { done: false, value: encoder.encode(body) };
            },
          };
        },
      },
    };
  }

  it("throws when the stream ends with only [DONE]", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sseResponse("data: [DONE]\n\n")));
    const onText = vi.fn();
    await expect(streamChat("hi", "openrouter/free", [], onText)).rejects.toThrow("empty stream");
    expect(onText).not.toHaveBeenCalled();
  });

  it("passes history through and delivers tokens", async () => {
    const fetchMock = vi.fn().mockResolvedValue(sseResponse('data: {"token":"Hello"}\n\ndata: [DONE]\n\n'));
    vi.stubGlobal("fetch", fetchMock);
    const onText = vi.fn();
    const history = [{ role: "user" as const, content: "earlier" }];
    await streamChat("hi", "openrouter/free", history, onText);
    expect(onText).toHaveBeenCalledWith("Hello");
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.history).toEqual(history);
    expect(body.message).toBe("hi");
  });
});
