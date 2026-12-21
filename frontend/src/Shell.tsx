import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { api, Me, Quota, SigningStatus } from './api';
import { Icon, Logo } from './admin/ui';
import { latestAction, needsAction } from './admin/model';
import { SigningBanner } from './SigningPanel';
import { logoutTarget } from './util';

interface Counts { pending: number; toSign: number; users: number; reports: number; quota: Quota | null; signing: SigningStatus | null }
const CountsContext = createContext<{ counts: Counts; refresh: () => void }>({
  counts: { pending: 0, toSign: 0, users: 0, reports: 0, quota: null, signing: null }, refresh: () => {},
});
/** Admin pages call refresh() after changing devices, versions or signing dates so the badges and banners stay right. */
export const useAdminCounts = () => useContext(CountsContext);

function useCounts(admin: boolean) {
  const [counts, setCounts] = useState<Counts>({ pending: 0, toSign: 0, users: 0, reports: 0, quota: null, signing: null });
  const refreshSigning = useCallback(() => {
    if (admin) api.signingStatus().then((signing) => setCounts((c) => ({ ...c, signing }))).catch(() => { /* banner is best effort */ });
  }, [admin]);
  const refresh = useCallback(() => {
    if (!admin) return;
    Promise.all([api.adminDevices(), api.adminApps(), api.users(), api.adminReports('open')]).then(([d, apps, users, reports]) => setCounts((c) => ({
      ...c,
      pending: d.devices.filter((x) => x.status === 'pending').length,
      toSign: apps.filter((a) => needsAction(latestAction(a.versions))).length,
      users: users.length, reports: reports.length, quota: d.quota,
    }))).catch(() => { /* badges are best effort */ });
    refreshSigning();
  }, [admin, refreshSigning]);
  useEffect(() => { refresh(); }, [refresh]);
  return { counts, refresh, refreshSigning };
}

export default function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const value = useCounts(me.is_admin);
  const { counts } = value;
  const link = ({ isActive }: { isActive: boolean }) => `navlink${isActive ? ' active' : ''}`;
  // Phones: admins get a menu button instead of six nav links squeezed into the header.
  const [menu, setMenu] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => { setMenu(false); }, [pathname]);
  const onAdmin = me.is_admin && pathname.startsWith('/admin');
  const { refresh, refreshSigning } = value;
  useEffect(() => { if (onAdmin) refreshSigning(); }, [onAdmin, pathname, refreshSigning]);
  useEffect(() => {
    if (!menu) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenu(false); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [menu]);
  const attention = counts.pending + counts.toSign + counts.reports > 0;
  return (
    <CountsContext.Provider value={value}>
      <div className="shell">
        <aside className={`side${me.is_admin ? ' has-menu' : ''}${menu ? ' open' : ''}`}>
          <NavLink to="/apps" className="brand">
            <Logo size={34} />
            <span><span className="brand-name">IPA Store</span><br /><span className="xs muted">Ad Hoc</span></span>
          </NavLink>
          {me.is_admin && (
            <button type="button" className="menu-btn" aria-expanded={menu} aria-controls="main-nav"
              aria-label={menu ? 'Close menu' : `Open menu${attention ? ' (items need attention)' : ''}`} onClick={() => setMenu((m) => !m)}>
              <Icon name={menu ? 'close' : 'menu'} size={22} />
              {attention && !menu && <span className="menu-dot" aria-hidden="true" />}
            </button>
          )}
          <nav className="groups" id="main-nav" aria-label="Main">
            <div className="side-label">Store</div>
            <NavLink to="/apps" className={link}><Icon name="apps" /><span className="nl">Apps</span></NavLink>
            <NavLink to="/register" className={link}><Icon name="phone" /><span className="nl">My devices</span></NavLink>
            {me.is_admin && <>
              <div className="side-label">Admin</div>
              <NavLink to="/admin/users" className={link}><Icon name="people" /><span className="nl">People</span>
                {counts.users > 0 && <span className="count muted">{counts.users}</span>}</NavLink>
              <NavLink to="/admin/devices" className={link}><Icon name="devices" /><span className="nl">Devices</span>
                {counts.pending > 0 && <span className="count warn" title={`${counts.pending} pending`}>{counts.pending}<span className="count-word"> pending</span></span>}</NavLink>
              <NavLink to="/admin/sources" className={link}><Icon name="folder" /><span className="nl">Sources</span>
                {counts.toSign > 0 && <span className="count new" title={`${counts.toSign} to do`}>{counts.toSign}<span className="count-word"> to do</span></span>}</NavLink>
              <NavLink to="/admin/reports" className={link}><Icon name="flag" /><span className="nl">Reports</span>
                {counts.reports > 0 && <span className="count warn" title={`${counts.reports} open`}>{counts.reports}<span className="count-word"> open</span></span>}</NavLink>
              <NavLink to="/admin/jobs" className={link}><Icon name="jobs" /><span className="nl">Jobs</span></NavLink>
              <NavLink to="/admin/audit" className={link}><Icon name="audit" /><span className="nl">Audit</span></NavLink>
            </>}
          </nav>
          <div className="side-foot">
            <span className="who">{me.email || me.name} · </span>
            <button type="button" className="link" onClick={() => {
              // The backend returns the IdP's end-session URL (RP-initiated logout), or null
              api.logout().then((r) => { window.location.href = logoutTarget(r?.redirect); },
                () => { window.location.href = '/'; });
            }}>Log out</button>
          </div>
        </aside>
        <main className="content">
          {onAdmin && <SigningBanner status={counts.signing} onChanged={refresh} />}
          {children}
        </main>
      </div>
    </CountsContext.Provider>
  );
}

export function QuotaCard({ quota }: { quota: Quota | null }) {
  if (!quota) return null;
  const pct = Math.min(100, (quota.counted / Math.max(1, quota.limit)) * 100);
  return (
    <div className="quota" role="group" aria-label="Device quota">
      <div className="row"><span className="grow">Device quota (approved + disabled)</span><strong>{quota.counted} / {quota.limit}</strong></div>
      <div className="bar"><div className={`fill ${quota.blocked ? 'red' : quota.warning ? 'yellow' : ''}`} style={{ width: `${pct}%` }} /></div>
      <div>{quota.blocked ? 'Limit reached: approvals are blocked' : `Warning at ${quota.warn_at} · approvals blocked at ${quota.limit}`}</div>
    </div>
  );
}
