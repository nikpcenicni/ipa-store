import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, Device } from '../api';
import { askDeviceName, Badge, errMsg, fmtDate, osLabel, useLoad } from '../util';
import { Icon, PageHead } from '../admin/ui';
import { useThisDevice } from './thisDevice';
import { ThisDeviceLine } from './DeviceLine';

export default function Register() {
  const [sp] = useSearchParams();
  const { data: devices, error, reload } = useLoad(api.myDevices);
  const here = useThisDevice(devices);
  const [busy, setBusy] = useState(false);
  const [renameErr, setRenameErr] = useState<string | null>(null);

  async function rename(d: Device) {
    const name = askDeviceName(d.name);
    if (name === null) return;
    setBusy(true); setRenameErr(null);
    try { await api.renameMyDevice(d.id, name); await reload(); }
    catch (e) { setRenameErr(errMsg(e)); } finally { setBusy(false); }
  }
  return (
    <div className="stack" style={{ maxWidth: 760 }}>
      <PageHead title="My devices" sub="Register the iPhone or iPad you want to install apps on." />
      <StatusBanner status={sp.get('status')} />
      <section className="card">
        <h2>Register this device</h2>
        <p style={{ margin: 0 }}><strong>Do this in Safari on the iPhone or iPad itself.</strong></p>
        <ol className="steps">
          <li>Tap the button below to download the registration profile.</li>
          <li>Open <em>Settings</em> and tap <em>Profile Downloaded</em> near the top.</li>
          <li>Tap <em>Install</em> and confirm. The profile only reports the device's UDID; iOS may show it as “not signed”, which is expected.</li>
          <li>You are sent back here and the device appears below as <em>pending</em>. If an admin already imported it from the Apple Developer account, it is linked to your account straight away.</li>
        </ol>
        <a className="btn primary block pill" href="/register/profile">Register this device</a>
        <p className="muted small" style={{ margin: 0 }}>
          Once an admin approves the device, they must still add it in the Apple Developer Portal and re-sign the apps before installs work.
          You can review or remove profiles any time in Settings → General → VPN &amp; Device Management.
        </p>
      </section>
      <div className="section-head"><h2>Your devices</h2>{devices && <span className="tag">{devices.length}</span>}</div>
      {devices && <ThisDeviceLine device={here.device} candidates={here.candidates} all={devices} onChange={here.learn} />}
      {error && <div className="banner err">{error}</div>}
      {renameErr && <div className="banner err">{renameErr}</div>}
      {devices && devices.length === 0 && <p className="muted" style={{ margin: 0 }}>No devices registered yet.</p>}
      {devices && devices.length > 0 && (
        <div className="card flush list">
          {devices.map((d) => (
            <div className="item" key={d.id}>
              <span className="src-icon" aria-hidden="true"><Icon name="phone" size={20} /></span>
              <div className="dev-main">
                <div><strong>{d.name || 'Unnamed device'}</strong> <span className="muted small">{d.model}</span>
                  {here.device?.id === d.id && <> <span className="new-tag">This device</span></>}</div>
                <div className="mono muted">{d.udid}</div>
                <div className="xs muted" title={d.os_version ? `Build ${d.os_version}` : undefined}>
                  {osLabel(d) || 'iOS version unknown'} · registered {fmtDate(d.created_at)}
                </div>
              </div>
              <Badge status={d.status} />
              <button type="button" className="btn sm" disabled={busy} onClick={() => rename(d)}>Rename</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const BANNERS: Record<string, [string, string]> = {
  pending: ['ok', 'Device submitted, awaiting admin approval.'],
  linked: ['ok', 'This device was already registered with Apple and is now linked to your account.'],
  'already-linked': ['ok', 'This device is already linked to your account. Nothing changed.'],
  'owned-by-other': ['warn', 'This device belongs to another account, so it was not linked to yours. An admin has been told and can reassign it.'],
};

export function StatusBanner({ status }: { status: string | null }) {
  const b = status ? BANNERS[status] : undefined;
  return b ? (
    <div className={`banner ${b[0]}`}>
      {b[1]}
      <div className="xs">The registration profile has done its job. You can remove it in Settings → General → VPN &amp; Device Management.</div>
    </div>
  ) : null;
}
