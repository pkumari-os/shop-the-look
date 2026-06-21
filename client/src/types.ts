// ---- Shared primitives ----

export interface ClickCoordinates {
  x: number;
  y: number;
}

// ---- Domain models (mirror server/app/models/domain.py) ----

export interface IdentifiedItem {
  category: string | null;
  color: string | null;
  pattern: string | null;
  fabric: string | null;
  brand_cues: string | null;
  style: string | null;
  gender: string | null;
  confidence: number;
}

export interface ProductMatch {
  id: string;
  title: string;
  retailer: string;
  retailer_display: string;
  price_cents: number;
  currency: string;
  image_url: string;
  product_url: string;
  category: string | null;
  color: string | null;
  brand: string | null;
  in_stock: boolean;
  score: number | null;
}

// ---- Request / response models ----

export interface UploadResponse {
  imageId: string;
  url: string;
}

export interface IdentifyRequest {
  imageId: string;
  click: ClickCoordinates;
}

// ---- SSE event shapes ----

export type ProgressStage = "classifying" | "identifying" | "searching";

export interface ProgressEvent {
  type: "progress";
  stage: ProgressStage;
}

export interface IdentifiedEvent {
  type: "identified";
  item: IdentifiedItem;
}

export interface ProductEvent {
  type: "product";
  product: ProductMatch;
  index: number;
}

export interface NoItemEvent {
  type: "no_item";
}

export interface DoneEvent {
  type: "done";
  count: number;
}

export interface ErrorEvent {
  type: "error";
  error: string;
  message: string;
  retryable: boolean;
}

export type SSEEvent =
  | ProgressEvent
  | IdentifiedEvent
  | ProductEvent
  | NoItemEvent
  | DoneEvent
  | ErrorEvent;

// ---- API error ----

export interface ApiError {
  error: string;
  message: string;
  retryable: boolean;
  requestId: string;
}
