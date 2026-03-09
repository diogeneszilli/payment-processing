import React, { useState, useEffect, useCallback } from 'react';
import { api, Tenant } from './api/client';
import Dashboard from './components/Dashboard';
import TenantSelector from './components/TenantSelector';
import ChargeList from './components/ChargeList';
import PaymentHistory from './components/PaymentHistory';
import JournalEntries from './components/JournalEntries';
import AuditLogView from './components/AuditLogView';
import NotificationList from './components/NotificationList';
import AdminPanel from './components/AdminPanel';

type Tab = 'charges' | 'payments' | 'journal' | 'notifications' | 'audit';

const TAB_LABELS: Record<Tab, string> = {
  charges: 'Charges',
  payments: 'Payments',
  journal: 'Journal',
  notifications: 'Notifications',
  audit: 'Audit Log',
};

function App() {
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [selectedTenant, setSelectedTenant] = useState<Tenant | null>(null);
  const [tab, setTab] = useState<Tab>('charges');
  const [refreshKey, setRefreshKey] = useState(0);

  const refresh = useCallback(() => {
    setRefreshKey(k => k + 1);
  }, []);

  useEffect(() => {
    api.getTenants().then(setTenants).catch(console.error);
  }, []);

  return (
    <div style={{ minHeight: '100vh', background: '#f0f2f5' }}>
      {/* Top bar */}
      <div style={{
        background: '#1a1a2e',
        padding: '14px 32px',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span style={{ fontSize: 20, fontWeight: 700, color: '#fff', letterSpacing: -0.5 }}>SFR3</span>
          <span style={{ fontSize: 14, color: '#8b8fa3' }}>Payment Processing</span>
        </div>
        <span style={{
          background: 'rgba(46,125,50,0.15)',
          color: '#66bb6a',
          padding: '4px 14px',
          borderRadius: 20,
          fontSize: 12,
          fontWeight: 600,
          letterSpacing: 0.5,
        }}>
          MVP DEMO
        </span>
      </div>

      {/* Admin section */}
      <div style={{ maxWidth: 1280, margin: '0 auto', padding: '24px 32px 0' }}>
        <Dashboard key={`dash-${refreshKey}`} />
        <div style={{ marginTop: 16 }}>
          <AdminPanel onAction={refresh} />
        </div>
      </div>

      {/* Divider */}
      <div style={{ borderTop: '1px solid #dde1e6', margin: '24px 0' }} />

      {/* Tenant section */}
      <div style={{ maxWidth: 1280, margin: '0 auto', padding: '0 32px 24px' }}>
        <TenantSelector
          tenants={tenants}
          selected={selectedTenant}
          onSelect={setSelectedTenant}
        />

        {selectedTenant && (
          <>
            <div style={{
              display: 'flex',
              gap: 4,
              marginBottom: 20,
              borderBottom: '2px solid #e0e0e0',
              paddingBottom: 0,
            }}>
              {(Object.keys(TAB_LABELS) as Tab[]).map(t => (
                <button
                  key={t}
                  onClick={() => setTab(t)}
                  style={{
                    padding: '10px 20px',
                    border: 'none',
                    borderBottom: tab === t ? '2px solid #1a73e8' : '2px solid transparent',
                    background: 'none',
                    cursor: 'pointer',
                    fontSize: 14,
                    fontWeight: tab === t ? 600 : 400,
                    color: tab === t ? '#1a73e8' : '#666',
                    marginBottom: -2,
                    transition: 'all 0.15s',
                  }}
                >
                  {TAB_LABELS[t]}
                </button>
              ))}
            </div>

            {tab === 'charges' && (
              <ChargeList
                key={`charges-${refreshKey}`}
                tenantId={selectedTenant.id}
                onPayment={refresh}
              />
            )}
            {tab === 'payments' && (
              <PaymentHistory
                key={`payments-${refreshKey}`}
                tenantId={selectedTenant.id}
                onRefund={refresh}
              />
            )}
            {tab === 'journal' && (
              <JournalEntries
                key={`journal-${refreshKey}`}
                tenantId={selectedTenant.id}
              />
            )}
            {tab === 'notifications' && (
              <NotificationList
                key={`notifs-${refreshKey}`}
                tenantId={selectedTenant.id}
              />
            )}
            {tab === 'audit' && (
              <AuditLogView
                key={`audit-${refreshKey}`}
                tenantId={selectedTenant.id}
              />
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default App;
