import { type FormEvent, useState } from "react";
import { ApiError, loginUser, registerUser, type User } from "../../api/client";

interface AuthScreenProps {
  onAuthenticated: (user: User) => void;
}

export function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user =
        mode === "login"
          ? await loginUser({ email, password })
          : await registerUser({ email, password, display_name: displayName });
      onAuthenticated(user);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not reach the backend. Is the API running?");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-full bg-canvas dot-grid-canvas text-ink-primary flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-[380px] rounded-[6px] bg-surface border border-border-default p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-border-subtle pb-4">
          <div className="space-y-1">
            <h1 className="text-[16px] font-semibold tracking-[-0.015em] text-ink-primary">
              AI Companion
            </h1>
            <p className="text-[12px] text-ink-secondary">Sign in to open your dashboard.</p>
          </div>
          <div className="flex items-end shrink-0">
            <div
              role="img"
              aria-label="Nebi companion"
              className="pixelated shrink-0"
              style={{
                width: "96px",
                height: "96px",
                backgroundImage: "url(/assets/companions/black-cat/idle.png)",
                backgroundPosition: "0px 0px",
                backgroundSize: "576px 96px",
                backgroundRepeat: "no-repeat",
              }}
            />
            <img
              src="/assets/props/desk_lamp_on.png"
              alt=""
              width={96}
              height={96}
              className="pixelated shrink-0 -ml-4"
              style={{ width: "96px", height: "96px" }}
            />
          </div>
        </div>

        <div className="flex border-b border-border-subtle">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`flex-1 pb-2 text-[13px] font-medium transition-colors cursor-pointer border-b-2 -mb-[1px] ${
              mode === "login"
                ? "text-ink-primary border-accent"
                : "text-ink-secondary border-transparent hover:text-ink-primary"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`flex-1 pb-2 text-[13px] font-medium transition-colors cursor-pointer border-b-2 -mb-[1px] ${
              mode === "register"
                ? "text-ink-primary border-accent"
                : "text-ink-secondary border-transparent hover:text-ink-primary"
            }`}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          {mode === "register" && (
            <label className="block space-y-1">
              <span className="text-[12px] text-ink-secondary">Display Name</span>
              <input
                type="text"
                required
                maxLength={80}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Lucas"
                className="w-full h-[30px] px-2.5 rounded-[4px] bg-inset border border-border-strong text-[13px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
              />
            </label>
          )}

          <label className="block space-y-1">
            <span className="text-[12px] text-ink-secondary">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full h-[30px] px-2.5 rounded-[4px] bg-inset border border-border-strong text-[13px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
            />
          </label>

          <label className="block space-y-1">
            <span className="text-[12px] text-ink-secondary">Password</span>
            <input
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "register" ? "At least 8 characters" : "Enter password"}
              className="w-full h-[30px] px-2.5 rounded-[4px] bg-inset border border-border-strong text-[13px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
            />
          </label>

          {error && (
            <div
              role="alert"
              className="rounded-[4px] border border-danger px-2.5 py-2 text-[12px] text-danger"
              style={{ backgroundColor: "var(--color-status-danger-muted)" }}
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full h-[32px] rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[13px] hover:bg-accent-hover active:scale-[0.98] disabled:opacity-45 transition-all cursor-pointer"
          >
            {submitting
              ? "Working..."
              : mode === "login"
                ? "Sign In"
                : "Create Account"}
          </button>
        </form>

        <p className="text-[11px] text-ink-muted text-center font-mono">
          Local dev seed: <span className="text-ink-secondary">just seed-dev</span>
        </p>
      </div>
    </div>
  );
}
