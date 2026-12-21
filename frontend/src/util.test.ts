import { describe, expect, it } from 'vitest';
import { installState, logoutTarget, osLabel } from './util';

describe('osLabel', () => {
  it('prefers the iOS version, falls back to the build', () => {
    expect(osLabel({ os_version: '22C152', ios_version: '18.2' })).toBe('iOS 18.2');
    expect(osLabel({ os_version: '99Z1', ios_version: null })).toBe('Build 99Z1');
    expect(osLabel({ os_version: null, ios_version: null })).toBe('');
  });
});

describe('installState', () => {
  it('approved wins, then pending, else none', () => {
    expect(installState([{ status: 'pending' }, { status: 'approved' }])).toBe('approved');
    expect(installState([{ status: 'rejected' }, { status: 'pending' }])).toBe('pending');
    expect(installState([{ status: 'disabled' }, { status: 'rejected' }])).toBe('none');
    expect(installState([])).toBe('none');
  });
});

describe('logoutTarget', () => {
  it('follows the IdP URL or a relative path, else goes home', () => {
    const idp = 'https://auth.example.com/application/o/ipa-store/end-session/?post_logout_redirect_uri=https%3A%2F%2Fs.example%2F';
    expect(logoutTarget(idp)).toBe(idp);
    expect(logoutTarget(null)).toBe('/');
    expect(logoutTarget(undefined)).toBe('/');
    expect(logoutTarget('/apps')).toBe('/apps');
    expect(logoutTarget('//evil.example')).toBe('/');
    expect(logoutTarget('javascript:alert(1)')).toBe('/');
    expect(logoutTarget('data:text/html,x')).toBe('/');
  });
});
