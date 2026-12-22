import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { errMsg, installState, useLoad } from '../util';
import { DeviceNotice } from './Apps';
import { AppIcon, Icon, Stars } from '../admin/ui';
import { categoryLabel } from '../catalog';
import { ReportProblem, Reviews } from './Feedback';
import { fmtSize, shortDate } from '../admin/model';
import { devicesHere, readInstalled, readThisDevice, rememberInstall, rememberThisDevice, resignedSince } from './installMemory';

export function browserIssue(ua: string): 'non-ios' | 'not-safari' | null {
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && 'ontouchend' in document);
  if (!ios) return 'non-ios';
  if (/FBAN|FBAV|Instagram|Line\/|GSA|CriOS|FxiOS|EdgiOS/.test(ua)) return 'not-safari';
  return null;
}

/** The store's own iPhone/iPad app (ios/). */
const COMPANION_APP = 'app.ipa-store.client';

export default function Install() {
  const { appId = '' } = useParams();
  const { data: app, error, reload } = useLoad(() => api.app(appId), appId);
  const { data: devices } = useLoad(api.myDevices);
  const state = devices ? installState(devices) : null;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const issue = browserIssue(navigator.userAgent);
  const pv = app?.published_version ?? null;
  const resigned = !!app && resignedSince(readInstalled(app.id), pv);

  const candidates = devicesHere(devices ?? [], navigator.userAgent);
  const [picked, setPicked] = useState<number | null>(readThisDevice);
  const device = candidates.length === 1 ? candidates[0] : candidates.find((d) => d.id === picked) ?? null;

  async function install() {
    setBusy(true); setErr(null);
    try {
      const r = await api.installLink(appId, device?.id ?? null);
      if (app && pv) rememberInstall(app.id, pv);
      window.location.href = r.itms_url;
    } catch (e) { setErr(errMsg(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ maxWidth: 760 }}>
      <Link to="/apps" className="btn ghost back"><Icon name="back" />Apps</Link>
      {error && <div className="banner err">{error}</div>}
      {!app && !error && <p className="muted">Loading…</p>}
      {app && (
        <article className="card flush">
          <div className="detail-band">
            <AppIcon id={app.id} name={app.name} url={app.icon_url} size="xl" />
            <div className="grow" style={{ flexBasis: 220 }}>
              <h1>{app.name}</h1>
              <div className="muted">{app.developer}</div>
              {app.rating.count > 0 && (
                <a href="#reviews-h" className="rating-line"><Stars value={app.rating.average} size={14} />
                  <span className="small">{app.rating.average?.toFixed(1)} · {app.rating.count} rating{app.rating.count === 1 ? '' : 's'}</span></a>
              )}
              <div className="chips">
                {app.category && <span className="chip">{categoryLabel(app.category)}</span>}
                {app.published_version && <span className="chip"><Icon name="tag" size={13} />{app.published_version.version}</span>}
                {app.published_version?.size ? <span className="chip"><Icon name="box" size={13} />{fmtSize(app.published_version.size)}</span> : null}
                {pv?.signed_at && <span className="chip" title="When this build was last signed for the registered devices">Signed {shortDate(pv.signed_at)}</span>}
              </div>
            </div>
          </div>
          <div className="detail-body">
            {issue === 'not-safari' && <div className="banner warn"><strong>Open this page in Safari.</strong> Installing only works from Safari, not from in-app browsers or other browsers.</div>}
            {issue === 'non-ios' && <div className="banner warn">Installation only works on a registered iPhone or iPad. You can still browse here, but the install will not work on this device.</div>}
            {app.replaces_app && (
              <div className="banner warn">
                <strong>Delete the App Store version of {app.replaces_app} first.</strong> This build uses the same identifier, so iOS treats it
                as an update to the official app and the install stays on “Waiting…” forever, holding up other installs too.
                Go to Settings → General → iPhone Storage → {app.replaces_app} → <em>Delete App</em> (not <em>Offload App</em>), then install.
              </div>
            )}
            {resigned && (
              <div className="banner warn">
                <strong>Delete the app first, then install again.</strong> {app.name} was re-signed on {shortDate(pv?.signed_at)}, after you
                installed it on this device. Installing over the old copy keeps the old one, which may not open.
              </div>
            )}
            {err && <div className="banner err">{err}</div>}
            {state === 'approved' && issue === null && candidates.length > 1 && (
              <label className="field">Which device is this?
                <select value={device?.id ?? ''} onChange={(e) => { const id = Number(e.target.value) || null; setPicked(id); rememberThisDevice(id); }}>
                  <option value="">Choose, so updates are tracked for the right one</option>
                  {candidates.map((d) => <option key={d.id} value={d.id}>{d.name || 'Unnamed device'} (…{d.udid.slice(-4)})</option>)}
                </select>
              </label>
            )}
            {state === 'approved'
              ? <button className="btn primary block pill" disabled={busy} onClick={install}>{busy ? 'Preparing…' : `Install ${app.name}`}</button>
              : state && <DeviceNotice state={state} />}
            {app.bundle_id === COMPANION_APP && issue !== 'non-ios' && (
              <p className="small" style={{ margin: 0 }}>
                Installed it? <a href={`ipa-store://connect?url=${encodeURIComponent(window.location.origin)}`}>Open the app with this store’s address filled in</a>.
              </p>
            )}
            {app.published_version?.notes && (
              <section><h2>What’s new</h2><p className="pre-line">{app.published_version.notes}</p></section>
            )}
            {app.description && <section><h2>Description</h2><p className="muted">{app.description}</p></section>}
            <p className="small muted" style={{ margin: 0 }}>
              Your device must be <Link to="/register">registered</Link> and approved by an admin. After a device is approved, the admin has to add it
              in the Apple Developer Portal and re-sign the apps; installs only work once that is done. If iOS says the app cannot be installed,
              ask the admin whether re-signing is finished.
            </p>
            <p className="small muted" style={{ margin: 0 }}>
              <strong>Already have it?</strong> If the app was re-signed (the “Signed” date is newer than your copy), delete it from your device
              and install again. If an install is stuck on “Waiting…”, touch and hold the icon, tap <em>Cancel Download</em>, and restart the device
              before installing anything else.
            </p>
            <Reviews app={app} onChange={reload} />
            <ReportProblem app={app} />
          </div>
        </article>
      )}
    </div>
  );
}
