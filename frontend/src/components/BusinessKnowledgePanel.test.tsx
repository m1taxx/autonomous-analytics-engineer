import { describe, expect, it } from "vitest";
import { knowledgeCandidates } from "./BusinessKnowledgePanel";

describe("business knowledge proposals", () => {
  it("only exposes proposed definitions, not evidence or status fields", () => {
    const result = knowledgeCandidates({
      fields: [
        {
          table: "dataset", column: "price", role: "measure",
          meaning: "Net amount", status: "proposed_unverified",
          value: 123, evidence_id: "fake",
        },
        { status: "user_confirmed_definition", column: "other" },
      ],
    });
    expect(result).toEqual([{
      kind: "fields", checks: [],
      definition: {
        table: "dataset", column: "price", role: "measure", meaning: "Net amount",
      },
    }]);
  });
});
