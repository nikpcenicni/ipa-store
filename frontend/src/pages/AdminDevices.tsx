import { useEffect, useState } from 'react';
import { api, AppleStatus, Device } from '../api';
import { ApiError } from '../api';
import JobsPanel from '../JobsPanel';
import ApplePanel from '../ApplePanel';
import ImportDevices from '../ImportDevices';
import { Badge, errMsg, fmtDate, NotAuthorized, useLoad } from '../util';

export default function AdminDevices() {
  const { data, error, forbidden, reload } = useLoad(api.adminDevices);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err' | 'warn'; text: string } | null>(null);
  const [next, setNext] = useState<number | null | undefined>(undefined); // job id of last approve
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const [apple, setApple] = useState<AppleStatus | null>(null);
  useEffect(() => { api.appleStatus().then(setApple).catch(() => setApple(null)); }, [tick]);
  const auto = !!apple?.auto_sync && apple.configured;

  if (forbidden) return <NotAuthorized />;
  const quota = data?.quota;

  async function act(kind: 'approve' | 'reject' | 'disable', d: Device) {
    setBusy(true); setMsg(null);
    try {
      if (kind === 'approve') {
        const r = await api.approve(d.id);
        setNext(r.job_id);
        setMsg({ kind: 'ok', text: `Approved ${d.name || d.udid}.${r.job_id
          ? (auto ? ` Apple sync job #${r.job_id} queued: it registers the device, regenerates the profile, then re-signs.` : ` Re-sign job #${r.job_id} queued.`)
          : ' No published apps, so no re-sign job was needed.'}` });
      } else {
        if (kind === 'disable' && !confirm('Disable this device? It still counts toward the 100-device annual limit.')) return;
        await (kind === 'reject' ? api.reject(d.id) : api.disable(d.id));
      }
      setTick((t) => t + 1);
      await reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setMsg({ kind: 'err', text: `Cannot approve: ${e.message}. The device quota is full.` });
      else setMsg({ kind: 'err', text: errMsg(e) });
      await reload();
    } finally { setBusy(false); }
  }

  async function assign(d: Device) {
    const cur = d.user_email || d.claim_email || '';
    const input = prompt(`Owner email for ${d.name || d.udid} (empty to unassign).\n`
      + 'If nobody with that email has logged in yet, the device is linked at their first login.', cur);
    if (input === null) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.assignDevice(d.id, input.trim() || null);
      setMsg({ kind: 'ok', text: r.user_email ? `Linked ${d.name || d.udid} to ${r.user_email}.`
        : r.claim_email ? `${d.name || d.udid} will be linked when ${r.claim_email} logs in.`
          : `${d.name || d.udid} is now unassigned.` });
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); }
  }

  async function resign() {
    if (!confirm('Re-sign ALL published apps with the current provisioning profile? Only do this after replacing the profile file on the server.')) return;
    setMsg(null);
    try {
      const r = await api.resignAll();
      setMsg({ kind: 'ok', text: `Re-sign job #${r.job_id} queued.` });
      setTick((t) => t + 1);
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); }
  }

  return (
    <>
      <h1>Devices</h1>
      {error && <div className="banner err">{error}</div>}
      {quota && (
        <div className="card">
          <div className="row"><strong>Device quota</strong><span className="grow" /><span>{quota.counted} / {quota.limit}</span></div>
          <div className="bar"><div className={`fill ${quota.blocked ? 'red' : quota.warning ? 'yellow' : ''}`} style={{ width: `${Math.min(100, (quota.counted / Math.max(1, quota.limit)) * 100)}%` }} /></div>
          {quota.warning && !quota.blocked && <div className="banner warn">Approaching the limit (warning at {quota.warn_at}).</div>}
          {quota.blocked && <div className="banner err">Device limit reached — approving more devices is blocked.</div>}
          <p className="muted small">Approved and disabled devices both count toward Apple's 100-device annual limit.</p>
        </div>
      )}
      {msg && <div className={`banner ${msg.kind}`}>{msg.text}</div>}
      {next !== undefined && !auto && (
        <div className="banner warn">
          <strong>Next:</strong> download the export, import it in Apple Developer Portal, regenerate the Ad Hoc profile,
          replace the profile file on the server, then click <em>Re-sign all apps</em>.
          {next ? ` (Job #${next} was started automatically but is only useful once the profile is replaced.)` : ''}
        </div>
      )}
      <ApplePanel status={apple} onJob={(text) => { setMsg({ kind: 'ok', text }); setTick((t) => t + 1); }} />
      <ImportDevices appleEnabled={!!apple?.enabled} onDone={(text) => { setMsg({ kind: 'ok', text }); setTick((t) => t + 1); reload(); }} />
      <div className="row wrap">
        <a className="btn" href="/api/admin/devices/export.txt" download>Download Apple import file</a>
        <button className="btn" onClick={resign}>Re-sign all apps</button>
      </div>

      <div className="devices">
        {data?.devices.map((d) => (
          <div className="card device" key={d.id}>
            <div className="row">
              <span className="mono grow">{d.udid}</span>
              <Badge status={d.status} />
            </div>
            <div className="small">
              {d.user_email
                ? d.user_email
                : d.claim_email
                  ? <span className="warn-text">Unassigned · will link to {d.claim_email} at login</span>
                  : <span className="warn-text">Unassigned</span>}
            </div>
            <div className="small muted">{d.name || 'Unnamed'} · {d.model || '?'} · iOS {d.os_version || '?'} · {fmtDate(d.created_at)}</div>
            <div className="row wrap">
              {(d.status === 'pending' || d.status === 'rejected' || d.status === 'disabled') && (
                <button className="btn primary" disabled={busy || !!quota?.blocked} onClick={() => act('approve', d)}>Approve</button>
              )}
              {d.status === 'pending' && <button className="btn" disabled={busy} onClick={() => act('reject', d)}>Reject</button>}
              <button className="btn" disabled={busy} onClick={() => assign(d)}>Assign</button>
              {d.status === 'approved' && <button className="btn danger" disabled={busy} onClick={() => act('disable', d)}>Disable</button>}
            </div>
          </div>
        ))}
        {data && data.devices.length === 0 && <p className="muted">No devices yet.</p>}
      </div>
      <JobsPanel refreshKey={tick} />
    </>
  );
}
