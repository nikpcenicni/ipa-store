import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from './api';

export function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}
export const isForbidden = (e: unknown) => e instanceof ApiError && e.status === 403;

export function fmtDate(s: string | null | undefined): string {
  if (!s) return '—';
  const d = new Date(s.endsWith('Z') || /[+-]\d\d:?\d\d$/.test(s) ? s : s + 'Z');
  return isNaN(d.getTime()) ? s : d.toLocaleString();
}

export function Badge({ status }: { status: string }) {
  return <span className={`badge b-${status}`}>{status}</span>;
}

export function NotAuthorized() {
  return <div className="banner err"><strong>Not authorized.</strong> This page is for administrators only.</div>;
}

/** Load data on mount and whenever `dep` changes; reload() refetches. 403 sets `forbidden`. */
export function useLoad<T>(fn: () => Promise<T>, dep: unknown = null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const reload = useCallback(() =>
    fnRef.current().then((d) => { setData(d); setError(null); }).catch((e) => {
      if (isForbidden(e)) setForbidden(true); else setError(errMsg(e));
    }), []);
  useEffect(() => { reload(); }, [reload, dep]);
  return { data, error, forbidden, reload };
}
