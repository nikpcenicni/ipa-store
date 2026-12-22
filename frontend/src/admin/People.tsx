import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import { AppSignIns } from '../AppSignIns';
import { QuotaCard, useAdminCounts } from '../Shell';
import { NotAuthorized, useLoad } from '../util';
import { shortDate } from './model';
import { Avatar, Icon, PageHead } from './ui';

export default function People() {
  const users = useLoad(api.users);
  const devices = useLoad(api.adminDevices);
  const { counts } = useAdminCounts();
  const nav = useNavigate();
  const [open, setOpen] = useState<number | null>(null);
  if (users.forbidden || devices.forbidden) return <NotAuthorized />;
  const byUser = new Map<number, NonNullable<typeof devices.data>['devices']>();
  devices.data?.devices.forEach((d) => { if (d.user_id !== null) byUser.set(d.user_id, [...(byUser.get(d.user_id) ?? []), d]); });

  return (
    <>
      <PageHead title="People" sub="Everyone who has signed in, their role and their devices."><QuotaCard quota={counts.quota} /></PageHead>
      <div className="banner info row">
        <Icon name="info" />
        <span>Roles come from your identity provider. Members of the admin group (<code>OIDC_ADMIN_VALUE</code>) are admins; change membership there and it applies at the next sign-in.</span>
      </div>
      {(users.error || devices.error) && <div className="banner err">{users.error || devices.error}</div>}
      {!users.data && !users.error && <p className="muted">Loading…</p>}
      {users.data?.length === 0 && <p className="muted">Nobody has signed in yet.</p>}
      <div className="grid">
        {users.data?.map((u) => {
          const mine = byUser.get(u.id) ?? [];
          return (
            <article className="card person" key={u.id}>
              <div className="person-head">
                <Avatar id={u.id} name={u.name} email={u.email} />
                <div className="grow">
                  <div className="strong ellipsis">{u.name || u.email || `User ${u.id}`}</div>
                  <div className="small muted ellipsis" title={u.email}>{u.email || 'No verified email'}</div>
                </div>
                <span className={`tag ${u.is_admin ? 'admin' : ''}`}>{u.is_admin ? 'Admin' : 'Member'}</span>
              </div>
              <div className="person-devices">
                {mine.map((d) => (
                  <div key={d.id}>
                    <span className={`dot ${d.status}`} aria-hidden="true" />
                    <span className="grow ellipsis">{d.name || d.model || d.udid}</span>
                    <span className="muted">{d.status}</span>
                  </div>
                ))}
                {mine.length === 0 && <span className="muted">No devices registered</span>}
              </div>
              {open === u.id && (
                <div className="stack tight" id={`sign-ins-${u.id}`}>
                  <AppSignIns load={() => api.userAppSignIns(u.id)} end={(id) => api.endUserAppSignIn(u.id, id)} onEnded={users.reload}
                    empty="No app sign-ins left." />
                </div>
              )}
              <div className="person-foot">
                <span className="xs muted">Last sign-in {shortDate(u.last_login_at)}</span>
                {(u.app_sign_ins > 0 || open === u.id) && (
                  <button type="button" className="btn sm" aria-expanded={open === u.id} aria-controls={`sign-ins-${u.id}`}
                    onClick={() => setOpen(open === u.id ? null : u.id)}>
                    {u.app_sign_ins === 1 ? '1 app sign-in' : `${u.app_sign_ins} app sign-ins`}
                  </button>
                )}
                <button type="button" className="btn sm" onClick={() => nav(`/admin/devices?view=user:${u.id}`)}>
                  {mine.length === 1 ? '1 device' : `${mine.length} devices`} →
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </>
  );
}
