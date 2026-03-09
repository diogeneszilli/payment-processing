import React, { useState, useEffect } from 'react';
import { api, DashboardStats } from '../api/client';

function fmt(cents: number): string {
  return `$${(cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2 })}`;
}

const styles: Record<string, React.CSSProperties> = {
  container: {
    background: '#fff',
    borderRadius: 10,
    padding: 20,
    boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
  },
  sectionLabel: {
    fontSize: 12,
    fontWeight: 600,
    color: '#999',
    textTransform: 'uppercase' as const,
    letterSpacing: 1,
    marginBottom: 16,
  },
  financialGrid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(4, 1fr)',
    gap: 16,
    marginBottom: 16,
  },
  operationalGrid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(3, 1fr)',
    gap: 12,
  },
  opCard: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: '8px 14px',
    background: '#f8f9fa',
    borderRadius: 6,
  },
  tagRow: {
    display: 'flex',
    flexWrap: 'wrap' as const,
    gap: 6,
  },
  tag: {
    fontSize: 11,
    padding: '2px 8px',
    borderRadius: 10,
    fontWeight: 500,
  },
};

function Tag({ label, count, color, bgColor }: {
  label: string; count: number; color: string; bgColor: string;
}) {
  if (count === 0) return null;
  return (
    <span style={{ ...styles.tag, color, background: bgColor }}>
      {count} {label}
    </span>
  );
}

export default function Dashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null);

  useEffect(() => {
    api.getStats().then(setStats).catch(console.error);
  }, []);

  if (!stats) return <div style={{ padding: 20, color: '#999' }}>Loading...</div>;

  const { charges, payments } = stats;

  return (
    <div style={styles.container}>
      <div style={styles.sectionLabel}>Portfolio Overview</div>

      {/* Financial row */}
      <div style={styles.financialGrid}>
        {[
          { label: 'Collected', value: fmt(stats.total_collected), color: '#2e7d32' },
          { label: 'Outstanding', value: fmt(stats.total_outstanding), color: '#e65100' },
          { label: 'Overdue', value: fmt(stats.total_overdue), color: '#c62828' },
          { label: 'Collection Rate', value: `${stats.collection_rate}%`, color: '#1565c0' },
        ].map(c => (
          <div key={c.label} style={{
            background: '#fafafa',
            borderRadius: 8,
            padding: '14px 16px',
            borderLeft: `3px solid ${c.color}`,
          }}>
            <div style={{ fontSize: 11, color: '#888', marginBottom: 4, textTransform: 'uppercase' as const, letterSpacing: 0.5 }}>{c.label}</div>
            <div style={{ fontSize: 22, fontWeight: 700, color: c.color }}>{c.value}</div>
          </div>
        ))}
      </div>

      {/* Operational row */}
      <div style={styles.operationalGrid}>
        <div style={styles.opCard}>
          <span style={{ fontSize: 13, color: '#666' }}>Charges</span>
          <div style={styles.tagRow}>
            <Tag label="paid" count={charges.paid} color="#2e7d32" bgColor="#e8f5e9" />
            <Tag label="pending" count={charges.pending} color="#e65100" bgColor="#fff3e0" />
            <Tag label="partial" count={charges.partially_paid} color="#f57f17" bgColor="#fffde7" />
            <Tag label="overdue" count={charges.overdue} color="#c62828" bgColor="#ffebee" />
            <Tag label="waived" count={charges.waived} color="#666" bgColor="#f0f0f0" />
          </div>
        </div>

        <div style={{
          ...styles.opCard,
          ...(payments.failed > 0 ? { background: '#fff8f8', border: '1px solid #ffcdd2' } : {}),
        }}>
          <span style={{ fontSize: 13, color: '#666' }}>Payments</span>
          <div style={styles.tagRow}>
            <Tag label="succeeded" count={payments.succeeded} color="#2e7d32" bgColor="#e8f5e9" />
            <Tag label="failed" count={payments.failed} color="#c62828" bgColor="#ffebee" />
            <Tag label="processing" count={payments.processing} color="#1565c0" bgColor="#e3f2fd" />
            <Tag label="refunded" count={payments.refunded} color="#6a1b9a" bgColor="#f3e5f5" />
          </div>
        </div>

        <div style={styles.opCard}>
          <span style={{ fontSize: 13, color: '#666' }}>Leases</span>
          <div style={styles.tagRow}>
            <Tag label="autopay" count={stats.autopay_leases} color="#1565c0" bgColor="#e3f2fd" />
            <Tag label="manual" count={stats.active_leases - stats.autopay_leases} color="#666" bgColor="#f0f0f0" />
          </div>
        </div>
      </div>
    </div>
  );
}
