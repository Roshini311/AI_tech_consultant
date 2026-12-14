import { describe, it, expect } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createApp } from "../src/index.js";

describe("Task 2 Inbox Agent Health", () => {
  it("initializes database and serves /health", async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "t2-health-"));
    const dbFile = path.join(tmpDir, "test.db");
    const { app, db } = createApp(dbFile);

    const server = app.listen(0);
    const addr = server.address() as { port: number };
    try {
      const res = await fetch(`http://127.0.0.1:${addr.port}/health`);
      expect(res.status).toBe(200);
      const body = (await res.json()) as Record<string, unknown>;
      expect(body.status).toBe("ok");
      expect(body.service).toBe("task2-inbox-agent");
      expect(body.email_sending_mode).toBe("simulated");
    } finally {
      server.close();
      db.close();
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
