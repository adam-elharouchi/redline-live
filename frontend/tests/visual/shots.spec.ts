// Screenshot loop at the three CLAUDE.md widths. Routes:
//   feed     /                         (or /?replay=<id> via SHOTS_QUERY): the watchlist
//   redline  /filings/<id>             (SHOTS_FILING_ID; defaults to the first READY row)
//   empty    /                         (the live watchlist with no 10-K yet, when the DB has none)
//   preview  the watchlist with a row hovered (wide) or tapped (narrow)
import { test } from "@playwright/test";
import { mkdirSync } from "node:fs";

const WIDTHS = [390, 768, 1440] as const;
const OUT = "screenshots";

mkdirSync(OUT, { recursive: true });

for (const width of WIDTHS) {
  test.describe(`${String(width)}px`, () => {
    test.use({ viewport: { width, height: width < 768 ? 844 : 900 } });

    test("feed", async ({ page }) => {
      await page.goto(`/${process.env["SHOTS_QUERY"] ?? ""}`);
      // loaded = a data row or the real empty copy (not LOADING…); the deployed app answers
      // from another continent, so this is not a fixed delay
      await page.waitForSelector(
        "[data-shot=feed] [data-status], .feed__empty:not(:has-text('LOADING'))",
      );
      await page.waitForTimeout(800);
      await page.screenshot({ path: `${OUT}/${String(width)}-feed.png`, fullPage: false });
    });

    test("preview", async ({ page }) => {
      await page.goto(`/${process.env["SHOTS_QUERY"] ?? ""}`);
      const row = page.locator("[data-shot=feed] [data-status=READY]").first();
      await row.waitFor();
      if (width >= 1024) await row.hover();
      else await row.click();
      await page.waitForSelector(".galley, .preview__meta:not(:has-text('LOADING'))");
      await page.waitForTimeout(800);
      await page.screenshot({ path: `${OUT}/${String(width)}-preview.png`, fullPage: false });
    });

    test("redline", async ({ page }) => {
      const id = process.env["SHOTS_FILING_ID"];
      if (id === undefined) {
        await page.goto(`/${process.env["SHOTS_QUERY"] ?? ""}`);
        await page.waitForSelector("[data-shot=feed] a[href^='/filings/']");
        await page.locator("[data-shot=feed] a[href^='/filings/']").first().click();
      } else {
        await page.goto(`/filings/${id}`);
      }
      await page.waitForSelector("[data-shot=redline]");
      await page.waitForTimeout(800);
      await page.screenshot({ path: `${OUT}/${String(width)}-redline.png`, fullPage: false });
    });

    test("empty", async ({ page }) => {
      await page.goto("/");
      await page.waitForSelector(
        "[data-shot=feed] [data-status], .feed__empty:not(:has-text('LOADING'))",
      );
      await page.waitForTimeout(300);
      await page.screenshot({ path: `${OUT}/${String(width)}-empty.png`, fullPage: false });
    });
  });
}
