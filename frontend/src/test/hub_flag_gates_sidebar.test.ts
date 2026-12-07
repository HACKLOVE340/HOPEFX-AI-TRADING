/**
 * VITE_HUB_ENABLED and the sidebar, after the hubs (2026-12-07).
 *
 * The flag used to drop the AI Core *hub* row from the column (owner decision
 * 6, 2026-10-26) while AI Core stayed listed on the Operations hub. With no
 * hubs, AI Core is a plain Super Admin row; hiding it on the flag would make
 * it unreachable by clicking. So the flag no longer reaches the sidebar
 * (standard, decision N4) and still does not choose the startup view.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { NAV_ITEMS, itemVisibleToRole } from '../components/sidebar/navConfig';

const read = (rel: string) => readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', rel), 'utf8');

describe('AI Core in the sidebar', () => {
  it('is a Super Admin row, visible to the Super Admin alone', () => {
    const item = NAV_ITEMS.find((i) => i.path === '/ai-core');
    expect(item?.superAdminOnly).toBe(true);
    expect(itemVisibleToRole(item!, true, true)).toBe(true);
    expect(itemVisibleToRole(item!, true, false)).toBe(false);
  });

  it('does not depend on the presence flag', () => {
    expect(read('components/sidebar/Sidebar.tsx')).not.toMatch(/hubEnabled/);
  });

  it('startup still opens on Presence: the AI Core page selects the presence tab, not the flag', () => {
    expect(read('pages/AICore.tsx')).not.toMatch(/hubEnabled/);
  });
});
