import { describe, expect, it } from 'vitest';
import type { SigningExpiry, SigningStatus } from './api';
import { dateInput, signingAlerts } from './signing';

const none: SigningExpiry = { expires_at: null, source: null, apple_expires_at: null, manual_expires_at: null, days_left: null, warning: false, expired: false };
const st = (extra: Partial<SigningStatus> = {}): SigningStatus => ({
  warn_days: 30, certificate: none, profile: none, push_certificate: null, profile_present: true, profile_changed: false, last_resign_at: null, ...extra,
});

describe('signing alerts', () => {
  it('is quiet without dates or changes', () => {
    expect(signingAlerts(null)).toEqual([]);
    expect(signingAlerts(st())).toEqual([]);
    expect(signingAlerts(st({ profile: { ...none, expires_at: '2099-01-01T00:00:00Z', days_left: 9000, source: 'manual' } }))).toEqual([]);
  });
  it('warns within the window and errs once expired', () => {
    const a = signingAlerts(st({
      certificate: { ...none, expires_at: '2027-01-10T00:00:00Z', days_left: 12, warning: true, source: 'apple' },
      profile: { ...none, expires_at: '2026-12-01T00:00:00Z', days_left: -3, warning: true, expired: true, source: 'manual' },
    }));
    expect(a.map((x) => [x.key, x.kind])).toEqual([['certificate', 'warn'], ['profile', 'err']]);
    expect(a[0].text).toBe('The distribution certificate expires in 12 days (2027-01-10).');
    expect(a[1].text).toContain('expired on 2026-12-01');
  });
  it('says today and 1 day', () => {
    const one = signingAlerts(st({ profile: { ...none, expires_at: '2027-01-02T00:00:00Z', days_left: 1, warning: true } }));
    expect(one[0].text).toContain('in 1 day (');
    const today = signingAlerts(st({ profile: { ...none, expires_at: '2027-01-02T00:00:00Z', days_left: 0, warning: true } }));
    expect(today[0].text).toContain('expires today');
  });
  it('covers the push certificate of app sync', () => {
    const at = (extra: Partial<SigningExpiry>) => signingAlerts(st({ push_certificate: { ...none, expires_at: '2027-01-10T00:00:00Z', warning: true, ...extra } }));
    expect(at({ days_left: 12 })[0]).toMatchObject({ key: 'push_certificate', kind: 'warn' });
    expect(at({ days_left: -1, expired: true })[0].text).toContain('App sync has stopped');
  });
  it('flags a changed profile', () => {
    expect(signingAlerts(st({ profile_changed: true })).map((x) => x.key)).toEqual(['changed']);
  });
  it('formats dates for date inputs', () => {
    expect(dateInput('2027-03-01T00:00:00Z')).toBe('2027-03-01');
    expect(dateInput(null)).toBe('');
  });
});
