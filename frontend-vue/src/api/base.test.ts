// @vitest-environment jsdom
import { expect, it } from "vitest";
import { OLLAMA_BASE, SNACKBAR_BASE, UCORE_BASE } from "./base";

it("defaults to the page origin so API calls never cross an origin", () => {
  expect(SNACKBAR_BASE).toBe(window.location.origin);
  expect(UCORE_BASE).toBe(window.location.origin);
  expect(OLLAMA_BASE).toBe("http://localhost:11434");
});

it("keeps scheme and host so new URL() and EventSource still work", () => {
  expect(new URL("/api/chat/history", UCORE_BASE).origin).toBe(window.location.origin);
});
