/**
 * Volume 01, V1-11 (mobile drawer part): Escape closes the drawer, focus moves
 * into it on open, Tab stays inside it, and focus returns to the opener.
 */
import React, { useState } from 'react';
import { describe, it, expect } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import MobileDrawer from '../components/sidebar/MobileDrawer';

const Harness: React.FC = () => {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>Open navigation menu</button>
      <button type="button">Behind the drawer</button>
      {open && (
        <MobileDrawer onClose={() => setOpen(false)}>
          <a href="/dashboard">Dashboard</a>
          <a href="/trade">Trade</a>
          <button type="button">Sign out</button>
        </MobileDrawer>
      )}
    </>
  );
};

function openDrawer() {
  render(<Harness />);
  const opener = screen.getByRole('button', { name: 'Open navigation menu' });
  opener.focus();
  fireEvent.click(opener);
  return opener;
}

describe('the mobile drawer', () => {
  it('is a modal dialog and moves focus into itself', () => {
    openDrawer();
    const drawer = screen.getByRole('dialog', { name: 'Navigation' });
    expect(drawer.getAttribute('aria-modal')).toBe('true');
    expect(document.activeElement).toBe(screen.getByRole('link', { name: 'Dashboard' }));
  });

  it('keeps Tab inside it, both ways', () => {
    openDrawer();
    screen.getByRole('button', { name: 'Sign out' }).focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(screen.getByRole('link', { name: 'Dashboard' }));
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Sign out' }));
  });

  it('closes on Escape and returns focus to the opener', () => {
    const opener = openDrawer();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Navigation' })).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it('is the drawer App.tsx renders', () => {
    const app = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'App.tsx'), 'utf8');
    expect(app).toMatch(/<MobileDrawer onClose=\{closeDrawer\}>/);
  });
});
