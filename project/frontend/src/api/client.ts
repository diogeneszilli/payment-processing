const BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'Request failed');
  }
  return res.json();
}

export interface Tenant {
  id: string;
  external_id: string;
  first_name: string;
  last_name: string;
  email: string;
  status: string;
}

export interface Lease {
  id: string;
  tenant_id: string;
  property_id: string;
  monthly_rent: number;
  autopay_enabled: boolean;
  status: string;
}

export interface Charge {
  id: string;
  lease_id: string;
  type: string;
  description: string;
  amount: number;
  amount_display: string;
  billing_period: string;
  due_date: string;
  status: string;
}

export interface Payment {
  id: string;
  charge_id: string;
  tenant_id: string;
  amount: number;
  amount_display: string;
  status: string;
  attempt_number: number;
  is_fallback: boolean;
  failure_reason: string | null;
  failure_code: string | null;
  idempotency_key: string;
  created_at: string;
}

export interface PaymentMethod {
  id: string;
  tenant_id: string;
  type: string;
  last_four: string;
  bank_name: string | null;
  card_brand: string | null;
  is_default: boolean;
  fallback_enabled: boolean;
}

export interface JournalEntry {
  id: string;
  reference_id: string;
  entry_type: string;
  account: string;
  amount: number;
  amount_display: string;
  balance_after: number;
  description: string;
  created_at: string;
}

export interface AuditLog {
  id: string;
  actor_type: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  changes: Record<string, any> | null;
  created_at: string;
}

export interface Notification {
  id: string;
  tenant_id: string;
  type: string;
  title: string;
  message: string;
  read: boolean;
  created_at: string;
}

export interface ChargeBreakdown {
  pending: number;
  paid: number;
  partially_paid: number;
  overdue: number;
  waived: number;
}

export interface PaymentBreakdown {
  succeeded: number;
  failed: number;
  processing: number;
  refunded: number;
}

export interface DashboardStats {
  total_collected: number;
  total_collected_display: string;
  total_outstanding: number;
  total_outstanding_display: string;
  total_overdue: number;
  total_overdue_display: string;
  collection_rate: number;
  active_leases: number;
  autopay_leases: number;
  charges: ChargeBreakdown;
  payments: PaymentBreakdown;
}

export const api = {
  // Data
  getTenants: () => request<Tenant[]>('/tenants/'),
  getLeases: (tenantId?: string) =>
    request<Lease[]>(tenantId ? `/leases/?tenant_id=${tenantId}` : '/leases/'),
  getCharges: (tenantId?: string) =>
    request<Charge[]>(tenantId ? `/charges/?tenant_id=${tenantId}` : '/charges/'),
  getPayments: (tenantId?: string) =>
    request<Payment[]>(tenantId ? `/payments/?tenant_id=${tenantId}` : '/payments/'),
  getPaymentMethods: (tenantId: string) =>
    request<PaymentMethod[]>(`/payment-methods/?tenant_id=${tenantId}`),
  getJournal: (tenantId?: string, limit?: number) => {
    const params = new URLSearchParams();
    if (tenantId) params.set('tenant_id', tenantId);
    params.set('limit', String(limit || 100));
    return request<JournalEntry[]>(`/journal/?${params.toString()}`);
  },
  getAuditLogs: (tenantId?: string, limit?: number) => {
    const params = new URLSearchParams();
    if (tenantId) params.set('tenant_id', tenantId);
    params.set('limit', String(limit || 50));
    return request<AuditLog[]>(`/audit/?${params.toString()}`);
  },
  getStats: () => request<DashboardStats>('/dashboard/stats'),

  // Actions
  createPayment: (data: {
    charge_id: string;
    payment_method_id: string;
    amount: number;
    idempotency_key?: string;
  }) => request<Payment>('/payments/', { method: 'POST', body: JSON.stringify(data) }),

  refundPayment: (paymentId: string, amount?: number) =>
    request<Payment>(`/payments/${paymentId}/refund`, {
      method: 'POST',
      body: amount ? JSON.stringify({ amount }) : '{}',
    }),

  createPaymentPlan: (chargeId: string, installments: number) =>
    request<Charge[]>(`/charges/${chargeId}/payment-plan`, {
      method: 'POST',
      body: JSON.stringify({ installments }),
    }),

  getNotifications: (tenantId?: string) =>
    request<Notification[]>(tenantId ? `/notifications/?tenant_id=${tenantId}` : '/notifications/'),

  markNotificationRead: (id: string) =>
    request<Notification>(`/notifications/${id}/read`, { method: 'POST' }),

  // Admin triggers
  generateRentCharges: () =>
    request<any>('/admin/generate-rent-charges', { method: 'POST' }),
  applyLateFees: () =>
    request<any>('/admin/apply-late-fees', { method: 'POST' }),
  retryFailedPayments: () =>
    request<any>('/admin/retry-failed-payments', { method: 'POST' }),
  processAutopay: () =>
    request<any>('/admin/process-autopay', { method: 'POST' }),

  // Setup scenarios
  setupRentCharges: () =>
    request<any>('/admin/setup/rent-charges', { method: 'POST' }),
  setupLateFees: () =>
    request<any>('/admin/setup/late-fees', { method: 'POST' }),
  setupFailedPayment: () =>
    request<any>('/admin/setup/failed-payment', { method: 'POST' }),
  setupAutopay: () =>
    request<any>('/admin/setup/autopay', { method: 'POST' }),
};
