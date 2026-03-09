import React, { useState, useEffect } from 'react';
import { api, Notification } from '../api/client';
import Pagination, { PAGE_SIZE } from './Pagination';

const typeStyles: Record<string, { bg: string; color: string }> = {
  payment_succeeded: { bg: '#e8f5e9', color: '#2e7d32' },
  payment_failed: { bg: '#ffebee', color: '#c62828' },
  late_fee: { bg: '#fff3e0', color: '#e65100' },
  refund: { bg: '#ede7f6', color: '#4527a0' },
  dispute: { bg: '#fce4ec', color: '#ad1457' },
  payment_plan: { bg: '#e3f2fd', color: '#1565c0' },
};

interface Props {
  tenantId: string;
}

export default function NotificationList({ tenantId }: Props) {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [page, setPage] = useState(1);

  const loadData = () => {
    api.getNotifications(tenantId).then(setNotifications).catch(console.error);
  };

  useEffect(() => { loadData(); setPage(1); }, [tenantId]);

  const markRead = async (id: string) => {
    await api.markNotificationRead(id);
    loadData();
  };

  return (
    <div style={{ background: '#fff', borderRadius: 8, padding: 20, boxShadow: '0 1px 3px rgba(0,0,0,0.08)', marginBottom: 24 }}>
      <h3 style={{ marginBottom: 8 }}>Notifications</h3>
      <div style={{ fontSize: 13, color: '#666', marginBottom: 12 }}>
        Automated notifications sent to the tenant for payment events, late fees, refunds, and disputes.
      </div>
      {notifications.length === 0 ? (
        <p style={{ color: '#666', fontSize: 14 }}>No notifications yet. Process a payment to generate notifications.</p>
      ) : (
        <>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {notifications.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map(n => {
              const style = typeStyles[n.type] || { bg: '#f5f5f5', color: '#666' };
              return (
                <div
                  key={n.id}
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: 12,
                    padding: '12px 16px',
                    borderRadius: 8,
                    background: n.read ? '#fafafa' : style.bg,
                    border: n.read ? '1px solid #eee' : `1px solid ${style.color}30`,
                    opacity: n.read ? 0.7 : 1,
                    transition: 'all 0.2s',
                  }}
                >
                  <div style={{
                    width: 8,
                    height: 8,
                    borderRadius: 4,
                    background: n.read ? '#ccc' : style.color,
                    marginTop: 6,
                    flexShrink: 0,
                  }} />
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <span style={{ fontWeight: 600, fontSize: 14, color: n.read ? '#999' : style.color }}>
                        {n.title}
                      </span>
                      <span style={{ fontSize: 11, color: '#999' }}>
                        {new Date(n.created_at).toLocaleString()}
                      </span>
                    </div>
                    <div style={{ fontSize: 13, color: n.read ? '#999' : '#444' }}>
                      {n.message}
                    </div>
                    <div style={{ marginTop: 6, display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{
                        display: 'inline-block',
                        padding: '1px 8px',
                        borderRadius: 4,
                        fontSize: 11,
                        fontWeight: 600,
                        background: style.color + '15',
                        color: style.color,
                      }}>
                        {n.type.replace(/_/g, ' ')}
                      </span>
                      {!n.read && (
                        <button
                          onClick={() => markRead(n.id)}
                          style={{
                            padding: '2px 8px',
                            border: '1px solid #ccc',
                            borderRadius: 4,
                            background: '#fff',
                            color: '#666',
                            fontSize: 11,
                            cursor: 'pointer',
                          }}
                        >
                          Mark read
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
          <Pagination page={page} totalPages={Math.ceil(notifications.length / PAGE_SIZE)} onPageChange={setPage} />
        </>
      )}
    </div>
  );
}
