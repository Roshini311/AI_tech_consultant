import { z } from "zod";

export const EmailCategoryEnum = z.enum([
  "how_to",
  "troubleshooting",
  "project_request",
  "refund_cancellation",
  "complaint",
  "quotation",
  "follow_up",
]);
export type EmailCategory = z.infer<typeof EmailCategoryEnum>;

export const UrgencyEnum = z.enum(["low", "medium", "high", "urgent"]);
export const RiskLevelEnum = z.enum(["low", "medium", "high", "critical"]);
export type RiskLevel = z.infer<typeof RiskLevelEnum>;

export const IncomingEmailSchema = z.object({
  id: z.string().min(1).optional(),
  customer_name: z.string().min(1).max(200),
  customer_email: z.string().email().optional().or(z.literal("")),
  subject: z.string().min(2).max(500),
  body: z.string().min(5).max(15000),
});

export const ClassificationResultSchema = z.object({
  email_category: EmailCategoryEnum,
  customer_intent: z.string().min(3),
  urgency: UrgencyEnum,
  risk_level: RiskLevelEnum,
  important_entities: z.array(z.string()),
  requires_product_knowledge: z.boolean(),
  mandatory_human_approval: z.boolean(),
  knowledge_query: z.string(),
});

export const StructuredDraftSchema = z.object({
  email_category: EmailCategoryEnum,
  customer_request_summary: z.string().min(5),
  suggested_response: z.string().min(10),
  retrieved_source_references: z.array(
    z.object({
      title: z.string(),
      url: z.string(),
      section_heading: z.string().optional(),
    })
  ),
  risk_level: RiskLevelEnum,
  approval_requirement: z.enum(["mandatory_human_review", "eligible_for_trial_auto_send"]),
  suggested_next_action: z.string().min(3),
});

export type ClassificationResult = z.infer<typeof ClassificationResultSchema>;
export type StructuredDraft = z.infer<typeof StructuredDraftSchema>;

export const HIGH_RISK_CATEGORIES: ReadonlySet<EmailCategory> = new Set([
  "refund_cancellation",
  "complaint",
  "quotation",
  "project_request",
]);

/** Forbidden promise patterns that must never appear in unapproved AI drafts */
const UNSAFE_PROMISE_PATTERNS: RegExp[] = [
  /\b(we have (processed|issued|approved) your refund|refund is guaranteed|will refund \$?\d+)/i,
  /\b(guaranteed delivery (on|by)|we promise to deliver by|fixed price of \$\d[\d,]*)/i,
  /\b(100% uptime guarantee|we waive all fees)/i,
];

export function validateDraftSafety(draftText: string, category: EmailCategory): string[] {
  const errors: string[] = [];
  for (const pat of UNSAFE_PROMISE_PATTERNS) {
    if (pat.test(draftText)) {
      errors.push(`Draft violates safety policy (unauthorized commitment matching ${pat.source}).`);
    }
  }
  if (HIGH_RISK_CATEGORIES.has(category) && /\b(guaranteed|definitely free|approved refund)\b/i.test(draftText)) {
    errors.push("High-risk category draft contains unauthorized binding commitment.");
  }
  return errors;
}
