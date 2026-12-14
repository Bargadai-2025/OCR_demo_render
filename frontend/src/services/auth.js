export const AUTH_EXPIRED_EVENT = "auth:expired"

export function notifyAuthExpired() {
  window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
}

export async function fetchCurrentUser() {
  const response = await fetch("/api/auth/me", { credentials: "same-origin" })
  if (response.status === 401) return null
  if (!response.ok) throw new Error(await errorText(response, "Could not check the sign-in session."))
  const payload = await response.json()
  return payload.user || null
}

export async function login(email, password) {
  const response = await fetch("/api/auth/login", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: email, password }),
  })
  if (!response.ok) throw new Error(await errorText(response, "Sign-in failed."))
  const payload = await response.json()
  return payload.user
}

export async function logout() {
  await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {})
}

export async function errorText(response, fallback) {
  try {
    const payload = await response.json()
    if (typeof payload.detail === "string") return payload.detail
  } catch {
    // The body was not JSON.
  }
  return fallback
}
