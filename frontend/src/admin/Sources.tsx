import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AdminApp, api, Category, Source, SourcePatch, Version } from '../api';
import { CATEGORY_LABELS, CATEGORY_ORDER, categoryLabel } from '../catalog';
import { useAdminCounts } from '../Shell';
import { Badge, errMsg, fmtDate, isForbidden, NotAuthorized, useLoad } from '../util';
import AddSourceDialog from './AddSource';
import {
  appsIn, bundleIdError, fmtSize, latestAction, LatestAction, needsAction, newestFirst, shortDate, SortKey, sortApps, SourceEntry,
  sourceEntries, staleSigned, updateFeed,
} from './model';
import LinkGithubDialog from './LinkGithub';
import { AppIcon, GithubMark, Icon, PageHead, SearchBox } from './ui';

type Msg = { kind: 'ok' | 'err'; text: string } | null;

/** Sources and apps; polls while a version is downloading or signing. */
function useCatalog() {
  const [sources, setSources] = useState<Source[] | null>(null);
  const [apps, setApps] = useState<AdminApp[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const { refresh } = useAdminCounts();
  const timer = useRef<number | undefined>(undefined);
  const load = useCallback(async () => {
    window.clearTimeout(timer.current);
    try {
      const [s, a] = await Promise.all([api.sources(), api.adminApps()]);
      setSources(s); setApps(a); setError(null);
      if (a.some((x) => x.versions.some((v) => v.status === 'downloading' || v.status === 'signing'))) {
        timer.current = window.setTimeout(load, 2500);
      } else refresh();
    } catch (e) { if (isForbidden(e)) setForbidden(true); else setError(errMsg(e)); }
  }, [refresh]);
  useEffect(() => { load(); return () => window.clearTimeout(timer.current); }, [load]);
  return { sources, apps, error, forbidden, reload: load };
}

function useActions(reload: () => Promise<void>, setMsg: (m: Msg) => void) {
  const [busy, setBusy] = useState(false);
  const run = async (a: LatestAction) => {
    if (!a.version) return;
    setBusy(true); setMsg(null);
    try {
      if (a.kind === 'sign' || a.kind === 'retry') {
        const r = await api.signVersion(a.version.id);
        setMsg({ kind: 'ok', text: `Sign job #${r.job_id} queued for ${a.version.version}.` });
      } else if (a.kind === 'publish') {
        await api.publishVersion(a.version.id);
        setMsg({ kind: 'ok', text: `Published ${a.version.version}.` });
      }
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); await reload(); }
  };
  return { busy, run };
}

async function copy(text: string, setMsg: (m: Msg) => void) {
  try { await navigator.clipboard.writeText(text); setMsg({ kind: 'ok', text: 'Copied to the clipboard.' }); }
  catch { setMsg({ kind: 'err', text: `Could not copy. The URL is: ${text}` }); }
}

const KIND: Record<SourceEntry['kind'], string> = { altstore: 'AltStore', github: 'GitHub releases', upload: 'Uploads' };

function SourceIcon({ e }: { e: SourceEntry }) {
  return (
    <span className="src-icon" aria-hidden="true">
      {e.kind === 'github' ? <GithubMark /> : e.kind === 'upload' ? <Icon name="upload" size={20} /> : e.name.slice(0, 1).toUpperCase()}
    </span>
  );
}

function syncLine(s: Source | null) {
  if (!s) return '';
  const st = s.last_status?.startsWith('error') ? s.last_status : s.last_status === 'not_modified' ? 'not modified' : s.last_status ? 'synced' : 'never synced';
  return s.last_synced_at ? `${st} · ${fmtDate(s.last_synced_at)}` : st;
}

function Pill({ a, busy, onRun }: { a: LatestAction; busy: boolean; onRun: () => void }) {
  const live = a.kind === 'sign' || a.kind === 'retry' || a.kind === 'publish';
  return (
    <button type="button" className={`pill ${live ? 'go' : a.kind === 'busy' ? 'busy' : ''}`} disabled={!live || busy}
      aria-label={a.label} onClick={onRun}>{a.pill}</button>
  );
}

function Back({ to, label }: { to: string; label: string }) {
  return <Link to={to} className="btn ghost back"><Icon name="back" />{label}</Link>;
}

// ---------------------------------------------------------------- list

