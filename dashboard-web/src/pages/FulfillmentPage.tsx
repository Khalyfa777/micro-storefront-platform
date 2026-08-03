import { useCallback, useEffect, useMemo, useState } from "react";
import "../fulfillment-workspace.css";

type ApiFetch = (path: string, options?: RequestInit) => Promise<unknown>;

type QueueItem = {
  job_id: string;
  order_id: string;
  order_number: string;
  order_status: string;
  payment_status: string;
  fulfillment_status: string;
  product_name: string;
  customer_name: string;
  customer_phone: string;
  customer_email?: string | null;
  fulfillment_mode: string;
  state: string;
  workflow_step: string;
  urgency: string;
  action_required: string;
  action_due_at?: string | null;
  expires_at?: string | null;
  created_at: string;
  updated_at: string;
};

type CustomerField = {
  field_key: string;
  label: string;
  field_type: string;
  is_required: boolean;
  is_sensitive: boolean;
  has_value: boolean;
  value?: unknown;
};

type JobDetail = {
  queue_item: QueueItem;
  customer_fields: CustomerField[];
  customer_instructions?: string | null;
  seller_instructions?: string | null;
  failure_reason?: string | null;
  internal_note_count: number;
  events: Array<{
    id: string;
    actor_type: string;
    event_type: string;
    from_state?: string | null;
    to_state?: string | null;
    metadata: Record<string, unknown>;
    created_at: string;
  }>;
};

type Alert = {
  alert_type: string;
  severity: string;
  title: string;
  detail: string;
  job_id?: string | null;
};

type Notification = {
  id: string;
  order_id: string;
  channel: string;
  recipient: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  failure_reason?: string | null;
  payload: Record<string, unknown>;
  created_at: string;
};

type FulfillmentPageProps = {
  selectedStoreId: string | null;
  apiFetch: ApiFetch;
};

const queueViews = [
  ["all", "All paid"],
  ["new", "New paid"],
  ["awaiting", "Awaiting fulfilment"],
  ["customer", "Customer information"],
  ["seller", "Seller action"],
  ["partial", "Partially fulfilled"],
  ["fulfilled", "Fulfilled"],
  ["attention", "Needs attention"],
  ["expired", "Expired assisted"],
] as const;

