import { useReducer } from "react";
import { ErrorBoundary } from "./components/shared/ErrorBoundary";
import { explorationReducer, initialState } from "./stores/explorationReducer";
import type { Variant } from "./stores/explorationReducer";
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
                className={`variant-tab${currentVariant === "explainer" ? " active" : ""}`}
                onClick={() => dispatch({ type: "setVariant", variant: "explainer" })}
              >
                Explainer
              </button>
            </nav>
          </div>
        </header>

        <main className="app-main">
          {state.variant === "shopthelook" ? (
            <ShopTheLookView />
          ) : (
            <ComingSoonView />
          )}
        </main>
      </div>
    </ErrorBoundary>
  );
}

function ShopTheLookView() {
  return (
    <div className="coming-soon">
      <h2>ShopTheLook</h2>
      <p>Upload a fashion photo, click a garment, and find it for sale.</p>
      <p className="muted">UI components coming in Phase 3 (S-13).</p>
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
