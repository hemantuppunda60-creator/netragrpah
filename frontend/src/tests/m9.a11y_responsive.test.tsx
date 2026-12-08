import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import "../lib/i18n";
import { TrendsPage } from "../features/trends/TrendsPage";
import { AssistantPage } from "../features/assistant/AssistantPage";

vi.mock("../api/client", () => ({
  api: {
    get: vi.fn(async (url: string) => {
      if (url.includes("/analytics/trends")) {
        return { series: [], forecast: { expected_next_month: 0 }, by_category: [] };
      }
      if (url.includes("/analytics/hotspots")) {
        return { points: [] };
      }
      if (url.includes("/chat/suggestions")) {
        return { items: ["How many cases are open?"] };
      }
      if (url.includes("/chat/sessions")) {
        return { items: [] };
      }
      return {};
    }),
    post: vi.fn(async () => ({})),
  },
}));

vi.mock("../features/auth/useAuth", () => ({
  useAuth: () => ({
    user: {
      id: "u1",
      officer_id: "io1",
      full_name: "Officer One",
      role: "investigating_officer",
      llm_enabled: false,
      permissions: ["trends.view", "hotspots.view", "chat.use"],
    },
  }),
}));

describe("M-9 Accessibility checks on Trends & Assistant", () => {
  it("TrendsPage passes axe with no violations", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <TrendsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const results = await axe.run(container);
    expect(results.violations).toHaveLength(0);
  });

  it("AssistantPage passes axe with no violations", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <AssistantPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const results = await axe.run(container);
    expect(results.violations).toHaveLength(0);
  });
});
