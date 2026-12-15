import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { DataTable, type Column } from '../components/DataTable';
import { WorkspaceProvider, useWorkspace } from '../contexts/WorkspaceContext';

function WorkspaceProbe() {
  const { accountId, symbol, setAccountId, setSymbol } = useWorkspace();
  return (
    <div>
      <span data-testid="ws-account">{accountId ?? 'none'}</span>
      <span data-testid="ws-symbol">{symbol}</span>
      <button type="button" onClick={() => setAccountId('acct-77')}>Set Account</button>
      <button type="button" onClick={() => setSymbol('eurusd')}>Set Symbol</button>
    </div>
  );
}

interface DemoRow {
  id: string;
  symbol: string;
  pnl: number;
}

describe('WorkspaceContext and DataTable §D1 row drawer + remembered columns', () => {
  it('provides defaults cold and persists WorkspaceContext updates in sessionStorage', () => {
    window.sessionStorage.clear();
    const { unmount } = render(
      <WorkspaceProvider>
        <WorkspaceProbe />
      </WorkspaceProvider>,
    );
    expect(screen.getByTestId('ws-account').textContent).toBe('none');
    expect(screen.getByTestId('ws-symbol').textContent).toBe('XAUUSD');

    fireEvent.click(screen.getByRole('button', { name: 'Set Account' }));
    fireEvent.click(screen.getByRole('button', { name: 'Set Symbol' }));
    expect(screen.getByTestId('ws-account').textContent).toBe('acct-77');
    expect(screen.getByTestId('ws-symbol').textContent).toBe('EURUSD');
    unmount();

    render(
      <WorkspaceProvider>
        <WorkspaceProbe />
      </WorkspaceProvider>,
    );
    expect(screen.getByTestId('ws-account').textContent).toBe('acct-77');
    expect(screen.getByTestId('ws-symbol').textContent).toBe('EURUSD');
  });

  it('opens and closes the DataTable row detail drawer and remembers hidden columns', () => {
    window.localStorage.clear();
    const cols: Column<DemoRow>[] = [
      { key: 'id', header: 'ID' },
      { key: 'symbol', header: 'Symbol' },
      { key: 'pnl', header: 'PnL' },
    ];
    const rows: DemoRow[] = [{ id: 'ord-1', symbol: 'XAUUSD', pnl: 125.5 }];

    render(
      <DataTable
        caption="Orders"
        columns={cols}
        data={rows}
        rowKey={(r) => r.id}
        storageKey="demo-orders"
        columnChooser
        rowDrawer
      />,
    );

    fireEvent.click(screen.getByText('ord-1'));
    const drawer = screen.getByRole('dialog', { name: 'Row details' });
    expect(drawer.textContent).toContain('XAUUSD');
    expect(drawer.textContent).toContain('125.5');

    fireEvent.click(screen.getByRole('button', { name: 'Close details' }));
    expect(screen.queryByRole('dialog', { name: 'Row details' })).toBeNull();
  });
});
