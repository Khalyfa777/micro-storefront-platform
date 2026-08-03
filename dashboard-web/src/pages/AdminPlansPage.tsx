import type {
  AdminSellerOnboardingSettings,
  SellerOnboardingSettingsDraft,
} from "../types/seller-onboarding-settings";


type AdminSubscriptionPlanItem = {
  id: string;
  name: string;
  monthly_fee: string | number;
  is_quote_only: boolean;
  is_active: boolean;
};

type SubscriptionPlanDraft = {
  display_name: string;
  monthly_fee: string;
  is_quote_only: boolean;
  product_limit: string;
  can_upload_images: boolean;
  can_use_custom_domain: boolean;
  can_receive_online_payments: boolean;
  is_active: boolean;
};

type SubscriptionPlanDraftField =
  keyof SubscriptionPlanDraft;

type SellerOnboardingDraftField =
  keyof SellerOnboardingSettingsDraft;

type AdminPlansPageProps = {
  subscriptionPlans:
    AdminSubscriptionPlanItem[];
  planDrafts:
    Record<string, SubscriptionPlanDraft>;
  loadingSubscriptionPlans: boolean;
  loadSubscriptionPlans:
    () => void | Promise<void>;
  updatePlanDraft: (
    planName: string,
    field: SubscriptionPlanDraftField,
    value: string | boolean,
  ) => void;
  saveSubscriptionPlan:
    (planName: string) => void | Promise<void>;

  sellerOnboardingSettings:
    AdminSellerOnboardingSettings | null;
  sellerOnboardingSettingsDraft:
    SellerOnboardingSettingsDraft;
  loadingSellerOnboardingSettings: boolean;
  savingSellerOnboardingSettings: boolean;
  sellerOnboardingSettingsError: string;
  loadSellerOnboardingSettings:
    () => void | Promise<void>;
  updateSellerOnboardingSettingsDraft: (
    field: SellerOnboardingDraftField,
    value: string | boolean,
  ) => void;
  saveSellerOnboardingSettings:
    () => void | Promise<void>;
};


function formatUpdatedAt(
  value?: string,
): string {
  if (!value) {
    return "Not loaded";
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Not loaded";
  }

  return new Intl.DateTimeFormat(
    "en-GH",
    {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    },
  ).format(date);
}


