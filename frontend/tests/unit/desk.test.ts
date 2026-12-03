import { describe, expect, it } from "vitest";

import { DEFAULT_PROFILE, paragraphsOf, parseProfile } from "../../src/lib/desk";

describe("parseProfile", () => {
  it("takes a valid stored profile", () => {
    expect(parseProfile({ position: "long", risk: "high" })).toEqual({
      position: "long",
      risk: "high",
    });
  });
  it("falls back field by field", () => {
    expect(parseProfile({ position: "hedged", risk: "low" })).toEqual({
      position: "none",
      risk: "low",
    });
    expect(parseProfile(null)).toEqual(DEFAULT_PROFILE);
    expect(parseProfile("long")).toEqual(DEFAULT_PROFILE);
  });
});

describe("paragraphsOf", () => {
  it("splits on blank lines and trims", () => {
    expect(paragraphsOf("One.\n\nTwo\nstill two.\n\n\n  Three.  \n")).toEqual([
      "One.",
      "Two\nstill two.",
      "Three.",
    ]);
  });
  it("is empty for an empty answer", () => {
    expect(paragraphsOf("")).toEqual([]);
    expect(paragraphsOf("\n \n")).toEqual([]);
  });
});
