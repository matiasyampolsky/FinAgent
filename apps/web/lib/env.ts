import fs from "node:fs";
import path from "node:path";

let cachedDotEnv: Record<string, string> | null = null;

function readRootDotEnv(): Record<string, string> {
  if (cachedDotEnv !== null) {
    return cachedDotEnv;
  }
  const map: Record<string, string> = {};
  if (process.env.NODE_ENV === "production") {
    cachedDotEnv = map;
    return map;
  }
  const candidates = [
    path.resolve(process.cwd(), ".env"),
    path.resolve(process.cwd(), "../../.env"),
  ];
  for (const filePath of candidates) {
    if (!fs.existsSync(filePath)) continue;
    const raw = fs.readFileSync(filePath, "utf8");
    for (const line of raw.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) continue;
      const eq = trimmed.indexOf("=");
      if (eq <= 0) continue;
      const key = trimmed.slice(0, eq).trim();
      let value = trimmed.slice(eq + 1).trim();
      if (
        (value.startsWith('"') && value.endsWith('"')) ||
        (value.startsWith("'") && value.endsWith("'"))
      ) {
        value = value.slice(1, -1);
      }
      if (!(key in map)) {
        map[key] = value;
      }
    }
    break;
  }
  cachedDotEnv = map;
  return map;
}

function getEnv(name: string, fallback = ""): string {
  const fromProc = process.env[name];
  if (fromProc !== undefined && fromProc !== "") {
    return fromProc;
  }
  const fromFile = readRootDotEnv()[name];
  return fromFile !== undefined && fromFile !== "" ? fromFile : fallback;
}

export function getServerConfig() {
  const rawRate = Number.parseInt(getEnv("RATE_LIMIT_LOGIN_PER_MINUTE", "5"), 10);
  return {
    apiBaseUrl: getEnv("API_BASE_URL", "http://localhost:8000").replace(/\/+$/, ""),
    apiKey: getEnv("API_KEY", ""),
    accessPassword: getEnv("ACCESS_PASSWORD", ""),
    sessionSecret: getEnv("SESSION_SECRET", ""),
    referenceMonth: getEnv("REFERENCE_DATE", "2026-12-31").slice(0, 7),
    rateLimitLoginPerMinute: Number.isFinite(rawRate) && rawRate > 0 ? rawRate : 5,
  };
}
