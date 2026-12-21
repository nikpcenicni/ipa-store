import { useState } from 'react';
import { api, BulkAssignResult, ImportResult } from './api';
import { errMsg } from './util';

/** Import devices registered in the Apple Developer account before the store existed. */
export default function ImportDevices({ appleEnabled, onDone }: { appleEnabled: boolean; onDone: (msg: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportResult | BulkAssignResult | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function run(p: Promise<ImportResult>) {
    setBusy(true); setErr(null); setResult(null);
    try {
      const r = await p;
      setResult(r);
      onDone(`Imported ${r.imported} device${r.imported === 1 ? '' : 's'}.${r.job_id ? ` Job #${r.job_id} queued.` : ''}`);
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }

  async function runAssign(p: Promise<BulkAssignResult>) {
    setBusy(true); setErr(null); setResult(null);
    try {
      const r = await p;
      setResult(r);
      onDone(`Assigned ${r.assigned} device${r.assigned === 1 ? '' : 's'}`
        + (r.claimed ? `; ${r.claimed} will link when the owner first logs in.` : '.'));
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }

  function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (f) run(api.importDevices(f));
  }

  function pickAssign(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (f) runAssign(api.assignDevices(f));
  }

  return (
    <details className="card">
      <summary><strong>Import existing devices</strong></summary>
      <p className="small">
        Devices already registered in your Apple Developer account can be added as <em>approved</em> without
        re-registering. Then link each one to its owner: the owner registers the phone through this store (it links
        automatically), or you assign it by email below.
      </p>
      <div className="row wrap">
        <label className="btn">
          {busy ? 'Working…' : 'Import file (.txt / .csv)'}
          <input type="file" accept=".txt,.csv,.tsv,text/plain,text/csv" hidden disabled={busy} onChange={pick} />
        </label>
        <label className="btn">
          Assign owners (udid,email)
          <input type="file" accept=".txt,.csv,.tsv,text/plain,text/csv" hidden disabled={busy} onChange={pickAssign} />
        </label>
        {appleEnabled && (
          <button className="btn" disabled={busy} onClick={() => run(api.importAppleDevices())}>Import from Apple</button>
        )}
      </div>
      <p className="muted small">
        File format: Apple's device list export (Device ID, Device Name, Device Platform, tab-separated) or CSV.
        UDIDs already in the store are skipped. Imported devices count toward the quota.
      </p>
      <p className="muted small">
        Assign owners: one <span className="mono">udid,email</span> row per device already in the store. Devices of
        users who have logged in link now; the rest link at the owner's first login. Devices that already belong to
        someone are skipped.
      </p>
      {err && <div className="banner err">{err}</div>}
      {result && result.skipped.length > 0 && (
        <div className="banner warn">
          Skipped {result.skipped.length}:
          <ul className="small">
            {result.skipped.slice(0, 20).map((s, i) => <li key={i}><span className="mono">{s.udid}</span>: {s.reason}</li>)}
            {result.skipped.length > 20 && <li>…and {result.skipped.length - 20} more</li>}
          </ul>
        </div>
      )}
    </details>
  );
}
