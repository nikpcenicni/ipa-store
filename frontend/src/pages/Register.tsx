import { useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { Badge, fmtDate, useLoad } from '../util';

export default function Register() {
  const [sp] = useSearchParams();
  const { data: devices, error } = useLoad(api.myDevices);
  return (
    <>
      <h1>Register your device</h1>
      {sp.get('status') === 'pending' && <div className="banner ok">Device submitted, awaiting admin approval.</div>}
      <div className="card">
        <p><strong>This must be done in Safari on the iPhone/iPad you want to install apps on.</strong></p>
        <ol>
          <li>On the device, in Safari, tap the button below to download the registration profile.</li>
          <li>Open <em>Settings</em> and tap <em>Profile Downloaded</em> near the top.</li>
          <li>Tap <em>Install</em> and confirm. The profile only reports the device's UDID; iOS may show it as “not signed” — that is expected.</li>
          <li>You are sent back to this page and the device appears below as <em>pending</em>.</li>
        </ol>
        <a className="btn primary block" href="/register/profile">Register this device</a>
        <p className="muted small">
          Once an admin approves the device, they must still add it in the Apple Developer Portal and re-sign the apps before installs work.
          You can review or remove profiles any time in Settings → General → VPN &amp; Device Management.
        </p>
      </div>
      <h2>Your devices</h2>
      {error && <div className="banner err">{error}</div>}
      {devices && devices.length === 0 && <p className="muted">No devices registered yet.</p>}
      {devices?.map((d) => (
        <div className="card row" key={d.id}>
          <div className="grow">
            <div>{d.name || 'Unnamed device'} <span className="muted small">{d.model}</span></div>
            <div className="mono small muted">{d.udid}</div>
            <div className="small muted">iOS {d.os_version || '?'} · registered {fmtDate(d.created_at)}</div>
          </div>
          <Badge status={d.status} />
        </div>
      ))}
    </>
  );
}
