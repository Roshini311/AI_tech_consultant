import path from "node:path";
import { fileURLToPath } from "node:url";
import dotenv from "dotenv";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "../..");
dotenv.config({ path: path.join(rootDir, ".env") });

export interface AppConfig {
  port: number;
  aiMode: "live" | "mock";
  anthropicApiKey: string;
  claudeModelPrimary: string;
  claudeModelFast: string;
  claudeMaxTokens: number;
  knowledgeBrainUrl: string;
  knowledgeBrainTimeoutMs: number;
  dbPath: string;
  promptVersion: string;
  autonomousApprovalThreshold: number;
  emailSendingMode: "simulated";
  corsOrigins: string[];
}

export function getConfig(): AppConfig {
  const apiKey = (process.env.ANTHROPIC_API_KEY ?? "").trim();
  const rawMode = (process.env.AI_MODE ?? "auto").trim().toLowerCase();
  const aiMode: "live" | "mock" =
    rawMode === "mock" ? "mock" : rawMode === "live" ? "live" : apiKey ? "live" : "mock";

  const rawDbPath = process.env.TASK2_DB_PATH ?? path.join(rootDir, "data", "task2_inbox.db");
  const dbPath = path.isAbsolute(rawDbPath)
    ? rawDbPath
    : path.resolve(__dirname, "..", rawDbPath);

  return {
    port: Number(process.env.TASK2_PORT ?? 8002),
    aiMode,
    anthropicApiKey: apiKey,
    claudeModelPrimary: process.env.CLAUDE_MODEL_PRIMARY ?? "claude-sonnet-4-20250514",
    claudeModelFast: process.env.CLAUDE_MODEL_FAST ?? "claude-haiku-4-5-20251001",
    claudeMaxTokens: Number(process.env.CLAUDE_MAX_TOKENS ?? 2048),
    knowledgeBrainUrl: process.env.KNOWLEDGE_BRAIN_URL ?? "http://localhost:8001",
    knowledgeBrainTimeoutMs: Number(process.env.KNOWLEDGE_BRAIN_TIMEOUT_MS ?? 15000),
    dbPath,
    promptVersion: process.env.PROMPT_VERSION_INBOX ?? "v1.0.0",
    autonomousApprovalThreshold: Number(process.env.AUTONOMOUS_APPROVAL_THRESHOLD ?? 20),
    emailSendingMode: "simulated",
    corsOrigins: (process.env.CORS_ORIGINS ?? "http://localhost:5173,http://127.0.0.1:5173")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean),
  };
}
