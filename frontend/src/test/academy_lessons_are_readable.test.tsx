/**
 * The Academy must teach, not tease.
 *
 * Fifteen episodes, all `script_ready`, none filmed — so every card said "Coming
 * soon" and every dialog said "Coming soon" again, while the scripts behind them
 * sat in `docs/VIDEO_TUTORIALS.md`. A reader could see the chapter list and
 * nothing else. The server now sends the written lesson with the episode, and
 * these tests hold the page to it:
 *
 *  * a card whose script exists says Read, not Coming soon;
 *  * opening it renders the lesson — prose, bullet lists and the demo commands,
 *    with inline `code` and **bold** kept;
 *  * the "coming soon" language that remains describes the *video*, in one line,
 *    and never replaces the lesson;
 *  * an episode with no script keeps the old honest placeholder.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

const listMock = vi.fn();
const getMock = vi.fn();

vi.mock('../hooks/useApi', () => ({
  tutorialsApi: {
    list: () => listMock(),
    get: (...a: unknown[]) => getMock(...a),
  },
}));

import Academy from '../pages/Academy';

const ok = (data: unknown) => Promise.resolve({ data });

const EPISODE = {
  episode: 1,
  title: 'Introduction to HOPEFX',
  level: 'Beginner',
  duration_min: 15,
  plan: 'free' as const,
  status: 'script_ready',
  summary: 'What HOPEFX is, the four-layer architecture, and a live demo.',
  chapters: ['0:00 Introduction', '1:00 What is HOPEFX?'],
  thumbnail_text: 'HOPEFX AI Trading',
  locked: false,
  published: false,
  has_lesson: true,
};

const LESSON = [
  { kind: 'heading', level: 2, text: 'Script Outline' },
  { kind: 'heading', level: 3, text: '[0:00–1:00] Hook' },
  { kind: 'paragraph', text: 'Most trading bots are **backtested** on in-sample data.' },
  { kind: 'bullets', items: ['Self-hosted framework', 'Runs on `your own server`'] },
  { kind: 'code', text: 'curl http://localhost:8000/api/signals/latest' },
];

function renderPage() {
  return render(
    <MemoryRouter>
      <Academy />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  listMock.mockReset();
  getMock.mockReset();
});

afterEach(cleanup);

describe('the Academy with a written lesson', () => {
  beforeEach(() => {
    listMock.mockImplementation(() => ok({ episodes: [EPISODE], total: 1, user_plan: 'free' }));
    getMock.mockImplementation(() =>
      ok({ ...EPISODE, video_url: null, lesson: LESSON }),
    );
  });

  it('says Read on the card, because the script is ready', async () => {
    renderPage();
    expect(await screen.findByText('Read')).toBeTruthy();
    expect(screen.queryByText('Coming soon')).toBeNull();
  });

  it('counts what a reader can actually do today', async () => {
    renderPage();
    await screen.findByText('Read');
    expect(screen.getByText(/written lesson/i)).toBeTruthy();
  });

  it('renders the lesson when the episode is opened', async () => {
    renderPage();
    await userEvent.click(await screen.findByText('Introduction to HOPEFX'));

    await waitFor(() => expect(getMock).toHaveBeenCalledWith(1));

    // Prose, with inline bold kept as bold rather than asterisks.
    const bold = await screen.findByText('backtested');
    expect(bold.tagName).toBe('STRONG');

    // Bullets, with inline code inside one of them.
    expect(screen.getByText('Self-hosted framework')).toBeTruthy();
    expect(screen.getByText('your own server').tagName).toBe('CODE');

    // The commands a reader is meant to run, verbatim.
    expect(screen.getByText('curl http://localhost:8000/api/signals/latest')).toBeTruthy();

    // And the remaining "coming soon" language names what is missing — the video.
    expect(screen.getByText(/video in production/i)).toBeTruthy();
    expect(screen.queryByText('Coming soon')).toBeNull();
  });
});

describe('an episode with no script', () => {
  beforeEach(() => {
    const unscripted = { ...EPISODE, episode: 16, title: 'Not Written Yet', has_lesson: false };
    listMock.mockImplementation(() => ok({ episodes: [unscripted], total: 1, user_plan: 'free' }));
    getMock.mockImplementation(() => ok({ ...unscripted, video_url: null, lesson: null }));
  });

  it('keeps the honest placeholder', async () => {
    renderPage();
    expect(await screen.findByText('Coming soon')).toBeTruthy();
    await userEvent.click(screen.getByText('Not Written Yet'));
    await waitFor(() => expect(getMock).toHaveBeenCalledWith(16));
    // The dialog says it too, and offers the chapter outline it does have.
    await waitFor(() => expect(screen.getAllByText('Coming soon').length).toBeGreaterThan(0));
  });
});
