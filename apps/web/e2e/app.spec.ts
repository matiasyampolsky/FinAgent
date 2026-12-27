import { expect, test } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.describe("FinAgent web flow", () => {
  test("login, live Postgres summary, chat + tool panel, error/retry, new chat, logout", async ({
    page,
  }) => {
    test.skip(!PASSWORD, "E2E_PASSWORD environment variable is required");

    // 1. Unauthenticated view shows login screen, CSP header, & synthetic data banner.
    const homeResp = await page.goto("/");
    expect(homeResp?.headers()["content-security-policy"]).toContain("default-src 'self'");
    await expect(page.getByText("Demo with synthetic data")).toBeVisible();
    await expect(page.getByLabel("Owner password")).toBeVisible();
    await expect(page.getByText("Spending by category")).toHaveCount(0);

    // 2. Wrong password rejected.
    await page.getByLabel("Owner password").fill("definitely-wrong-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.locator('main [role="alert"]')).toContainText(/incorrect password/i);

    // 3. Valid password enters workspace and loads REAL monthly summary from PostgreSQL.
    await page.getByLabel("Owner password").fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "December 2026" })).toBeVisible();
    await expect(page.getByText("Income: 19,600.00 ILS")).toBeVisible();
    await expect(page.getByRole("button", { name: /Housing/ })).toBeVisible();

    // 4. Switch month to November 2026 and back to December 2026 (real backend data).
    await page.getByRole("button", { name: "Previous month" }).click();
    await expect(page.getByRole("heading", { name: "November 2026" })).toBeVisible();
    await expect(page.getByText("Income: 19,600.00 ILS")).toBeVisible();
    await page.getByRole("button", { name: "Next month" }).click();
    await expect(page.getByRole("heading", { name: "December 2026" })).toBeVisible();

    // 5. Intercept /api/chat so E2E never requires a paid LLM key in CI.
    let chatAttempt = 0;
    await page.route("**/api/chat", async (route) => {
      chatAttempt += 1;
      if (chatAttempt === 1) {
        await route.fulfill({
          status: 502,
          contentType: "application/json",
          body: JSON.stringify({
            error: { code: "llm_error", message: "Temporary upstream failure." },
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          conversation_id: "22222222-2222-2222-2222-222222222222",
          answer: "You spent 1,920.50 ILS on Food in December 2026.",
          data: { currency: "ILS", tool_outputs: [] },
          tool_calls: [
            {
              name: "get_spending_total",
              arguments: {
                start_date: "2026-12-01",
                end_date: "2026-12-31",
                category: "Food",
              },
              duration_ms: 12,
            },
          ],
          latency_ms: 340,
        }),
      });
    });

    // First attempt errors and shows Retry button.
    await page.getByRole("button", { name: "How much did I spend on food this month?" }).click();
    await expect(page.locator('main [role="alert"]')).toContainText("Temporary upstream failure.");
    await page.getByRole("button", { name: "Retry" }).click();

    // Retry succeeds; expand tool calls panel.
    await expect(
      page.getByText("You spent 1,920.50 ILS on Food in December 2026."),
    ).toBeVisible();
    const toolToggle = page.getByRole("button", { name: /1 tool used/i });
    await toolToggle.click();
    await expect(page.getByText("get_spending_total")).toBeVisible();
    await expect(page.getByText(/"category": "Food"/)).toBeVisible();

    // 6. New chat resets conversation.
    await page.getByRole("button", { name: "New chat" }).click();
    await expect(page.getByText("Ask anything about your spending")).toBeVisible();

    // 7. Sign out all revokes session on the server and returns to login screen.
    await page.getByRole("button", { name: "Sign out all" }).click();
    await expect(page.getByLabel("Owner password")).toBeVisible();
  });
});
