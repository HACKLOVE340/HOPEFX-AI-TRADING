/**
 * Workspace primitives — unit tests.
 *
 * Covers the rules the primitives enforce:
 * - StatusBanner is announced as a status region.
 * - DetailDrawer is a modal dialog, closes on Escape and on Close.
 * - MetricCard shows a dash for a missing value, never zero.
 * - MetricCard is a button only when it has a destination.
 * - EntityList rows are buttons only when they can open detail.
 * - ActionPanel stays disabled while pending and shows the result state.
 */

import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import {
  ActionPanel,
  DetailDrawer,
  EntityList,
  MetricCard,
  StatusBanner,
} from '../components/workspace/primitives';
import { WorkspaceBody, WORKSPACES } from '../components/workspace/WorkspaceShell';

describe('StatusBanner', () => {
  it('is announced as a status region with its title', () => {
    render(<StatusBanner tone="warn" title="No live feed">Prices are not quotes.</StatusBanner>);
    const region = screen.getByRole('status');
    expect(region).toHaveTextContent('No live feed');
    expect(region).toHaveTextContent('Prices are not quotes.');
  });
});

describe('DetailDrawer', () => {
  it('renders as a modal dialog labelled by its title', () => {
    render(<DetailDrawer open title="BTC order" onClose={() => {}}>body</DetailDrawer>);
    const dialog = screen.getByRole('dialog', { name: 'BTC order' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
  });

  it('closes on Escape', () => {
    const onClose = vi.fn();
    render(<DetailDrawer open title="Detail" onClose={onClose}>body</DetailDrawer>);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes from the Close button and renders nothing when closed', () => {
    const onClose = vi.fn();
    const { rerender } = render(<DetailDrawer open title="Detail" onClose={onClose}>body</DetailDrawer>);
    fireEvent.click(screen.getByRole('button', { name: 'Close detail' }));
    expect(onClose).toHaveBeenCalledTimes(1);
    rerender(<DetailDrawer open={false} title="Detail" onClose={onClose}>body</DetailDrawer>);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('MetricCard', () => {
  it('shows an em dash for a missing value, never zero', () => {
    render(<MetricCard label="Equity" state="unavailable" />);
    expect(screen.getByText('—')).toBeInTheDocument();
    expect(screen.queryByText('0')).toBeNull();
    expect(screen.queryByText('0.00')).toBeNull();
  });

  it('shows a real zero when zero is the value', () => {
    render(<MetricCard label="Open trades" value={0} state="live" />);
    expect(screen.getByText('0')).toBeInTheDocument();
  });

  it('is not a button without a destination', () => {
    render(<MetricCard label="Equity" value="10,000" state="live" />);
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('is a button with a destination', () => {
    const onOpen = vi.fn();
    render(<MetricCard label="Equity" value="10,000" state="live" onOpen={onOpen} />);
    fireEvent.click(screen.getByRole('button', { name: 'Equity: open detail' }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it('states where the value comes from', () => {
    render(<MetricCard label="Last price" value="3,300.00" state="reference" />);
    expect(screen.getByText('Reference, not a quote')).toBeInTheDocument();
  });
});

describe('EntityList', () => {
  it('is summary only and not interactive when there is no onOpen', () => {
    render(
      <EntityList
        title="Positions"
        rows={[{ id: '1', primary: 'XAU/USD', secondary: 'long' }]}
        emptyTitle="None"
        emptyText="none"
      />,
    );
    expect(screen.getByText('Summary only')).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('makes rows open detail when onOpen is provided', () => {
    const onOpen = vi.fn();
    const row = { id: '1', primary: 'XAU/USD', secondary: 'long' };
    render(<EntityList title="Positions" rows={[row]} emptyTitle="None" emptyText="none" onOpen={onOpen} />);
    fireEvent.click(screen.getByRole('button', { name: /XAU\/USD/ }));
    expect(onOpen).toHaveBeenCalledWith(row);
  });

  it('explains an empty list rather than only saying it is empty', () => {
    render(<EntityList title="Orders" rows={[]} emptyTitle="No orders today" emptyText="Orders appear here." />);
    expect(screen.getByText('No orders today')).toBeInTheDocument();
    expect(screen.getByText('Orders appear here.')).toBeInTheDocument();
  });
});

describe('ActionPanel', () => {
  it('does not offer confirm while disabled and shows the reason', () => {
    render(
      <ActionPanel
        title="Order"
        scope="Paper"
        expectedEffect="Creates a paper order"
        risk="Synthetic prices"
        disabledReason="Not wired."
        result="idle"
        onConfirm={() => {}}
      />,
    );
    expect(screen.getByRole('button', { name: /Review order/ })).toBeDisabled();
    expect(screen.getByText('Not wired.')).toBeInTheDocument();
  });

  it('moves through review and confirm, then reports the server result', () => {
    const onConfirm = vi.fn();
    render(
      <ActionPanel
        title="Halt trading"
        scope="Account"
        expectedEffect="Stops new orders"
        risk="Reversible by admin"
        result="success"
        auditRef="AUD-1"
        onConfirm={onConfirm}
      />,
    );
    expect(screen.getByText('Confirmed by the server')).toBeInTheDocument();
    expect(screen.getByText(/AUD-1/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Review halt trading/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('tells the user not to resubmit when the outcome is unknown', () => {
    render(
      <ActionPanel title="Order" scope="Paper" expectedEffect="x" risk="y" result="unknown" onConfirm={() => {}} />,
    );
    expect(screen.getByText(/Do not resubmit/)).toBeInTheDocument();
  });
});

describe('WorkspaceBody', () => {
  it('renders every workspace without any numeric placeholder read as data', () => {
    for (const w of WORKSPACES) {
      const { unmount } = render(<WorkspaceBody id={w.id} />);
      expect(screen.queryAllByText(/^\$?0(\.0+)?$/)).toHaveLength(0);
      unmount();
    }
  });
});
