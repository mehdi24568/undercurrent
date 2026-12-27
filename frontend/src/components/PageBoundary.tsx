import { Component, type ErrorInfo, type ReactNode } from "react";

/** Keeps a fault in one page from taking down the menu and the rest of the application. */
export class PageBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page failed to render", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page">
        <h1 className="page-title">This page could not be drawn</h1>
        <p className="lede">Your data is not affected. Try again, or use the menu to open another page.</p>
        <div className="errorbox mt16" role="alert"><b>Error.</b> {this.state.error.message} <button className="btn sm ghost" onClick={() => this.setState({ error: null })}>Try again</button></div>
      </div>
    );
  }
}
