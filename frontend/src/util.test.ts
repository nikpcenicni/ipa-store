import { describe, expect, it } from 'vitest';
import { osLabel } from './util';

describe('osLabel', () => {
  it('prefers the iOS version, falls back to the build', () => {
    expect(osLabel({ os_version: '22C152', ios_version: '18.2' })).toBe('iOS 18.2');
    expect(osLabel({ os_version: '99Z1', ios_version: null })).toBe('Build 99Z1');
    expect(osLabel({ os_version: null, ios_version: null })).toBe('');
  });
});