function formatDate(value?: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function matchesView(item: QueueItem, view: string) {
  if (view === "all") return item.payment_status === "paid";
  if (view === "new") return item.payment_status === "paid" && item.state === "pending";
  if (view === "customer") return item.action_required === "customer_information" || item.action_required === "customer_action";
  if (view === "seller") return item.action_required === "seller_action" || item.action_required === "seller_code" || item.action_required === "inventory";
  if (view === "partial") return item.fulfillment_status === "delivered" && item.state !== "completed";
  if (view === "fulfilled") return ["completed", "delivered"].includes(item.state);
  if (view === "attention") return ["failed", "expired"].includes(item.state) || item.action_required === "needs_attention";
  if (view === "expired") return item.state === "expired";
  return !["completed", "delivered", "cancelled", "failed", "expired"].includes(item.state);
}

export function FulfillmentPage({ selectedStoreId, apiFetch }: FulfillmentPageProps) {
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [view, setView] = useState("all");
  const [mode, setMode] = useState("");
  const payment = "paid";
  const [orderStatus, setOrderStatus] = useState("");
  const [fulfillmentStatus, setFulfillmentStatus] = useState("");
  const [product, setProduct] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [urgency, setUrgency] = useState("");
  const [actionRequired, setActionRequired] = useState("");
  const [customer, setCustomer] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadWorkspace = useCallback(async () => {
    if (!selectedStoreId) return;
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (mode) params.set("fulfillment_mode", mode);
      if (payment) params.set("payment_status", payment);
      if (orderStatus) params.set("order_status", orderStatus);
      if (fulfillmentStatus) params.set("fulfillment_status", fulfillmentStatus);
      if (product.trim()) params.set("product", product.trim());
      if (dateFrom) params.set("date_from", new Date(`${dateFrom}T00:00:00`).toISOString());
      if (dateTo) params.set("date_to", new Date(`${dateTo}T23:59:59`).toISOString());
      if (urgency) params.set("urgency", urgency);
      if (actionRequired) params.set("action_required", actionRequired);
      if (customer.trim()) params.set("customer", customer.trim());
      const query = params.toString();
      const [queueData, alertData, notificationData] = await Promise.all([
        apiFetch(`/stores/${selectedStoreId}/fulfillment/queue${query ? `?${query}` : ""}`),
        apiFetch(`/stores/${selectedStoreId}/fulfillment/alerts`),
        apiFetch(`/stores/${selectedStoreId}/notifications?limit=50`),
      ]);
      setQueue(Array.isArray(queueData) ? queueData as QueueItem[] : []);
      setAlerts(Array.isArray(alertData) ? alertData as Alert[] : []);
      setNotifications(Array.isArray(notificationData) ? notificationData as Notification[] : []);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load fulfilment workspace.");
    } finally {
      setLoading(false);
    }
  }, [actionRequired, apiFetch, customer, dateFrom, dateTo, fulfillmentStatus, mode, orderStatus, payment, product, selectedStoreId, urgency]);

  useEffect(() => {
    const initialLoadTimer = window.setTimeout(() => {
      void loadWorkspace();
    }, 0);

    return () => window.clearTimeout(initialLoadTimer);
  }, [loadWorkspace]);

  const filteredQueue = useMemo(
    () => queue.filter((item) => matchesView(item, view)),
    [queue, view],
  );

  async function openJob(jobId: string) {
    if (!selectedStoreId) return;
    setError("");
    try {
      const data = await apiFetch(`/stores/${selectedStoreId}/fulfillment/jobs/${jobId}/operations`);
      setDetail(data as JobDetail);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load fulfilment detail.");
    }
  }

  async function sellerAction(action: string, payload?: Record<string, unknown>) {
    if (!selectedStoreId || !detail) return;
    try {
      await apiFetch(
        `/stores/${selectedStoreId}/fulfillment/jobs/${detail.queue_item.job_id}/actions`,
        {
          method: "POST",
          body: JSON.stringify({ action, delivery_payload: payload || null }),
        },
      );
      await openJob(detail.queue_item.job_id);
      await loadWorkspace();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Fulfilment action failed.");
    }
  }

  async function promptDelivery(kind: string) {
    const raw = window.prompt(
      kind === "fail" || kind === "cancel"
        ? `Enter the ${kind === "fail" ? "failure" : "cancellation"} reason`
        : "Enter secure delivery data as JSON, for example {\"code\":\"123456\"}",
    );
    if (!raw) return;
    if (kind === "fail" || kind === "cancel") {
      await sellerAction(kind, { reason: raw });
      return;
    }
    try {
      const payload = JSON.parse(raw) as Record<string, unknown>;
      await sellerAction(kind, payload);
    } catch {
      setError("Delivery data must be valid JSON.");
    }
  }

  async function assignInventory() {
    if (!selectedStoreId || !detail) return;
    const inventoryItemId = window.prompt("Enter the inventory item UUID");
    if (!inventoryItemId) return;
    await apiFetch(
      `/stores/${selectedStoreId}/fulfillment/jobs/${detail.queue_item.job_id}/inventory/assign`,
      { method: "POST", body: JSON.stringify({ inventory_item_id: inventoryItemId }) },
    );
    await openJob(detail.queue_item.job_id);
    await loadWorkspace();
  }

  async function requestCustomerInformation() {
    if (!selectedStoreId || !detail) return;
    const missingKeys = detail.customer_fields
      .filter((field) => !field.has_value)
      .map((field) => field.field_key);
    const rawKeys = window.prompt(
      "Enter configured field keys, separated by commas",
      missingKeys.join(", "),
    );
    if (!rawKeys) return;
    const fieldKeys = Array.from(
      new Set(
        rawKeys
          .split(",")
          .map((value) => value.trim().toLowerCase())
          .filter(Boolean),
      ),
    );
    if (fieldKeys.length === 0) {
      setError("Select at least one configured customer information field.");
      return;
    }
    const message = window.prompt(
      "Optional message shown to the customer",
      "Please provide the requested information to continue fulfilment.",
    );
    try {
      await apiFetch(
        `/stores/${selectedStoreId}/fulfillment/jobs/${detail.queue_item.job_id}/customer-information/request`,
        {
          method: "POST",
          body: JSON.stringify({ field_keys: fieldKeys, message: message || null }),
        },
      );
      await openJob(detail.queue_item.job_id);
      await loadWorkspace();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not request customer information.");
    }
  }

  async function addNote() {
    if (!selectedStoreId || !detail) return;
    const note = window.prompt("Add an internal audit note");
    if (!note) return;
    await apiFetch(
      `/stores/${selectedStoreId}/fulfillment/jobs/${detail.queue_item.job_id}/audit-notes`,
      { method: "POST", body: JSON.stringify({ note }) },
    );
    await openJob(detail.queue_item.job_id);
  }

  async function revealField(fieldKey: string) {
    if (!selectedStoreId || !detail) return;
    try {
      const result = await apiFetch(
        `/stores/${selectedStoreId}/fulfillment/jobs/${detail.queue_item.job_id}/customer-fields/${fieldKey}/reveal`,
        { method: "POST" },
      );
      const revealed = result as { value: unknown };
      window.alert(`${fieldKey}: ${String(revealed.value)}`);
      await openJob(detail.queue_item.job_id);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not reveal customer information.");
    }
  }

  async function retryNotification(id: string) {
    if (!selectedStoreId) return;
    await apiFetch(`/stores/${selectedStoreId}/notifications/${id}/retry`, { method: "POST" });
    await loadWorkspace();
  }

  if (!selectedStoreId) {
    return <section className="fulfillment-empty">Select a store to manage fulfilment.</section>;
  }

  return (
    <section className="fulfillment-workspace">
      <header className="fulfillment-hero">
        <div>
          <p className="eyebrow">TG Digital Hub operations</p>
          <h2>Fulfilment workspace</h2>
          <p>Paid orders, customer actions, secure delivery, inventory and notification controls.</p>
        </div>
        <button type="button" className="primary-action" onClick={() => void loadWorkspace()} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </header>

      {error && <div className="fulfillment-error" role="alert">{error}</div>}

      <div className="fulfillment-alert-strip" aria-label="Operational alerts">
        {alerts.length === 0 ? (
          <div className="alert-card calm"><strong>No active alerts</strong><span>Inventory and delivery operations look stable.</span></div>
        ) : (
          alerts.slice(0, 6).map((alert, index) => (
            <button key={`${alert.alert_type}-${index}`} type="button" className={`alert-card ${alert.severity}`} onClick={() => alert.job_id && void openJob(alert.job_id)}>
              <strong>{alert.title}</strong><span>{alert.detail}</span>
            </button>
          ))
        )}
      </div>

      <div className="fulfillment-layout">
        <div className="fulfillment-main">
          <div className="queue-tabs">
            {queueViews.map(([key, label]) => (
              <button key={key} type="button" className={view === key ? "active" : ""} onClick={() => setView(key)}>
                {label}
              </button>
            ))}
          </div>

          <div className="fulfillment-filters">
            <input value={customer} onChange={(event) => setCustomer(event.target.value)} onKeyDown={(event) => event.key === "Enter" && void loadWorkspace()} placeholder="Customer, phone or order" />
            <select value={mode} onChange={(event) => setMode(event.target.value)}>
              <option value="">All modes</option>
              <option value="INSTANT_CODE">Instant code</option>
              <option value="INSTANT_PIN_PAIR">PIN pair</option>
              <option value="INSTANT_LINK">Instant link</option>
              <option value="MANUAL_INVITATION">Manual invitation</option>
              <option value="MANUAL_ACCOUNT_SETUP">Account setup</option>
              <option value="SHARED_CAPACITY">Shared capacity</option>
              <option value="LIVE_ASSISTED_FULFILLMENT">Assisted verification</option>
              <option value="CUSTOM_MANUAL">Custom manual</option>
            </select>
            <input value={product} onChange={(event) => setProduct(event.target.value)} placeholder="Product" />
            <select value={orderStatus} onChange={(event) => setOrderStatus(event.target.value)}><option value="">All order statuses</option><option value="pending">Pending</option><option value="paid">Paid</option><option value="processing">Processing</option><option value="completed">Completed</option><option value="cancelled">Cancelled</option></select>
            <select value={fulfillmentStatus} onChange={(event) => setFulfillmentStatus(event.target.value)}><option value="">All fulfilment statuses</option><option value="awaiting_fulfillment">Awaiting fulfilment</option><option value="awaiting_customer_information">Customer information</option><option value="awaiting_customer_action">Customer action</option><option value="processing">Processing</option><option value="delivered">Delivered</option><option value="completed">Completed</option><option value="failed">Failed</option></select>
            <input type="date" aria-label="From date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} />
            <input type="date" aria-label="To date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} />
            <select value={urgency} onChange={(event) => setUrgency(event.target.value)}>
              <option value="">All urgency</option><option value="URGENT">Urgent</option><option value="HIGH">High</option><option value="NORMAL">Normal</option><option value="LOW">Low</option>
            </select>
            <select value={actionRequired} onChange={(event) => setActionRequired(event.target.value)}>
              <option value="">All actions</option><option value="customer_information">Customer information</option><option value="customer_action">Customer action</option><option value="seller_action">Seller action</option><option value="seller_code">Seller code</option><option value="inventory">Inventory</option><option value="needs_attention">Needs attention</option>
            </select>
            <button type="button" onClick={() => void loadWorkspace()}>Apply</button>
          </div>

          <div className="queue-list">
            {filteredQueue.length === 0 ? (
              <div className="queue-empty">No fulfilment jobs match this view.</div>
            ) : filteredQueue.map((item) => (
              <button key={item.job_id} type="button" className={detail?.queue_item.job_id === item.job_id ? "queue-row selected" : "queue-row"} onClick={() => void openJob(item.job_id)}>
                <div><strong>{item.order_number}</strong><span>{item.customer_name} · {item.product_name}</span></div>
                <div><span className={`status-pill ${item.state}`}>{item.state.replaceAll("_", " ")}</span><small>{item.action_required.replaceAll("_", " ")}</small></div>
                <div><span>{item.fulfillment_mode.replaceAll("_", " ")}</span><small>{formatDate(item.action_due_at || item.created_at)}</small></div>
              </button>
            ))}
          </div>
        </div>

        <aside className="fulfillment-detail">
          {!detail ? <div className="detail-empty"><h3>Select an order</h3><p>Open a queue item to view its secure actions and audit history.</p></div> : (
            <>
              <div className="detail-heading"><div><p className="eyebrow">{detail.queue_item.order_number}</p><h3>{detail.queue_item.product_name}</h3><p>{detail.queue_item.customer_name} · {detail.queue_item.customer_phone}</p></div><button type="button" onClick={() => setDetail(null)}>×</button></div>
              <div className="detail-status"><span className={`status-pill ${detail.queue_item.state}`}>{detail.queue_item.state}</span><span>{detail.queue_item.workflow_step.replaceAll("_", " ")}</span></div>
              {detail.failure_reason && <div className="fulfillment-error">{detail.failure_reason}</div>}
              <div className="detail-actions">
                <button type="button" onClick={() => void assignInventory()}>Assign inventory</button>
                <button type="button" onClick={() => void promptDelivery("provide_delivery")}>Provide delivery</button>
                <button type="button" onClick={() => void promptDelivery("provide_temporary_code")}>Provide timed code</button>
                <button type="button" onClick={() => void promptDelivery("provide_account_identifier")}>Provide account</button>
                <button type="button" onClick={() => void promptDelivery("provide_phone_number")}>Assign phone number</button>
                <button type="button" onClick={() => void sellerAction("mark_invitation_sent")}>Invitation sent</button>
                <button type="button" onClick={() => void sellerAction("record_account_setup")}>Account setup recorded</button>
                <button type="button" onClick={() => void requestCustomerInformation()}>Request customer info</button>
                <button type="button" onClick={() => void sellerAction("revoke_delivery")}>Revoke delivery access</button>
                <button type="button" onClick={() => void sellerAction("complete")}>Mark complete</button>
                <button type="button" onClick={() => void promptDelivery("fail")}>Fail with reason</button>
                <button type="button" onClick={() => void promptDelivery("cancel")}>Cancel with reason</button>
                <button type="button" onClick={() => void addNote()}>Add audit note</button>
              </div>
              <section className="detail-section"><h4>Customer information</h4>{detail.customer_fields.length === 0 ? <p>No fulfilment fields configured.</p> : detail.customer_fields.map((field) => <div className="field-row" key={field.field_key}><div><strong>{field.label}</strong><span>{field.has_value ? field.is_sensitive ? "Stored securely" : String(field.value ?? "Provided") : field.is_required ? "Required" : "Optional"}</span></div>{field.has_value && <button type="button" onClick={() => void revealField(field.field_key)}>Reveal</button>}</div>)}</section>
              <section className="detail-section"><h4>Audit trail</h4>{detail.events.slice().reverse().map((event) => <div className="audit-row" key={event.id}><strong>{event.event_type.replaceAll("_", " ")}</strong><span>{event.actor_type} · {formatDate(event.created_at)}</span></div>)}</section>
            </>
          )}
        </aside>
      </div>

      <section className="notification-panel">
        <div><p className="eyebrow">Durable outbox</p><h3>Seller notifications</h3></div>
        <button type="button" onClick={async () => { await apiFetch(`/stores/${selectedStoreId}/notifications/dispatch-due`, { method: "POST", body: JSON.stringify({ limit: 10 }) }); await loadWorkspace(); }}>Dispatch due</button>
        <div className="notification-list">{notifications.length === 0 ? <p>No notification records yet.</p> : notifications.map((notification) => <div className="notification-row" key={notification.id}><div><strong>{String(notification.payload.order_number || "Order")}</strong><span>{notification.channel} · {notification.status} · {notification.attempt_count}/{notification.max_attempts}</span>{notification.failure_reason && <small>{notification.failure_reason}</small>}</div>{["retry", "dead_letter"].includes(notification.status) && <button type="button" onClick={() => void retryNotification(notification.id)}>Retry</button>}</div>)}</div>
      </section>
    </section>
  );
}