export function SourcesList() {
  const { sources, apps, error, forbidden, reload } = useCatalog();
  const [q, setQ] = useState('');
  const [msg, setMsg] = useState<Msg>(null);
  const [adding, setAdding] = useState(false);
  const [uploading, setUploading] = useState(false);
  const nav = useNavigate();
  if (forbidden) return <NotAuthorized />;
  const entries = sources && apps ? sourceEntries(sources, apps) : [];
  const shown = entries.filter((e) => !q.trim() || e.name.toLowerCase().includes(q.trim().toLowerCase()));
  const pending = (key: string) => appsIn(key, apps ?? [], sources ?? []).filter((a) => needsAction(latestAction(a.versions))).length;

  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    setUploading(true); setMsg(null);
    try {
      const v = await api.upload(f);
      setMsg({ kind: 'ok', text: `Uploaded ${v.app_name || 'the app'} ${v.version}. Open the app to sign it.` });
    } catch (err) { setMsg({ kind: 'err', text: errMsg(err) }); } finally { setUploading(false); reload(); }
  }

  async function resign() {
    if (!confirm('Re-sign ALL published apps with the current provisioning profile? Only do this after replacing the profile file on the server.')) return;
    setMsg(null);
    try {
      const r = await api.resignAll();
      setMsg({ kind: 'ok', text: `Re-sign job #${r.job_id} queued. Follow it under Jobs.` });
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { reload(); }
  }

  async function remove(s: Source) {
    if (!confirm(`Delete the source "${s.name}"? Its versions stay, listed under Manual uploads.`)) return;
    try { await api.deleteSource(s.id); setMsg({ kind: 'ok', text: `Deleted ${s.name}.` }); }
    catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { reload(); }
  }

  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <PageHead title="Sources" sub="AltStore sources, GitHub releases and uploads. Open one to see its apps, then an app to see every version." />
      <div className="row wrap">
        <SearchBox value={q} onChange={setQ} label="Search sources" />
        <button type="button" className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} />Add source</button>
        <label className="btn">
          {uploading ? 'Uploading…' : 'Upload .ipa'}
          <input type="file" accept=".ipa" hidden disabled={uploading} onChange={upload} />
        </label>
        <button type="button" className="btn" onClick={resign} title="Sign every published app again with the current profile, e.g. after replacing it">
          <Icon name="sync" size={16} />Re-sign all apps
        </button>
      </div>
      {error && <div className="banner err">{error}</div>}
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
      {!sources && !error && <p className="muted">Loading…</p>}
      {apps && apps.length > 0 && (
        <div className="card flush"><Link to="/admin/sources/all" className="row-link">
          <span className="src-icon" aria-hidden="true"><Icon name="list" size={22} /></span>
          <span className="grow"><span className="t">All sources</span>
            <span className="s">See every app from your {entries.length} source{entries.length === 1 ? '' : 's'} · {apps.length} app{apps.length === 1 ? '' : 's'}</span></span>
          <span className="chev"><Icon name="chevron" size={16} /></span>
        </Link></div>
      )}
      {sources && (
        <>
          <div className="section-head"><h2>Sources</h2><span className="tag">{entries.length}</span></div>
          <div className="card flush list">
            {shown.map((e) => {
              const n = pending(e.key);
              return (
                <div className="item split-row" key={e.key}>
                  <Link to={`/admin/sources/${e.key}`} className="row-link">
                    <SourceIcon e={e} />
                    <span className="grow"><span className="t">{e.name}</span><span className="s">{e.url}</span></span>
                    <span className="tag">{KIND[e.kind]}</span>
                    {n > 0 && <span className="badge b-new">{n} to do</span>}
                    <span className="chev"><Icon name="chevron" size={16} /></span>
                  </Link>
                  {e.source && <>
                    <button type="button" className="btn icon" aria-label={`Copy URL of ${e.name}`} onClick={() => copy(e.url, setMsg)}><Icon name="copy" size={16} /></button>
                    <button type="button" className="btn icon danger" aria-label={`Delete ${e.name}`} onClick={() => remove(e.source!)}><Icon name="trash" size={16} /></button>
                  </>}
                </div>
              );
            })}
            {entries.length === 0 && (
              <div className="item center stack tight">
                <strong>No sources yet</strong>
                <span className="muted">Add an AltStore source or a GitHub repository, or upload an .ipa.</span>
              </div>
            )}
            {entries.length > 0 && shown.length === 0 && <div className="item muted">No sources match.</div>}
          </div>
        </>
      )}
      <p className="xs muted">Only add sources and upload apps you hold the redistribution rights for (docs/ip-responsibility.md).</p>
      {adding && <AddSourceDialog onClose={() => setAdding(false)} onAdded={(s, synced) => {
        setAdding(false);
        setMsg({ kind: 'ok', text: `Added ${s.name}.${synced}` });
        reload();
        nav(`/admin/sources/${s.id}`);
      }} />}
    </div>
  );
}

