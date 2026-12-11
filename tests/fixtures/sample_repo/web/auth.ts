// Session token helpers for the web client.
export interface Session {
  token: string;
  expiresAt: number;
}

/** Returns true when the session token has expired. */
export function isExpired(session: Session, now: number = Date.now()): boolean {
  return session.expiresAt <= now;
}

export const refreshSession = async (session: Session): Promise<Session> => {
  if (!isExpired(session)) {
    return session;
  }
  const res = await fetch("/api/refresh", { method: "POST" });
  return (await res.json()) as Session;
};

export class AuthStore {
  private session: Session | null = null;

  login(token: string): void {
    this.session = { token, expiresAt: Date.now() + 3600_000 };
  }

  async currentToken(): Promise<string | null> {
    if (!this.session) return null;
    this.session = await refreshSession(this.session);
    return this.session.token;
  }
}
