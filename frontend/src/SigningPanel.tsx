import { FormEvent, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, SigningExpiry, SigningStatus } from './api';
import { dateInput, PUSH_RENEWAL_DOCS, RENEWAL_DOCS, SIGNING_LABELS, SigningKind, signingAlerts } from './signing';
import { errMsg, fmtDate } from './util';

/** Shown on every admin page: certificate/profile expiring or expired, and a profile replaced since the last re-sign. */
export function SigningBanner({ status, onChanged }: { status: SigningStatus | null; onChanged: () => void }) {
  const [queued, setQueued] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const alerts = signingAlerts(status);
  if (alerts.length === 0 && !queued) return null;

  async function resign() {
    if (!confirm('Re-sign ALL published apps with the current provisioning profile?')) return;
    setBusy(true);
    try {
      const r = await api.resignAll();
      setQueued(`Re-sign job #${r.job_id} queued. Follow it under Jobs.`);
    } catch (e) { setQueued(errMsg(e)); } finally { setBusy(false); onChanged(); }
  }

  return (
    <div className="stack tight signing-alerts">
      {alerts.map((a) => (
        <div key={a.key} className={`banner ${a.kind} row wrap`} role="status">
          <span className="grow">{a.text}</span>
          {a.key === 'changed'
            ? !queued && <button type="button" className="btn sm" disabled={busy} onClick={resign}>Re-sign all apps</button>
            : <>
              <a href={a.key === 'push_certificate' ? PUSH_RENEWAL_DOCS : RENEWAL_DOCS} target="_blank" rel="noopener noreferrer">How to renew</a>
              {status?.[a.key as SigningKind]?.source === 'manual' && <Link to="/admin/devices#signing">Update the date</Link>}
            </>}
        </div>
      ))}
      {queued && <div className="banner ok" role="status">{queued}</div>}
    </div>
  );
}

function Source({ e }: { e: SigningExpiry }) {
  if (e.source === 'apple') return <span className="muted"> · from App Store Connect, used instead of the date below</span>;
  return null;
}

/** Expiry dates of the signing material. Manual dates are entered by the operator (the store never reads the files). */
export function SigningPanel({ status, onSaved }: { status: SigningStatus | null; onSaved: () => void }) {
  const [cert, setCert] = useState('');
  const [prof, setProf] = useState('');
  const [push, setPush] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  useEffect(() => {
    setCert(dateInput(status?.certificate.manual_expires_at));
    setProf(dateInput(status?.profile.manual_expires_at));
    setPush(dateInput(status?.push_certificate?.manual_expires_at));
  }, [status?.certificate.manual_expires_at, status?.profile.manual_expires_at, status?.push_certificate?.manual_expires_at]);
  if (!status) return null;

  async function save(ev: FormEvent) {
    ev.preventDefault();
    setBusy(true); setMsg(null);
    try {
      await api.setSigningExpiry({
        certificate_expires_at: cert || null, profile_expires_at: prof || null,
        ...(status?.push_certificate && { push_certificate_expires_at: push || null }),
      });
      setMsg({ kind: 'ok', text: 'Saved.' });
      onSaved();
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); }
  }

  const row = (k: SigningKind) => {
    const e = status[k];
    if (!e) return null;
    return (
      <div className="small">
        <span className="cap">{SIGNING_LABELS[k]}</span>: {e.expires_at
          ? <span className={e.warning ? 'warn-text' : ''} title={fmtDate(e.expires_at)}>{e.expired ? 'expired' : 'expires'} {dateInput(e.expires_at)}{e.days_left !== null && !e.expired && ` (${e.days_left} day${e.days_left === 1 ? '' : 's'} left)`}</span>
          : 'expiry date unknown'}
        <Source e={e} />
      </div>
    );
  };

  return (
    <form className="card stack tight" id="signing" onSubmit={save}>
      <strong>Certificate and profile expiry</strong>
      {row('certificate')}
      {row('profile')}
      {row('push_certificate')}
      <p className="small muted">
        Admin pages warn {status.warn_days} days before a date and notifications are sent at {status.warn_days}, 7 and 1 days
        and on expiry. Enter the dates shown in the Apple Developer Portal (Certificates and Profiles); the store never reads
        the files. With App Store Connect automation the dates come from Apple.
        {status.push_certificate && ' The MDM push certificate of app sync is listed at identity.apple.com; renew it there with the same Apple Account.'}
        {' '}<a href={RENEWAL_DOCS} target="_blank" rel="noopener noreferrer">Yearly renewals</a>
      </p>
      <div className="row wrap">
        <label className="field">Certificate expires
          <input type="date" value={cert} onChange={(e) => setCert(e.target.value)} />
        </label>
        <label className="field">Profile expires
          <input type="date" value={prof} onChange={(e) => setProf(e.target.value)} />
        </label>
        {status.push_certificate && (
          <label className="field">MDM push certificate expires
            <input type="date" value={push} onChange={(e) => setPush(e.target.value)} />
          </label>
        )}
      </div>
      <div className="row wrap">
        <button type="submit" className="btn" disabled={busy}>Save dates</button>
        <span className="small muted">Last re-sign of all apps: {status.last_resign_at ? fmtDate(status.last_resign_at) : 'never'}</span>
      </div>
      {!status.profile_present && <div className="banner err small">The provisioning profile file the signer uses does not exist.</div>}
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
    </form>
  );
}
