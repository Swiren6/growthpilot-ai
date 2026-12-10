import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api";

afterEach(() => vi.restoreAllMocks());

describe("api client", () => {
  it("calls the same-origin proxy, never the backend directly", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ status: "ok" }), { status: 200 }));
    await api.health();
    expect(spy.mock.calls[0][0]).toBe("/api/health");
  });
  it("turns the backend error envelope into an ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({
      error: { code: "permission_denied", message: "Autonomy level 1 does not allow execution.", details: { level: 1 } },
    }), { status: 403 }));
    await expect(api.approveExperiment("x")).rejects.toMatchObject({ status: 403, code: "permission_denied" });
  });
  it("reports a network failure clearly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fetch failed"));
    const err = await api.overview().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("network_error");
  });
  it("sends uploads as multipart form data", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 201 }));
    await api.upload(new File(["a,b"], "x.csv"));
    const init = spy.mock.calls[0][1] as RequestInit;
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.headers).toBeUndefined();
  });
});
