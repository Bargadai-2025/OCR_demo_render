import { useEffect, useState } from "react"
import { BrowserRouter, Route, Routes } from "react-router-dom"

import AdminPortal from "./admin/AdminPortal.jsx"
import LoginPage from "./auth/LoginPage.jsx"
import Dashboard from "./dashboard/Dashboard.jsx"
import { AUTH_EXPIRED_EVENT, fetchCurrentUser, logout } from "./services/auth.js"

function MainApp() {
  const [user, setUser] = useState(undefined)
  const [notice, setNotice] = useState("")

  useEffect(() => {
    fetchCurrentUser()
      .then(setUser)
      .catch((caught) => {
        setNotice(caught?.message || "Could not check the sign-in session.")
        setUser(null)
      })
  }, [])

  useEffect(() => {
    const expired = () => {
      setNotice("Your session has ended. Sign in again.")
      setUser(null)
    }
    window.addEventListener(AUTH_EXPIRED_EVENT, expired)
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, expired)
  }, [])

  if (user === undefined) return <p className="mu" style={{ padding: 16 }}>Checking sign-in…</p>
  if (!user) {
    return (
      <LoginPage
        notice={notice}
        onSignedIn={(signedIn) => {
          setNotice("")
          setUser(signedIn)
        }}
      />
    )
  }
  return (
    <Dashboard
      key={user.id}
      user={user}
      onLogout={() => {
        logout().finally(() => setUser(null))
      }}
    />
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/dashboard/*" element={<AdminPortal />} />
        <Route path="*" element={<MainApp />} />
      </Routes>
    </BrowserRouter>
  )
}