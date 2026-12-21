import { FormEvent, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, AUDIT_FILTER_KEYS, auditCsvUrl, AuditEntry, AuditFilters } from '../api';
import { errMsg, fmtDate, isForbidden, NotAuthorized } from '../util';
import { Icon, PageHead } from './ui';

/** Action prefixes the backend writes (docs/api-contract.md › Audit log), offered as suggestions. */
const ACTIONS = ['device.', 'device.register', 'device.approve', 'device.reject', 'device.disable', 'device.rename',
  'device.import', 'device.assign', 'device.unassign', 'device.link', 'source.', 'version.', 'app.upload', 'resign_all',
  'apple.', 'report.', 'review.delete'];

function readFilters(p: URLSearchParams): AuditFilters {
  const f: AuditFilters = {};
  for (const k of AUDIT_FILTER_KEYS) f[k] = p.get(k) ?? '';
  return f;
}

function AuditRow({ e }: { e: AuditEntry }) {
  const who = e.actor_email || e.actor_name || (e.actor_user_id === null ? 'system' : `user ${e.actor_user_id} (removed)`);
  return (
    <article className="item audit-item">
      <div className="row wrap">
        <span className="act grow">{e.action}</span>
        <time className="xs muted" dateTime={e.created_at}>{fmtDate(e.created_at)}</time>
      </div>
      {e.target && <div className="small tgt"><span className="muted">Target </span><span className="mono">{e.target}</span></div>}
      {e.detail && <div className="small det pre-line">{e.detail}</div>}
      <div className="xs muted">by {who} · #{e.id}</div>
    </article>
  );
}

export default function Audit() {
  const [params, setParams] = useSearchParams();
  const applied = useMemo(() => readFilters(params), [params]);
  const [draft, setDraft] = useState<AuditFilters>(applied);
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);

  async function load(before: number | null) {
    const mine = ++seq.current;
    setBusy(true);
    try {
      const page = await api.audit(applied, before);
      if (mine !== seq.current) return;  // filters changed meanwhile
      setItems((old) => (before === null ? page.items : [...(old ?? []), ...page.items]));
      setNext(page.next_before);
      setError(null);
    } catch (e) {
      if (mine !== seq.current) return;
      if (isForbidden(e)) setForbidden(true); else setError(errMsg(e));
    } finally {
      if (mine === seq.current) setBusy(false);
    }
  }

  useEffect(() => {
    setDraft(applied);
    setItems(null);
    load(null);
  }, [applied]);

  function apply(ev: FormEvent) {
    ev.preventDefault();
    const p = new URLSearchParams();
    for (const k of AUDIT_FILTER_KEYS) { const v = (draft[k] ?? '').trim(); if (v) p.set(k, v); }
    setParams(p, { replace: true });
  }
  const filtered = AUDIT_FILTER_KEYS.some((k) => applied[k]);
  const set = (k: keyof AuditFilters) => (e: { target: { value: string } }) => setDraft((d) => ({ ...d, [k]: e.target.value }));

  if (forbidden) return <NotAuthorized />;
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <PageHead title="Audit log" sub="Every approval, enrollment, signing, source and moderation change, newest first.">
        <a className="btn" href={auditCsvUrl(applied)} download><Icon name="download" size={16} /> Download CSV</a>
      </PageHead>
      <form className="card audit-filters" onSubmit={apply} role="search" aria-label="Filter the audit log">
        <label className="field">Action starts with
          <input type="text" list="audit-actions" value={draft.action} onChange={set('action')} placeholder="device." autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        </label>
        <datalist id="audit-actions">{ACTIONS.map((a) => <option key={a} value={a} />)}</datalist>
        <label className="field">Actor email
          <input type="search" value={draft.actor} onChange={set('actor')} placeholder="alice@" autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        </label>
        <label className="field">Target or detail contains
          <input type="search" value={draft.q} onChange={set('q')} placeholder="UDID, id, URL…" autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        </label>
        <label className="field">From (UTC)
          <input type="date" value={draft.since} onChange={set('since')} max={draft.until || undefined} />
        </label>
        <label className="field">To (UTC, inclusive)
          <input type="date" value={draft.until} onChange={set('until')} min={draft.since || undefined} />
        </label>
        <div className="btns">
          <button type="submit" className="btn primary">Apply</button>
          {filtered && <button type="button" className="btn" onClick={() => setParams({}, { replace: true })}>Clear</button>}
        </div>
      </form>
      {error && <div className="banner err" role="alert">{error}</div>}
      {items === null && !error && <p className="muted">Loading…</p>}
      {items && items.length === 0 && <div className="card muted">{filtered ? 'No entries match these filters.' : 'The audit log is empty.'}</div>}
      {items && items.length > 0 && (
        <div className="card flush list">{items.map((e) => <AuditRow key={e.id} e={e} />)}</div>
      )}
      {items && next !== null && (
        <button type="button" className="btn block" disabled={busy} onClick={() => load(next)}>{busy ? 'Loading…' : 'Load more'}</button>
      )}
    </div>
  );
}