// ---------------------------------------------------------------- one source

export function SourceApps() {
  const { sourceKey = 'all' } = useParams();
  const { sources, apps, error, forbidden, reload } = useCatalog();
  const [q, setQ] = useState('');
  const [sort, setSort] = useState<SortKey>('default');
  const [asc, setAsc] = useState(true);
  const [msg, setMsg] = useState<Msg>(null);
  const [syncing, setSyncing] = useState(false);
  const { busy, run } = useActions(reload, setMsg);
  const nav = useNavigate();
  if (forbidden) return <NotAuthorized />;
  if (!sources || !apps) return <>{error ? <div className="banner err">{error}</div> : <p className="muted">Loading…</p>}</>;
  const entry = sourceKey === 'all' ? null : sourceEntries(sources, apps).find((e) => e.key === sourceKey);
  if (sourceKey !== 'all' && !entry) return <><Back to="/admin/sources" label="Sources" /><div className="banner err">Source not found.</div></>;
  const srcName = (id: number | null) => (id === null ? 'Manual uploads' : sources.find((s) => s.id === id)?.name ?? '?');
  const needle = q.trim().toLowerCase();
  const list = sortApps(appsIn(sourceKey, apps, sources).filter((a) => !needle || `${a.name} ${a.bundle_id} ${a.description ?? ''}`.toLowerCase().includes(needle)), sort, asc);
  const s = entry?.source ?? null;

  async function sync() {
    if (!s) return;
    setSyncing(true); setMsg(null);
    try {
      const r = await api.syncSource(s.id);
      const auto = r.auto_sign_jobs?.length ? ` ${r.auto_sign_jobs.length} queued for automatic signing.` : '';
      setMsg({ kind: 'ok', text: (r.not_modified ? 'Not modified since the last sync.' : `${r.new_versions} new version${r.new_versions === 1 ? '' : 's'}.`) + auto });
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setSyncing(false); reload(); }
  }
  async function remove() {
    if (!s || !confirm(`Delete the source "${s.name}"? Its versions stay, listed under Manual uploads.`)) return;
    try { await api.deleteSource(s.id); nav('/admin/sources'); } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); }
  }
  const pick = (k: SortKey) => { if (k === sort) setAsc(!asc); else { setSort(k); setAsc(k !== 'date'); } };

  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <Back to="/admin/sources" label="Sources" />
      <PageHead title={entry ? entry.name : 'All sources'}
        sub={entry ? <span className="wrap-any">{entry.url}{s ? ` · ${syncLine(s)}` : ''}</span> : `${apps.length} apps from ${sourceEntries(sources, apps).length} sources`}>
        {s && (
          <div className="row wrap">
            <button type="button" className="btn sm" disabled={syncing} onClick={sync}>{syncing ? 'Syncing…' : s.kind === 'github' ? 'Check for releases' : 'Sync now'}</button>
            <button type="button" className="btn sm" onClick={() => copy(s.url, setMsg)}>Copy URL</button>
            {s.kind === 'github' && <a className="btn sm" href={s.url} target="_blank" rel="noreferrer noopener">Open on GitHub</a>}
            <button type="button" className="btn sm danger" onClick={remove}>Delete</button>
          </div>
        )}
      </PageHead>
      {s?.kind === 'github' && <p className="small muted" style={{ margin: 0 }}>Assets matching <code>{s.asset_pattern}</code>{s.include_prereleases ? ', pre-releases included' : ''}.</p>}
      {s?.last_status?.startsWith('error') && <div className="banner err">{s.last_status}</div>}
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
      {s && <Automation s={s} reload={reload} setMsg={setMsg} />}
      <div className="row wrap">
        <SearchBox value={q} onChange={setQ} label="Search apps" />
        <div className="seg" role="group" aria-label="Sort apps">
          {(['default', 'name', 'date'] as SortKey[]).map((k) => (
            <button key={k} type="button" aria-pressed={sort === k} onClick={() => pick(k)}>
              {k[0].toUpperCase() + k.slice(1)}{sort === k ? (asc ? ' ↑' : ' ↓') : ''}
            </button>
          ))}
        </div>
      </div>
      <div className="card flush list">
        {list.map((a) => {
          const act = latestAction(a.versions);
          const vs = newestFirst(a.versions);
          const live = vs.find((v) => v.status === 'published');
          const firstSrc = sourceKey === 'all' ? a.source_ids[0] ?? null : entry?.source?.id ?? null;
          return (
            <div className="item split-row" key={a.id}>
              <Link to={`/admin/sources/${sourceKey}/apps/${a.id}`} className="row-link">
                <span className="icon-wrap">
                  <AppIcon id={a.id} name={a.name} url={a.icon_url} />
                  <span className="src-badge" aria-hidden="true">{srcName(firstSrc).slice(0, 1).toUpperCase()}</span>
                </span>
                <span className="grow">
                  <span className="t">{a.name}</span>
                  <span className="s">{vs[0]?.version ?? '—'}{a.description ? ` • ${a.description}` : ''}</span>
                  <span className="s xs">{vs.length} version{vs.length === 1 ? '' : 's'} · {live ? `live ${live.version}` : 'not published'}{a.installs.devices ? ` · on ${a.installs.devices} device${a.installs.devices === 1 ? '' : 's'}` : ''}
                    {sourceKey === 'all' ? ` · ${a.source_ids.map(srcName).join(', ')}` : ''}</span>
                </span>
              </Link>
              <Pill a={act} busy={busy} onRun={() => run(act)} />
            </div>
          );
        })}
        {list.length === 0 && <div className="item muted">{needle ? 'No apps match.' : 'No apps here yet. Sync the source to fetch them.'}</div>}
      </div>
    </div>
  );
}

