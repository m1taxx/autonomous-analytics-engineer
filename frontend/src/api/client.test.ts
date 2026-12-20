import { afterEach, describe, expect, it, vi } from "vitest";
import { streamAgent } from "./client";

const params = {
  file: new File(["a,b\n1,2\n"], "data.csv"),
  message: "Overview",
  history: [],
  useLlm: true,
};

afterEach(() => { vi.unstubAllGlobals(); });

describe("agent stream termination", () => {
  it("finishes on done even if the server keeps its stream open", async () => {
    const cancel = vi.fn();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(
          'event: phase\ndata: {"stage":"planning","elapsed_ms":0,"previous_stage_ms":0}\n\n'
          + 'event: done\ndata: {"provider":"deterministic","used_fallback":true}\n\n',
        ));
      },
      cancel,
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(stream)));
    const onPhase = vi.fn();
    const onDone = vi.fn();
    await streamAgent(params, { onPhase, onDone });
    expect(onPhase).toHaveBeenCalledWith(expect.objectContaining({ stage: "planning" }));
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(cancel).toHaveBeenCalled();
  });

  it("rejects a truncated stream without done", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(
      'event: token\ndata: {"text":"partial"}\n\n',
    )));
    await expect(streamAgent(params, {})).rejects.toThrow("closed before completion");
  });
});
