import type { IdentifiedItem, ProductMatch } from "../types";

// ---- State ----

export type Variant = "shopthelook" | "explainer";

export type EcomStage =
  | "idle"
  | "classifying"
  | "identifying"
  | "identified"
  | "searching"
  | "streaming"
  | "done"
  | "no_item"
  | "error";

export interface EcomState {
  variant: "shopthelook";
  stage: EcomStage;
  imageId: string | null;
  imageUrl: string | null;
  item: IdentifiedItem | null;
  products: ProductMatch[];
  totalCount: number;
  error: string | null;
  retryable: boolean;
  loading: boolean;
  lastRequest: { imageId: string; imageUrl: string } | null;
}

export interface ExplainerState {
  variant: "explainer";
}

export type AppState = EcomState | ExplainerState;

// ---- Actions ----

export type EcomAction =
  | { type: "ecomImageSelected"; imageId: string; imageUrl: string }
  | { type: "ecomStart"; imageId: string; imageUrl: string }
  | { type: "ecomProgress"; stage: "classifying" | "identifying" | "searching" }
  | { type: "ecomIdentified"; item: IdentifiedItem }
  | { type: "ecomProduct"; product: ProductMatch }
  | { type: "ecomDone"; count: number }
  | { type: "ecomNoItem" }
  | { type: "ecomError"; message: string; retryable: boolean }
  | { type: "ecomReset" }
  | { type: "ecomRetry" };

export type ExplainerAction =
  | { type: "explainerStart" }
  | { type: "explainerSuccess" };

export type AppAction =
  | EcomAction
  | ExplainerAction
  | { type: "setVariant"; variant: Variant };

// ---- Initial state ----

const initialEcomState: EcomState = {
  variant: "shopthelook",
  stage: "idle",
  imageId: null,
  imageUrl: null,
  item: null,
  products: [],
  totalCount: 0,
  error: null,
  retryable: false,
  loading: false,
  lastRequest: null,
};

export const initialState: AppState = initialEcomState;

// ---- Reducer ----

export function explorationReducer(state: AppState, action: AppAction): AppState {
  if (action.type === "setVariant") {
    if (action.variant === "shopthelook") return initialEcomState;
    return { variant: "explainer" };
  }

  if (state.variant === "explainer") {
    if (action.type === "explainerStart" || action.type === "explainerSuccess") {
      throw new Error("not implemented: Explainer variant is Coming Soon");
    }
    return state;
  }

  const ecom = state as EcomState;

  switch (action.type) {
    case "ecomImageSelected":
      return {
        ...initialEcomState,
        imageId: action.imageId,
        imageUrl: action.imageUrl,
      };

    case "ecomStart":
      if (ecom.loading) return ecom; // ignore duplicate clicks while in-flight
      return {
        ...ecom,
        // Defensively repopulate imageId/imageUrl from the action payload so
        // a reset-then-start sequence cannot lose the displayed image.
        imageId: action.imageId,
        imageUrl: action.imageUrl,
        stage: "classifying",
        item: null,
        products: [],
        totalCount: 0,
        error: null,
        retryable: false,
        loading: true,
        lastRequest: { imageId: action.imageId, imageUrl: action.imageUrl },
      };

    case "ecomRetry":
      if (!ecom.lastRequest) return ecom;
      return explorationReducer(ecom, {
        type: "ecomStart",
        imageId: ecom.lastRequest.imageId,
        imageUrl: ecom.lastRequest.imageUrl,
      });

    case "ecomProgress":
      return { ...ecom, stage: action.stage };

    case "ecomIdentified":
      return { ...ecom, stage: "identified", item: action.item };

    case "ecomProduct":
      return {
        ...ecom,
        stage: "streaming",
        products: [...ecom.products, action.product],
      };

    case "ecomDone":
      return { ...ecom, stage: "done", totalCount: action.count, loading: false };

    case "ecomNoItem":
      return { ...ecom, stage: "no_item", loading: false };

    case "ecomError":
      return {
        ...ecom,
        stage: "error",
        error: action.message,
        retryable: action.retryable,
        loading: false,
      };

    case "ecomReset":
      return initialEcomState;

    default:
      return ecom;
  }
}