function autoSyncLine(s: Source) {
  if (!s.next_auto_sync_at) return 'Automatic sync is off (SOURCE_SYNC_HOURS=0): new versions are only found with Sync now.';
  return `Synced automatically${s.last_auto_sync_at ? `, last ${fmtDate(s.last_auto_sync_at)}` : ''}; next round ${fmtDate(s.next_auto_sync_at)}.`;
}

/** Per-source auto sign / auto publish (docs/api-contract.md › Automatic sign and publish). */
function Automation({ s, reload, setMsg }: { s: Source; reload: () => Promise<void>; setMsg: (m: Msg) => void }) {
  const [busy, setBusy] = useState(false);
  async function save(body: SourcePatch) {
    setBusy(true); setMsg(null);
    try {
      const r = await api.updateSource(s.id, body);
      setMsg({ kind: 'ok', text: r.auto_publish ? 'New versions are signed and published automatically.'
        : r.auto_sign ? 'New versions are signed automatically; publish them yourself.' : 'Automatic signing is off.' });
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); }
  }
  return (
    <section className="card stack tight" aria-labelledby={`auto-${s.id}`}>
      <h2 id={`auto-${s.id}`} style={{ margin: 0 }}>Automation</h2>
      <label className="check"><input type="checkbox" checked={s.auto_sign} disabled={busy}
        onChange={(e) => save({ auto_sign: e.target.checked })} />Sign new versions automatically</label>
      <label className="check"><input type="checkbox" checked={s.auto_publish} disabled={busy || !s.auto_sign}
        onChange={(e) => save({ auto_publish: e.target.checked })} />Publish them once signed</label>
      <p className="xs muted" style={{ margin: 0 }}>
        After each sync, the newest new version of each app from this source is signed. With publishing on it then goes
        live for every user, replacing the published version, exactly like Publish. Older versions that appear later are
        left alone. Only publish automatically from sources you trust. {autoSyncLine(s)}
      </p>
    </section>
  );
}

// ---------------------------------------------------------------- one app

function useApp() {
  const { sourceKey = 'all', appId = '' } = useParams();
  const cat = useCatalog();
  const app = cat.apps?.find((a) => String(a.id) === appId) ?? null;
  const entry = cat.sources && cat.apps && sourceKey !== 'all' ? sourceEntries(cat.sources, cat.apps).find((e) => e.key === sourceKey) : null;
  return { ...cat, app, sourceKey, backLabel: sourceKey === 'all' ? 'All sources' : entry?.name ?? 'Source' };
}

function ActionButton({ a, busy, onRun, small }: { a: LatestAction; busy: boolean; onRun: () => void; small?: boolean }) {
  const go = a.kind === 'sign' || a.kind === 'retry' || a.kind === 'publish';
  return <button type="button" className={`btn pill ${small ? 'sm' : ''} ${go ? 'primary' : ''}`} disabled={!go || busy} onClick={onRun}>{a.label}</button>;
}

