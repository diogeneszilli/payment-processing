import React, { useState, useEffect } from 'react';
import { api, Charge, PaymentMethod } from '../api/client';
import Pagination, { PAGE_SIZE } from './Pagination';

const styles: Record<string, React.CSSProperties> = {
  section: { background: '#fff', borderRadius: 8, padding: 20, boxShadow: '0 1px 3px rgba(0,0,0,0.08)', marginBottom: 24 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '8px 12px', borderBottom: '2px solid #e0e0e0', fontSize: 13, color: '#666' },
  td: { padding: '10px 12px', borderBottom: '1px solid #f0f0f0', fontSize: 14 },
  btn: { padding: '5px 10px', background: '#1a73e8', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 12 },
  btnFail: { padding: '5px 10px', background: '#c62828', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 12, marginLeft: 4 },
  btnSecondary: { padding: '5px 10px', background: '#fff', color: '#1a73e8', border: '1px solid #1a73e8', borderRadius: 4, cursor: 'pointer', fontSize: 12, marginLeft: 4 },
  btnPlan: { padding: '5px 10px', background: '#fff', color: '#7b1fa2', border: '1px solid #7b1fa2', borderRadius: 4, cursor: 'pointer', fontSize: 12, marginLeft: 4 },
  btnDisabled: { padding: '5px 10px', background: '#ccc', color: '#666', border: 'none', borderRadius: 4, fontSize: 12 },
  msg: { marginTop: 8, marginBottom: 12, fontSize: 13, padding: '8px 12px', borderRadius: 4 },
  methodInfo: { fontSize: 12, color: '#666', marginBottom: 12 },
};

function badge(color: string): React.CSSProperties {
  return { display: 'inline-block', padding: '2px 8px', borderRadius: 4, fontSize: 12, fontWeight: 600, background: color + '20', color };
}

const statusColor: Record<string, string> = {
  pending: '#e65100',
  paid: '#2e7d32',
  overdue: '#c62828',
  partially_paid: '#f9a825',
  waived: '#666',
};

function fmt(cents: number): string {
  return `$${(cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2 })}`;
}

interface Props {
  tenantId: string;
  onPayment: () => void;
}

