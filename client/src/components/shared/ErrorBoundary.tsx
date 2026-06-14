import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("ErrorBoundary caught:", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="error-state" role="alert">
          <span className="error-icon" aria-hidden="true">⚠</span>
          <p className="error-message">Something went wrong: {this.state.message}</p>
          <button
            className="btn btn-secondary"
            onClick={() => this.setState({ hasError: false, message: "" })}
          >
            Dismiss
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
