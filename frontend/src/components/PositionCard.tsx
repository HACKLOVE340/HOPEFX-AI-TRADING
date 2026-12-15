/**
 * PositionCard
 *
 * Full-featured position management component with:
 *   - Live P&L display (updated from WS price ticks)
 *   - Inline SL/TP modification
 *   - Partial close
 *   - Full and partial close, each confirmed with the order it sends (lib/positionActions.ts)
 *   - Hedge, confirmed, with one Idempotency-Key per intended hedge; on a netting
 *     account the server refuses it and the card says to close instead
 *   - Position details (margin, leverage, swap, commission)
 */
import { useState, useCallback } from 'react'
import {
  TrendingUp, TrendingDown, X, Edit2, Shield, GitBranch,
  ChevronDown, ChevronUp, AlertTriangle, Check
} from 'lucide-react'
import { useStore } from '../store'
import { tradingApi } from '../hooks/useApi'
import type { Position } from '../store'
import { useConfirm } from './ConfirmDialog'
import { usePriceFormatter } from '../hooks/useInstrumentSpecs'
import { orderKeyFor, settleOrderKey, submitOutcomeUnknown } from '../lib/orderIdempotency'
import { closeConfirm, hedgeConfirm, isNettingRefusal, partialCloseConfirm } from '../lib/positionActions'

interface Props {
  position: Position
  compact?: boolean
}

