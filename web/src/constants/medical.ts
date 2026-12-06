export const AGE_BANDS = ["0-12", "13-17", "18-30", "31-45", "46-60", "60+"] as const;

export const BLOOD_GROUPS = [
  "unknown",
  "A+",
  "A-",
  "B+",
  "B-",
  "AB+",
  "AB-",
  "O+",
  "O-",
] as const;

export const CRITICAL_FLAG_OPTIONS = [
  { id: "diabetic", label: "Diabetic" },
  { id: "epilepsy", label: "Epilepsy" },
  { id: "heart_condition", label: "Heart condition" },
  { id: "asthma", label: "Asthma" },
  { id: "blood_thinners", label: "On blood thinners" },
  { id: "pacemaker", label: "Pacemaker" },
  { id: "pregnancy", label: "Pregnant" },
  { id: "kidney_disease", label: "Kidney disease" },
  { id: "severe_allergy", label: "Severe allergy" },
] as const;

export const ALLERGY_OPTIONS = [
  { id: "penicillin", label: "Penicillin" },
  { id: "sulfa", label: "Sulfa drugs" },
  { id: "aspirin_nsaid", label: "Aspirin / NSAIDs" },
  { id: "latex", label: "Latex" },
  { id: "peanuts_nuts", label: "Peanuts / Tree nuts" },
  { id: "shellfish", label: "Shellfish" },
  { id: "dairy", label: "Dairy" },
  { id: "bee_sting", label: "Bee / Insect sting" },
  { id: "contrast_dye", label: "Contrast dye" },
] as const;

export const CONDITION_OPTIONS = [
  { id: "hypertension", label: "Hypertension (High BP)" },
  { id: "diabetes_type_1", label: "Type 1 Diabetes" },
  { id: "diabetes_type_2", label: "Type 2 Diabetes" },
  { id: "epilepsy", label: "Epilepsy / Seizures" },
  { id: "asthma", label: "Asthma" },
  { id: "coronary_artery_disease", label: "Heart / Coronary disease" },
  { id: "thyroid_disorder", label: "Thyroid disorder" },
  { id: "bleeding_disorder", label: "Bleeding disorder" },
] as const;

export const PUBLIC_FIELD_TOGGLES = [
  { key: "display_name", label: "Display name", defaultOn: true },
  { key: "age_band", label: "Age band", defaultOn: true },
  { key: "blood_group", label: "Blood group", defaultOn: true },
  { key: "critical_flags", label: "Critical emergency flags", defaultOn: true },
  { key: "allergies", label: "Allergies", defaultOn: true },
  { key: "conditions", label: "Chronic conditions", defaultOn: false },
  { key: "medicines", label: "Medications", defaultOn: false },
  { key: "notes", label: "Emergency notes", defaultOn: false },
  { key: "organ_donor", label: "Organ donor status", defaultOn: false },
  { key: "preferred_hospital", label: "Preferred hospital", defaultOn: false },
] as const;

export const DEFAULT_PUBLIC_FIELDS: string[] = PUBLIC_FIELD_TOGGLES.filter(
  (item) => item.defaultOn
).map((item) => item.key);

export const ALERT_CHANNEL_OPTIONS = [
  { id: "sms", label: "SMS", requires: "phone" },
  { id: "whatsapp", label: "WhatsApp", requires: "phone" },
  { id: "email", label: "Email", requires: "email" },
] as const;

export const MAX_CONTACTS_PER_PROFILE = 3;

export function resolveOptionLabel(
  value: string,
  options: readonly { id: string; label: string }[]
): string {
  return options.find((opt) => opt.id === value)?.label ?? value;
}

export const TAG_TYPES = [
  { id: "helmet", label: "Helmet Sticker" },
  { id: "phone", label: "Phone Case Sticker" },
  { id: "wallet", label: "Wallet Card" },
  { id: "bag", label: "Bag / Keychain Tag" },
] as const;
