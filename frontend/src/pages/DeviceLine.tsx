import { useState } from 'react';
import type { Device } from '../api';

/** Says which registered device this is, and lets the user correct it. Nothing when there is no choice to get wrong. */
export function ThisDeviceLine({ device, candidates, all, onChange }: {
  device: Device | null; candidates: Device[]; all: Device[]; onChange: (id: number | null) => void;
}) {
  const [changing, setChanging] = useState(false);
  const approved = all.filter((d) => d.status === 'approved');
  if (candidates.length === 0 || approved.length < 2) return null;
  if (device && !changing) {
    return (
      <p className="small" style={{ margin: 0 }}>
        This device: <strong>{device.name || 'Unnamed device'}</strong>
        {candidates.length > 1 && <> · <button type="button" className="link small" onClick={() => setChanging(true)}>Change</button></>}
      </p>
    );
  }
  return (
    <label className="field">Which device is this?
      <select value={device?.id ?? ''} onChange={(e) => { onChange(Number(e.target.value) || null); setChanging(false); }}>
        <option value="">Choose, so updates are tracked for the right one</option>
        {candidates.map((d) => <option key={d.id} value={d.id}>{d.name || 'Unnamed device'} (…{d.udid.slice(-4)})</option>)}
      </select>
    </label>
  );
}