export function PositionCard({ position, compact = false }: Props) {
  const removePosition = useStore((s) => s.removePosition)
  const upsertPosition = useStore((s) => s.upsertPosition)

  const [expanded, setExpanded] = useState(false)
  const [editingSL, setEditingSL] = useState(false)
  const [editingTP, setEditingTP] = useState(false)
  const [slValue, setSlValue] = useState(position.stop_loss?.toString() ?? '')
  const [tpValue, setTpValue] = useState(position.take_profit?.toString() ?? '')
  const [partialQty, setPartialQty] = useState('')
  const [showPartial, setShowPartial] = useState(false)
  const [closing, setClosing] = useState(false)
  const [hedging, setHedging] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  // Set when the server refused a hedge because this account nets positions.
  const [hedgeUnavailable, setHedgeUnavailable] = useState<string | null>(null)
  const confirm = useConfirm()
  // Prices at the instrument's precision (§D8): EUR/USD at 4 decimals, not 2.
  const fmtPrice = usePriceFormatter()
  const px = (v: number | null | undefined) => fmtPrice(position.symbol, v)

  const side = position.side ?? position.direction ?? 'long'
  const isLong = side === 'long'
  const pnlPositive = position.unrealized_pnl >= 0
  const pnlPct =
    position.entry_price > 0
      ? ((position.current_price - position.entry_price) / position.entry_price) *
        100 *
        (isLong ? 1 : -1)
      : 0

  const showError = (msg: string) => {
    setError(msg)
    setTimeout(() => setError(null), 4000)
  }

  const handleClose = useCallback(async () => {
    if (closing) return
    if (!(await confirm({ ...closeConfirm(position), variant: 'danger' }))) return
    setClosing(true)
    try {
      await tradingApi.closePosition(position.id)
      removePosition(position.id)
    } catch (err: any) {
      showError(err?.response?.data?.detail ?? 'Failed to close position')
    } finally {
      setClosing(false)
    }
  }, [position, closing, removePosition, confirm])

  const handlePartialClose = useCallback(async () => {
    const qty = parseFloat(partialQty)
    if (!qty || qty <= 0 || qty >= position.size) {
      showError('Partial close quantity must be > 0 and < position size')
      return
    }
    if (!(await confirm({ ...partialCloseConfirm(position, qty), variant: 'danger' }))) return
    try {
      const res = await tradingApi.partialClosePosition(position.id, qty)
      upsertPosition(res.data)
      setShowPartial(false)
      setPartialQty('')
    } catch (err: any) {
      showError(err?.response?.data?.detail ?? 'Partial close failed')
    }
  }, [position, partialQty, upsertPosition, confirm])

  const handleModifySL = useCallback(async () => {
    const sl = parseFloat(slValue) || null
    try {
      const res = await tradingApi.modifyPosition(position.id, { stop_loss: sl ?? undefined })
      if (res.data) upsertPosition(res.data)
      setEditingSL(false)
    } catch (err: any) {
      showError(err?.response?.data?.detail ?? 'Failed to modify stop-loss')
    }
  }, [position.id, slValue, upsertPosition])

  const handleModifyTP = useCallback(async () => {
    const tp = parseFloat(tpValue) || null
    try {
      const res = await tradingApi.modifyPosition(position.id, { take_profit: tp ?? undefined })
      if (res.data) upsertPosition(res.data)
      setEditingTP(false)
    } catch (err: any) {
      showError(err?.response?.data?.detail ?? 'Failed to modify take-profit')
    }
  }, [position.id, tpValue, upsertPosition])

  const handleHedge = useCallback(async () => {
    if (hedging) return
    const ok = await confirm({ ...hedgeConfirm(position), variant: 'danger' })
    if (!ok) return
    // One key per intended hedge of this position; reused only when the last
    // attempt's outcome was unknown, so a retry cannot double the book.
    const ticket = `hedge:${position.id}:${position.size}`
    const key = orderKeyFor(ticket)
    setHedging(true)
    try {
      const res = await tradingApi.hedgePosition(position.id, key)
      settleOrderKey(ticket, false)
      const st = String((res.data as any)?.status ?? '')
      setNotice(res.status === 202 ? `Hedge order accepted, not yet filled${st ? ` (${st})` : ''}.` : 'Hedge order filled.')
      setTimeout(() => setNotice(null), 6000)
    } catch (err: any) {
      settleOrderKey(ticket, submitOutcomeUnknown(err))
      const status = err?.response?.status
      const detail = err?.response?.data?.detail
      if (isNettingRefusal(status, detail)) {
        setHedgeUnavailable(String(detail))
      } else {
        showError(typeof detail === 'string' ? detail : 'Hedge failed')
      }
    } finally {
      setHedging(false)
    }
  }, [position, hedging, confirm])

  if (compact) {
    return (
      <tr className="border-t border-slate-800 hover:bg-slate-800/30 transition-colors">
        <td className="py-2.5 px-3">
          <div className="flex items-center gap-2">
            {isLong
              ? <TrendingUp className="w-3.5 h-3.5 text-green-400" />
              : <TrendingDown className="w-3.5 h-3.5 text-red-400" />}
            <span className="font-mono text-xs font-semibold">{position.symbol}</span>
          </div>
        </td>
        <td className="py-2.5 px-3">
          <span className={`px-1.5 py-0.5 rounded text-xs font-medium ${
            isLong ? 'bg-[color-mix(in_srgb,var(--gain)_10%,var(--surface))] text-[var(--gain)]' : 'bg-[color-mix(in_srgb,var(--loss)_10%,var(--surface))] text-[var(--loss)]'
          }`}>
            {side.toUpperCase()}
          </span>
        </td>
        <td className="py-2.5 px-3 text-xs font-mono">{position.size}</td>
        <td className="py-2.5 px-3 text-xs font-mono">{px(position.entry_price)}</td>
        <td className="py-2.5 px-3 text-xs font-mono">{px(position.current_price)}</td>
        <td className={`py-2.5 px-3 text-xs font-mono font-semibold text-right ${
          pnlPositive ? 'text-green-400' : 'text-red-400'
        }`}>
          {pnlPositive ? '+' : ''}{position.unrealized_pnl.toFixed(2)}
        </td>
        <td className="py-2.5 px-3 text-center">
          <button
            onClick={handleClose}
            disabled={closing}
            className="px-2 py-1 bg-[color-mix(in_srgb,var(--loss)_10%,var(--surface))] text-[var(--loss)] rounded text-xs hover:bg-[color-mix(in_srgb,var(--loss)_10%,var(--surface))] disabled:opacity-50 transition-colors"
          >
            {closing ? '…' : 'Close'}
          </button>
        </td>
      </tr>
    )
  }

  return (
    <div className={`bg-slate-900 rounded-xl border transition-colors ${
      pnlPositive ? 'border-green-500/20' : 'border-red-500/20'
    }`}>
      {/* Error banner */}
      {error && (
        <div className="flex items-center gap-2 px-4 py-2 bg-[color-mix(in_srgb,var(--loss)_10%,var(--surface))] border-b border-red-500/20 text-red-400 text-xs rounded-t-xl">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="flex items-center gap-2 px-4 py-2 border-b border-[var(--border)] text-xs text-[var(--gain)] rounded-t-xl" data-testid="position-notice">
          <Check className="w-3.5 h-3.5 shrink-0" />
          {notice}
        </div>
      )}

      {/* Main row */}
      <div className="flex items-center gap-3 px-4 py-3">
        {/* Symbol + side */}
        <div className={`p-2 rounded-lg ${isLong ? 'bg-green-500/10' : 'bg-red-500/10'}`}>
          {isLong
            ? <TrendingUp className="w-4 h-4 text-green-400" />
            : <TrendingDown className="w-4 h-4 text-red-400" />}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-mono font-bold text-sm">{position.symbol}</span>
            <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${
              isLong ? 'bg-[color-mix(in_srgb,var(--gain)_10%,var(--surface))] text-[var(--gain)]' : 'bg-[color-mix(in_srgb,var(--loss)_10%,var(--surface))] text-[var(--loss)]'
            }`}>
              {side.toUpperCase()}
            </span>
            <span className="text-xs text-slate-500">{position.size} lots</span>
          </div>
          <div className="flex items-center gap-3 mt-0.5 text-xs text-slate-400">
            <span>Entry: <span className="font-mono text-ink">{px(position.entry_price)}</span></span>
            <span>Now: <span className="font-mono text-ink">{px(position.current_price)}</span></span>
          </div>
        </div>

        {/* P&L */}
        <div className="text-right">
          <div className={`text-base font-bold font-mono ${pnlPositive ? 'text-green-400' : 'text-red-400'}`}>
            {pnlPositive ? '+' : ''}{position.unrealized_pnl.toFixed(2)}
          </div>
          <div className={`text-xs font-mono ${pnlPositive ? 'text-green-500' : 'text-red-500'}`}>
            {pnlPositive ? '+' : ''}{pnlPct.toFixed(2)}%
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-1 ml-2">
          <button
            onClick={() => setExpanded((v) => !v)}
            className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-800 hover:text-ink transition-colors"
            title="Details"
          >
            {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
          <button
            onClick={handleClose}
            disabled={closing}
            className="p-1.5 rounded-lg text-red-400 hover:bg-[color-mix(in_srgb,var(--loss)_10%,var(--surface))] transition-colors disabled:opacity-50"
            title="Close position"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Expanded details */}
      {expanded && (
        <div className="border-t border-slate-800 px-4 py-3 space-y-3">
          {/* SL / TP row */}
          <div className="grid grid-cols-2 gap-3">
            {/* Stop Loss */}
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs text-slate-400">Stop Loss</span>
                <button
                  onClick={() => { setEditingSL((v) => !v); setSlValue(position.stop_loss?.toString() ?? '') }}
                  className="text-slate-500 hover:text-ink transition-colors"
                >
                  <Edit2 className="w-3 h-3" />
                </button>
              </div>
              {editingSL ? (
                <div className="flex gap-1">
                  <input aria-label="Stop loss price"
                    type="number"
                    step="0.01"
                    value={slValue}
                    onChange={(e) => setSlValue(e.target.value)}
                    className="flex-1 bg-slate-800 border border-red-500/50 rounded px-2 py-1 text-xs text-white focus:outline-none"
                    autoFocus
                  />
                  <button onClick={handleModifySL} className="p-1 text-green-400 hover:bg-[color-mix(in_srgb,var(--gain)_13%,var(--surface))] rounded">
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <button onClick={() => setEditingSL(false)} className="p-1 text-slate-400 hover:bg-slate-700 rounded">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : (
                <div className="text-sm font-mono text-red-400">
                  {position.stop_loss ? px(position.stop_loss) : '—'}
                </div>
              )}
            </div>

            {/* Take Profit */}
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs text-slate-400">Take Profit</span>
                <button
                  onClick={() => { setEditingTP((v) => !v); setTpValue(position.take_profit?.toString() ?? '') }}
                  className="text-slate-500 hover:text-ink transition-colors"
                >
                  <Edit2 className="w-3 h-3" />
                </button>
              </div>
              {editingTP ? (
                <div className="flex gap-1">
                  <input aria-label="Take profit price"
                    type="number"
                    step="0.01"
                    value={tpValue}
                    onChange={(e) => setTpValue(e.target.value)}
                    className="flex-1 bg-slate-800 border border-green-500/50 rounded px-2 py-1 text-xs text-white focus:outline-none"
                    autoFocus
                  />
                  <button onClick={handleModifyTP} className="p-1 text-green-400 hover:bg-[color-mix(in_srgb,var(--gain)_13%,var(--surface))] rounded">
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <button onClick={() => setEditingTP(false)} className="p-1 text-slate-400 hover:bg-slate-700 rounded">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : (
                <div className="text-sm font-mono text-green-400">
                  {position.take_profit ? px(position.take_profit) : '—'}
                </div>
              )}
            </div>
          </div>

          {/* Metadata */}
          <div className="grid grid-cols-3 gap-2 text-xs">
            {(position as any).margin_used != null && (
              <div className="bg-slate-800 rounded p-2">
                <div className="text-slate-500">Margin</div>
                <div className="font-mono text-ink">${(position as any).margin_used.toFixed(0)}</div>
              </div>
            )}
            {(position as any).swap != null && (
              <div className="bg-slate-800 rounded p-2">
                <div className="text-slate-500">Swap</div>
                <div className={`font-mono ${(position as any).swap >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                  {(position as any).swap >= 0 ? '+' : ''}{(position as any).swap.toFixed(2)}
                </div>
              </div>
            )}
            {(position as any).commission != null && (
              <div className="bg-slate-800 rounded p-2">
                <div className="text-slate-500">Commission</div>
                <div className="font-mono text-ink">{(position as any).commission.toFixed(2)}</div>
              </div>
            )}
            <div className="bg-slate-800 rounded p-2">
              <div className="text-slate-500">Opened</div>
              <div className="font-mono text-ink">
                {new Date(position.opened_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </div>
            </div>
          </div>

          {/* Partial close */}
          <div>
            <button
              onClick={() => setShowPartial((v) => !v)}
              className="text-xs text-slate-500 hover:text-ink flex items-center gap-1 transition-colors"
            >
              <Shield className="w-3 h-3" />
              Partial close
            </button>
            {showPartial && (
              <div className="flex gap-2 mt-2">
                <input aria-label="Partial close quantity"
                  type="number"
                  step="0.01"
                  min="0.01"
                  max={position.size - 0.01}
                  value={partialQty}
                  onChange={(e) => setPartialQty(e.target.value)}
                  placeholder={`Max ${(position.size - 0.01).toFixed(2)}`}
                  className="flex-1 bg-slate-800 border border-slate-700 rounded px-2 py-1.5 text-xs text-white focus:border-amber-500 focus:outline-none"
                />
                <button
                  onClick={handlePartialClose}
                  className="px-3 py-1.5 bg-[color-mix(in_srgb,var(--warn)_13%,var(--surface))] text-[var(--warn)] rounded text-xs hover:bg-[color-mix(in_srgb,var(--warn)_13%,var(--surface))] transition-colors"
                >
                  Close {partialQty || '?'} lots
                </button>
              </div>
            )}
          </div>

          {/* Hedge */}
          {hedgeUnavailable ? (
            <p className="text-xs text-slate-400 px-3 py-1.5" data-testid="hedge-unavailable">
              Hedging is not available on this account: it nets positions, so an opposite order would close this one. Close the position instead.
            </p>
          ) : (
          <button
            onClick={handleHedge}
            disabled={hedging}
            className="flex items-center gap-2 text-xs text-slate-400 hover:text-ink hover:bg-slate-800 px-3 py-1.5 rounded-lg transition-colors disabled:opacity-50"
          >
            <GitBranch className="w-3.5 h-3.5" />
            {hedging ? 'Placing hedge…' : 'Hedge position'}
          </button>
          )}
        </div>
      )}
    </div>
  )
}
