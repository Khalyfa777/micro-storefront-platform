export type StorefrontTemplateKey =
  | "legacy"
  | "compact"
  | "showcase"
  | "grid"
  | "catalogue"
  | "editorial";

export type SellerSelectableStorefrontTemplate =
  Exclude<StorefrontTemplateKey, "legacy">;

export type StorefrontTemplateDefinition = {
  key: SellerSelectableStorefrontTemplate;
  name: string;
  eyebrow: string;
  description: string;
  bestFor: string;
  browsingStyle: string;
};

export const storefrontTemplateDefinitions:
  readonly StorefrontTemplateDefinition[] = [
    {
      key: "compact",
      name: "Compact",
      eyebrow: "Fast browsing",
      description:
        "Balanced product cards that keep more of your catalogue visible without making the store feel crowded.",
      bestFor:
        "Digital products, subscriptions, services, and mixed catalogues.",
      browsingStyle:
        "Efficient, familiar, and conversion-focused.",
    },
    {
      key: "showcase",
      name: "Showcase",
      eyebrow: "Large product focus",
      description:
        "Generous product media and breathing room for stores where every item deserves to feel important.",
      bestFor:
        "Fashion drops, premium products, limited collections, and visual brands.",
      browsingStyle:
        "Large cards with a slower, immersive scroll.",
    },
    {
      key: "grid",
      name: "Grid",
      eyebrow: "Modern commerce",
      description:
        "A clean ecommerce grid that helps customers compare several products quickly across mobile and desktop.",
      bestFor:
        "Fashion, beauty, accessories, electronics, and general retail.",
      browsingStyle:
        "Visual comparison with a familiar storefront rhythm.",
    },
    {
      key: "catalogue",
      name: "Catalogue",
      eyebrow: "High inventory",
      description:
        "A dense, highly scannable layout designed to keep large inventories manageable and quick to browse.",
      bestFor:
        "Stores with many SKUs, codes, services, or frequently changing stock.",
      browsingStyle:
        "Maximum scanning speed with restrained product rows.",
    },
    {
      key: "editorial",
      name: "Editorial",
      eyebrow: "Brand-led",
      description:
        "A premium storytelling layout with stronger hierarchy, featured moments, and more visual brand presence.",
      bestFor:
        "Premium brands, curated collections, launches, and lifestyle stores.",
      browsingStyle:
        "Brand-first presentation with curated product moments.",
    },
  ];

export function isSellerSelectableStorefrontTemplate(
  value: unknown,
): value is SellerSelectableStorefrontTemplate {
  return storefrontTemplateDefinitions.some(
    (template) => template.key === value,
  );
}

export function getStorefrontTemplateDefinition(
  key: SellerSelectableStorefrontTemplate,
): StorefrontTemplateDefinition {
  const template = storefrontTemplateDefinitions.find(
    (item) => item.key === key,
  );

  if (!template) {
    throw new Error(`Unknown storefront template: ${key}`);
  }

  return template;
}
