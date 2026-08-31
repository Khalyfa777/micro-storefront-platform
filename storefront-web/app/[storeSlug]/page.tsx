import StorefrontTemplateRenderer, {
  type StorefrontProduct,
  type StorefrontStore,
} from "../components/StorefrontTemplateRenderer";
import {
  resolveStorefrontApiBaseUrl,
  resolveStorefrontMediaUrl,
} from "../lib/api-url";
import { getWhatsAppNumber } from "../lib/phone";

const API_URL =
  resolveStorefrontApiBaseUrl();

type StoreFetchResult =
  | {
      ok: true;
      data: {
        store: StorefrontStore;
        products: StorefrontProduct[];
      };
    }
  | {
      ok: false;
      status: number;
      detail: string;
    };

async function getStore(
  storeSlug: string,
): Promise<StoreFetchResult> {
  const res = await fetch(
    `${API_URL}/public/stores/${storeSlug}`,
    {
      cache: "no-store",
    },
  );

  const data = await res
    .json()
    .catch(() => null);

  if (!res.ok) {
    return {
      ok: false,
      status: res.status,
      detail:
        data?.detail
        || "Store is not available.",
    };
  }

  return {
    ok: true,
    data,
  };
}

export default async function StorePage({
  params,
}: {
  params: Promise<{
    storeSlug: string;
  }>;
}) {
  const { storeSlug } = await params;
  const result = await getStore(storeSlug);

  if (!result.ok) {
    const isUnavailable =
      "status" in result
      && result.status === 403;

    return (
      <main className="not-found">
        <div className="not-found-card">
          <h1>
            {isUnavailable
              ? "Store temporarily unavailable"
              : "Store not found"}
          </h1>

          <p>
            {isUnavailable
              ? "This store is not accepting orders right now. Please check again later."
              : "This store does not exist or is currently unavailable."}
          </p>

          <a
            className="btn btn-dark"
            href="/track"
          >
            Track order
          </a>
        </div>
      </main>
    );
  }

  const store = result.data.store;
  const products =
    result.data.products || [];

  const whatsappNumber =
    getWhatsAppNumber(
      store.whatsapp_number,
    );

  const bannerUrl =
    resolveStorefrontMediaUrl(
      store.banner_url,
    );

  const logoUrl =
    resolveStorefrontMediaUrl(
      store.logo_url,
    );

  return (
    <StorefrontTemplateRenderer
      store={store}
      products={products}
      whatsappNumber={whatsappNumber}
      bannerUrl={bannerUrl}
      logoUrl={logoUrl}
    />
  );
}
