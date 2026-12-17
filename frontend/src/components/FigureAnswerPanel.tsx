/**
 * The answer a figure owes the reader who clicked it — rendered **where it was asked**.
 *
 * Why this exists: the audit's operating-page test (`audit-2026-10/browser/drilldown.mjs`)
 * measured `/dashboard` as **1 in-place result out of 8 clicks, 7 that leave the page**. Every
 * one of those seven was a headline figure rendered as a `<a href>`, so the reader who clicked
 * "EQUITY $100,000" to ask *what moved it* was sent to `/wallet` and lost the page they were
 * reading (F-35, the owner's own complaint: "I click replay and it sends me to strategy").
 *
 * A figure now opens this panel in place, showing only what the page has already measured, and
 * the destination the figure used to be is still one link inside the panel — a door, offered
 * after the answer, instead of a trapdoor standing in for one. Nothing is removed: the route
 * that explained the number still explains it, and the reader chooses to go.
 *
 * Honesty rules carried by the model behind `rows` (see `figureAnswerRows.ts`):
 *   - an unmeasured reading is `—`, never `0.00`;
 *   - a total built from part of the book says how many rows it covers;
 *   - a figure the page cannot break down says so in words rather than showing a blank panel.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';

export interface AnswerRow {
  /** What is being named — the same vocabulary the page uses on screen. */
  readonly label: string;
  /** The reading, already formatted. `—` when the deployment has not measured it. */
  readonly value: string;
}

export interface AnswerDoor {
  readonly href: string;
  /** What the full page answers, used for the link text. Never a bare URL. */
  readonly answers: string;
}

export interface FigureAnswerPanelProps {
  /** Ties the panel to the control that opened it (`aria-controls` on the control). */
  readonly id: string;
  /** The figure's own reading, verbatim, so the panel is anchored to what was clicked. */
  readonly title: string;
  readonly rows: readonly AnswerRow[];
  readonly door?: AnswerDoor;
  /** A measured qualification the rows cannot carry, e.g. how many rows are unmarked. */
  readonly note?: string;
}

/**
 * Rendered under its control, inside the page. `role="region"` with a name, so a screen
 * reader can tell the panel apart from the page around it; the door is a real `<Link>`
 * (focusable, openable in a new tab) rather than an onClick, and it is the last thing in
 * the panel so the answer is read before the offer to leave.
 */
export const FigureAnswerPanel: React.FC<FigureAnswerPanelProps> = ({ id, title, rows, door, note }) => (
  <section
    id={id}
    role="region"
    aria-label={`${title} — measured on this page`}
    className="figure-answer"
  >
    <div className="figure-answer-title">{title}</div>
    <dl className="figure-answer-rows">
      {rows.map((row) => (
        <div className="figure-answer-row" key={row.label}>
          <dt>{row.label}</dt>
          <dd>{row.value}</dd>
        </div>
      ))}
    </dl>
    {note ? <p className="figure-answer-note">{note}</p> : null}
    {door ? (
      <Link className="figure-answer-door" to={door.href}>
        Open {door.answers}
        <ArrowUpRight size={12} strokeWidth={2.5} aria-hidden />
      </Link>
    ) : null}
  </section>
);

export default FigureAnswerPanel;
