/** An error answered by `/api/v1`: `{"error": {"code", "message", "fields"}}`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;

  constructor(status: number, code: string, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

/** The session is missing or stale (401): the app sends the user to the login. */
export class Unauthenticated extends ApiError {
  constructor(message = "Faça login para continuar") {
    super(401, "unauthenticated", message);
    this.name = "Unauthenticated";
  }
}
