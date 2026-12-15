/**
 * DataTable §D1 (INSTITUTIONAL_PAGE_STANDARD): a totals row for money columns,
 * CSV export of the rows the table holds, and a column chooser. All three are
 * opt-in, so the existing call sites render exactly as before.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';

import { DataTable, toCsv, csvCell, type Column } from '../components/DataTable';

interface Row { id: string; name: string; amount: number }

const rows: Row[] = [
  { id: 'a', name: 'Alpha, Inc', amount: 10.5 },
  { id: 'b', name: 'Beta "B"', amount: -2.25 },
];
const columns: Column<Row>[] = [
  { key: 'name', header: 'Name', sortable: true },
  { key: 'amount', header: 'Amount', align: 'right', total: (rs) => rs.reduce((s, r) => s + r.amount, 0).toFixed(2) },
];

describe('DataTable totals, export and columns', () => {
  it('draws no toolbar and no totals unless asked', () => {
    render(<DataTable<Row> columns={[{ key: 'name', header: 'Name' }]} data={rows} rowKey={(r) => r.id} />);
    expect(screen.queryByTestId('datatable-toolbar')).toBeNull();
    expect(screen.queryByTestId('datatable-totals')).toBeNull();
  });

  it('totals a money column over every row, not only the page', () => {
    const many = Array.from({ length: 25 }, (_, i) => ({ id: String(i), name: `n${i}`, amount: 1 }));
    render(<DataTable<Row> columns={columns} data={many} rowKey={(r) => r.id} pageSize={10} />);
    const foot = screen.getByTestId('datatable-totals');
    expect(foot.textContent).toContain('25.00');
    expect(foot.textContent).toContain('Total (25 rows)');
  });

  it('writes CSV with quoting', () => {
    expect(csvCell('a,b')).toBe('"a,b"');
    expect(csvCell('say "hi"')).toBe('"say ""hi"""');
    expect(csvCell(null)).toBe('');
    expect(toCsv(columns, rows)).toBe('Name,Amount\r\n"Alpha, Inc",10.5\r\n"Beta ""B""",-2.25');
  });

  it('the export button downloads the rows', () => {
    const create = vi.fn(() => 'blob:x');
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    render(<DataTable<Row> columns={columns} data={rows} rowKey={(r) => r.id} exportFilename="things" />);
    fireEvent.click(screen.getByRole('button', { name: /Export CSV \(2 rows\)/ }));
    expect(create).toHaveBeenCalledTimes(1);
    expect(click).toHaveBeenCalledTimes(1);
    expect(revoke).toHaveBeenCalledWith('blob:x');
    click.mockRestore();
  });

  it('the column chooser hides a column and never hides the last one', () => {
    render(<DataTable<Row> columns={columns} data={rows} rowKey={(r) => r.id} columnChooser />);
    const group = screen.getByRole('group', { name: 'Visible columns' });
    const amountBox = within(group).getByRole('checkbox', { name: 'Amount' });
    fireEvent.click(amountBox);
    expect(screen.queryByRole('columnheader', { name: /Amount/ })).toBeNull();
    const nameBox = within(group).getByRole('checkbox', { name: 'Name' });
    expect((nameBox as HTMLInputElement).disabled).toBe(true);
  });
});
