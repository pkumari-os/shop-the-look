import { describe, expect, it } from "vitest";
import {
  explorationReducer,
  initialState,
  type EcomState,
} from "../explorationReducer";
import type { IdentifiedItem, ProductMatch } from "../../types";

const mockItem: IdentifiedItem = {
  category: "midi dress",
  color: "red",
  pattern: "floral",
  fabric: "cotton",
  brand_cues: null,
  style: "boho",
  confidence: 0.85,
};

const mockProduct: ProductMatch = {
  id: "p1",
  title: "Red Floral Dress",
  retailer: "ebay",
  retailer_display: "eBay",
  price_cents: 2999,
  currency: "USD",
  image_url: "https://example.com/img.jpg",
  product_url: "https://example.com/product",
  category: null,
  color: null,
  brand: null,
  in_stock: true,
  score: 0.82,
};

describe("explorationReducer — ShopTheLook", () => {
  it("starts in idle shopthelook state", () => {
    const s = initialState as EcomState;
    expect(s.variant).toBe("shopthelook");
    expect(s.stage).toBe("idle");
    expect(s.loading).toBe(false);
  });

  it("ecomStart sets stage to classifying and loading", () => {
    const s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    }) as EcomState;
    expect(s.stage).toBe("classifying");
    expect(s.loading).toBe(true);
    expect(s.imageId).toBe("abc");
  });

  it("ecomProgress updates stage", () => {
    const started = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    const s = explorationReducer(started, {
      type: "ecomProgress",
      stage: "identifying",
    }) as EcomState;
    expect(s.stage).toBe("identifying");
  });

  it("ecomIdentified sets item", () => {
    const started = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    const s = explorationReducer(started, {
      type: "ecomIdentified",
      item: mockItem,
    }) as EcomState;
    expect(s.stage).toBe("identified");
    expect(s.item).toEqual(mockItem);
  });

  it("ecomProduct accumulates products", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, { type: "ecomProduct", product: mockProduct });
    s = explorationReducer(s, { type: "ecomProduct", product: { ...mockProduct, id: "p2" } });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("streaming");
    expect(ecom.products).toHaveLength(2);
  });

  it("ecomDone sets count and clears loading", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, { type: "ecomDone", count: 5 });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("done");
    expect(ecom.totalCount).toBe(5);
    expect(ecom.loading).toBe(false);
  });

  it("ecomNoItem clears loading", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, { type: "ecomNoItem" });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("no_item");
    expect(ecom.loading).toBe(false);
  });

  it("ecomError sets error message and clears loading", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, {
      type: "ecomError",
      message: "Something went wrong",
      retryable: true,
    });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("error");
    expect(ecom.error).toBe("Something went wrong");
    expect(ecom.retryable).toBe(true);
    expect(ecom.loading).toBe(false);
  });

  it("ecomReset returns to idle", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, { type: "ecomReset" });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("idle");
    expect(ecom.loading).toBe(false);
  });

  it("ecomStart preserves imageId/imageUrl after a prior reset", () => {
    // Regression: handleClick used to dispatch ecomReset then ecomStart,
    // which wiped the displayed image because ecomStart only wrote
    // imageId/imageUrl into lastRequest, not into the top-level state.
    // Lock in the invariant that ecomStart repopulates the canvas image.
    let s = explorationReducer(initialState, {
      type: "ecomImageSelected",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, { type: "ecomReset" });
    s = explorationReducer(s, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    const ecom = s as EcomState;
    expect(ecom.imageId).toBe("abc");
    expect(ecom.imageUrl).toBe("/img.jpg");
    expect(ecom.stage).toBe("classifying");
    expect(ecom.loading).toBe(true);
  });

  it("setVariant to explainer changes variant", () => {
    const s = explorationReducer(initialState, {
      type: "setVariant",
      variant: "explainer",
    });
    expect(s.variant).toBe("explainer");
  });

  it("setVariant back to shopthelook resets to initial", () => {
    let s = explorationReducer(initialState, { type: "setVariant", variant: "explainer" });
    s = explorationReducer(s, { type: "setVariant", variant: "shopthelook" });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("idle");
  });

  it("explainer actions throw not-implemented", () => {
    const explainer = explorationReducer(initialState, {
      type: "setVariant",
      variant: "explainer",
    });
    expect(() =>
      explorationReducer(explainer, { type: "explainerStart" })
    ).toThrow("not implemented");
  });

  it("ecomRetry re-dispatches last request", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, {
      type: "ecomError",
      message: "fail",
      retryable: true,
    });
    s = explorationReducer(s, { type: "ecomRetry" });
    const ecom = s as EcomState;
    expect(ecom.stage).toBe("classifying");
    expect(ecom.loading).toBe(true);
    expect(ecom.imageId).toBe("abc");
  });

  it("ignores duplicate ecomStart while loading", () => {
    let s = explorationReducer(initialState, {
      type: "ecomStart",
      imageId: "abc",
      imageUrl: "/img.jpg",
    });
    s = explorationReducer(s, {
      type: "ecomStart",
      imageId: "xyz",
      imageUrl: "/other.jpg",
    });
    const ecom = s as EcomState;
    expect(ecom.imageId).toBe("abc");
    expect(ecom.loading).toBe(true);
  });
});
