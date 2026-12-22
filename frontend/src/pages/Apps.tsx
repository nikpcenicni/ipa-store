import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, App, Category, Install } from '../api';
import { AppIcon, PageHead, SearchBox, Stars } from '../admin/ui';
import {
  AppSort, categoryCounts, categoryLabel, filterApps, filterInstalled, Installed, installedState, InstallFilter, isNew, sortApps,
} from '../catalog';
import { installState, InstallState, useLoad } from '../util';
import { useThisDevice } from './thisDevice';

type CatFilter = Category | 'all' | 'none';

const PILL: Record<Installed, string> = { no: 'Get', yes: 'Installed', update: 'Update' };
const FILTERS: [InstallFilter, string][] = [['all', 'All'], ['installed', 'Installed'], ['not-installed', 'Not installed']];

function AppCard({ a, installed }: { a: App; installed: Installed }) {
  const v = a.published_version;
  return (
    <Link to={`/install/${a.id}`} className="app-card" aria-label={`${a.name}${a.developer ? ` by ${a.developer}` : ''}${installed === 'no' ? '' : `, ${PILL[installed].toLowerCase()}`}`}>
      <AppIcon id={a.id} name={a.name} url={a.icon_url} size="lg" />
      <span className="app-card-body">
        <span className="app-card-title">
          <span className="t">{a.name}</span>
          {isNew(a) && <span className="new-tag">New</span>}
        </span>
        <span className="s">{a.developer || categoryLabel(a.category)}</span>
        <span className="app-card-meta">
          {a.rating.count > 0
            ? <><Stars value={a.rating.average} size={12} /><span>{a.rating.count}</span></>
            : <span>No ratings yet</span>}
          {v && <span className="dotsep">{v.version}</span>}
        </span>
      </span>
      <span className={`pill ${installed === 'yes' ? '' : installed === 'update' ? 'update' : 'go'}`}>{PILL[installed]}</span>
    </Link>
  );
}

export default function Apps() {
  const { data, error } = useLoad(api.apps);
  const { data: devices } = useLoad(api.myDevices);
  const state = devices ? installState(devices) : null;
  const { device } = useThisDevice(devices);
  const [records, setRecords] = useState<Map<number, Install> | null>(null);
  const deviceId = device?.id;
  useEffect(() => {
    let current = true;
    setRecords(null);
    if (deviceId) {
      api.installs(deviceId).then((l) => { if (current) setRecords(new Map(l.map((i) => [i.app_id, i]))); }, () => { /* the page works without */ });
    }
    return () => { current = false; };
  }, [deviceId]);
  const stateOf = (a: App) => installedState(a, records?.get(a.id));
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState('');
  const cat = (params.get('category') || 'all') as CatFilter;
  const sort = (params.get('sort') || 'name') as AppSort;
  const asked = params.get('show') as InstallFilter | null;
  const show: InstallFilter = records && FILTERS.some(([k]) => k === asked) ? asked! : 'all';
  const set = (k: string, v: string, def: string) => {
    const p = new URLSearchParams(params);
    if (v === def) p.delete(k); else p.set(k, v);
    setParams(p, { replace: true });
  };

  const apps = data ?? [];
  const cats = useMemo(() => categoryCounts(apps), [apps]);
  const list = filterInstalled(sortApps(filterApps(apps, q, cat), sort), show, stateOf);
  const updates = records ? apps.filter((a) => stateOf(a) === 'update').length : 0;
  // Browsing everything by name: group into category sections, like the App Store.
  const grouped = cat === 'all' && show === 'all' && !q.trim() && sort === 'name' && cats.length > 1;

  return (
    <div className="stack apps-page">
      <PageHead title="Apps" sub="Apps signed for your registered devices. Open one on your iPhone or iPad to install it." />
      {state && <DeviceNotice state={state} />}
      {error && <div className="banner err">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && apps.length === 0 && (
        <div className="card center stack tight">
          <strong>No apps yet</strong>
          <span className="muted">An admin hasn’t published any apps. Meanwhile, make sure your device is <Link to="/register">registered</Link>.</span>
        </div>
      )}
      {apps.length > 0 && <>
        <div className="toolbar">
          <SearchBox value={q} onChange={setQ} label="Search apps" placeholder="Search apps" />
          <label className="sort">
            <span className="sr-only">Sort by</span>
            <select value={sort} onChange={(e) => set('sort', e.target.value, 'name')}>
              <option value="name">Name</option>
              <option value="rating">Top rated</option>
              <option value="updated">Recently updated</option>
            </select>
          </label>
        </div>
        {records && (
          <div className="seg full" role="group" aria-label={`On ${device?.name || 'this device'}`}>
            {FILTERS.map(([k, label]) => (
              <button type="button" key={k} aria-pressed={show === k} onClick={() => set('show', k, 'all')}>
                {label}{k === 'installed' && updates > 0 && <> <span className="new-tag" aria-label={`${updates} to update`}>{updates}</span></>}
              </button>
            ))}
          </div>
        )}
        {cats.length > 1 && (
          <div className="chips-row" role="group" aria-label="Category">
            <button type="button" className="chip-btn" aria-pressed={cat === 'all'} onClick={() => set('category', 'all', 'all')}>
              All <span className="n">{apps.length}</span>
            </button>
            {cats.map(({ cat: c, n }) => {
              const key = c ?? 'none';
              return (
                <button type="button" key={key} className="chip-btn" aria-pressed={cat === key} onClick={() => set('category', key, 'all')}>
                  {categoryLabel(c)} <span className="n">{n}</span>
                </button>
              );
            })}
          </div>
        )}
        {list.length === 0 && (
          <div className="card muted">
            {q.trim() ? `No apps match “${q.trim()}”.` : show === 'installed' ? 'None of these apps are on this device.' : show === 'not-installed' ? 'You have them all.' : 'No apps match.'}
          </div>
        )}
        {grouped
          ? cats.map(({ cat: c }) => {
            const items = list.filter((a) => a.category === c);
            return items.length > 0 && (
              <section key={c ?? 'none'} className="app-section">
                <div className="row">
                  <h2 className="grow">{categoryLabel(c)}</h2>
                  {items.length > 6 && <button type="button" className="link" onClick={() => set('category', c ?? 'none', 'all')}>See all {items.length}</button>}
                </div>
                <div className="app-grid">{items.slice(0, 6).map((a) => <AppCard key={a.id} a={a} installed={stateOf(a)} />)}</div>
              </section>
            );
          })
          : list.length > 0 && <div className="app-grid">{list.map((a) => <AppCard key={a.id} a={a} installed={stateOf(a)} />)}</div>}
      </>}
    </div>
  );
}

/** Shown instead of Install when the user has no approved device: register it, or wait for the admin. */
export function DeviceNotice({ state }: { state: InstallState }) {
  if (state === 'approved') return null;
  if (state === 'pending') {
    return (
      <div className="banner info">
        <strong>Waiting for approval.</strong> Your device is registered and an admin still has to approve it. After that, the admin adds
        it in the Apple Developer Portal and re-signs the apps; then you can install. <Link to="/register">My devices</Link>
      </div>
    );
  }
  return (
    <div className="card stack tight">
      <strong>Register this device to install apps</strong>
      <span className="muted small">Apps can only be installed on a registered iPhone or iPad that an admin has approved. Open this page in Safari on the device.</span>
      <Link to="/register" className="btn primary block pill">Register this device</Link>
    </div>
  );
}
