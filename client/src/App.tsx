import { useCallback, useEffect, useReducer, useRef } from "react";
import { ErrorBoundary } from "./components/shared/ErrorBoundary";
import { Breadcrumb } from "./components/shared/Breadcrumb";
import { ImageUploader } from "./components/ecommerce/ImageUploader";
import { SampleGallery } from "./components/ecommerce/SampleGallery";
import { EcomCanvas } from "./components/ecommerce/EcomCanvas";
import { ProductPanel } from "./components/ecommerce/ProductPanel";
import { explorationReducer, initialState } from "./stores/explorationReducer";
import type { EcomState, Variant } from "./stores/explorationReducer";
import { openIdentifyStream } from "./services/sseClient";
import type { IdentifyStreamHandle } from "./services/sseClient";
import "./styles/index.css";

function App() {
  const [state, dispatch] = useReducer(explorationReducer, initialState);

  const currentVariant: Variant =
    state.variant === "shopthelook" ? "shopthelook" : "explainer";

  return (
    <ErrorBoundary>
      <div className="app-root">
        <header className="app-header">
          <div className="header-inner">
            <span className="brand">ShopTheLook</span>
            <nav className="variant-selector" role="tablist" aria-label="App variant">
              <button
                role="tab"
                aria-selected={currentVariant === "shopthelook"}
                className={`variant-tab${currentVariant === "shopthelook" ? " active" : ""}`}
                onClick={() => dispatch({ type: "setVariant", variant: "shopthelook" })}
              >
                ShopTheLook
              </button>
              <button
                role="tab"
                aria-selected={currentVariant === "explainer"}
                className={`variant-tab disabled`}
                disabled
                title="Coming Soon"
              >
                Explainer
              </button>
            </nav>
          </div>
        </header>

        <main className="app-main">
          {state.variant === "shopthelook" ? (
            <ShopTheLookView state={state as EcomState} dispatch={dispatch} />
          ) : (
            <ComingSoonView />
          )}
        </main>
      </div>
    </ErrorBoundary>
  );
}

function ShopTheLookView({
  state,
  dispatch,
}: {
  state: EcomState;
  dispatch: React.Dispatch<any>;
}) {
  const streamRef = useRef<IdentifyStreamHandle | null>(null);

  const handleUpload = useCallback(
    (imageId: string, imageUrl: string) => {
      dispatch({ type: "ecomStart", imageId, imageUrl });
    },
    [dispatch]
  );

  const handleClick = useCallback(
    (x: number, y: number) => {
      if (!state.imageId || state.loading) return;

      // Abort previous stream if any
      streamRef.current?.abort();

      dispatch({ type: "ecomReset" });
      dispatch({
        type: "ecomStart",
        imageId: state.imageId,
        imageUrl: state.imageUrl!,
      });

      const handle = openIdentifyStream(
        { imageId: state.imageId, click: { x, y } },
        {
          onProgress: (stage) => dispatch({ type: "ecomProgress", stage }),
          onIdentified: (item) => dispatch({ type: "ecomIdentified", item }),
          onProduct: (product) => dispatch({ type: "ecomProduct", product }),
          onDone: (count) => dispatch({ type: "ecomDone", count }),
          onNoItem: () => dispatch({ type: "ecomNoItem" }),
          onError: (error, message, retryable) =>
            dispatch({ type: "ecomError", message, retryable }),
        }
      );
      streamRef.current = handle;
    },
    [state.imageId, state.imageUrl, state.loading, dispatch]
  );

  const handleReset = useCallback(() => {
    streamRef.current?.abort();
    dispatch({ type: "ecomReset" });
  }, [dispatch]);

  const handleRetry = useCallback(() => {
    dispatch({ type: "ecomRetry" });
  }, [dispatch]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      streamRef.current?.abort();
    };
  }, []);

  // Handle keyboard: Esc closes panel
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && state.stage !== "idle") {
        handleReset();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [state.stage, handleReset]);

  const breadcrumbItems = [
    { label: "Upload", onClick: state.imageId ? handleReset : undefined },
    ...(state.imageId ? [{ label: "Click garment" }] : []),
    ...(state.item ? [{ label: state.item.category || "Identified" }] : []),
  ];

  const hasImage = Boolean(state.imageId && state.imageUrl);

  return (
    <div className="shopthelook-view">
      {hasImage && <Breadcrumb items={breadcrumbItems} />}

      <div className="shopthelook-layout">
        <div className="shopthelook-left">
          {!hasImage ? (
            <div className="upload-section">
              <ImageUploader onUpload={handleUpload} disabled={state.loading} />
              <div className="divider-text">or try a sample</div>
              <SampleGallery onSelect={handleUpload} disabled={state.loading} />
            </div>
          ) : (
            <EcomCanvas
              imageUrl={state.imageUrl!}
              loading={state.loading}
              onClick={handleClick}
              clickPoint={null}
            />
          )}
        </div>

        <div className="shopthelook-right">
          <ProductPanel
            stage={state.stage}
            item={state.item}
            products={state.products}
            totalCount={state.totalCount}
            error={state.error}
            retryable={state.retryable}
            onRetry={handleRetry}
            onReset={handleReset}
          />
        </div>
      </div>
    </div>
  );
}

function ComingSoonView() {
  return (
    <div className="coming-soon">
      <h2>Explainer — Coming Soon</h2>
      <p>This variant is under construction.</p>
    </div>
  );
}

export default App;