export function AppDetail() {
  const { app, sources, apps, error, forbidden, reload, sourceKey, backLabel } = useApp();
  const [msg, setMsg] = useState<Msg>(null);
  const { busy, run } = useActions(reload, setMsg);
  if (forbidden) return <NotAuthorized />;
  if (!apps) return <>{error ? <div className="banner err">{error}</div> : <p className="muted">Loading…</p>}</>;
  if (!app) return <><Back to={`/admin/sources/${sourceKey}`} label={backLabel} /><div className="banner err">App not found.</div></>;
  const vs = newestFirst(app.versions);
  const latest = vs[0];
  const live = vs.find((v) => v.status === 'published');
  const act = latestAction(app.versions);
  const srcNames = app.source_ids.map((id) => (id === null ? 'Manual uploads' : sources?.find((s) => s.id === id)?.name ?? '?'));
  const info: [string, string][] = [
    ['Source', srcNames.join(', ')], ['Developer', app.developer || '—'], ['Size', fmtSize(latest?.size)],
    ['Newest version', latest ? `${latest.version}${latest.build_version ? ` (${latest.build_version})` : ''}` : '—'],
    ['Live for users', live ? live.version : 'Not published'], ['Updated', shortDate(latest?.released_at || latest?.created_at)],
    ['On devices', app.installs.devices === 0 ? 'None yet' : `${app.installs.devices}${app.installs.synced ? ` (${app.installs.synced} confirmed by app sync)` : ''}`],
    ['Identifier', app.bundle_id.startsWith('github:') ? 'Read from the IPA when it is first signed' : app.bundle_id],
    ...(app.signing_bundle_id ? [['Signed as', app.signing_bundle_id] as [string, string]] : []),
  ];
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <Back to={`/admin/sources/${sourceKey}`} label={backLabel} />
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
      <article className="card flush">
        <div className="detail-band">
          <AppIcon id={app.id} name={app.name} url={app.icon_url} size="xl" />
          <div className="grow" style={{ flexBasis: 240 }}>
            <h1>{app.name}</h1>
            {app.description && <div className="muted">{app.description}</div>}
            <div className="chips">
              {latest && <span className="chip"><Icon name="tag" size={13} />{latest.version}</span>}
              <span className="chip"><Icon name="box" size={13} />{fmtSize(latest?.size)}</span>
              {latest && <Badge status={latest.status} />}
            </div>
          </div>
          <div className="stack tight" style={{ alignItems: 'flex-end' }}>
            <ActionButton a={act} busy={busy} onRun={() => run(act)} />
            <span className="xs muted" style={{ maxWidth: 260, textAlign: 'right' }}>{act.hint}</span>
          </div>
        </div>
        <div className="detail-body">
          {latest?.error && <div className="banner err">{latest.error}</div>}
          <section>
            <div className="row"><h2 className="grow">What’s new</h2>
              <Link className="btn ghost" to={`/admin/sources/${sourceKey}/apps/${app.id}/history`}>Version history · {vs.length} ›</Link></div>
            {latest && <div className="row small muted"><span className="grow">Version {latest.version}</span><span>{shortDate(latest.released_at || latest.created_at)}</span></div>}
            <p className="pre-line">{latest?.notes || 'No release notes.'}</p>
          </section>
          {app.description && <section><h2>Description</h2><p className="muted">{app.description}</p></section>}
          <section>
            <h2 style={{ marginBottom: 8 }}>Information</h2>
            <dl className="info">{info.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          </section>
          {app.installs.devices > 0 && <InstalledOnList app={app} live={live} />}
          {sources && <UpdatesFrom app={app} sources={sources} reload={reload} setMsg={setMsg} />}
          <CategoryField app={app} reload={reload} setMsg={setMsg} />
          <ReplacesApp app={app} reload={reload} setMsg={setMsg} />
          <SigningBundleId app={app} reload={reload} setMsg={setMsg} />
        </div>
      </article>
    </div>
  );
}

