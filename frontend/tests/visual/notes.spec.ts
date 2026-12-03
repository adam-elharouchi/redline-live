// Extra shots for the hand check: the redline scrolled to its first margin note (desktop)
// and the summary strip filtered to STRENGTHENED. Not part of the CLAUDE.md nine.
import { test } from "@playwright/test";

test.use({ viewport: { width: 1440, height: 900 } });

test("redline notes", async ({ page }) => {
  await page.goto("/filings/2");
  await page.waitForSelector("[data-shot=redline]");
  await page.locator(".note").first().scrollIntoViewIfNeeded();
  await page.mouse.wheel(0, -200);
  await page.waitForTimeout(500);
  await page.screenshot({ path: "screenshots/1440-redline-notes.png" });
});

test("redline filtered", async ({ page }) => {
  await page.goto("/filings/2");
  await page.waitForSelector("[data-shot=redline]");
  await page.getByRole("button", { name: /STRENGTHENED/ }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: "screenshots/1440-redline-filtered.png" });
});

test("redline removed blocks", async ({ page }) => {
  await page.goto("/filings/2");
  await page.waitForSelector("[data-shot=redline]");
  await page.getByRole("button", { name: /REMOVED/ }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: "screenshots/1440-redline-removed.png" });
});
