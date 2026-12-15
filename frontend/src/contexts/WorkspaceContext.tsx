import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';

export interface WorkspaceContextValue {
  accountId: string | null;
  symbol: string;
  setAccountId: (accountId: string | null) => void;
  setSymbol: (symbol: string) => void;
}

const STORAGE_ACCOUNT_KEY = 'hopefx:workspace:accountId';
const STORAGE_SYMBOL_KEY = 'hopefx:workspace:symbol';
const DEFAULT_SYMBOL = 'XAUUSD';

function readSession(key: string): string | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

function writeSession(key: string, value: string | null): void {
  try {
    if (typeof window === 'undefined') return;
    if (value === null || value === '') {
      window.sessionStorage.removeItem(key);
    } else {
      window.sessionStorage.setItem(key, value);
    }
  } catch {
    // Ignore storage quota / private-mode errors
  }
}

const WorkspaceContext = createContext<WorkspaceContextValue>({
  accountId: null,
  symbol: DEFAULT_SYMBOL,
  setAccountId: () => {},
  setSymbol: () => {},
});

/**
 * Global account & instrument context (Institutional Page Standard §C, P3).
 * Any page may read or update shared context, while still working cold from a
 * deep link when no context was previously set.
 */
export const WorkspaceProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [accountId, setAccountIdState] = useState<string | null>(() => readSession(STORAGE_ACCOUNT_KEY));
  const [symbol, setSymbolState] = useState<string>(() => readSession(STORAGE_SYMBOL_KEY) || DEFAULT_SYMBOL);

  const setAccountId = useCallback((next: string | null) => {
    const cleaned = next && next.trim() ? next.trim() : null;
    setAccountIdState(cleaned);
    writeSession(STORAGE_ACCOUNT_KEY, cleaned);
  }, []);

  const setSymbol = useCallback((next: string) => {
    const cleaned = (next || '').trim().toUpperCase() || DEFAULT_SYMBOL;
    setSymbolState(cleaned);
    writeSession(STORAGE_SYMBOL_KEY, cleaned);
  }, []);

  const value = useMemo(
    () => ({ accountId, symbol, setAccountId, setSymbol }),
    [accountId, symbol, setAccountId, setSymbol],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
};

export function useWorkspace(): WorkspaceContextValue {
  return useContext(WorkspaceContext);
}
