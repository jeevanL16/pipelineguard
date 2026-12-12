import React from "react";
import { Button } from "../ui/Button";

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <main className="pg-container py-8">
      <h1 className="pg-headline-lg">PipelineGuard could not load</h1>
      <p className="pg-body-md pg-muted">Reload the page to restore the current view.</p>
      <Button className="mt-4" onClick={() => window.location.reload()}>Reload page</Button>
    </main>;
  }
}
