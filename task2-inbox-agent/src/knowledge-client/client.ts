import { z } from "zod";
import { getConfig } from "../config.js";

export const CitationSchema = z.object({
  article_id: z.string(),
  title: z.string(),
  url: z.string(),
  section_heading: z.string().default(""),
  score: z.number().default(0),
  source_type: z.enum(["documentation", "expert_knowledge"]).default("documentation"),
});

export const ImageRefSchema = z.object({
  image_id: z.string(),
  image_url: z.string(),
  local_path: z.string().default(""),
  alt_text: z.string().default(""),
  section_heading: z.string().default(""),
});

export const KnowledgeQueryResponseSchema = z.object({
  query_id: z.string(),
  question: z.string(),
  answer: z.string(),
  answer_status: z.enum(["answered", "partial", "insufficient_evidence", "error"]),
  source_article_titles: z.array(z.string()),
  source_urls: z.array(z.string()),
  citations: z.array(CitationSchema),
  relevant_image_references: z.array(ImageRefSchema).default([]),
  confidence: z.number().nullable().optional(),
  human_assistance_required: z.boolean(),
  escalation_id: z.string().nullable().optional(),
  escalation_reason: z.string().default(""),
  ai_mode: z.enum(["live", "mock"]),
  model_used: z.string(),
  latency_ms: z.number(),
});

export type KnowledgeQueryResponse = z.infer<typeof KnowledgeQueryResponseSchema>;

export type KnowledgeLookupResult =
  | {
      state: "answered";
      data: KnowledgeQueryResponse;
    }
  | {
      state: "insufficient_evidence";
      data: KnowledgeQueryResponse;
    }
  | {
      state: "unavailable";
      error: string;
    };

export class KnowledgeBrainClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;

  constructor(baseUrl?: string, timeoutMs?: number) {
    const cfg = getConfig();
    this.baseUrl = (baseUrl ?? cfg.knowledgeBrainUrl).replace(/\/+$/, "");
    this.timeoutMs = timeoutMs ?? cfg.knowledgeBrainTimeoutMs;
  }

  async query(question: string, topK = 4): Promise<KnowledgeLookupResult> {
    try {
      const resp = await fetch(`${this.baseUrl}/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          top_k: topK,
          retrieval_mode: "hybrid",
          auto_escalate: true,
        }),
        signal: AbortSignal.timeout(this.timeoutMs),
      });

      if (!resp.ok) {
        const text = await resp.text().catch(() => "");
        return {
          state: "unavailable",
          error: `Knowledge Brain returned HTTP ${resp.status}: ${text.slice(0, 200)}`,
        };
      }

      const raw = await resp.json();
      const parsed = KnowledgeQueryResponseSchema.safeParse(raw);
      if (!parsed.success) {
        return {
          state: "unavailable",
          error: `Knowledge Brain schema mismatch: ${parsed.error.message}`,
        };
      }

      if (
        parsed.data.answer_status === "insufficient_evidence" ||
        parsed.data.answer_status === "error"
      ) {
        return { state: "insufficient_evidence", data: parsed.data };
      }

      return { state: "answered", data: parsed.data };
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      return {
        state: "unavailable",
        error: `Knowledge Brain unreachable (${msg})`,
      };
    }
  }
}
