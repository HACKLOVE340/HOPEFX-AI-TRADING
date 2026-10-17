/**
 * The docs open where the reader is.
 *
 * Every guide on `/docs` was an outbound link to
 * `github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/docs/…`. On a page whose
 * entire job is answering a question, the answer was a departure — and the
 * drill-down census counted it as one the page never declared (F-35).
 *
 * The replacement is a reader on the same page: `GET /api/docs/{slug}` returns
 * the markdown the repository already holds, and the panel renders it without
 * injecting HTML. This file pins the three things that make that real rather
 * than cosmetic:
 *
 *   * clicking a guide reads the server and shows the text — the reader stays;
 *   * a refused read says so and claims no document;
 *   * no guide entry is an outbound GitHub anchor any more.
 */
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const getMock = vi.fn();

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: vi.fn(() => ({ send: vi.fn() })),
}));

vi.mock('../hooks/useApi', () => ({
  api: {
    defaults: { baseURL: '/api', timeout: 15000, headers: { 'Content-Type': 'application/json' } },
    interceptors: { request: { handlers: [{}], use: vi.fn() }, response: { handlers: [{}], use: vi.fn() } },
    get: (...args: unknown[]) => getMock(...args),
    post: vi.fn().mockResolvedValue({ data: {} }),
    put: vi.fn().mockResolvedValue({ data: {} }),
    patch: vi.fn().mockResolvedValue({ data: {} }),
    delete: vi.fn().mockResolvedValue({ data: {} }),
  },
  getCsrfToken: vi.fn().mockResolvedValue('test-csrf-token'),
  prefetchCsrfToken: vi.fn().mockResolvedValue(undefined),
  resetCsrfCache: vi.fn(),
}));

function wrap(element: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/docs']}>
        <Routes>
          <Route path="/docs" element={element} />
          <Route path="*" element={<div>Left the docs page</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const INSTALLATION = [
  '# Installation',
  '',
  'HOPEFX runs from a Python 3.11 virtual environment.',
  '',
  '## Steps',
  '',
  '- Create the venv',
  '- Install `requirements-ci.txt`',
  '',
  '```bash',
  'python3 -m venv .venv',
  '```',
  '',
  'Then bootstrap the database.',
].join('\n');

beforeEach(() => {
  getMock.mockReset();
});

afterEach(cleanup);

describe('the docs open where the reader is', () => {
  it('renders a guide from the server on this page, without navigating', async () => {
    getMock.mockResolvedValue({
      data: { slug: 'INSTALLATION.md', title: 'Installation', bytes: INSTALLATION.length, markdown: INSTALLATION },
    });
    const DocsPage = (await import('../pages/DocsPage')).default;
    wrap(<DocsPage />);

    fireEvent.click(screen.getByRole('button', { name: /^installation$/i }));

    await waitFor(() => {
      expect(screen.getByRole('region', { name: /document: installation/i })).toBeInTheDocument();
    });
    expect(getMock).toHaveBeenCalledWith('/docs/INSTALLATION.md');
    const reader = document.getElementById('docs-reader')!;
    expect(reader.textContent).toMatch(/python 3\.11 virtual environment/i);
    // The heading, the list and the fenced command all arrive as rendered nodes.
    expect(reader.textContent).toMatch(/create the venv/i);
    expect(reader.textContent).toMatch(/python3 -m venv \.venv/);
    expect(reader.textContent).not.toMatch(/\*\*/);
    // No route change: the page is still the docs page.
    expect(screen.queryByText('Left the docs page')).toBeNull();
  });

  it('says the read was refused instead of showing an empty document', async () => {
    getMock.mockRejectedValue({
      response: { status: 404, data: { detail: 'Unknown document.' } },
    });
    const DocsPage = (await import('../pages/DocsPage')).default;
    wrap(<DocsPage />);

    fireEvent.click(screen.getByRole('button', { name: /quick start/i }));

    await waitFor(() => {
      expect(document.getElementById('docs-reader')!.textContent).toMatch(/quick start \(quickstart\.md\) could not be read/i);
    });
    const readerText = document.getElementById('docs-reader')!.textContent ?? '';
    expect(readerText).toMatch(/no other page was visited/i);
    expect(readerText).toMatch(/unknown document/i);
    // A refusal is not an empty document: no markdown syntax leaks through.
    expect(readerText).not.toMatch(/##/);
  });

  it('closes the reader on request', async () => {
    getMock.mockResolvedValue({ data: { title: 'Installation', markdown: INSTALLATION } });
    const DocsPage = (await import('../pages/DocsPage')).default;
    wrap(<DocsPage />);

    fireEvent.click(screen.getByRole('button', { name: /^installation$/i }));
    await screen.findByRole('region', { name: /document: installation/i });
    fireEvent.click(screen.getByRole('button', { name: /close document/i }));
    expect(document.getElementById('docs-reader')).toBeNull();
  });

  it('leaves no guide as an outbound GitHub anchor', async () => {
    getMock.mockResolvedValue({ data: { title: 'Installation', markdown: INSTALLATION } });
    const DocsPage = (await import('../pages/DocsPage')).default;
    const { container } = wrap(<DocsPage />);

    const outbound = Array.from(container.querySelectorAll('a[href]')).filter(a =>
      /github\.com\/HACKLOVE340\/HOPEFX-AI-TRADING\/blob\/main\/docs/i.test(a.getAttribute('href') ?? ''),
    );
    expect(outbound).toEqual([]);
    // The open button, not a link, is what a guide offers.
    expect(screen.getByRole('button', { name: /^installation$/i })).toBeInTheDocument();
  });
});
