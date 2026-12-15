import React from 'react';

interface PageErrorBoundaryProps {
  children: React.ReactNode;
}

interface PageErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
}

/**
 * Per-page error boundary with in-place recovery (Institutional Page Standard §S1 L4).
 * Resetting clears the boundary state without forcing a full window reload.
 */
export class PageErrorBoundary extends React.Component<PageErrorBoundaryProps, PageErrorBoundaryState> {
  constructor(props: PageErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): PageErrorBoundaryState {
    return { hasError: true, error };
  }

  private handleReset = (): void => {
    this.setState({ hasError: false, error: null });
  };

  render(): React.ReactNode {
    if (this.state.hasError) {
      return (
        <section
          role="alert"
          aria-label="Page error"
          style={{
            margin: 'var(--space-24) auto',
            maxWidth: 560,
            padding: 'var(--space-20)',
            borderRadius: 'var(--r-md, 10px)',
            border: '1px solid var(--border)',
            background: 'var(--surface)',
            color: 'var(--text)',
          }}
        >
          <h2 style={{ margin: '0 0 var(--space-8)', fontSize: 'var(--fs-title)', color: 'var(--text-strong)' }}>
            This page hit an unexpected error
          </h2>
          <p style={{ margin: '0 0 var(--space-16)', fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
            {this.state.error?.message || 'An unexpected rendering error occurred.'}
          </p>
          <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
            <button
              type="button"
              onClick={this.handleReset}
              style={{
                padding: '8px 14px',
                borderRadius: 6,
                border: '1px solid var(--link)',
                background: 'var(--raised)',
                color: 'var(--text-strong)',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Try again
            </button>
          </div>
        </section>
      );
    }
    return this.props.children;
  }
}

export default PageErrorBoundary;
