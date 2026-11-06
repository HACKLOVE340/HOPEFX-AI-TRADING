/**
 * The approved alert → incident flow, and the four properties it was approved on.
 *
 * Written after the pages were type-checked but before they were ever rendered,
 * because the approval rested on behaviour rather than on markup:
 *
 *   1. **A row is an address.** The fired list must carry a real `<a href>` to the
 *      incident, not a click handler — the class of defect the audit found on the
 *      positions table (WP-07) and then found again here: the section's rows had
 *      no destination at all.
 *   2. **A refused write never reads as done.** If acknowledge fails — unreadable
 *      store, substitute store, commit failure — the page must still say nobody
 *      has acknowledged it. Rendering the operator's name from a 503 would be the
 *      single most dangerous thing this page could do.
 *   3. **Unreadable is not empty.** A 503 on read must not render as "no incident".
 *   4. **The scope in the URL reaches the server.** Filters that are only shown
 *      and never sent are decoration; the test asserts the request parameters.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

import AlertIncident from '../pages/AlertIncident';
import AlertingSection from '../pages/superadmin/AlertingSection';

const alertIncidentMock = vi.fn();
const acknowledgeMock = vi.fn();
const unacknowledgeMock = vi.fn();
const silenceMock = vi.fn();
const ruleIncidentsMock = vi.fn();
const alertRulesMock = vi.fn();
const firedAlertsMock = vi.fn();
const prometheusMock = vi.fn();

vi.mock('../hooks/useApi', () => ({
  superadminApi: {
    alertIncident: (id: string, params?: Record<string, string>) => alertIncidentMock(id, params),
    acknowledgeIncident: (id: string, params?: Record<string, string>) => acknowledgeMock(id, params),
    unacknowledgeIncident: (id: string, params?: Record<string, string>) => unacknowledgeMock(id, params),
    silenceAlert: (id: string, minutes: number) => silenceMock(id, minutes),
    ruleIncidents: (id: string, params?: Record<string, string>) => ruleIncidentsMock(id, params),
    alertRules: () => alertRulesMock(),
    firedAlerts: (params?: Record<string, string>) => firedAlertsMock(params),
    prometheusStatus: () => prometheusMock(),
  },
}));

// The section polls; the tests drive it through explicit renders.
vi.mock('../hooks/usePolling', () => ({ usePolling: () => undefined }));

const INCIDENT_ID = '1b88f6c5-0000-4000-8000-000000000001';

const payload = (over: Record<string, unknown> = {}) => ({
  incident_id: INCIDENT_ID,
  id_origin: 'stored',
  incident: {
    event_id: INCIDENT_ID,
    rule_id: 'ar_drawdown_10',
    rule_name: 'Portfolio Drawdown > 10%',
    severity: 'critical',
    detail: 'measured drawdown 11.2% against a 10% threshold',
    fired_at: '2026-10-13T04:23:58+00:00',
  },
  rule: {
    rule_id: 'ar_drawdown_10',
    name: 'Portfolio Drawdown > 10%',
    condition: 'drawdown_pct > 0.10',
    severity: 'critical',
    channels: ['telegram', 'email'],
    enabled: true,
    fire_count: 2,
    last_fired: '2026-10-13T04:23:58+00:00',
  },
  rule_state: 'found',
  rule_id: 'ar_drawdown_10',
  rule_fire_count: 2,
  rule_last_fired: '2026-10-13T04:23:58+00:00',
  trace: { trace_id: null, correlation_id: null, reason: 'the alert writer records no trace or correlation id' },
  unstated: ['trace_id', 'correlation_id', 'measured_value', 'threshold', 'acknowledged_by'],
  scope: { severity: 'critical', rule_id: null, limit: 100 },
  ...over,
});

const renderIncident = (query = '?severity=critical') =>
  render(
    <MemoryRouter initialEntries={[`/alerting/fired/${INCIDENT_ID}${query}`]}>
      <Routes>
        <Route path="/alerting/fired/:eventId" element={<AlertIncident />} />
      </Routes>
    </MemoryRouter>,
  );

beforeEach(() => {
  vi.clearAllMocks();
  alertIncidentMock.mockResolvedValue({ data: payload() });
  acknowledgeMock.mockResolvedValue({
    data: payload({
      incident: { ...payload().incident, acknowledged_by: 'ops@hopefx.io', acknowledged_at: '2026-10-13T06:00:00+00:00' },
      acknowledgement: { acknowledged_by: 'ops@hopefx.io', acknowledged_at: '2026-10-13T06:00:00+00:00', changed: true, already_acknowledged: false },
    }),
  });
  unacknowledgeMock.mockResolvedValue({ data: payload({ acknowledgement: { changed: true, already_acknowledged: false } }) });
  alertRulesMock.mockResolvedValue({ data: { rules: [{ rule_id: 'ar_drawdown_10', name: 'Portfolio Drawdown > 10%', condition: 'x', severity: 'critical', channels: [], enabled: true, fire_count: 2, last_fired: null }] } });
  firedAlertsMock.mockResolvedValue({
    data: {
      history: [{
        event_id: INCIDENT_ID,
        rule_id: 'ar_drawdown_10',
        rule_name: 'Portfolio Drawdown > 10%',
        severity: 'critical',
        detail: 'measured drawdown 11.2% against a 10% threshold',
        fired_at: '2026-10-13T04:23:58+00:00',
      }],
      total: 1,
      total_unfiltered: 2,
      availability: 'measured',
      measurement_status: 'measured',
    },
  });
  prometheusMock.mockResolvedValue({ data: { available: true, firing_alerts: 1, active_rules: 3 } });
});

describe('the incident page', () => {
  it('names what the record does not tell you, from the response, not from a list of its own', async () => {
    renderIncident();
    await screen.findByText(/measured drawdown 11\.2%/);
    expect(screen.getByText('What this record does not tell you')).toBeTruthy();
    // The human wording for the backend's own `unstated` entries.
    expect(screen.getByText(/the measured value/)).toBeTruthy();
    expect(screen.getByText(/the threshold it was compared against/)).toBeTruthy();
    expect(screen.getByText(/whether anyone has acknowledged it/)).toBeTruthy();
  });

  it('sends the scope it was opened with to the server', async () => {
    renderIncident('?severity=critical&rule_id=ar_drawdown_10');
    await screen.findByText(/measured drawdown 11\.2%/);
    expect(alertIncidentMock).toHaveBeenCalledWith(INCIDENT_ID, { severity: 'critical', rule_id: 'ar_drawdown_10' });
  });

  it('says nobody has acknowledged it, and records who did once they do', async () => {
    renderIncident();
    await screen.findByText(/No one has acknowledged this incident yet\./);
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }));
    await waitFor(() => expect(acknowledgeMock).toHaveBeenCalled());
    // Twice on purpose: the record row now says who acknowledged it, and the
    // banner announces the change. Both are the page keeping its promise; a
    // single getBy would fail on the duplication rather than test anything.
    expect((await screen.findAllByText(/ops@hopefx\.io/)).length).toBeGreaterThan(0);
    expect(await screen.findByText(/Acknowledged by ops@hopefx\.io/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Withdraw' })).toBeTruthy();
  });

  it('never shows an acknowledgement that was refused', async () => {
    // The failure the page must not disguise: a write that did not land.
    acknowledgeMock.mockRejectedValueOnce({
      response: {
        status: 503,
        data: { detail: { error: 'incident_not_acknowledged', reason: 'history_write_failed', note: 'the acknowledgement was not written — the incident is still unacknowledged' } },
      },
    });
    renderIncident();
    await screen.findByText(/No one has acknowledged this incident yet\./);
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }));
    await waitFor(() => expect(acknowledgeMock).toHaveBeenCalled());

    // Still unacknowledged on screen, with the reason shown.
    expect(await screen.findByText(/No one has acknowledged this incident yet\./)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Withdraw' })).toBeNull();
    expect(await screen.findByText(/history_write_failed/)).toBeTruthy();
    expect(screen.getByText(/still unacknowledged/)).toBeTruthy();
  });

  it('renders a deleted rule as a fact about the incident, not as an error', async () => {
    alertIncidentMock.mockResolvedValue({
      data: payload({ rule: null, rule_state: 'not_found', rule_fire_count: null }),
    });
    renderIncident();
    await screen.findByText(/The rule that fired this alert has been deleted\./);
    // The incident itself is still on screen: the firing outlives the rule.
    expect(screen.getAllByText(/Portfolio Drawdown > 10%/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/measured drawdown 11\.2%/).length).toBeGreaterThan(0);
  });

  it('renders an unreadable store as unreadable, never as an absent incident', async () => {
    alertIncidentMock.mockRejectedValueOnce({
      response: { status: 503, data: { detail: { error: 'alert_history_unavailable', reason: 'redis_unreachable' } } },
    });
    renderIncident();
    await screen.findByText(/The incident store is not readable/);
    expect(screen.getByText(/That is not the same as it being absent/)).toBeTruthy();
    expect(screen.queryByText(/No fired alert in the history matches/)).toBeNull();
  });

  it('renders a 404 as an incident that is genuinely not in the history', async () => {
    alertIncidentMock.mockRejectedValueOnce({ response: { status: 404, data: { detail: { error: 'unknown_incident' } } } });
    renderIncident();
    await screen.findByText(/That incident is not in the history/);
    expect(screen.getByText(/No fired alert in the history matches/)).toBeTruthy();
  });

  it('links to every incident from the rule that produced it', async () => {
    renderIncident();
    await screen.findByText(/measured drawdown 11\.2%/);
    const link = screen.getByRole('link', { name: /Every incident from this rule/ });
    expect(link.getAttribute('href')).toBe('/alerting/rules/ar_drawdown_10/incidents');
  });
});

describe('the fired list', () => {
  const renderSection = (query = '?section=alerting&tab=fired') =>
    render(
      <MemoryRouter initialEntries={[`/master-control${query}`]}>
        <Routes>
          <Route path="/master-control" element={<AlertingSection />} />
        </Routes>
      </MemoryRouter>,
    );

  it('gives a fired row its own address, as a real link', async () => {
    renderSection();
    fireEvent.click(await screen.findByRole('button', { name: /Fired Alerts/ }));
    const anchor = await screen.findByRole('link', { name: /1b88f6c5/ });
    expect(anchor.getAttribute('href')).toContain(`/alerting/fired/${INCIDENT_ID}`);
  });

  it('carries the current scope in the link, so the list comes back filtered', async () => {
    renderSection('?section=alerting&tab=fired&severity=critical');
    fireEvent.click(await screen.findByRole('button', { name: /Fired Alerts/ }));
    const anchor = await screen.findByRole('link', { name: /1b88f6c5/ });
    expect(anchor.getAttribute('href')).toBe(`/alerting/fired/${INCIDENT_ID}?severity=critical`);
  });

  it('sends the scope in the URL to the server instead of filtering only on screen', async () => {
    renderSection('?section=alerting&tab=fired&severity=critical&rule_id=ar_drawdown_10');
    await waitFor(() =>
      expect(firedAlertsMock).toHaveBeenCalledWith({ severity: 'critical', rule_id: 'ar_drawdown_10' }),
    );
  });

  it('shows the recorded detail rather than an em dash for a row the writer did fill in', async () => {
    renderSection();
    fireEvent.click(await screen.findByRole('button', { name: /Fired Alerts/ }));
    await screen.findByRole('link', { name: /1b88f6c5/ });
    // The section declared `name`/`message`/`value`, none of which the writer
    // stores: every row rendered an empty Rule cell and "—".
    expect(screen.getByText(/measured drawdown 11\.2%/)).toBeTruthy();
    expect(screen.getAllByText(/Portfolio Drawdown > 10%/).length).toBeGreaterThan(0);
  });

  it('refuses to print a count when the store was unreadable', async () => {
    firedAlertsMock.mockResolvedValueOnce({
      data: { history: [], total: 0, total_unfiltered: null, availability: 'unavailable', measurement_status: 'unmeasured', unavailable_reason: 'redis_unreachable' },
    });
    renderSection();
    fireEvent.click(await screen.findByRole('button', { name: /Fired Alerts/ }));
    expect(await screen.findByText(/The alert store could not be read/)).toBeTruthy();
    expect(screen.getByText(/count not measured/)).toBeTruthy();
    expect(screen.queryByText(/0 in scope/)).toBeNull();
  });
});
