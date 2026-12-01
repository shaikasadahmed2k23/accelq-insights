import { expect, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const OUT = resolve(dirname(fileURLToPath(import.meta.url)), "../../design/out");
mkdirSync(OUT, { recursive: true });

export const USERNAME = process.env.E2E_USERNAME ?? "admin";
export const PASSWORD = process.env.E2E_PASSWORD ?? "";

export function requirePassword() {
  if (!PASSWORD) throw new Error("Set E2E_PASSWORD (local admin password) to run the e2e checks");
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Session saved by global-setup.ts (one login per run; the login endpoint is rate limited). */
export const STATE_FILE = resolve(dirname(fileURLToPath(import.meta.url)), ".auth/state.json");

/** Open `path` signed in: the saved session normally; the login form only if it has expired. */
export async function login(page: Page, path = "/snapshot") {
  await page.goto(path);
  const signIn = page.getByRole("button", { name: "Sign in" });
  const target = new RegExp(escape(path));
  await expect(page.locator("main").or(signIn).first()).toBeVisible();
  if (await signIn.isVisible()) {
    await page.getByLabel("Username").fill(USERNAME);
    await page.getByLabel("Password").fill(PASSWORD);
    await signIn.click();
  }
  await expect(page).toHaveURL(target);
}

export async function noLoading(page: Page) {
  await expect(page.locator(".animate-shimmer")).toHaveCount(0);
  await expect(page.locator(".animate-spin")).toHaveCount(0);
}

export const toNumber = (text: string) => Number(text.replace(/[^0-9.]/g, ""));
