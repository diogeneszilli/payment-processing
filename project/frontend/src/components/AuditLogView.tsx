import React, { useState, useEffect } from 'react';
import { api, AuditLog } from '../api/client';
import Pagination, { PAGE_SIZE } from './Pagination';

const styles: Record<string, React.CSSProperties> = {
  section: { background: '#fff', borderRadius: 8, padding: 20, boxShadow: '0 1px 3px rgba(0,0,0,0.08)', marginBottom: 24 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '8px 12px', borderBottom: '2px solid #e0e0e0', fontSize: 13, color: '#666' },
  td: { padding: '10px 12px', borderBottom: '1px solid #f0f0f0', fontSize: 14 },
  info: { fontSize: 13, color: '#666', marginBottom: 12 },
};

function badge(color: string): React.CSSProperties {
  return { display: 'inline-block', padding: '2px 8px', borderRadius: 4, fontSize: 12, fontWeight: 600, background: color + '20', color };
}

const actionColor: Record<string, string> = {
  'charge.created': '#1565c0',
  'charge.late_fee_created': '#e65100',
  'charge.payment_plan_created': '#6a1b9a',
  'payment.succeeded': '#2e7d32',
  'payment.failed': '#c62828',
  'payment.processing': '#f9a825',
  'payment.refunded': '#4527a0',
};

interface Props {
  tenantId: string;
}

export default function AuditLogView({ tenantId }: Props) {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [page, setPage] = useState(1);

  useEffect(() => {
    api.getAuditLogs(tenantId, 100).then(setLogs).catch(console.error);
    setPage(1);
  }, [tenantId]);

  return (
    <div style={styles.section}>
      <h3 style={{ marginBottom: 8 }}>Audit Log</h3>
      <div style={styles.info}>
        Append-only audit trail. Every action is recorded with actor, resource, and changes. Cannot be modified or deleted.
      </div>
      {logs.length === 0 ? (
        <p style={{ color: '#666', fontSize: 14 }}>No audit entries yet. Process a payment to generate audit entries.</p>
      ) : (
        <>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>Timestamp</th>
                <th style={styles.th}>Actor</th>
                <th style={styles.th}>Action</th>
                <th style={styles.th}>Resource</th>
                <th style={styles.th}>Changes</th>
              </tr>
            </thead>
            <tbody>
              {logs.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map(log => (
                <tr key={log.id}>
                  <td style={styles.td}>{new Date(log.created_at).toLocaleString()}</td>
                  <td style={styles.td}>
                    <span style={{ fontSize: 12 }}>
                      {log.actor_type}:{log.actor_id}
                    </span>
                  </td>
                  <td style={styles.td}>
                    <span style={badge(actionColor[log.action] || '#666')}>
                      {log.action}
                    </span>
                  </td>
                  <td style={styles.td}>
                    <span style={{ fontSize: 12 }}>{log.resource_type}</span>
                    <br />
                    <span style={{ fontSize: 11, fontFamily: 'monospace', color: '#999' }}>
                      {log.resource_id.slice(0, 12)}...
                    </span>
                  </td>
                  <td style={styles.td}>
                    {log.changes ? (
                      <span style={{ fontSize: 12, fontFamily: 'monospace' }}>
                        {Object.entries(log.changes).map(([k, v]) => `${k}: ${v}`).join(', ')}
                      </span>
                    ) : '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pagination page={page} totalPages={Math.ceil(logs.length / PAGE_SIZE)} onPageChange={setPage} />
        </>
      )}
    </div>
  );
}
