import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { api, ApiError, AppleStatus, Device } from '../api';
import ApplePanel from '../ApplePanel';
import ImportDevices from '../ImportDevices';
import { SigningPanel } from '../SigningPanel';
import { QuotaCard, useAdminCounts } from '../Shell';
import { askDeviceName, Badge, errMsg, NotAuthorized, osLabel, useLoad } from '../util';
import { Facet, facetTest, parseFacet } from './model';
import { PageHead, SearchBox } from './ui';

type Msg = { kind: 'ok' | 'err' | 'warn'; text: string } | null;

export default function Devices() {
  const { data, error, forbidden, reload } = useLoad(api.adminDevices);
  const users = useLoad(api.users);
  const { counts, refresh } = useAdminCounts();
  const { hash } = useLocation();
  const [sp, setSp] = useSearchParams();
  const facet = parseFacet(sp.get('view'));
  const [q, setQ] = useState('');
  const [msg, setMsg] = useState<Msg>(null);
  const [next, setNext] = useState<number | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [apple, setApple] = useState<AppleStatus | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { api.appleStatus().then(setApple).catch(() => setApple(null)); }, [tick]);
  const auto = !!apple?.auto_sync && !!apple?.configured;
  const signingLoaded = !!counts.signing && !!data;
  useEffect(() => {  // "Update the date" in the expiry banner links here
    if (hash === '#signing' && signingLoaded) document.getElementById('signing')?.scrollIntoView({ block: 'start' });
  }, [hash, signingLoaded]);

  const devices = data?.devices ?? [];
  const nameOf = useMemo(() => {
    const m = new Map<number, string>();
    users.data?.forEach((u) => m.set(u.id, u.name || u.email || `User ${u.id}`));
    return (id: number | null) => (id === null ? '' : m.get(id) ?? `User ${id}`);
  }, [users.data]);

  if (forbidden || users.forbidden) return <NotAuthorized />;
  const quota = data?.quota ?? null;
  const setFacet = (f: Facet) => setSp(f === 'all' ? {} : { view: f }, { replace: true });
  const changed = () => { setTick((t) => t + 1); refresh(); return reload(); };

  async function act(kind: 'approve' | 'reject' | 'disable', d: Device) {
    if (kind === 'disable' && !confirm('Disable this device? It still counts toward the 100-device annual limit.')) return;
    setBusy(true); setMsg(null);
    try {
      if (kind === 'approve') {
        const r = await api.approve(d.id);
        setNext(r.job_id);
        setMsg({ kind: 'ok', text: `Approved ${d.name || d.udid}.${r.job_id
          ? (auto ? ` Apple sync job #${r.job_id} queued: it registers the device, regenerates the profile, then re-signs.`
            + (apple?.certificate.p12_present ? '' : ' It cannot build the profile until you generate a distribution certificate (Apple panel below).')
            : ` Re-sign job #${r.job_id} queued.`)
          : ' No published apps, so no re-sign job was needed.'}` });
      } else {
        await (kind === 'reject' ? api.reject(d.id) : api.disable(d.id));
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setMsg({ kind: 'err', text: `Cannot approve: ${e.message}. The device quota is full.` });
      else setMsg({ kind: 'err', text: errMsg(e) });
    } finally { setBusy(false); await changed(); }
  }

  async function rename(d: Device) {
    const name = askDeviceName(d.name);
    if (name === null) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.renameDevice(d.id, name);
      setMsg({ kind: 'ok', text: `Renamed to ${r.name}.` });
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); await changed(); }
  }

  async function assign(d: Device) {
    const cur = d.user_email || d.claim_email || '';
    const input = prompt(`Owner email for ${d.name || d.udid} (empty to unassign).\n`
      + 'If nobody with that email has signed in yet, the device is linked at their first sign-in.', cur);
    if (input === null) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.assignDevice(d.id, input.trim() || null);
      setMsg({ kind: 'ok', text: r.user_email ? `Linked ${d.name || d.udid} to ${r.user_email}.`
        : r.claim_email ? `${d.name || d.udid} will be linked when ${r.claim_email} signs in.`
          : `${d.name || d.udid} is now unassigned.` });
    } catch (e) { setMsg({ kind: 'err', text: errMsg(e) }); } finally { setBusy(false); await changed(); }
  }

  const count = (f: Facet) => devices.filter(facetTest(f)).length;
  const groups: { title: string; items: { f: Facet; label: string; dot: string }[] }[] = [
    { title: 'Needs attention', items: [{ f: 'unassigned', label: 'Unassigned', dot: 'pending' }, { f: 'pending', label: 'Pending approval', dot: 'pending' }] },
    { title: 'Devices', items: [{ f: 'all', label: 'All devices', dot: '' }, { f: 'approved', label: 'Approved', dot: 'approved' },
      { f: 'disabled', label: 'Disabled', dot: 'disabled' }, { f: 'rejected', label: 'Rejected', dot: 'rejected' }] },
    { title: 'Owners', items: (users.data ?? []).filter((u) => devices.some((d) => d.user_id === u.id))
      .map((u) => ({ f: `user:${u.id}` as Facet, label: u.name || u.email, dot: '' })) },
  ];
  const titles: Record<string, string> = { all: 'All devices', unassigned: 'Unassigned devices', pending: 'Pending approval', approved: 'Approved', disabled: 'Disabled', rejected: 'Rejected' };
  const title = facet.startsWith('user:') ? `${nameOf(Number(facet.slice(5)))}’s devices` : titles[facet];
  const needle = q.trim().toLowerCase();
  const list = devices.filter(facetTest(facet)).filter((d) => !needle
    || [d.name, d.model, d.udid, d.user_email, d.claim_email, nameOf(d.user_id)].join(' ').toLowerCase().includes(needle));
  const unowned = list.filter((d) => d.user_id === null), owned = list.filter((d) => d.user_id !== null);
  const sections = facet === 'all'
    ? [{ key: 'un', title: `Unassigned · ${unowned.length}`, un: true, items: unowned }, { key: 'own', title: `Owned · ${owned.length}`, un: false, items: owned }]
    : [{ key: 'one', title: '', un: facet === 'unassigned', items: list }];

  return (
    <>
      <PageHead title="Devices" sub="Every registered or imported device, who owns it and its approval state."><QuotaCard quota={quota} /></PageHead>
      {error && <div className="banner err">{error}</div>}
      {quota?.warning && !quota.blocked && <div className="banner warn">Approaching the device limit (warning at {quota.warn_at}).</div>}
      {quota?.blocked && <div className="banner err">Device limit reached: approving more devices is blocked.</div>}
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
      {next !== undefined && !auto && (
        <div className="banner warn">
          <strong>Next:</strong> download the Apple import file, import it in the Apple Developer Portal, regenerate the Ad Hoc profile,
          replace the profile file on the server, then click <em>Re-sign all apps</em> under <Link to="/admin/sources">Sources</Link>.
          {next ? ` (Job #${next} was started automatically but is only useful once the profile is replaced.)` : ''}
        </div>
      )}
      <div className="split">
        <nav className="card facets" aria-label="Filter devices">
          {groups.map((g) => g.items.length > 0 && (
            <div key={g.title}>
              <div className="side-label">{g.title}</div>
              {g.items.map((it) => (
                <button key={it.f} type="button" className="facet" aria-pressed={facet === it.f} onClick={() => setFacet(it.f)}>
                  <span className={`dot ${it.dot}`} aria-hidden="true" /><span>{it.label}</span><span className="n">{count(it.f)}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>
        <section className="split-main">
          <div className="row wrap">
            <h2 className="grow">{title}</h2>
            <SearchBox value={q} onChange={setQ} label="Search devices" placeholder="Name, model, UDID or owner" />
          </div>
          <div className="row wrap">
            <a className="btn sm" href="/api/admin/devices/export.txt" download>Download Apple import file</a>
          </div>
          {(facet === 'unassigned' || (facet === 'all' && unowned.length > 0)) && (
            <div className="banner un small">
              Unassigned devices are in your Apple account but nobody owns them here. Assign an email, or ask the owner to open
              My devices on the phone and register it to claim it. Assigning never changes approval.
            </div>
          )}
          {!data && !error && <p className="muted">Loading…</p>}
          {sections.map((s) => s.items.length > 0 && (
            <div key={s.key} className="stack tight">
              {s.title && <h3 className={`group-title ${s.un ? 'un' : ''}`}>{s.title}</h3>}
              <div className={`card flush list ${s.un ? 'un' : ''}`}>
                {s.items.map((d) => (
                  <div className="item dev-row" key={d.id}>
                    <div className="dev-main">
                      <div><strong>{d.name || 'Unnamed device'}</strong> <span className="muted">· {d.model || '?'}</span>
                        {d.udid_verified === false && <> <span className="tag warn-text" title="The store could not verify that this device itself sent its UDID. Compare it with the owner’s before you approve.">Not verified</span></>}</div>
                      <div className="mono muted">{d.udid}</div>
                    </div>
                    <span className="dev-owner">{d.user_id !== null ? (d.user_email || nameOf(d.user_id))
                      : d.claim_email ? `Links to ${d.claim_email} at sign-in` : 'No owner'}</span>
                    <span className="dev-os" title={d.os_version ? `Build ${d.os_version}` : undefined}>{osLabel(d)}</span>
                    <Badge status={d.status} />
                    <span className="actions">
                      {(d.status === 'pending' || d.status === 'rejected' || d.status === 'disabled') && (
                        <button type="button" className="btn sm ok" disabled={busy || !!quota?.blocked} onClick={() => act('approve', d)}>Approve</button>
                      )}
                      {d.status === 'pending' && <button type="button" className="btn sm danger" disabled={busy} onClick={() => act('reject', d)}>Reject</button>}
                      <button type="button" className={`btn sm ${d.user_id === null ? 'strong' : ''}`} disabled={busy} onClick={() => assign(d)}>
                        {d.user_id === null ? (d.claim_email ? 'Change claim' : 'Assign') : 'Reassign'}</button>
                      <button type="button" className="btn sm" disabled={busy} onClick={() => rename(d)}>Rename</button>
                      {d.status === 'approved' && <button type="button" className="btn sm danger" disabled={busy} onClick={() => act('disable', d)}>Disable</button>}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
          {data && list.length === 0 && <div className="card center muted">{devices.length === 0 ? 'No devices yet.' : 'Nothing here.'}</div>}
          <ImportDevices appleEnabled={!!apple?.enabled} onDone={(text) => { setMsg({ kind: 'ok', text }); changed(); }} />
          <ApplePanel status={apple} onJob={(text) => { setMsg({ kind: 'ok', text }); setTick((t) => t + 1); }} />
          <SigningPanel status={counts.signing} onSaved={refresh} />
        </section>
      </div>
    </>
  );
}
