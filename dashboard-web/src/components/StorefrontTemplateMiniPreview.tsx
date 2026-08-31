import type {
  SellerSelectableStorefrontTemplate,
} from "../types/storefront-template";
import "../storefront-template-mini-preview.css";

type StorefrontTemplateMiniPreviewProps = {
  template: SellerSelectableStorefrontTemplate;
};

export function StorefrontTemplateMiniPreview({
  template,
}: StorefrontTemplateMiniPreviewProps) {
  return (
    <span
      className={[
        "storefront-template-mini",
        `storefront-template-mini-${template}`,
      ].join(" ")}
      aria-hidden="true"
    >
      <span className="storefront-template-mini-top">
        <i />
        <b />
      </span>
      <span className="storefront-template-mini-hero" />
      <span className="storefront-template-mini-products">
        <i />
        <i />
        <i />
        <i />
      </span>
    </span>
  );
}
