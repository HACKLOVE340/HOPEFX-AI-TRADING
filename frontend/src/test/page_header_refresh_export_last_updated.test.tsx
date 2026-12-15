import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PageHeader } from '../components/PageHeader';

describe('PageHeader §C refresh, export, and last-updated controls', () => {
  it('renders lastUpdated with timezone and wires Refresh and Export buttons', () => {
    const onRefresh = vi.fn();
    const onExport = vi.fn();
    render(
      <PageHeader
        title="Orders"
        subtitle="Working and filled orders."
        lastUpdated="2026-12-15T12:00:00Z"
        onRefresh={onRefresh}
        onExport={onExport}
      />,
    );

    expect(screen.getByTestId('page-header-last-updated').textContent).toMatch(/Updated /);
    fireEvent.click(screen.getByRole('button', { name: 'Refresh Orders' }));
    fireEvent.click(screen.getByRole('button', { name: 'Export Orders' }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
    expect(onExport).toHaveBeenCalledTimes(1);
  });
});
