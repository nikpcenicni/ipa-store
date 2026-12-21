import { useId, type ReactNode } from 'react';
import { hue, initials } from './model';

const PATHS: Record<string, ReactNode> = {
  apps: <><rect x="3" y="3" width="7" height="7" rx="2" /><rect x="14" y="3" width="7" height="7" rx="2" /><rect x="3" y="14" width="7" height="7" rx="2" /><rect x="14" y="14" width="7" height="7" rx="2" /></>,
  phone: <><rect x="6" y="2" width="12" height="20" rx="3" /><path d="M11 18h2" /></>,
  people: <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.8-3.5 3.4-5.5 6.5-5.5s5.7 2 6.5 5.5" /><circle cx="17" cy="9" r="2.5" /><path d="M17 14.5c2.3 0 4 1.6 4.5 4.5" /></>,
  devices: <><rect x="3" y="4" width="11" height="16" rx="2.5" /><rect x="15" y="9" width="6" height="11" rx="1.5" /></>,
  folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
  jobs: <path d="M4 6h16M4 12h10M4 18h7" />,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  chevron: <path d="m9 6 6 6-6 6" />,
  back: <path d="m15 6-6 6 6 6" />,
  copy: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>,
  trash: <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />,
  list: <path d="M4 7h16M4 12h16M4 17h16" />,
  upload: <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.5" /></>,
  tag: <><path d="M3 12V4h8l10 10-8 8z" /><circle cx="7.5" cy="8.5" r="1.5" /></>,
  box: <path d="M3 7h18v13H3zM3 7l2-3h14l2 3M10 11h4" />,
  check: <path d="m5 12 5 5 9-10" />,
  sync: <path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  flag: <path d="M5 21V4m0 0h11l-2 4 2 4H5" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  audit: <><rect x="5" y="3" width="14" height="18" rx="2" /><path d="M9 8h6M9 12h6M9 16h3" /></>,
  download: <path d="M12 4v12M7 11l5 5 5-5M5 20h14" />,
};

export function Icon({ name, size = 18 }: { name: keyof typeof PATHS | string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{PATHS[name]}</svg>
  );
}

/** The store's logo: an app grid whose last tile is an install arrow. Same drawing as public/favicon.svg. */
export function Logo({ size = 32 }: { size?: number }) {
  const g = `logo-${useId().replace(/:/g, '')}`;
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id={g} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#5a86ff" /><stop offset="1" stopColor="#2140c4" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="15" fill={`url(#${g})`} />
      <g fill="#fff">
        <rect x="13" y="13" width="17" height="17" rx="5" /><rect x="34" y="13" width="17" height="17" rx="5" />
        <rect x="13" y="34" width="17" height="17" rx="5" />
      </g>
      <g fill="none" stroke="#fff" strokeWidth={3.4} strokeLinecap="round" strokeLinejoin="round">
        <path d="M42.5 34.5v10M38 40.5l4.5 4.5 4.5-4.5" />
        <path d="M35.5 45.5v2.5a2.5 2.5 0 0 0 2.5 2.5h9a2.5 2.5 0 0 0 2.5-2.5v-2.5" />
      </g>
    </svg>
  );
}

const STAR = 'M12 2.8l2.8 5.8 6.3.9-4.6 4.4 1.1 6.3L12 17.2l-5.6 3 1.1-6.3L2.9 9.5l6.3-.9z';

/** Read-only star rating (value 0-5, halves rounded to the nearest half). */
export function Stars({ value, size = 14 }: { value: number | null; size?: number }) {
  const v = Math.round((value ?? 0) * 2) / 2;
  return (
    <span className="stars" aria-label={value == null ? 'No ratings' : `${value} out of 5 stars`} role="img">
      {[1, 2, 3, 4, 5].map((i) => {
        const fill = v >= i ? 'full' : v >= i - 0.5 ? 'half' : 'empty';
        return (
          <svg key={i} width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className={`star ${fill}`}>
            <path d={STAR} className="star-bg" />
            {fill !== 'empty' && <path d={STAR} className="star-fg" />}
          </svg>
        );
      })}
    </span>
  );
}

/** Pick 1-5 stars; a radio group so it works with keyboard and screen readers. */
export function StarPicker({ value, onChange, name }: { value: number; onChange: (v: number) => void; name: string }) {
  return (
    <div className="star-picker" role="radiogroup" aria-label="Rating">
      {[1, 2, 3, 4, 5].map((i) => (
        <label key={i} title={`${i} star${i === 1 ? '' : 's'}`}>
          <input type="radio" name={name} value={i} checked={value === i} onChange={() => onChange(i)} className="sr-only" />
          <svg width={30} height={30} viewBox="0 0 24 24" aria-hidden="true" className={`star ${value >= i ? 'full' : 'empty'}`}>
            <path d={STAR} className="star-bg" />{value >= i && <path d={STAR} className="star-fg" />}
          </svg>
          <span className="sr-only">{i} star{i === 1 ? '' : 's'}</span>
        </label>
      ))}
    </div>
  );
}

export function GithubMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12 2a10 10 0 0 0-3.2 19.5c.5.1.7-.2.7-.5v-1.7c-2.8.6-3.4-1.3-3.4-1.3-.4-1.2-1.1-1.5-1.1-1.5-.9-.6.1-.6.1-.6 1 .1 1.5 1 1.5 1 .9 1.5 2.3 1.1 2.9.8.1-.6.3-1.1.6-1.3-2.2-.3-4.6-1.1-4.6-5 0-1.1.4-2 1-2.7-.1-.3-.4-1.3.1-2.7 0 0 .8-.3 2.8 1a9.6 9.6 0 0 1 5 0c1.9-1.3 2.8-1 2.8-1 .5 1.4.2 2.4.1 2.7.6.7 1 1.6 1 2.7 0 3.9-2.4 4.7-4.6 5 .4.3.7.9.7 1.9V21c0 .3.2.6.7.5A10 10 0 0 0 12 2z" />
    </svg>
  );
}

export function AppIcon({ id, name, url, size = '' }: { id: number; name: string; url: string | null; size?: '' | 'lg' | 'xl' }) {
  return url
    ? <img src={url} alt="" className={`icon ${size}`} />
    : <span className={`icon ${size} ph ph${hue(id)}`} aria-hidden="true">{(name || '?').slice(0, 1).toUpperCase()}</span>;
}

export function Avatar({ id, name, email }: { id: number; name: string | null; email: string }) {
  return <span className={`avatar av${hue(id)}`} aria-hidden="true">{initials(name, email)}</span>;
}

export function SearchBox({ value, onChange, label, placeholder }: { value: string; onChange: (v: string) => void; label: string; placeholder?: string }) {
  return (
    <label className="search">
      <Icon name="search" size={16} />
      <span className="sr-only">{label}</span>
      <input type="search" value={value} placeholder={placeholder ?? label} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{sub && <p>{sub}</p>}</div>
      {children}
    </div>
  );
}
