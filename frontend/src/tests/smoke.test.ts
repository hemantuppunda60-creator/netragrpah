import { describe, it, expect } from "vitest";

describe("M-0 smoke test", () => {
  it("runs Vitest in jsdom environment", () => {
    expect(typeof window).toBe("object");
    expect(document).toBeDefined();
  });
});
