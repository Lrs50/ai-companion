export interface HealthStatus {
  status: "ok";
  version: string;
  database_dialect: string;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`Health check failed (${response.status})`);
  }
  const data: unknown = await response.json();
  if (
    typeof data !== "object" ||
    data === null ||
    !("status" in data) ||
    !("version" in data) ||
    !("database_dialect" in data)
  ) {
    throw new Error("Invalid health payload");
  }
  const record = data as Record<string, unknown>;
  if (
    record.status !== "ok" ||
    typeof record.version !== "string" ||
    typeof record.database_dialect !== "string"
  ) {
    throw new Error("Invalid health field types");
  }
  return {
    status: "ok",
    version: record.version,
    database_dialect: record.database_dialect,
  };
}
