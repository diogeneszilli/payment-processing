import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../api/client';

interface Props {
  onAction: () => void;
}

type Result = { text: string; ok: boolean } | null;

const AUTO_DISMISS_MS = 7000;
const FADE_MS = 700;

function useAutoDismiss(): [Result, boolean, (r: Result) => void] {
  const [value, setValue] = useState<Result>(null);
  const [fading, setFading] = useState(false);

  useEffect(() => {
    if (!value) return;
    setFading(false);
    const fadeTimer = setTimeout(() => setFading(true), AUTO_DISMISS_MS - FADE_MS);
    const removeTimer = setTimeout(() => { setValue(null); setFading(false); }, AUTO_DISMISS_MS);
    return () => { clearTimeout(fadeTimer); clearTimeout(removeTimer); };
  }, [value]);

  return [value, fading, setValue];
}

const actions = [
  { key: 'rent', label: 'Generate Charges', fn: api.generateRentCharges, icon: '+' },
  { key: 'late', label: 'Apply Late Fees', fn: api.applyLateFees, icon: '!' },
  { key: 'retry', label: 'Retry Failed', fn: api.retryFailedPayments, icon: '\u21BB' },
  { key: 'autopay', label: 'Process Autopay', fn: api.processAutopay, icon: '\u25B6' },
];

const setupActions = [
  { key: 'setup-rent', label: 'Generate Charges', fn: api.setupRentCharges, desc: 'New lease with rent due today' },
  { key: 'setup-late', label: 'Late Fees', fn: api.setupLateFees, desc: 'Pending charge 10 days overdue' },
  { key: 'setup-retry', label: 'Failed Payment', fn: api.setupFailedPayment, desc: 'Failed payment from 1h ago' },
  { key: 'setup-autopay', label: 'Autopay', fn: api.setupAutopay, desc: 'Autopay + pending charge' },
];

export default function AdminPanel({ onAction }: Props) {
  const [running, setRunning] = useState<string | null>(null);
  const [actionResult, actionFading, setActionResult] = useAutoDismiss();
  const [setupResult, setupFading, setSetupResult] = useAutoDismiss();

  const run = async (key: string, fn: () => Promise<any>, target: 'action' | 'setup') => {
    setRunning(key);
    setActionResult(null);
    setSetupResult(null);
    const setResult = target === 'action' ? setActionResult : setSetupResult;
    try {
      const res = await fn();
      const text = res.message
        || Object.entries(res)
            .filter(([k]) => k !== 'date' && k !== 'message')
            .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${typeof v === 'object' ? JSON.stringify(v) : v}`)
            .join(' | ');
      setResult({ text: text || 'Done', ok: true });
      onAction();
    } catch (err: any) {
      setResult({ text: err.message, ok: false });
    } finally {
      setRunning(null);
    }
  };

  return (
    <div style={{
      display: 'grid',
      gridTemplateColumns: '1fr 1fr',
      gap: 16,
    }}>
      {/* Data Setup column */}
      <div style={{
        background: '#fff',
        borderRadius: 10,
        boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
        overflow: 'hidden',
      }}>
        <div style={{
          padding: '14px 20px',
          borderBottom: '1px solid #f0f0f0',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
        }}>
          <span style={{ width: 6, height: 6, borderRadius: 3, background: '#1565c0', display: 'inline-block' }} />
          <span style={{ fontSize: 12, fontWeight: 600, color: '#999', textTransform: 'uppercase' as const, letterSpacing: 1 }}>
            Data Setup
          </span>
        </div>
        <div style={{ padding: '12px 16px' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {setupActions.map(s => (
              <button
                key={s.key}
                disabled={!!running}
                onClick={() => run(s.key, s.fn, 'setup')}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '8px 12px',
                  border: '1px dashed #ccc',
                  borderRadius: 6,
                  cursor: running ? 'default' : 'pointer',
                  background: running === s.key ? '#f5f5f5' : '#fafafa',
                  fontSize: 13,
                  color: running ? '#bbb' : '#555',
                  textAlign: 'left' as const,
                  transition: 'all 0.15s',
                }}
              >
                <span style={{
                  width: 24, height: 24,
                  borderRadius: 6,
                  background: running === s.key ? '#f0f0f0' : '#e3f2fd',
                  color: '#1565c0',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: 13,
                  fontWeight: 700,
                  flexShrink: 0,
                }}>
                  {'\u2699'}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div>{running === s.key ? 'Setting up...' : s.label}</div>
                  <div style={{ fontSize: 11, color: '#aaa', marginTop: 1 }}>{s.desc}</div>
                </div>
              </button>
            ))}
          </div>
          {setupResult && (
            <div style={{
              marginTop: 10,
              padding: '8px 12px',
              borderRadius: 6,
              fontSize: 12,
              background: setupResult.ok ? '#e3f2fd' : '#ffebee',
              color: setupResult.ok ? '#1565c0' : '#c62828',
              opacity: setupFading ? 0 : 1,
              transition: `opacity ${FADE_MS}ms ease-out`,
            }}>
              {setupResult.text}
            </div>
          )}
        </div>
      </div>

      {/* Admin Actions column */}
      <div style={{
        background: '#fff',
        borderRadius: 10,
        boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
        overflow: 'hidden',
      }}>
        <div style={{
          padding: '14px 20px',
          borderBottom: '1px solid #f0f0f0',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
        }}>
          <span style={{ width: 6, height: 6, borderRadius: 3, background: '#e65100', display: 'inline-block' }} />
          <span style={{ fontSize: 12, fontWeight: 600, color: '#999', textTransform: 'uppercase' as const, letterSpacing: 1 }}>
            Admin Actions
          </span>
        </div>
        <div style={{ padding: '12px 16px' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {actions.map(a => (
              <button
                key={a.key}
                disabled={!!running}
                onClick={() => run(a.key, a.fn, 'action')}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '8px 12px',
                  border: '1px solid #eee',
                  borderRadius: 6,
                  cursor: running ? 'default' : 'pointer',
                  background: running === a.key ? '#f5f5f5' : '#fff',
                  fontSize: 13,
                  color: running ? '#bbb' : '#444',
                  textAlign: 'left' as const,
                  transition: 'all 0.15s',
                }}
              >
                <span style={{
                  width: 24, height: 24,
                  borderRadius: 6,
                  background: running === a.key ? '#f0f0f0' : '#fff3e0',
                  color: '#e65100',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: 14,
                  fontWeight: 700,
                  flexShrink: 0,
                }}>
                  {a.icon}
                </span>
                {running === a.key ? 'Running...' : a.label}
              </button>
            ))}
          </div>
          {actionResult && (
            <div style={{
              marginTop: 10,
              padding: '8px 12px',
              borderRadius: 6,
              fontSize: 12,
              background: actionResult.ok ? '#e8f5e9' : '#ffebee',
              color: actionResult.ok ? '#2e7d32' : '#c62828',
              opacity: actionFading ? 0 : 1,
              transition: `opacity ${FADE_MS}ms ease-out`,
            }}>
              {actionResult.text}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
