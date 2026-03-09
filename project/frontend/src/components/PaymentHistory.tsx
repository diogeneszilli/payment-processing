import React, { useState, useEffect } from 'react';
import { api, Payment } from '../api/client';
import Pagination, { PAGE_SIZE } from './Pagination';

const styles: Record<string, React.CSSProperties> = {
  section: { background: '#fff', borderRadius: 8, padding: 20, boxShadow: '0 1px 3px rgba(0,0,0,0.08)', marginBottom: 24 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '8px 12px', borderBottom: '2px solid #e0e0e0', fontSize: 13, color: '#666' },
  td: { padding: '10px 12px', borderBottom: '1px solid #f0f0f0', fontSize: 14 },
  btnRefund: { padding: '4px 10px', background: '#fff', color: '#e65100', border: '1px solid #e65100', borderRadius: 4, cursor: 'pointer', fontSize: 12 },
  msg: { marginTop: 8, marginBottom: 12, fontSize: 13, padding: '8px 12px', borderRadius: 4 },
};

function badge(color: string): React.CSSProperties {
  return { display: 'inline-block', padding: '2px 8px', borderRadius: 4, fontSize: 12, fontWeight: 600, background: color + '20', color };
}

const statusColor: Record<string, string> = {
  succeeded: '#2e7d32',
  failed: '#c62828',
  pending: '#e65100',
  processing: '#1565c0',
  refunded: '#4527a0',
};

function fmt(cents: number): string {
  return `$${(cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2 })}`;
}

interface Props {
  tenantId: string;
  onRefund: () => void;
}

export default function PaymentHistory({ tenantId, onRefund }: Props) {
  const [payments, setPayments] = useState<Payment[]>([]);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [refunding, setRefunding] = useState<string | null>(null);
  const [page, setPage] = useState(1);

  const loadData = () => {
    api.getPayments(tenantId).then(setPayments).catch(console.error);
  };

  useEffect(() => { loadData(); setPage(1); }, [tenantId]);

  const handleRefund = async (payment: Payment) => {
    setRefunding(payment.id);
    try {
      await api.refundPayment(payment.id);
      setMessage({ text: `Refund of ${fmt(payment.amount)} issued. Check Journal for reversal entries.`, ok: true });
      loadData();
      onRefund();
    } catch (err: any) {
      setMessage({ text: err.message, ok: false });
    } finally {
      setRefunding(null);
    }
  };

  return (
    <div style={styles.section}>
      <h3 style={{ marginBottom: 12 }}>Payment History</h3>
      {message && (
        <div style={{ ...styles.msg, background: message.ok ? '#e8f5e9' : '#ffebee', color: message.ok ? '#2e7d32' : '#c62828' }}>
          {message.text}
        </div>
      )}
      {payments.length === 0 ? (
        <p style={{ color: '#666', fontSize: 14 }}>No payments yet. Go to Charges tab and click "Pay Full".</p>
      ) : (
        <>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>Date</th>
                <th style={styles.th}>Amount</th>
                <th style={styles.th}>Status</th>
                <th style={styles.th}>Attempt</th>
                <th style={styles.th}>Fallback</th>
                <th style={styles.th}>Failure Reason</th>
                <th style={styles.th}>Idempotency Key</th>
                <th style={styles.th}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {payments.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map(p => (
                <tr key={p.id}>
                  <td style={styles.td}>{new Date(p.created_at).toLocaleString()}</td>
                  <td style={styles.td}>{fmt(p.amount)}</td>
                  <td style={styles.td}>
                    <span style={badge(statusColor[p.status] || '#666')}>{p.status}</span>
                  </td>
                  <td style={styles.td}>#{p.attempt_number}</td>
                  <td style={styles.td}>{p.is_fallback ? 'Yes' : '-'}</td>
                  <td style={styles.td}>{p.failure_reason || '-'}</td>
                  <td style={styles.td}>
                    <span style={{ fontSize: 11, fontFamily: 'monospace', color: '#999' }}>
                      {p.idempotency_key.length > 20 ? p.idempotency_key.slice(0, 20) + '...' : p.idempotency_key}
                    </span>
                  </td>
                  <td style={styles.td}>
                    {p.status === 'succeeded' && (
                      <button
                        style={styles.btnRefund}
                        disabled={refunding === p.id}
                        onClick={() => handleRefund(p)}
                      >
                        {refunding === p.id ? '...' : 'Refund'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pagination page={page} totalPages={Math.ceil(payments.length / PAGE_SIZE)} onPageChange={setPage} />
        </>
      )}
    </div>
  );
}
