# Item 1A hand labels

One file per fixture: `NVDA.txt`, `GS.txt`, `ZETA.txt`, `MELI.txt`, `WTW.txt`, `CRL.txt`, `TRMB.txt`, `AVY.txt`, `UHS.txt`, `ALKS.txt`.

CRL replaced WBD on 2026-12-01, because WBD isn't in the SEC's ticker file. The WBD label you already pasted is kept in `unused/WBD.txt`. CRL's label comes from its 10-K filed **2026-02-18**: `tests/fixtures/filings/CRL_2026-02-18.htm`.

For each one:
1. Open the company's FY2025 10-K (filed 2026-02-25) on EDGAR in a browser.
2. Skip the table of contents. Find the **real** "Item 1A. Risk Factors" heading in the body.
3. Select from the first line **after** that heading down to the last line **before** the next item heading (usually "Item 1B. Unresolved Staff Comments", sometimes "Item 1C. Cybersecurity").
4. Paste it into `<TICKER>.txt` as plain text. Formatting doesn't matter: the eval compares words, and a 95% overlap counts as correct.
5. In `../labels.json`, add to that fixture's `breakages` any of these you noticed:
   - `toc_trap`: "Item 1A" appears in the table of contents as well as the real heading (almost always true);
   - `split_heading`: the heading looks broken in the page source (e.g. "Item 1A." and "Risk Factors" on separate lines or in separate styles);
   - `cross_reference`: the body says "see Item 1A, Risk Factors" somewhere outside the section;
   - `item_1c_end`: Item 1A is followed by Item 1C (Cybersecurity) rather than 1B.
