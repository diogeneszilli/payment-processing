import React from 'react';
import { Tenant } from '../api/client';

interface Props {
  tenants: Tenant[];
  selected: Tenant | null;
  onSelect: (t: Tenant) => void;
}

export default function TenantSelector({ tenants, selected, onSelect }: Props) {
  return (
    <div style={{ marginBottom: 24 }}>
      <div style={{
        fontSize: 12,
        fontWeight: 600,
        color: '#999',
        textTransform: 'uppercase' as const,
        letterSpacing: 1,
        marginBottom: 12,
      }}>
        Tenant Accounts
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${tenants.length}, 1fr)`, gap: 12 }}>
        {tenants.map(t => {
          const isActive = selected?.id === t.id;
          return (
            <button
              key={t.id}
              onClick={() => onSelect(t)}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                padding: '16px 20px',
                border: isActive ? '2px solid #1a73e8' : '1px solid #e0e0e0',
                borderRadius: 10,
                cursor: 'pointer',
                background: isActive ? '#e8f0fe' : '#fff',
                boxShadow: isActive ? '0 0 0 3px rgba(26,115,232,0.1)' : '0 1px 2px rgba(0,0,0,0.04)',
                textAlign: 'left' as const,
                transition: 'all 0.15s',
              }}
            >
              {/* Avatar */}
              <div style={{
                width: 40,
                height: 40,
                borderRadius: 20,
                background: isActive ? '#1a73e8' : '#e0e0e0',
                color: isActive ? '#fff' : '#666',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: 16,
                fontWeight: 700,
                flexShrink: 0,
              }}>
                {t.first_name[0]}
              </div>

              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{
                  fontWeight: 600,
                  fontSize: 15,
                  color: isActive ? '#1a73e8' : '#1a1a2e',
                  marginBottom: 2,
                }}>
                  {t.first_name} {t.last_name}
                </div>
                <div style={{ fontSize: 12, color: '#999' }}>
                  {t.external_id} &middot; {t.email}
                </div>
              </div>

              {/* Status dot */}
              <div style={{
                width: 8,
                height: 8,
                borderRadius: 4,
                background: t.status === 'active' ? '#4caf50' : '#bbb',
                flexShrink: 0,
              }} />
            </button>
          );
        })}
      </div>
    </div>
  );
}