export default function ChargeList({ tenantId, onPayment }: Props) {
  const [charges, setCharges] = useState<Charge[]>([]);
  const [methods, setMethods] = useState<PaymentMethod[]>([]);
  const [paying, setPaying] = useState<string | null>(null);
  const [messages, setMessages] = useState<{ text: string; ok: boolean }[]>([]);
  const [page, setPage] = useState(1);
  const [partialId, setPartialId] = useState<string | null>(null);
  const [partialAmount, setPartialAmount] = useState('');
  const [planId, setPlanId] = useState<string | null>(null);
  const [planCount, setPlanCount] = useState('3');

  const loadData = () => {
    api.getCharges(tenantId).then(setCharges);
    api.getPaymentMethods(tenantId).then(setMethods);
  };

  useEffect(() => { loadData(); setPage(1); }, [tenantId]);

  const defaultMethod = methods.find(m => m.is_default);
  const fallbackMethod = methods.find(m => m.fallback_enabled && !m.is_default);

  const handlePay = async (charge: Charge, forceFailAmount?: boolean, customAmount?: number) => {
    if (!defaultMethod) {
      setMessages([{ text: 'No default payment method found', ok: false }]);
      return;
    }

    setPaying(charge.id);
    let amount: number;
    if (customAmount) {
      amount = customAmount;
    } else if (forceFailAmount) {
      amount = Math.floor(charge.amount / 100) * 100 + 99;
    } else {
      amount = charge.amount;
    }

    try {
      const payment = await api.createPayment({
        charge_id: charge.id,
        payment_method_id: defaultMethod.id,
        amount,
      });

      const newMsg = payment.status === 'succeeded'
        ? { text: `Payment succeeded! ${fmt(amount)} via ${defaultMethod.type} ...${defaultMethod.last_four}`, ok: true }
        : { text: `Payment failed: ${payment.failure_reason || payment.failure_code || 'Unknown'} (attempt #${payment.attempt_number})`, ok: false };

      setMessages(prev => [newMsg, ...prev]);
      setPartialId(null);
      setPartialAmount('');
      loadData();
      onPayment();
    } catch (err: any) {
      if (err.message.includes('already in progress')) {
        setMessages(prev => [{ text: 'Idempotency: Payment already in progress (duplicate blocked)', ok: false }, ...prev]);
      } else {
        setMessages(prev => [{ text: err.message, ok: false }, ...prev]);
      }
    } finally {
      setPaying(null);
    }
  };

  const handlePaymentPlan = async (charge: Charge, count: number) => {
    setPaying(charge.id);
    try {
      const installments = await api.createPaymentPlan(charge.id, count);
      setMessages(prev => [{
        text: `Payment plan created: ${installments.length} installments of ${fmt(installments[0].amount)} each`,
        ok: true,
      }, ...prev]);
      setPlanId(null);
      setPlanCount('3');
      loadData();
      onPayment();
    } catch (err: any) {
      setMessages(prev => [{ text: err.message, ok: false }, ...prev]);
    } finally {
      setPaying(null);
    }
  };

  return (
    <div style={styles.section}>
      <h3 style={{ marginBottom: 8 }}>Charges</h3>
      {defaultMethod && (
        <div style={styles.methodInfo}>
          Default: {defaultMethod.type.toUpperCase()} ...{defaultMethod.last_four}
          {defaultMethod.bank_name && ` (${defaultMethod.bank_name})`}
          {fallbackMethod && ` | Fallback: ${fallbackMethod.type.toUpperCase()} ...${fallbackMethod.last_four}`}
        </div>
      )}
      {messages.slice(0, 5).map((m, i) => (
        <div key={i} style={{ ...styles.msg, background: m.ok ? '#e8f5e9' : '#ffebee', color: m.ok ? '#2e7d32' : '#c62828' }}>
          {m.text}
        </div>
      ))}
      <table style={styles.table}>
        <thead>
          <tr>
            <th style={styles.th}>Period</th>
            <th style={styles.th}>Type</th>
            <th style={styles.th}>Amount</th>
            <th style={styles.th}>Due Date</th>
            <th style={styles.th}>Status</th>
            <th style={styles.th}>Actions</th>
          </tr>
        </thead>
        <tbody>
          {charges.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map(c => (
            <React.Fragment key={c.id}>
              <tr>
                <td style={styles.td}>{c.billing_period || '-'}</td>
                <td style={styles.td}>{c.type}</td>
                <td style={styles.td}>{fmt(c.amount)}</td>
                <td style={styles.td}>{c.due_date}</td>
                <td style={styles.td}>
                  <span style={badge(statusColor[c.status] || '#666')}>{c.status}</span>
                </td>
                <td style={styles.td}>
                  {(c.status === 'pending' || c.status === 'overdue' || c.status === 'partially_paid') && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center' }}>
                      <button
                        style={paying === c.id ? styles.btnDisabled : styles.btn}
                        disabled={paying === c.id}
                        onClick={() => handlePay(c)}
                      >
                        {paying === c.id ? '...' : 'Pay Full'}
                      </button>
                      <button
                        style={paying === c.id ? styles.btnDisabled : styles.btnSecondary}
                        disabled={paying === c.id}
                        onClick={() => setPartialId(partialId === c.id ? null : c.id)}
                      >
                        Partial
                      </button>
                      <button
                        style={paying === c.id ? styles.btnDisabled : styles.btnPlan}
                        disabled={paying === c.id}
                        onClick={() => setPlanId(planId === c.id ? null : c.id)}
                      >
                        Payment Plan
                      </button>
                      <button
                        style={paying === c.id ? styles.btnDisabled : styles.btnFail}
                        disabled={paying === c.id}
                        onClick={() => handlePay(c, true)}
                        title="Force mock Stripe decline"
                      >
                        Force Fail
                      </button>
                    </div>
                  )}
                </td>
              </tr>
              {partialId === c.id && (
                <tr>
                  <td colSpan={6} style={{ ...styles.td, background: '#f8f9fa' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ fontSize: 13, color: '#666' }}>Amount (cents):</span>
                      <input
                        type="number"
                        value={partialAmount}
                        onChange={e => setPartialAmount(e.target.value)}
                        placeholder={String(Math.floor(c.amount / 2))}
                        style={{ width: 120, padding: '4px 8px', border: '1px solid #ccc', borderRadius: 4, fontSize: 13 }}
                      />
                      <button
                        style={styles.btn}
                        disabled={!partialAmount || paying === c.id}
                        onClick={() => handlePay(c, false, parseInt(partialAmount))}
                      >
                        Pay {partialAmount ? fmt(parseInt(partialAmount)) : '...'}
                      </button>
                      <button
                        style={{ ...styles.btnSecondary, marginLeft: 0 }}
                        onClick={() => { setPartialId(null); setPartialAmount(''); }}
                      >
                        Cancel
                      </button>
                    </div>
                  </td>
                </tr>
              )}
              {planId === c.id && (
                <tr>
                  <td colSpan={6} style={{ ...styles.td, background: '#f3e5f5' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ fontSize: 13, color: '#666' }}>Split into</span>
                      <select
                        value={planCount}
                        onChange={e => setPlanCount(e.target.value)}
                        style={{ padding: '4px 8px', border: '1px solid #ccc', borderRadius: 4, fontSize: 13 }}
                      >
                        {[2, 3, 4, 6, 12].map(n => (
                          <option key={n} value={n}>{n} installments ({fmt(Math.ceil(c.amount / n))} each)</option>
                        ))}
                      </select>
                      <button
                        style={{ ...styles.btnPlan, marginLeft: 0 }}
                        disabled={paying === c.id}
                        onClick={() => handlePaymentPlan(c, parseInt(planCount))}
                      >
                        Create Plan
                      </button>
                      <button
                        style={{ ...styles.btnSecondary, marginLeft: 0 }}
                        onClick={() => { setPlanId(null); setPlanCount('3'); }}
                      >
                        Cancel
                      </button>
                    </div>
                  </td>
                </tr>
              )}
            </React.Fragment>
          ))}
          {charges.length === 0 && (
            <tr><td style={styles.td} colSpan={6}>No charges found for this tenant.</td></tr>
          )}
        </tbody>
      </table>
      <Pagination page={page} totalPages={Math.ceil(charges.length / PAGE_SIZE)} onPageChange={setPage} />
    </div>
  );
}
