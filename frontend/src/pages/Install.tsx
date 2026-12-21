import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { errMsg, useLoad } from '../util';

export function browserIssue(ua: string): 'non-ios' | 'not-safari' | null {
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && 'ontouchend' in document);
  if (!ios) return 'non-ios';
  if (/FBAN|FBAV|Instagram|Line\/|GSA|CriOS|FxiOS|EdgiOS/.test(ua)) return 'not-safari';
  return null;
}

export default function Install() {
  const { appId = '' } = useParams();
  const { data: app, error } = useLoad(() => api.app(appId));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const issue = browserIssue(navigator.userAgent);

  async function install() {
    setBusy(true); setErr(null);
    try {
      const r = await api.installLink(appId);
      window.location.href = r.itms_url;
    } catch (e) { setErr(errMsg(e)); }
    finally { setBusy(false); }
  }

  return (
    <>
      <p><Link to="/apps">← Apps</Link></p>
      {error && <div className="banner err">{error}</div>}
      {app && (
        <div className="card">
          <div className="app">
            {app.icon_url ? <img src={app.icon_url} alt="" className="icon big" /> : <div className="icon big ph">{app.name.slice(0, 1)}</div>}
            <div className="grow">
              <h1>{app.name}</h1>
              <div className="muted small">{app.published_version ? `Version ${app.published_version.version}` : ''}{app.developer ? ` · ${app.developer}` : ''}</div>
            </div>
          </div>
          {app.description && <p>{app.description}</p>}
          {issue === 'not-safari' && <div className="banner warn"><strong>Open this page in Safari.</strong> Installing only works from Safari, not from in-app browsers or other browsers.</div>}
          {issue === 'non-ios' && <div className="banner warn">Installation only works on a registered iPhone or iPad. You can still browse here, but the install will not work on this device.</div>}
          {err && <div className="banner err">{err}</div>}
          <button className="btn primary block" disabled={busy} onClick={install}>{busy ? 'Preparing…' : `Install ${app.name}`}</button>
          <p className="muted small">
            Your device must be <Link to="/register">registered</Link> and approved by an admin. After a device is approved, the admin has to add it
            in the Apple Developer Portal and re-sign the apps — installs only work once that is done. If iOS says the app cannot be installed,
            ask the admin whether re-signing is finished.
          </p>
        </div>
      )}
    </>
  );
}