/** The devices app sync has read the app from. Devices without it only count: what the store delivered may be gone. */
function InstalledOnList({ app, live }: { app: AdminApp; live: Version | undefined }) {
  const { data, error } = useLoad(() => api.appInstalls(app.id), `${app.id}/${live?.id}`);
  const rest = data ? data.devices - data.synced : 0;
  return (
    <section>
      <h2 style={{ marginBottom: 8 }}>Installed on</h2>
      {error && <div className="banner err">{error}</div>}
      {data && data.on.length > 0 && (
        <div className="card flush list">
          {data.on.map((d) => (
            <div className="item" key={d.device_id}>
              <div className="dev-main">
                <div><strong>{d.device_name || 'Unnamed device'}</strong> <span className="muted small">{d.model}</span></div>
                <div className="xs muted">{d.user_name || d.user_email || 'No owner'} · synced {fmtDate(d.last_sync_at)}</div>
              </div>
              <span className="small">{d.version ?? 'Older version'}</span>
              <span className={`badge ${d.is_live ? 'b-approved' : 'b-pending'}`}>{d.is_live ? 'Current' : 'Not current'}</span>
            </div>
          ))}
        </div>
      )}
      {data && rest > 0 && (
        <p className="small muted" style={{ margin: '8px 0 0' }}>
          {data.on.length > 0 ? 'And on ' : 'On '}{rest} device{rest === 1 ? '' : 's'} without app sync, going by what the store delivered.
        </p>
      )}
    </section>
  );
}

/** Where the app's new versions come from; a manually uploaded app can be linked to a GitHub repository. */
function UpdatesFrom({ app, sources, reload, setMsg }: {
  app: AdminApp; sources: Source[]; reload: () => Promise<void>; setMsg: (m: Msg) => void;
}) {
  const [linking, setLinking] = useState(false);
  const feed = updateFeed(app, sources);
  return (
    <section>
      <h2 style={{ marginBottom: 8 }}>Updates</h2>
      {feed.kind === 'github' && (
        <p className="small" style={{ margin: 0 }}>
          New releases of <Link to={`/admin/sources/${feed.source.id}`}><strong>{feed.source.name}</strong></Link> on GitHub become
          versions of this app (assets matching <code>{feed.source.asset_pattern}</code>{feed.source.include_prereleases ? ', pre-releases included' : ''}).
          Deleting that source unlinks it and keeps every version.
        </p>
      )}
      {feed.kind === 'altstore' && (
        <p className="small muted" style={{ margin: 0 }}>Updated by the AltStore source <strong>{feed.source.name}</strong>. An app has one updating source.</p>
      )}
      {feed.kind === 'placeholder' && (
        <p className="small muted" style={{ margin: 0 }}>Fed by its GitHub source; the bundle ID is read from the IPA when it is first signed.</p>
      )}
      {feed.kind === 'none' && <>
        <div className="row wrap">
          <span className="small grow">Uploaded by hand: no source checks for new versions.</span>
          <button type="button" className="btn sm" onClick={() => setLinking(true)}><GithubMark />Link GitHub repo</button>
        </div>
        <p className="xs muted" style={{ margin: '6px 0 0' }}>
          Releases of the repository become new versions of this app. Their IPA must have the bundle ID <code>{app.bundle_id}</code>.
        </p>
      </>}
      {linking && <LinkGithubDialog app={app} onClose={() => setLinking(false)} onLinked={(s, note) => {
        setLinking(false);
        setMsg({ kind: 'ok', text: `Linked ${s.name} to ${app.name}.${note}` });
        reload();
      }} />}
    </section>
  );
}

/** The app's category on the Apps page: the source's, unless an admin picks one. */
function CategoryField({ app, reload, setMsg }: { app: AdminApp; reload: () => Promise<void>; setMsg: (m: Msg) => void }) {
  const [busy, setBusy] = useState(false);
  const value = app.category_override ? app.category ?? '' : '';
  async function change(v: string) {
    setBusy(true); setMsg(null);
    try {
      const r = await api.updateApp(app.id, { category: (v || null) as Category | null });
      setMsg({ kind: 'ok', text: `Category: ${categoryLabel(r.category)}.` });
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); }
  }
  return (
    <section>
      <h2 style={{ marginBottom: 8 }}>Category</h2>
      <label className="field">Shown on the Apps page under
        <select value={value} disabled={busy} onChange={(e) => change(e.target.value)}>
          <option value="">{app.source_category ? `From the source: ${CATEGORY_LABELS[app.source_category]}` : 'None (listed under More apps)'}</option>
          {CATEGORY_ORDER.map((c) => <option key={c} value={c}>{CATEGORY_LABELS[c]}</option>)}
        </select>
      </label>
    </section>
  );
}

