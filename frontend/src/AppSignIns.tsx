import { useState } from 'react';
import type { AppSignIn } from './api';
import { errMsg, fmtDate, useLoad } from './util';

/** Sign-ins of the iPhone and iPad app, each with a button that ends it. Used for one's own and, by admins, for anyone's. */
export function AppSignIns({ load, end, onEnded, empty }: {
  load: () => Promise<AppSignIn[]>; end: (id: number) => Promise<void>; onEnded?: () => void; empty?: string;
}) {
  const { data, error, reload } = useLoad(load);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function stop(s: AppSignIn) {
    if (!confirm(`End this sign-in${s.device_model ? ` on the ${s.device_model}` : ''}? The app has to sign in again there. Installed apps stay.`)) return;
    setBusy(true); setFailed(null);
    try { await end(s.id); onEnded?.(); } catch (e) { setFailed(errMsg(e)); } finally { await reload(); setBusy(false); }
  }

  if (error) return <div className="banner err">{error}</div>;
  if (!data) return <p className="muted small">Loading…</p>;
  return (
    <>
      {failed && <div className="banner err">{failed}</div>}
      {data.length === 0 && empty && <p className="muted small" style={{ margin: 0 }}>{empty}</p>}
      {data.map((s) => (
        <div className="row" key={s.id} data-testid="app-sign-in">
          <div className="grow">
            <div className="small"><strong>{s.device_model || 'Unknown model'}</strong></div>
            <div className="xs muted">Signed in {fmtDate(s.created_at)}{s.last_used_at && ` · last used ${fmtDate(s.last_used_at)}`}</div>
          </div>
          <button type="button" className="btn sm danger" disabled={busy} onClick={() => stop(s)}>End</button>
        </div>
      ))}
    </>
  );
}
