import SafeProductImage from "./SafeProductImage";
import type {
  StorefrontTemplateKey,
} from "../lib/storefront-template";
import {
  normalizeStorefrontTemplate,
} from "../lib/storefront-template";
import styles from "./StorefrontTemplateRenderer.module.css";

export type StorefrontProduct = {
  id: string;
  name: string;
  slug: string;
  description?: string | null;
  image_url?: string | null;
  price: string;
  stock_quantity?: number | null;
  is_active: boolean;
  is_featured: boolean;
};

export type StorefrontStore = {
  id: string;
  slug: string;
  name: string;
  bio?: string | null;
  logo_url?: string | null;
  banner_url?: string | null;
  whatsapp_number?: string | null;
  category?: string | null;
  can_receive_online_payments: boolean;
  storefront_template?: StorefrontTemplateKey | null;
};

type RendererProps = {
  store: StorefrontStore;
  products: StorefrontProduct[];
  whatsappNumber: string | null;
  bannerUrl: string | null;
  logoUrl: string | null;
};

function formatMoney(value: string | number) {
  const amount = Number(value);

  if (!Number.isFinite(amount)) {
    return "GHS 0.00";
  }

  const fixed = amount.toFixed(2);
  const [whole, decimal] = fixed.split(".");
  const grouped = whole.replace(
    /\B(?=(\d{3})+(?!\d))/g,
    ",",
  );

  return `GHS ${grouped}.${decimal}`;
}

function productAvailability(
  product: StorefrontProduct,
) {
  const stock = product.stock_quantity;
  const hasStock = typeof stock === "number";
  const isSoldOut = hasStock && stock <= 0;

  return {
    stock,
    hasStock,
    isSoldOut,
    label: hasStock
      ? isSoldOut
        ? "Sold out"
        : `${stock} available`
      : "Available",
  };
}

