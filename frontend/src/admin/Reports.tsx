import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, Report } from '../api';
import { useAdminCounts } from '../Shell';
import { REPORT_KINDS } from '../catalog';
import { errMsg, NotAuthorized, useLoad } from '../util';
import { shortDate } from './model';
import { PageHead } from './ui';

type Tab = 'open' | 'resolved' | 'all';

function ReportRow({ r, onDone }: { r: Report; onDone: (msg: string) => void }) {
  const [note, setNote] = useState(r.admin_note ?? '');
  const [busy, setBusy] = useState(false);
  async function act(kind: 'resolve' | 'reopen') {
    setBusy(true);
    try {
      if (kind === 'resolve') await api.resolveReport(r.id, note); else await api.reopenReport(r.id);
      onDone(kind === 'resolve' ? `Report #${r.id} resolved.` : `Report #${r.id} reopened.`);
    } catch (e) { onDone(errMsg(e)); } finally { setBusy(false); }
  }
  return (
    <article className="item report-item">
      <div className="row wrap">
        <strong className="grow">#{r.id} · {REPORT_KINDS[r.kind]}</strong>
        <span className={`badge ${r.status === 'open' ? 'b-pending' : 'b-approved'}`}>{r.status === 'open' ? 'Open' : 'Resolved'}</span>
      </div>
      <div className="small muted">
        <Link to={`/install/${r.app_id}`}>{r.app_name ?? `App ${r.app_id}`}</Link>{r.version ? ` ${r.version}` : ''} · {r.user_email ?? 'former user'} · {shortDate(r.created_at)}
      </div>
      <p className="pre-line small report-text">{r.text}</p>
      {r.status === 'open' ? (
        <div className="row wrap report-actions">
          <label className="field grow">
            <span className="sr-only">Note for the reporter</span>
            <input type="text" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note for the reporter (optional)" />
          </label>
          <button type="button" className="btn primary" disabled={busy} onClick={() => act('resolve')}>Resolve</button>
        </div>
      ) : (
        <div className="row wrap report-actions">
          <span className="small grow">{r.admin_note ? <><strong>Note:</strong> {r.admin_note}</> : <span className="muted">No note.</span>}
            {r.resolved_at && <span className="muted"> · resolved {shortDate(r.resolved_at)}</span>}</span>
          <button type="button" className="btn sm" disabled={busy} onClick={() => act('reopen')}>Reopen</button>
        </div>
      )}
    </article>
  );
}

export default function Reports() {
  const [params, setParams] = useSearchParams();
  const tab = (['open', 'resolved', 'all'].includes(params.get('status') || '') ? params.get('status') : 'open') as Tab;
  const { data, error, forbidden, reload } = useLoad(() => api.adminReports(tab === 'all' ? undefined : tab), tab);
  const { refresh } = useAdminCounts();
  const [msg, setMsg] = useState<string | null>(null);
  if (forbidden) return <NotAuthorized />;
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <PageHead title="Reports" sub="Problems users reported from an app’s page. Resolving one shows your note to the reporter." />
      <div className="seg" role="tablist" aria-label="Status">
        {(['open', 'resolved', 'all'] as Tab[]).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t}
            onClick={() => setParams(t === 'open' ? {} : { status: t }, { replace: true })}>{t[0].toUpperCase() + t.slice(1)}</button>
        ))}
      </div>
      {msg && <div className="banner ok" role="status">{msg}</div>}
      {error && <div className="banner err">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.length === 0 && <div className="card muted">{tab === 'open' ? 'No open reports.' : 'No reports.'}</div>}
      {data && data.length > 0 && (
        <div className="card flush list">
          {data.map((r) => <ReportRow key={`${r.id}-${r.status}`} r={r} onDone={(m) => { setMsg(m); reload(); refresh(); }} />)}
        </div>
      )}
    </div>
  );
}