/** Apps that keep an App Store bundle ID (tweaked builds) only install once the official app is deleted. */
function ReplacesApp({ app, reload, setMsg }: { app: AdminApp; reload: () => Promise<void>; setMsg: (m: Msg) => void }) {
  const [val, setVal] = useState(app.replaces_app ?? '');
  const [busy, setBusy] = useState(false);
  useEffect(() => { setVal(app.replaces_app ?? ''); }, [app.id, app.replaces_app]);
  const changed = val.trim() !== (app.replaces_app ?? '');
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      await api.updateApp(app.id, { replaces_app: val.trim() || null });
      setMsg({ kind: 'ok', text: val.trim() ? `Users are told to delete ${val.trim()} before installing.` : 'App Store warning removed.' });
      await reload();
    } catch (e2) { setMsg({ kind: 'err', text: errMsg(e2) }); } finally { setBusy(false); }
  }
  return (
    <section>
      <h2 style={{ marginBottom: 8 }}>App Store conflict</h2>
      <form className="row wrap" style={{ alignItems: 'flex-end' }} onSubmit={save}>
        <label className="field grow">Replaces the App Store app
          <input type="text" value={val} maxLength={100} onChange={(e) => setVal(e.target.value)} placeholder="e.g. YouTube — leave blank if it installs side by side" />
        </label>
        <button type="submit" className="btn" disabled={!changed || busy}>{busy ? 'Saving…' : 'Save'}</button>
      </form>
      <p className="xs muted" style={{ margin: '6px 0 0' }}>
        Set this when the build keeps the official app’s bundle ID (<code>{app.bundle_id}</code>). iOS treats it as an update to the
        App Store app and the install hangs, blocking other installs too, until the official app is deleted. The install page then says so.
      </p>
    </section>
  );
}

/** Sign under another bundle ID (zsign -b), so the build installs next to the App Store app instead of replacing it. */
function SigningBundleId({ app, reload, setMsg }: { app: AdminApp; reload: () => Promise<void>; setMsg: (m: Msg) => void }) {
  const [val, setVal] = useState(app.signing_bundle_id ?? '');
  const [busy, setBusy] = useState(false);
  useEffect(() => { setVal(app.signing_bundle_id ?? ''); }, [app.id, app.signing_bundle_id]);
  const invalid = bundleIdError(val);
  const changed = val.trim() !== (app.signing_bundle_id ?? '');
  const stale = staleSigned(app);
  async function save(e: FormEvent) {
    e.preventDefault();
    if (invalid) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.updateApp(app.id, { signing_bundle_id: val.trim() || null });
      setMsg({ kind: 'ok', text: r.signing_bundle_id
        ? `The next sign uses ${r.signing_bundle_id}.${r.resign_needed ? ' Re-sign to apply it.' : ''}`
        : `Bundle ID override removed; the next sign uses ${r.bundle_id}.` });
      await reload();
    } catch (e2) { setMsg({ kind: 'err', text: errMsg(e2) }); } finally { setBusy(false); }
  }
  async function resign() {
    setBusy(true); setMsg(null);
    try {
      const ids: number[] = [];
      for (const v of stale) ids.push((await api.signVersion(v.id)).job_id);
      setMsg({ kind: 'ok', text: `Re-sign queued (job${ids.length > 1 ? 's' : ''} #${ids.join(', #')}).` });
    } catch (e2) { setMsg({ kind: 'err', text: errMsg(e2) }); } finally { setBusy(false); await reload(); }
  }
  return (
    <section>
      <h2 style={{ marginBottom: 8 }}>Bundle ID override</h2>
      <form className="row wrap" style={{ alignItems: 'flex-end' }} onSubmit={save} noValidate>
        <label className="field grow">Sign as
          <input type="text" value={val} maxLength={155} autoCapitalize="none" autoCorrect="off" spellCheck={false}
            inputMode="url" aria-invalid={!!invalid} onChange={(e) => setVal(e.target.value)}
            placeholder={`Blank = sign as ${app.bundle_id}`} />
        </label>
        <button type="submit" className="btn" disabled={!changed || busy || !!invalid}>{busy ? 'Saving…' : 'Save'}</button>
      </form>
      {invalid && <p className="xs err-text" role="alert" style={{ margin: '6px 0 0' }}>{invalid}</p>}
      <div className="banner warn" style={{ marginTop: 8 }}>
        A new bundle ID lets the build install next to the App Store app (no need to delete it, so clear <em>App Store conflict</em> above),
        but iOS treats it as a different app: it does not keep the official app’s data, and anything tied to the original ID
        can break, such as Google sign-in and other login redirects, keychain sharing, push notifications, App Groups,
        associated domains (universal links) and iCloud. App extensions are renamed with it.
      </div>
      {stale.length > 0 && (
        <div className="row wrap" style={{ marginTop: 8, alignItems: 'center' }}>
          <span className="small grow">
            {stale.map((v) => v.version).join(', ')} {stale.length > 1 ? 'are' : 'is'} still signed
            as {stale[0].signed_bundle_id || app.bundle_id}. Changes apply on the next sign (also Re-sign all and device approvals).
          </span>
          <button type="button" className="btn primary" disabled={busy} onClick={resign}>Re-sign now</button>
        </div>
      )}
    </section>
  );
}

