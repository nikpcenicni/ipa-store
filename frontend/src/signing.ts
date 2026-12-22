import type { SigningExpiry, SigningStatus } from './api';

/** Where the yearly renewal steps are documented (docs/install/07-operations.md#yearly-renewals). */
export const RENEWAL_DOCS = 'https://pcenicni.dev/ipa-store/docs.html?p=operations#yearly-renewals';

/** docs/install/11-app-sync.md#renewing-every-year */
export const PUSH_RENEWAL_DOCS = 'https://pcenicni.dev/ipa-store/docs.html?p=app-sync#renewing-every-year';

export const SIGNING_LABELS = {
  certificate: 'distribution certificate', profile: 'Ad Hoc provisioning profile', push_certificate: 'MDM push certificate',
} as const;
export type SigningKind = keyof typeof SIGNING_LABELS;

export interface SigningAlert { key: string; kind: 'warn' | 'err'; text: string }

/** "2027-03-01T00:00:00Z" → "2027-03-01" (UTC), the value of an <input type="date">. */
export function dateInput(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 10) : '';
}

function expiryText(kind: SigningKind, e: SigningExpiry): string {
  const label = SIGNING_LABELS[kind];
  const day = dateInput(e.expires_at);
  if (e.expired) return `The ${label} expired on ${day}. ${kind === 'push_certificate' ? 'App sync has stopped.' : 'Apps signed with it no longer install or launch.'}`;
  const d = e.days_left ?? 0;
  const when = d <= 0 ? 'today' : d === 1 ? 'in 1 day' : `in ${d} days`;
  return `The ${label} expires ${when} (${day}).`;
}

/** Banners for admin pages: expiry within warn_days or past, and a profile replaced since the last re-sign. */
export function signingAlerts(s: SigningStatus | null): SigningAlert[] {
  if (!s) return [];
  const out: SigningAlert[] = [];
  (Object.keys(SIGNING_LABELS) as SigningKind[]).forEach((k) => {
    const e = s[k];
    if (e?.expires_at && e.warning) out.push({ key: k, kind: e.expired ? 'err' : 'warn', text: expiryText(k, e) });
  });
  if (s.profile_changed) out.push({ key: 'changed', kind: 'warn', text: 'The provisioning profile changed since the last re-sign.' });
  return out;
}
