export type AdminSellerOnboardingSettings = {
  id: 1;
  free_trial_enabled: boolean;
  trial_days: number;
  paid_subscription_days: number;
  updated_at: string;
};

export type SellerOnboardingSettingsDraft = {
  freeTrialEnabled: boolean;
  trialDays: string;
};
