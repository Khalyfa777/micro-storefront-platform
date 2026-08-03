"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { resolveStorefrontApiBaseUrl } from "../lib/api-url";

const API_URL = resolveStorefrontApiBaseUrl();
const TOKEN_KEY = "storeplug_delivery_token";

type CustomerField = {
  field_key: string;
  label: string;
  field_type: string;
  is_required: boolean;
  is_sensitive: boolean;
  validation_rules: Record<string, unknown>;
  has_value: boolean;
  value?: unknown;
};

type DeliveryItem = {
  job_id: string;
  mode: string;
  state: string;
  workflow_step: string;
  customer_instructions?: string | null;
  delivery_available: boolean;
  expires_at?: string | null;
  customer_fields: CustomerField[];
  actions: string[];
};

type DeliveryStatus = {
  order_number: string;
  payment_status: string;
  fulfillment_status: string;
  items: DeliveryItem[];
};

type RevealedItem = {
  job_id: string;
  delivery_payload?: Record<string, unknown> | null;
  customer_instructions?: string | null;
};

async function readJson(response: Response): Promise<unknown> {
  return response.json().catch(() => null);
}

function apiMessage(data: unknown, fallback: string) {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail?: unknown }).detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}

function formatState(value: string) {
  return value.replaceAll("_", " ");
}