export function AdminPlansPage({
  subscriptionPlans,
  planDrafts,
  loadingSubscriptionPlans,
  loadSubscriptionPlans,
  updatePlanDraft,
  saveSubscriptionPlan,
  sellerOnboardingSettings,
  sellerOnboardingSettingsDraft,
  loadingSellerOnboardingSettings,
  savingSellerOnboardingSettings,
  sellerOnboardingSettingsError,
  loadSellerOnboardingSettings,
  updateSellerOnboardingSettingsDraft,
  saveSellerOnboardingSettings,
}: AdminPlansPageProps) {
  const configuredTrialDays = Number(
    sellerOnboardingSettingsDraft.trialDays,
  );

  const trialDaysAreValid =
    Number.isInteger(configuredTrialDays) &&
    configuredTrialDays >= 1 &&
    configuredTrialDays <= 365;

  const immediatePaidPlanCount =
    subscriptionPlans.filter(
      (plan) =>
        plan.is_active &&
        !plan.is_quote_only &&
        Number(plan.monthly_fee) > 0,
    ).length;

  const onboardingSettingsChanged = Boolean(
    sellerOnboardingSettings &&
    (
      sellerOnboardingSettings
        .free_trial_enabled !==
        sellerOnboardingSettingsDraft
          .freeTrialEnabled ||
      sellerOnboardingSettings
        .trial_days !==
        configuredTrialDays
    ),
  );

  return (
    <div className="admin-plans-panel">
      <div className="admin-stores-header">
        <div>
          <p className="admin-section-eyebrow">
            Revenue controls
          </p>

          <h3>Plans and onboarding</h3>

          <p>
            Control how new sellers begin access,
            then manage the prices, limits, and
            features attached to each plan.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            void Promise.all([
              Promise.resolve(
                loadSellerOnboardingSettings(),
              ),
              Promise.resolve(
                loadSubscriptionPlans(),
              ),
            ]);
          }}
          disabled={
            loadingSubscriptionPlans ||
            loadingSellerOnboardingSettings
          }
        >
          {loadingSubscriptionPlans ||
          loadingSellerOnboardingSettings
            ? "Refreshing..."
            : "Refresh settings"}
        </button>
      </div>

      <section
        className="onboarding-defaults-card"
        aria-labelledby="onboarding-defaults-title"
      >
        <div className="onboarding-defaults-heading">
          <div>
            <span className="onboarding-defaults-kicker">
              New sellers only
            </span>

            <h4 id="onboarding-defaults-title">
              Seller onboarding defaults
            </h4>

            <p>
              Choose whether newly created seller
              accounts begin with a free trial or
              start paid access immediately.
            </p>
          </div>

          <div
            className={[
              "onboarding-mode-badge",
              sellerOnboardingSettingsDraft
                .freeTrialEnabled
                ? "is-trial"
                : "is-paid",
            ].join(" ")}
          >
            {sellerOnboardingSettingsDraft
              .freeTrialEnabled
              ? "Free trials on"
              : "Immediate paid access"}
          </div>
        </div>

        {sellerOnboardingSettingsError && (
          <div
            className="onboarding-settings-error"
            role="alert"
          >
            <span>
              {sellerOnboardingSettingsError}
            </span>

            <button
              type="button"
              onClick={() =>
                void loadSellerOnboardingSettings()
              }
              disabled={
                loadingSellerOnboardingSettings
              }
            >
              Try again
            </button>
          </div>
        )}

        <div className="onboarding-defaults-grid">
          <div className="onboarding-control-card">
            <div>
              <strong>
                Start new sellers with a free trial
              </strong>

              <p>
                Turning this off does not change
                any existing seller, trial, or
                subscription.
              </p>
            </div>

            <button
              type="button"
              className="onboarding-switch"
              role="switch"
              aria-checked={
                sellerOnboardingSettingsDraft
                  .freeTrialEnabled
              }
              aria-label={
                "Start new sellers with "
                + "a free trial"
              }
              onClick={() =>
                updateSellerOnboardingSettingsDraft(
                  "freeTrialEnabled",
                  !sellerOnboardingSettingsDraft
                    .freeTrialEnabled,
                )
              }
              disabled={
                !sellerOnboardingSettings ||
                loadingSellerOnboardingSettings ||
                savingSellerOnboardingSettings
              }
            >
              <span aria-hidden="true" />
            </button>
          </div>

          <label className="onboarding-days-field">
            <span>Free-trial duration</span>

            <div>
              <input
                type="number"
                min="1"
                max="365"
                step="1"
                inputMode="numeric"
                value={
                  sellerOnboardingSettingsDraft
                    .trialDays
                }
                onChange={(event) =>
                  updateSellerOnboardingSettingsDraft(
                    "trialDays",
                    event.target.value,
                  )
                }
                disabled={
                  !sellerOnboardingSettings ||
                  loadingSellerOnboardingSettings ||
                  savingSellerOnboardingSettings
                }
                aria-invalid={
                  !trialDaysAreValid
                }
              />

              <span>days</span>
            </div>

            <small>
              Saved even while trials are off, so
              it is ready for the next campaign.
            </small>
          </label>

          <div className="onboarding-effect-preview">
            <span>Current effect</span>

            {sellerOnboardingSettingsDraft
              .freeTrialEnabled ? (
              <>
                <strong>
                  {trialDaysAreValid
                    ? configuredTrialDays
                    : "—"}-day free trial
                </strong>

                <p>
                  New stores begin on trial at
                  GHS 0. Their selected paid plan
                  remains attached for conversion.
                </p>
              </>
            ) : (
              <>
                <strong>
                  Paid access starts immediately
                </strong>

                <p>
                  New stores begin an active
                  {sellerOnboardingSettings
                    ? (
                      ` ${sellerOnboardingSettings
                        .paid_subscription_days}-day`
                    )
                    : " 30-day"} subscription
                  period using the selected plan
                  price.
                </p>
              </>
            )}
          </div>
        </div>

        {!sellerOnboardingSettingsDraft
          .freeTrialEnabled &&
        immediatePaidPlanCount === 0 && (
          <div
            className="onboarding-settings-error"
            role="alert"
          >
            <span>
              Keep at least one active plan with a
              price above GHS 0 before using
              immediate paid access.
            </span>
          </div>
        )}

        <div className="onboarding-defaults-footer">
          <div>
            <strong>
              Existing sellers stay unchanged
            </strong>

            <span>
              Last saved{" "}
              {formatUpdatedAt(
                sellerOnboardingSettings
                  ?.updated_at,
              )}
            </span>
          </div>

          <button
            type="button"
            className="save-onboarding-defaults-btn"
            onClick={() =>
              void saveSellerOnboardingSettings()
            }
            disabled={
              !sellerOnboardingSettings ||
              !onboardingSettingsChanged ||
              !trialDaysAreValid ||
              (
                !sellerOnboardingSettingsDraft
                  .freeTrialEnabled &&
                immediatePaidPlanCount === 0
              ) ||
              loadingSellerOnboardingSettings ||
              savingSellerOnboardingSettings
            }
          >
            {savingSellerOnboardingSettings
              ? "Saving defaults..."
              : onboardingSettingsChanged
                ? "Save onboarding defaults"
                : "Defaults saved"}
          </button>
        </div>
      </section>

      <section className="plan-catalog-section">
        <div className="plan-catalog-heading">
          <div>
            <span>Plan catalogue</span>

            <h4>Seller plan configuration</h4>
          </div>

          <p>
            Plan changes can affect product limits
            and capabilities. Review each setting
            before saving.
          </p>
        </div>

        {subscriptionPlans.length === 0 ? (
          <div className="plans-empty-state">
            <strong>
              Subscription plans are not loaded
            </strong>

            <p>
              Refresh settings to load the current
              production plan catalogue.
            </p>
          </div>
        ) : (
          <div className="plan-settings-grid">
            {subscriptionPlans.map((plan) => {
              const draft =
                planDrafts[plan.name];

              if (!draft) {
                return null;
              }

              return (
                <div
                  className="plan-settings-card"
                  key={plan.id}
                >
                  <div className="plan-settings-title">
                    <div>
                      <span>{plan.name}</span>
                      <h4>
                        {draft.display_name}
                      </h4>
                    </div>

                    <strong>
                      {draft.product_limit
                        ? (
                          `${draft.product_limit} `
                          + "products"
                        )
                        : "Unlimited"}
                    </strong>
                  </div>

                  <label>
                    Display name
                    <input
                      value={draft.display_name}
                      onChange={(event) =>
                        updatePlanDraft(
                          plan.name,
                          "display_name",
                          event.target.value,
                        )
                      }
                    />
                  </label>

                  <label>
                    {draft.is_quote_only
                      ? (
                        "Monthly fee "
                        + "(quote only)"
                      )
                      : "Monthly fee"}
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={
                        draft.is_quote_only
                          ? "0"
                          : draft.monthly_fee
                      }
                      disabled={
                        draft.is_quote_only
                      }
                      onChange={(event) =>
                        updatePlanDraft(
                          plan.name,
                          "monthly_fee",
                          event.target.value,
                        )
                      }
                    />
                  </label>

                  <label>
                    Product limit
                    <input
                      type="number"
                      min="0"
                      step="1"
                      value={draft.product_limit}
                      placeholder={
                        "Blank means unlimited"
                      }
                      onChange={(event) =>
                        updatePlanDraft(
                          plan.name,
                          "product_limit",
                          event.target.value,
                        )
                      }
                    />
                  </label>

                  <div className="plan-checkboxes">
                    <label>
                      <input
                        type="checkbox"
                        checked={
                          draft.is_quote_only
                        }
                        onChange={(event) =>
                          updatePlanDraft(
                            plan.name,
                            "is_quote_only",
                            event.target.checked,
                          )
                        }
                      />
                      Quote-only pricing
                    </label>

                    <label>
                      <input
                        type="checkbox"
                        checked={
                          draft.can_upload_images
                        }
                        onChange={(event) =>
                          updatePlanDraft(
                            plan.name,
                            "can_upload_images",
                            event.target.checked,
                          )
                        }
                      />
                      Image uploads
                    </label>

                    <label>
                      <input
                        type="checkbox"
                        checked={
                          draft
                            .can_use_custom_domain
                        }
                        onChange={(event) =>
                          updatePlanDraft(
                            plan.name,
                            "can_use_custom_domain",
                            event.target.checked,
                          )
                        }
                      />
                      Custom domain
                    </label>

                    <label>
                      <input
                        type="checkbox"
                        checked={
                          draft
                            .can_receive_online_payments
                        }
                        onChange={(event) =>
                          updatePlanDraft(
                            plan.name,
                            (
                              "can_receive_online_payments"
                            ),
                            event.target.checked,
                          )
                        }
                      />
                      Online payments
                    </label>

                    <label>
                      <input
                        type="checkbox"
                        checked={draft.is_active}
                        onChange={(event) =>
                          updatePlanDraft(
                            plan.name,
                            "is_active",
                            event.target.checked,
                          )
                        }
                      />
                      Plan active
                    </label>
                  </div>

                  <button
                    type="button"
                    className="save-plan-btn"
                    onClick={() =>
                      void saveSubscriptionPlan(
                        plan.name,
                      )
                    }
                  >
                    Save plan
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
