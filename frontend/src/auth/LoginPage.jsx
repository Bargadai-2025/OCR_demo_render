import { useState } from "react"

import { login } from "../services/auth.js"
import "./login.css"

export default function LoginPage({ onSignedIn, notice }) {
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [remember, setRemember] = useState(false)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    if (!email.trim()) {
      setError("Enter an email id.")
      return
    }
    setBusy(true)
    setError("")
    try {
      const user = await login(email.trim(), password)
      setPassword("")
      onSignedIn(user)
    } catch (caught) {
      setError(caught?.message || "Sign-in failed.")
    } finally {
      setBusy(false)
    }
  }

  const alert = error || notice

  return (
    <div className="login-page">
      <header className="login-header">
        <img src="/company/utkarsh_login_logo.svg" alt="Utkarsh Small Finance Bank" />
      </header>
      <form className="login-form" onSubmit={submit} aria-label="Sign in">
        <label className="login-label login-label-user" htmlFor="login-user-id">
          User ID
        </label>
        <input
          id="login-user-id"
          className="login-input login-input-user"
          type="email"
          placeholder="Enter your email address"
          autoComplete="username"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label className="login-label login-label-password" htmlFor="login-password">
          Password
        </label>
        <input
          id="login-password"
          className="login-input login-input-password"
          type="password"
          placeholder="Enter password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <label className="login-remember">
          <input
            type="checkbox"
            checked={remember}
            onChange={(event) => setRemember(event.target.checked)}
          />
          Remember me
        </label>
        <button className="login-submit" type="submit" disabled={busy}>
          LOGIN
        </button>
        {alert ? (
          <p className="login-alert" role="alert">
            {alert}
          </p>
        ) : null}
      </form>
      <footer className="login-footer" />
    </div>
  )
}
