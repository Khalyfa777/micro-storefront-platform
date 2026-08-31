export type StorefrontTemplateKey =
  | "legacy"
  | "compact"
  | "showcase"
  | "grid"
  | "catalogue"
  | "editorial";

const storefrontTemplateKeys =
  new Set<StorefrontTemplateKey>([
    "legacy",
    "compact",
    "showcase",
    "grid",
    "catalogue",
    "editorial",
  ]);

export function normalizeStorefrontTemplate(
  value: unknown,
): StorefrontTemplateKey {
  if (
    typeof value === "string"
    && storefrontTemplateKeys.has(
      value as StorefrontTemplateKey,
    )
  ) {
    return value as StorefrontTemplateKey;
  }

  return "legacy";
}
