import { ApiError, apiRequest } from "./http";

export interface User {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
}

export async function fetchMe(): Promise<User | null> {
  try {
    const data = await apiRequest<{ user: User }>("/api/auth/me");
    return data.user;
  } catch (err: unknown) {
    if (err instanceof ApiError && err.status === 401) {
      return null;
    }
    throw err;
  }
}

export async function registerUser(input: {
  email: string;
  password: string;
  display_name: string;
}): Promise<User> {
  const data = await apiRequest<{ user: User }>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return data.user;
}

export async function loginUser(input: { email: string; password: string }): Promise<User> {
  const data = await apiRequest<{ user: User }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return data.user;
}

export async function logoutUser(): Promise<void> {
  await apiRequest<void>("/api/auth/logout", { method: "POST" });
}
