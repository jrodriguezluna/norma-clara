import { describe, expect, it } from "vitest";
import { citedPages } from "./review";

describe("citedPages", () => {
  it("usa la página donde se halló la cita si era la siguiente", () => {
    expect(citedPages({ page_v1: 5, page_v2: 6, verified_page_v1: null, verified_page_v2: 7 })).toEqual({ v1: 5, v2: 7 });
  });
  it("sin dato, la página citada por el modelo", () => {
    expect(citedPages({ page_v1: 5, page_v2: 6 })).toEqual({ v1: 5, v2: 6 });
  });
});