function LegacyStorefront({
  store,
  products,
  whatsappNumber,
  bannerUrl,
  logoUrl,
}: RendererProps) {
  return (
    <main className="store-page">
      <section className="store-profile-hero">
        {bannerUrl ? (
          <img
            className="store-banner"
            src={bannerUrl}
            alt={store.name}
          />
        ) : (
          <div className="store-banner store-banner-empty" />
        )}

        <div className="store-profile-card">
          <div className="store-profile-summary">
            {logoUrl ? (
              <img
                className="store-logo"
                src={logoUrl}
                alt={store.name}
              />
            ) : (
              <div className="store-logo store-logo-empty">
                {store.name.slice(0, 1).toUpperCase()}
              </div>
            )}

            <div className="store-profile-heading">
              <p className="eyebrow store-category-badge">
                {store.category || "Micro Storefront"}
              </p>
              <h1>{store.name}</h1>
            </div>
          </div>

          <p className="store-bio">
            {store.bio || "Shop products and place orders directly."}
          </p>

          <div className="store-actions">
            {whatsappNumber && (
              <a
                className="btn store-action-primary"
                href={`https://wa.me/${whatsappNumber}`}
                target="_blank"
                rel="noreferrer"
              >
                Chat on WhatsApp
              </a>
            )}

            <a
              className="btn store-action-secondary"
              href="/track"
            >
              Track order
            </a>
          </div>
        </div>
      </section>

      <section className="products-section">
        <div className="section-head">
          <div>
            <p className="eyebrow">Products</p>
            <h2>Available items</h2>
          </div>

          <span>
            {products.length}{" "}
            {products.length === 1
              ? "item"
              : "items"}
          </span>
        </div>

        <div className="product-grid">
          {products.map((product) => {
            const {
              hasStock,
              isSoldOut,
              stock,
            } = productAvailability(product);

            const description =
              product.description?.trim();

            return (
              <article
                className="product-card"
                key={product.id}
              >
                <SafeProductImage
                  imageUrl={product.image_url}
                  productName={product.name}
                />

                <div className="product-body">
                  <div className="product-top">
                    <h3>{product.name}</h3>
                    {product.is_featured && (
                      <span>Featured</span>
                    )}
                  </div>

                  {description && (
                    <p>{description}</p>
                  )}

                  <div className="product-meta-row">
                    <strong>
                      {formatMoney(product.price)}
                    </strong>
                    <span>
                      {hasStock
                        ? isSoldOut
                          ? "Sold out"
                          : `${stock} available`
                        : "Available"}
                    </span>
                  </div>

                  {isSoldOut ? (
                    <button
                      className="order-btn disabled"
                      disabled
                    >
                      Sold out
                    </button>
                  ) : (
                    <a
                      className="order-btn"
                      href={`/${store.slug}/order/${product.slug}`}
                    >
                      Order now
                    </a>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>
    </main>
  );
}

function TemplateStoreIdentity({
  store,
  whatsappNumber,
  bannerUrl,
  logoUrl,
  template,
}: Omit<RendererProps, "products"> & {
  template: Exclude<
    StorefrontTemplateKey,
    "legacy"
  >;
}) {
  return (
    <header className={styles.storeHero}>
      <div className={styles.heroMedia}>
        {bannerUrl ? (
          <img
            src={bannerUrl}
            alt=""
            className={styles.heroBanner}
          />
        ) : (
          <div
            className={styles.heroBannerFallback}
            aria-hidden="true"
          />
        )}

        <div className={styles.heroScrim} />
      </div>

      <div className={styles.heroContent}>
        <div className={styles.identityRow}>
          {logoUrl ? (
            <img
              className={styles.storeLogo}
              src={logoUrl}
              alt={store.name}
            />
          ) : (
            <div
              className={styles.storeLogoFallback}
              aria-hidden="true"
            >
              {store.name
                .trim()
                .slice(0, 2)
                .toUpperCase() || "SP"}
            </div>
          )}

          <div className={styles.identityCopy}>
            <span className={styles.category}>
              {store.category || "Online store"}
            </span>
            <h1>{store.name}</h1>
          </div>
        </div>

        <p className={styles.storeBio}>
          {store.bio
            || "Discover products and place your order directly."}
        </p>

        <div className={styles.heroActions}>
          {whatsappNumber && (
            <a
              href={`https://wa.me/${whatsappNumber}`}
              target="_blank"
              rel="noreferrer"
              className={styles.primaryAction}
            >
              Chat on WhatsApp
            </a>
          )}

          <a
            href="/track"
            className={styles.secondaryAction}
          >
            Track order
          </a>
        </div>

        <span className={styles.templateSignature}>
          {template}
        </span>
      </div>
    </header>
  );
}

function PremiumProductCard({
  storeSlug,
  product,
  template,
  index,
}: {
  storeSlug: string;
  product: StorefrontProduct;
  template: Exclude<
    StorefrontTemplateKey,
    "legacy"
  >;
  index: number;
}) {
  const {
    isSoldOut,
    label,
  } = productAvailability(product);

  const description =
    product.description?.trim();

  return (
    <article
      className={[
        styles.productCard,
        product.is_featured
          ? styles.featuredProduct
          : "",
        template === "editorial"
          && index === 0
          ? styles.editorialLead
          : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <div className={styles.productMedia}>
        <SafeProductImage
          imageUrl={product.image_url}
          productName={product.name}
        />

        <div className={styles.mediaBadges}>
          {product.is_featured && (
            <span>Featured</span>
          )}
          {isSoldOut && (
            <span className={styles.soldOutBadge}>
              Sold out
            </span>
          )}
        </div>
      </div>

      <div className={styles.productContent}>
        <div className={styles.productHeading}>
          <h3>{product.name}</h3>
          <strong>
            {formatMoney(product.price)}
          </strong>
        </div>

        {description && (
          <p>{description}</p>
        )}

        <div className={styles.productFooter}>
          <span className={styles.availability}>
            {label}
          </span>

          {isSoldOut ? (
            <span
              className={styles.disabledAction}
              aria-disabled="true"
            >
              Sold out
            </span>
          ) : (
            <a
              href={`/${storeSlug}/order/${product.slug}`}
              className={styles.productAction}
            >
              View product
            </a>
          )}
        </div>
      </div>
    </article>
  );
}

function PremiumStorefront({
  store,
  products,
  whatsappNumber,
  bannerUrl,
  logoUrl,
  template,
}: RendererProps & {
  template: Exclude<
    StorefrontTemplateKey,
    "legacy"
  >;
}) {
  const templateClass =
    styles[`template_${template}`];

  return (
    <main
      className={[
        styles.templatePage,
        templateClass,
      ].join(" ")}
      data-storefront-template={template}
    >
      <div className={styles.shell}>
        <TemplateStoreIdentity
          store={store}
          whatsappNumber={whatsappNumber}
          bannerUrl={bannerUrl}
          logoUrl={logoUrl}
          template={template}
        />

        <section className={styles.catalogueSection}>
          <div className={styles.sectionHeading}>
            <div>
              <span className={styles.sectionEyebrow}>
                Shop
              </span>
              <h2>
                {template === "catalogue"
                  ? "Browse the catalogue"
                  : template === "editorial"
                    ? "Curated for you"
                    : "Available products"}
              </h2>
            </div>

            <span className={styles.productCount}>
              {products.length}{" "}
              {products.length === 1
                ? "item"
                : "items"}
            </span>
          </div>

          {products.length === 0 ? (
            <div className={styles.emptyCatalogue}>
              <strong>
                No products available yet
              </strong>
              <p>
                Check back soon for new items
                from {store.name}.
              </p>
            </div>
          ) : (
            <div className={styles.productCollection}>
              {products.map((product, index) => (
                <PremiumProductCard
                  key={product.id}
                  storeSlug={store.slug}
                  product={product}
                  template={template}
                  index={index}
                />
              ))}
            </div>
          )}
        </section>

        <footer className={styles.storeFooter}>
          <span>{store.name}</span>
          <a href="/track">
            Track an order
          </a>
        </footer>
      </div>
    </main>
  );
}

export default function StorefrontTemplateRenderer(
  props: RendererProps,
) {
  const template =
    normalizeStorefrontTemplate(
      props.store.storefront_template,
    );

  if (template === "legacy") {
    return <LegacyStorefront {...props} />;
  }

  return (
    <PremiumStorefront
      {...props}
      template={template}
    />
  );
}
