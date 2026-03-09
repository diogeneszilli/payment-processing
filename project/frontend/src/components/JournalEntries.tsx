import React, { useState, useEffect } from 'react';
import { api, JournalEntry } from '../api/client';
import Pagination, { PAGE_SIZE } from './Pagination';

const styles: Record<string, React.CSSProperties> = {
  section: { background: '#fff', borderRadius: 8, padding: 20, boxShadow: '0 1px 3px rgba(0,0,0,0.08)', marginBottom: 24 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '8px 12px', borderBottom: '2px solid #e0e0e0', fontSize: 13, color: '#666' },
  td: { padding: '10px 12px', borderBottom: '1px solid #f0f0f0', fontSize: 14 },
  debit: { color: '#c62828', fontWeight: 600 },
  credit: { color: '#2e7d32', fontWeight: 600 },
  info: { fontSize: 13, color: '#666', marginBottom: 12, lineHeight: 1.5 },
};

function fmt(cents: number): string {
  return `$${(cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2 })}`;
}

interface Props {
  tenantId: string;
}

export default function JournalEntries({ tenantId }: Props) {
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [page, setPage] = useState(1);

  useEffect(() => {
    api.getJournal(tenantId, 100).then(setEntries).catch(console.error);
    setPage(1);
  }, [tenantId]);

  // Group entries by reference_id to show pairs
  const pairs: JournalEntry[][] = [];
  const seen = new Set<string>();
  for (const e of entries) {
    if (seen.has(e.reference_id)) continue;
    seen.add(e.reference_id);
    pairs.push(entries.filter(x => x.reference_id === e.reference_id));
  }

  return (
    <div style={styles.section}>
      <h3 style={{ marginBottom: 8 }}>Double-Entry Journal</h3>
      <div style={styles.info}>
        Every financial event creates a balanced pair: debit one account, credit another.
        Charge created = DR accounts_receivable / CR revenue.
        Payment received = DR cash / CR accounts_receivable.
        Refund issued = DR accounts_receivable / CR cash.
      </div>
      {entries.length === 0 ? (
        <p style={{ color: '#666', fontSize: 14 }}>No journal entries for this tenant yet. Process a payment to see entries.</p>
      ) : (
        <>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>Date</th>
                <th style={styles.th}>Reference</th>
                <th style={styles.th}>Type</th>
                <th style={styles.th}>Account</th>
                <th style={styles.th}>Amount</th>
                <th style={styles.th}>Balance After</th>
                <th style={styles.th}>Description</th>
              </tr>
            </thead>
            <tbody>
              {pairs.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((pair, pi) => (
                <React.Fragment key={pi}>
                  {pair.map((e, ei) => (
                    <tr key={e.id} style={ei === 0 && pi > 0 ? { borderTop: '2px solid #e0e0e0' } : undefined}>
                      <td style={styles.td}>{new Date(e.created_at).toLocaleString()}</td>
                      <td style={styles.td}>
                        <span style={{ fontSize: 11, fontFamily: 'monospace', color: '#999' }}>
                          {e.reference_id.length > 25 ? e.reference_id.slice(0, 25) + '...' : e.reference_id}
                        </span>
                      </td>
                      <td style={styles.td}>
                        <span style={e.entry_type === 'debit' ? styles.debit : styles.credit}>
                          {e.entry_type.toUpperCase()}
                        </span>
                      </td>
                      <td style={styles.td}>{e.account.replace(/_/g, ' ')}</td>
                      <td style={styles.td}>{fmt(e.amount)}</td>
                      <td style={styles.td}>{fmt(e.balance_after)}</td>
                      <td style={styles.td}>{e.description}</td>
                    </tr>
                  ))}
                </React.Fragment>
              ))}
            </tbody>
          </table>
          <Pagination page={page} totalPages={Math.ceil(pairs.length / PAGE_SIZE)} onPageChange={setPage} />
        </>
      )}
    </div>
  );
}
