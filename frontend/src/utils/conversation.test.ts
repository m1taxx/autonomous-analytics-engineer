// @vitest-environment node
import { describe, expect, it } from "vitest";
import { datasetScopeKey } from "./conversation";

function file(name: string, content: string): File {
  return { name, arrayBuffer: async () => new TextEncoder().encode(content).buffer } as File;
}

describe("datasetScopeKey", () => {
  it("restores only matching contents, sheet and additional files", async () => {
    const initial = await datasetScopeKey(file("sales.csv", "a\n1"), [], "Sheet1");
    expect(await datasetScopeKey(file("sales.csv", "a\n1"), [], "Sheet1")).toBe(initial);
    expect(await datasetScopeKey(file("sales.csv", "a\n2"), [], "Sheet1")).not.toBe(initial);
    expect(await datasetScopeKey(file("sales.csv", "a\n1"), [], "Sheet2")).not.toBe(initial);
    expect(await datasetScopeKey(file("sales.csv", "a\n1"), [file("other.csv", "x")], "Sheet1")).not.toBe(initial);
  });
});
