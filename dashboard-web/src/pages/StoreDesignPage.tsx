import {
  useEffect,
  useMemo,
  useState,
} from "react";
import type {
  SellerSelectableStorefrontTemplate,
  StorefrontTemplateKey,
} from "../types/storefront-template";
import {
  getStorefrontTemplateDefinition,
  isSellerSelectableStorefrontTemplate,
  storefrontTemplateDefinitions,
} from "../types/storefront-template";
import {
  StorefrontTemplateMiniPreview,
} from "../components/StorefrontTemplateMiniPreview";
import "../store-design.css";

type StoreDesignSummary = {
  id: string;
  name: string;
  slug: string;
  storefront_template?: StorefrontTemplateKey | null;
  publication_status: "draft" | "published";
};

type StoreDesignPageProps = {
  selectedStore: StoreDesignSummary | null;
  saveStorefrontTemplate: (
    template: SellerSelectableStorefrontTemplate,
  ) => Promise<void>;
};

type PreviewDevice = "mobile" | "desktop";

function StorefrontPreview({
  template,
  device,
  storeName,
}: {
  template: SellerSelectableStorefrontTemplate;
  device: PreviewDevice;
  storeName: string;
}) {
  const definition =
    getStorefrontTemplateDefinition(template);

  return (
    <div className={`design-preview-frame ${device}`}>
      <div
        className={`design-preview-store design-preview-${template}`}
      >
        <div className="design-preview-browser">
          <span />
          <span />
          <span />
        </div>

        <div className="design-preview-store-head">
          <div className="design-preview-logo">
            {storeName.trim().slice(0, 2).toUpperCase() || "SP"}
          </div>
          <div>
            <strong>{storeName || "Your store"}</strong>
            <small>{definition.eyebrow}</small>
          </div>
        </div>

        <div className="design-preview-feature">
          <span className="design-preview-kicker">
            Featured
          </span>
          <strong>Your products, your way.</strong>
          <small>
            A design preview of the selected storefront direction.
          </small>
        </div>

        <div className="design-preview-grid">
          {[
            "Signature product",
            "New arrival",
            "Customer favourite",
            "Featured service",
          ].map((name, index) => (
            <div
              className="design-preview-product"
              key={name}
            >
              <div
                className={`design-preview-product-media media-${index + 1}`}
              />
              <div className="design-preview-product-copy">
                <strong>{name}</strong>
                <span>GHS {20 + index * 15}.00</span>
                <small>View product</small>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function StoreDesignPage({
  selectedStore,
  saveStorefrontTemplate,
}: StoreDesignPageProps) {
  const currentTemplate =
    selectedStore?.storefront_template ?? "legacy";

  const currentSellerTemplate =
    isSellerSelectableStorefrontTemplate(currentTemplate)
      ? currentTemplate
      : null;

  const [
    selectedTemplate,
    setSelectedTemplate,
  ] = useState<
    SellerSelectableStorefrontTemplate | null
  >(currentSellerTemplate);

  const [
    previewDevice,
    setPreviewDevice,
  ] = useState<PreviewDevice>("mobile");

  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setSelectedTemplate(currentSellerTemplate);
  }, [
    selectedStore?.id,
    currentSellerTemplate,
  ]);

  const previewTemplate =
    selectedTemplate
    ?? currentSellerTemplate
    ?? "compact";

  const selectedDefinition = useMemo(
    () =>
      getStorefrontTemplateDefinition(
        previewTemplate,
      ),
    [previewTemplate],
  );

  const hasUnsavedChange =
    Boolean(selectedTemplate)
    && selectedTemplate !== currentSellerTemplate;

  async function applyTemplate() {
    if (
      !selectedTemplate
      || !hasUnsavedChange
      || saving
    ) {
      return;
    }

    setSaving(true);
    try {
      await saveStorefrontTemplate(selectedTemplate);
    } finally {
      setSaving(false);
    }
  }

  if (!selectedStore) {
    return (
      <section className="store-design-empty">
        <span>Store design</span>
        <h2>Select a store first</h2>
        <p>
          Choose a store from the sidebar to configure its
          storefront design.
        </p>
      </section>
    );
  }

  return (
    <section
      className="store-design-studio"
      aria-labelledby="store-design-title"
    >
      <header className="store-design-intro">
        <div>
          <p className="store-design-eyebrow">
            StorePlug Design Studio
          </p>
          <h2 id="store-design-title">
            Choose how customers experience your store.
          </h2>
          <p>
            Switch the browsing layout without changing your
            products, prices, orders, links, or fulfilment setup.
          </p>
        </div>

        <div className="store-design-current">
          <span>Current design</span>
          <strong>
            {currentSellerTemplate
              ? getStorefrontTemplateDefinition(
                  currentSellerTemplate,
                ).name
              : "Original StorePlug"}
          </strong>
          <small>
            {currentSellerTemplate
              ? "Seller-selected template"
              : "Compatibility mode — your current storefront stays unchanged."}
          </small>
        </div>
      </header>

      <div className="store-design-workspace">
        <div className="store-design-library">
          <div className="store-design-library-heading">
            <div>
              <span>Template library</span>
              <strong>Pick your storefront direction</strong>
            </div>
            <small>
              {storefrontTemplateDefinitions.length} premium layouts
            </small>
          </div>

          <div className="store-design-template-list">
            {storefrontTemplateDefinitions.map(
              (template) => {
                const isSelected =
                  previewTemplate === template.key;
                const isCurrent =
                  currentSellerTemplate === template.key;

                return (
                  <button
                    type="button"
                    key={template.key}
                    className={[
                      "store-design-template-card",
                      isSelected ? "selected" : "",
                      isCurrent ? "current" : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                    onClick={() =>
                      setSelectedTemplate(template.key)
                    }
                    aria-pressed={isSelected}
                  >
                    <StorefrontTemplateMiniPreview
                      template={template.key}
                    />

                    <span className="store-design-template-copy">
                      <span className="store-design-template-meta">
                        <span>{template.eyebrow}</span>
                        {isCurrent && <em>Current</em>}
                      </span>

                      <strong>{template.name}</strong>
                      <small>{template.description}</small>
                    </span>

                    <span
                      className="store-design-template-check"
                      aria-hidden="true"
                    >
                      Selected
                    </span>
                  </button>
                );
              },
            )}
          </div>
        </div>

        <div className="store-design-preview-panel">
          <div className="store-design-preview-toolbar">
            <div>
              <span>Design preview</span>
              <strong>{selectedDefinition.name}</strong>
            </div>

            <div
              className="store-design-device-toggle"
              aria-label="Preview device"
            >
              <button
                type="button"
                className={
                  previewDevice === "mobile"
                    ? "active"
                    : ""
                }
                onClick={() => setPreviewDevice("mobile")}
                aria-pressed={previewDevice === "mobile"}
              >
                Mobile
              </button>
              <button
                type="button"
                className={
                  previewDevice === "desktop"
                    ? "active"
                    : ""
                }
                onClick={() => setPreviewDevice("desktop")}
                aria-pressed={previewDevice === "desktop"}
              >
                Desktop
              </button>
            </div>
          </div>

          <StorefrontPreview
            template={previewTemplate}
            device={previewDevice}
            storeName={selectedStore.name}
          />

          <div className="store-design-preview-details">
            <div>
              <span>Best for</span>
              <strong>{selectedDefinition.bestFor}</strong>
            </div>
            <div>
              <span>Browsing style</span>
              <strong>
                {selectedDefinition.browsingStyle}
              </strong>
            </div>
          </div>

          <div className="store-design-actions">
            <div>
              <strong>
                {hasUnsavedChange
                  ? `Ready to use ${selectedDefinition.name}`
                  : currentSellerTemplate
                    ? "This design is currently active"
                    : "Choose a design to replace compatibility mode"}
              </strong>
              <small>
                Template selection changes presentation only.
              </small>
            </div>

            <button
              type="button"
              className="store-design-apply"
              disabled={!hasUnsavedChange || saving}
              onClick={applyTemplate}
            >
              {saving
                ? "Saving design..."
                : hasUnsavedChange
                  ? `Use ${selectedDefinition.name}`
                  : "Design saved"}
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