export default function DeliveryPage() {
  const [orderNumber, setOrderNumber] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [token, setToken] = useState("");
  const [status, setStatus] = useState<DeliveryStatus | null>(null);
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({});
  const [revealed, setRevealed] = useState<Record<string, RevealedItem>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const loadStatus = useCallback(async (activeToken: string) => {
    if (!activeToken) return;
    const response = await fetch(`${API_URL}/public/fulfillment/delivery/status`, {
      headers: { "X-Delivery-Token": activeToken },
      cache: "no-store",
    });
    const data = await readJson(response);
    if (!response.ok) {
      throw new Error(apiMessage(data, "Delivery access is unavailable or has expired."));
    }
    setStatus(data as DeliveryStatus);
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setOrderNumber((params.get("order") || "").trim().toUpperCase());
    const savedToken = window.sessionStorage.getItem(TOKEN_KEY) || "";
    if (!savedToken) return;
    setToken(savedToken);
    void loadStatus(savedToken).catch(() => {
      window.sessionStorage.removeItem(TOKEN_KEY);
      setToken("");
    });
  }, [loadStatus]);

  async function claimAccess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    setMessage("");
    try {
      const response = await fetch(`${API_URL}/public/fulfillment/delivery/claim`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ order_number: orderNumber, customer_phone: customerPhone }),
      });
      const data = await readJson(response);
      if (!response.ok) {
        throw new Error(apiMessage(data, "Delivery is not available."));
      }
      const grant = data as { delivery_token: string };
      window.sessionStorage.setItem(TOKEN_KEY, grant.delivery_token);
      setToken(grant.delivery_token);
      await loadStatus(grant.delivery_token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not open secure delivery.");
    } finally {
      setLoading(false);
    }
  }

  async function submitCustomerInformation(job: DeliveryItem) {
    if (!token) return;
    const values: Record<string, string> = {};
    for (const field of job.customer_fields) {
      const key = `${job.job_id}:${field.field_key}`;
      const value = (fieldValues[key] || "").trim();
      if (value) values[field.field_key] = value;
    }
    if (Object.keys(values).length === 0) {
      setError("Enter the requested information first.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/public/fulfillment/delivery/customer-information`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Delivery-Token": token },
        body: JSON.stringify({ job_id: job.job_id, values }),
      });
      const data = await readJson(response);
      if (!response.ok) throw new Error(apiMessage(data, "Information could not be saved."));
      setMessage("Your information was submitted securely.");
      await loadStatus(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Information could not be saved.");
    } finally {
      setLoading(false);
    }
  }

  async function runAction(jobId: string, action: string, responseValue?: string) {
    if (!token) return;
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/public/fulfillment/jobs/${jobId}/actions`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Delivery-Token": token },
        body: JSON.stringify({ action, response_value: responseValue || null }),
      });
      const data = await readJson(response);
      if (!response.ok) throw new Error(apiMessage(data, "The request could not be recorded."));
      setMessage("Your request was recorded. The seller can now continue fulfilment.");
      await loadStatus(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The request could not be recorded.");
    } finally {
      setLoading(false);
    }
  }

  async function revealDelivery() {
    if (!token) return;
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/public/fulfillment/delivery/reveal`, {
        method: "POST",
        headers: { "X-Delivery-Token": token },
      });
      const data = await readJson(response);
      if (!response.ok) throw new Error(apiMessage(data, "Delivery is not ready yet."));
      const items = (data as { items: RevealedItem[] }).items;
      setRevealed(Object.fromEntries(items.map((item) => [item.job_id, item])));
      setMessage("Delivery opened securely for this browser session.");
      await loadStatus(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Delivery is not ready yet.");
    } finally {
      setLoading(false);
    }
  }

  function closeAccess() {
    window.sessionStorage.removeItem(TOKEN_KEY);
    setToken("");
    setStatus(null);
    setRevealed({});
    setMessage("");
  }

  return (
    <main className="delivery-page">
      <section className="delivery-shell">
        <header className="delivery-header">
          <div><span className="delivery-kicker">TG Digital Hub</span><h1>Secure order delivery</h1></div>
          {token && <button type="button" className="delivery-link-button" onClick={closeAccess}>Close secure access</button>}
        </header>

        {!token ? (
          <form className="delivery-claim-card" onSubmit={claimAccess}>
            <h2>Open your paid order</h2>
            <p>Use the order number and phone number entered at checkout. Access is private, expiring and limited to one order.</p>
            <label>Order number<input required minLength={3} maxLength={30} value={orderNumber} onChange={(event) => setOrderNumber(event.target.value.toUpperCase())} placeholder="TG-2026-0001" /></label>
            <label>Customer phone<input required minLength={7} maxLength={30} value={customerPhone} onChange={(event) => setCustomerPhone(event.target.value)} inputMode="tel" placeholder="024 000 0000" /></label>
            <button type="submit" className="btn" disabled={loading}>{loading ? "Opening…" : "Open secure delivery"}</button>
          </form>
        ) : status ? (
          <div className="delivery-content">
            <section className="delivery-summary">
              <div><span>Order</span><strong>{status.order_number}</strong></div>
              <div><span>Payment</span><strong>{formatState(status.payment_status)}</strong></div>
              <div><span>Fulfilment</span><strong>{formatState(status.fulfillment_status)}</strong></div>
              <button type="button" className="delivery-link-button" onClick={() => void loadStatus(token)}>Refresh</button>
            </section>

            {status.payment_status !== "paid" && <div className="delivery-notice">Secrets remain locked until payment is confirmed.</div>}

            <div className="delivery-items">
              {status.items.map((item, itemIndex) => {
                const missingFields = item.customer_fields.filter((field) => !field.has_value);
                const delivery = revealed[item.job_id];
                return (
                  <article className="delivery-item-card" key={item.job_id}>
                    <div className="delivery-item-heading"><div><span>Item {itemIndex + 1}</span><h2>{formatState(item.mode)}</h2></div><strong className={`delivery-state ${item.state}`}>{formatState(item.state)}</strong></div>
                    <p>{item.customer_instructions || "Follow the status below. Your delivery will appear only when it is ready."}</p>
                    <div className="delivery-step">Current step: <strong>{formatState(item.workflow_step)}</strong></div>

                    {missingFields.length > 0 && (
                      <section className="delivery-fields">
                        <h3>Information needed</h3>
                        {missingFields.map((field) => {
                          const key = `${item.job_id}:${field.field_key}`;
                          const allowedValues = Array.isArray(field.validation_rules.allowed_values) ? field.validation_rules.allowed_values.map(String) : [];
                          return (
                            <label key={field.field_key}>{field.label}{field.is_required ? " *" : ""}
                              {allowedValues.length > 0 ? (
                                <select value={fieldValues[key] || ""} onChange={(event) => setFieldValues((current) => ({ ...current, [key]: event.target.value }))}><option value="">Select</option>{allowedValues.map((value) => <option key={value} value={value}>{value}</option>)}</select>
                              ) : (
                                <input type={field.field_type === "email" ? "email" : "text"} value={fieldValues[key] || ""} onChange={(event) => setFieldValues((current) => ({ ...current, [key]: event.target.value }))} autoComplete="off" />
                              )}
                            </label>
                          );
                        })}
                        <button type="button" className="btn" disabled={loading} onClick={() => void submitCustomerInformation(item)}>Submit securely</button>
                      </section>
                    )}

                    <div className="delivery-actions">
                      {item.actions.includes("request_sign_in_code") && <button type="button" onClick={() => void runAction(item.job_id, "request_sign_in_code")}>Request sign-in code</button>}
                      {item.actions.includes("submit_verification_code") && <button type="button" onClick={() => { const code = window.prompt("Enter the verification code you received"); if (code) void runAction(item.job_id, "submit_verification_code", code); }}>Submit verification code</button>}
                      {item.delivery_available && <button type="button" className="btn" onClick={() => void revealDelivery()}>Reveal secure delivery</button>}
                      {item.actions.includes("acknowledge") && <button type="button" onClick={() => void runAction(item.job_id, "acknowledge")}>Confirm received</button>}
                    </div>

                    {delivery?.delivery_payload && (
                      <section className="delivery-secret" aria-live="polite"><h3>Your secure delivery</h3><dl>{Object.entries(delivery.delivery_payload).map(([key, value]) => <div key={key}><dt>{formatState(key)}</dt><dd>{String(value)}</dd></div>)}</dl>{delivery.customer_instructions && <p>{delivery.customer_instructions}</p>}<small>Keep this information private. It is shown only in this browser session.</small></section>
                    )}
                  </article>
                );
              })}
            </div>
          </div>
        ) : <div className="delivery-loading">Loading secure order status…</div>}

        {message && <div className="delivery-success" role="status">{message}</div>}
        {error && <div className="delivery-error" role="alert">{error}</div>}
        <footer className="delivery-footer">Never share your secure access with another person. Contact TG Digital Hub support if an assisted code expires.</footer>
      </section>
    </main>
  );
}
