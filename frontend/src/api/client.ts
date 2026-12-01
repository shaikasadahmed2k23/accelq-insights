/**
 * Small typed fetch client over the generated OpenAPI types (src/api/schema.d.ts).
 *
 * URLs are always relative: in production FastAPI serves this app from the same origin, and in
 * development the Vite proxy forwards /api, /auth, /sync and /admin. The session cookie is
 * httpOnly, so the browser attaches it; this code never sees or stores a token.
 */
import type { paths } from "./schema";

type Method = "get" | "post" | "put" | "delete";
type JsonContent<T> = { content: { "application/json": T } };

type Operation<P extends keyof paths, M extends Method> = Extract<paths[P][M], { responses: unknown }>;

/** Paths that support method M. */
export type PathWith<M extends Method> = {
  [P in keyof paths]: Operation<P, M> extends never ? never : P;
}[keyof paths];

type SuccessBody<O> = O extends { responses: { 200: JsonContent<infer R> } }
  ? R
  : O extends { responses: { 201: JsonContent<infer R> } }
    ? R
    : undefined;

type QueryOf<O> = O extends { parameters: { query?: infer Q } } ? Q : never;
type PathParamsOf<O> = O extends { parameters: { path: infer Q } } ? Q : never;
type BodyOf<O> = O extends { requestBody: JsonContent<infer B> } ? B : O extends { requestBody?: JsonContent<infer B> } ? B : never;

export type Query<P extends PathWith<"get">> = NonNullable<QueryOf<Operation<P, "get">>>;
export type Response<P extends keyof paths, M extends Method = "get"> = SuccessBody<Operation<P, M>>;

type Options<O> = {
  query?: QueryOf<O>;
  path?: PathParamsOf<O>;
  body?: BodyOf<O>;
  signal?: AbortSignal;
  /** Login handles its own 401 ("wrong password"); everything else sends the user to /login. */
  redirectOn401?: boolean;
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type QueryValue = string | number | boolean | null | undefined | readonly (string | number | boolean)[];

export function toSearchParams(query: Record<string, QueryValue> | undefined): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null) continue;
    // FastAPI list params repeat the key: ?project_ids=1&project_ids=2
    for (const item of Array.isArray(value) ? value : [value]) params.append(key, String(item));
  }
  return params;
}

export function loginRedirectUrl(): string {
  const here = `${window.location.pathname}${window.location.search}`;
  return `/login?next=${encodeURIComponent(here)}`;
}

function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const { detail } = body;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return "The request was rejected by the server (invalid parameters).";
  }
  return `Request failed (${status})`;
}

async function request<P extends keyof paths, M extends Method>(
  method: M,
  path: P,
  options: Options<Operation<P, M>> = {},
): Promise<SuccessBody<Operation<P, M>>> {
  let url: string = path;
  for (const [key, value] of Object.entries((options.path ?? {}))) {
    url = url.replace(`{${key}}`, encodeURIComponent(String(value)));
  }
  const search = toSearchParams(options.query).toString();
  if (search) url += `?${search}`;

  const response = await fetch(url, {
    method: method.toUpperCase(),
    credentials: "same-origin",
    headers: options.body === undefined ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
    body: options.body === undefined ? null : JSON.stringify(options.body),
    signal: options.signal ?? null,
  });

  const text = await response.text();
  const body: unknown = text ? JSON.parse(text) : undefined;

  if (response.status === 401 && options.redirectOn401 !== false && window.location.pathname !== "/login") {
    window.location.assign(loginRedirectUrl());
  }
  if (!response.ok) throw new ApiError(response.status, errorMessage(response.status, body));
  return body as SuccessBody<Operation<P, M>>;
}

export const api = {
  get: <P extends PathWith<"get">>(path: P, options?: Options<Operation<P, "get">>) => request("get", path, options),
  post: <P extends PathWith<"post">>(path: P, options?: Options<Operation<P, "post">>) => request("post", path, options),
  put: <P extends PathWith<"put">>(path: P, options?: Options<Operation<P, "put">>) => request("put", path, options),
  delete: <P extends PathWith<"delete">>(path: P, options?: Options<Operation<P, "delete">>) =>
    request("delete", path, options),
};