export function VersionHistory() {
  const { app, sources, apps, error, forbidden, reload, sourceKey, backLabel } = useApp();
  const [msg, setMsg] = useState<Msg>(null);
  const { busy, run } = useActions(reload, setMsg);
  if (forbidden) return <NotAuthorized />;
  if (!apps) return <>{error ? <div className="banner err">{error}</div> : <p className="muted">Loading…</p>}</>;
  if (!app) return <><Back to={`/admin/sources/${sourceKey}`} label={backLabel} /><div className="banner err">App not found.</div></>;
  const vs = newestFirst(app.versions);
  const act = latestAction(app.versions);
  const many = app.source_ids.length > 1 || app.versions.some((v) => v.source_id !== app.source_ids[0]);
  const srcName = (v: Version) => (v.source_id === null ? (v.uploaded ? '' : 'Deleted source') : sources?.find((s) => s.id === v.source_id)?.name ?? '');
  const canUnpublish = (v: Version) => v.status === 'published' || v.status === 'superseded';
  /** Going back to an older version: sign one that was unpublished, then publish it. */
  const older = (v: Version): LatestAction | null => (v.status === 'unpublished' || v.status === 'signed' ? latestAction([v]) : null);
  async function unpublish(v: Version) {
    const what = v.status === 'published'
      ? `${app!.name} leaves the store: nobody can install it until you publish a version again.`
      : 'Install links for it stop working.';
    if (!confirm(`Unpublish ${v.version}?\n${what} Copies on devices stay. The signed file is deleted; you can sign it again later.`)) return;
    setMsg(null);
    try { await api.unpublishVersion(v.id); setMsg({ kind: 'ok', text: `Unpublished ${v.version}.` }); }
    catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { await reload(); }
  }
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <Back to={`/admin/sources/${sourceKey}/apps/${app.id}`} label={app.name} />
      <PageHead title="Version history" sub={`${app.name} · newest first, by version number`} />
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
      <div className="card flush">
        {vs.map((v, i) => (
          <div className="ver" key={v.id}>
            <div className="ver-head">
              <strong>Version {v.version}</strong>
              {v.build_version && <span className="small muted">build {v.build_version}</span>}
              <Badge status={v.status} />
              {i === 0 && <span className="latest-tag">Latest</span>}
              {v.uploaded && <span className="tag" title="An admin uploaded this version by hand">Uploaded</span>}
              {many && srcName(v) && <span className="tag">{srcName(v)}</span>}
              <span className="when">{fmtSize(v.size)} · {shortDate(v.released_at || v.created_at)}</span>
            </div>
            <p className="pre-line small" style={{ margin: '6px 0 0' }}>{v.notes || 'No release notes available.'}</p>
            {v.error && <p className="small err-text" style={{ margin: '4px 0 0' }}>{v.error}</p>}
            {(i === 0 || v.download_url || older(v) || canUnpublish(v)) && (
              <div className="row wrap" style={{ marginTop: 10 }}>
                {i === 0 && <ActionButton a={act} busy={busy} small onRun={() => run(act)} />}
                {i > 0 && older(v) && <ActionButton a={older(v)!} busy={busy} small onRun={() => run(older(v)!)} />}
                {canUnpublish(v) && <button type="button" className="btn sm danger" disabled={busy} onClick={() => unpublish(v)}>Unpublish</button>}
                {v.download_url && <button type="button" className="btn sm" onClick={() => copy(v.download_url!, setMsg)}>Copy download URL</button>}
              </div>
            )}
          </div>
        ))}
      </div>
      <p className="xs muted">The newest version can be signed and published from here. To go back to an older one, unpublish it, sign it again and publish it. Approving a device re-signs every published app.</p>
    </div>
  );
}
