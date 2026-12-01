import { request, type FullConfig } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname } from "node:path";

import { PASSWORD, requirePassword, STATE_FILE, USERNAME } from "./helpers";

/**
 * Sign in once for the whole run and save the session cookie. The login endpoint is rate limited
 * (5 attempts per minute per IP), so tests reuse this session instead of signing in each time.
 */
export default async function globalSetup(config: FullConfig) {
  requirePassword();
  const baseURL = config.projects[0]?.use.baseURL;
  const context = await request.newContext({ baseURL });
  const response = await context.post("/auth/login", { data: { username: USERNAME, password: PASSWORD } });
  if (!response.ok()) throw new Error(`Login for the e2e run failed: ${response.status()} ${await response.text()}`);
  mkdirSync(dirname(STATE_FILE), { recursive: true });
  await context.storageState({ path: STATE_FILE });
  await context.dispose();
}
