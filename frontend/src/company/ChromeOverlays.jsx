import { useState } from "react"
import { Hotspot } from "./Stage.jsx"

/** Default search pill matches 1.svg / 2.svg / 4.svg header (1920 design). */
const DEFAULT_SEARCH = { left: 1441, top: 20, width: 282, height: 53 }

/** Icon hit-targets sit after the search pill (user / bell / logout). */
const DEFAULT_ICONS = {
  menu: { left: 1755, top: 18, width: 52, height: 56 },
  bell: { left: 1818, top: 18, width: 52, height: 56 },
  logout: { left: 1875, top: 18, width: 40, height: 56 },
}

/**
 * Controls over the SVG header only — never redraws the purple bar.
 * Search input is opaque so the SVG "Search" label does not show through.
 */
export default function ChromeOverlays({
  query,
  onQuery,
  onHome,
  notifications,
  onOpenNotification,
  secondaryItems,
  onNavigateSecondary,
  onLogout,
  onOpenRawOcr,
  user,
  searchRect,
  iconRects,
}) {
  const [bellOpen, setBellOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const search = { ...DEFAULT_SEARCH, ...(searchRect || {}) }
  const icons = {
    menu: { ...DEFAULT_ICONS.menu, ...(iconRects?.menu || {}) },
    bell: { ...DEFAULT_ICONS.bell, ...(iconRects?.bell || {}) },
    logout: { ...DEFAULT_ICONS.logout, ...(iconRects?.logout || {}) },
  }

  return (
    <>
      <img
        className="co-ov co-chrome-brand"
        src="/company/utkarsh_branding_logo.svg"
        alt="Utkarsh"
        draggable={false}
        style={{ left: 28, top: 16, height: 42, width: "auto" }}
      />
      <Hotspot left={24} top={18} width={220} height={64} title="Home" onClick={onHome} />

      <div
        className="co-ov co-chrome-search"
        style={{ left: search.left, top: search.top, width: search.width, height: search.height }}
      >
        <input
          aria-label="Search"
          placeholder="Search"
          value={query || ""}
          onChange={(event) => onQuery?.(event.target.value)}
        />
      </div>

      <Hotspot
        left={icons.bell.left}
        top={icons.bell.top}
        width={icons.bell.width}
        height={icons.bell.height}
        title="Notifications"
        onClick={() => {
          setBellOpen((v) => !v)
          setMenuOpen(false)
        }}
      />
      <Hotspot
        left={icons.menu.left}
        top={icons.menu.top}
        width={icons.menu.width}
        height={icons.menu.height}
        title="Menu"
        onClick={() => {
          setMenuOpen((v) => !v)
          setBellOpen(false)
        }}
      />
      <Hotspot
        left={icons.logout.left}
        top={icons.logout.top}
        width={icons.logout.width}
        height={icons.logout.height}
        title="Log out"
        onClick={onLogout}
      />

      {onOpenRawOcr ? (
        <Hotspot
          className="co-chrome-hidden-hit"
          left={1728}
          top={34}
          width={24}
          height={24}
          title="Raw OCR JSON"
          aria-label="Open raw structured OCR output"
          onClick={onOpenRawOcr}
        />
      ) : null}

      {bellOpen ? (
        <div className="co-ov co-stage-menu" style={{ left: icons.bell.left - 160, top: 86 }} role="dialog" aria-label="Notifications">
          {user?.role === "admin" ? (
            <button
              type="button"
              className="co-stage-menu-admin"
              onClick={() => {
                onNavigateSecondary?.("Dashboard")
                setBellOpen(false)
              }}
            >
              Dashboard
            </button>
          ) : null}
          {user?.role === "admin" && notifications?.length ? (
            <div className="co-stage-menu-divider" aria-hidden />
          ) : null}
          {notifications?.length ? (
            notifications.map((item, index) => (
              <button
                key={index}
                type="button"
                onClick={() => {
                  if (item.id) onOpenNotification?.(item.id)
                  setBellOpen(false)
                }}
              >
                {item.text}
              </button>
            ))
          ) : user?.role === "admin" ? null : (
            <button type="button" onClick={() => setBellOpen(false)}>
              No notifications.
            </button>
          )}
        </div>
      ) : null}

      {menuOpen ? (
        <div className="co-ov co-stage-menu" style={{ left: icons.menu.left - 100, top: 86 }} role="menu">
          <div className="co-stage-menu-meta">
            {user?.username} · {user?.role || "user"}
          </div>
          {(secondaryItems || []).map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => {
                setMenuOpen(false)
                onNavigateSecondary?.(name)
              }}
            >
              {name}
            </button>
          ))}
        </div>
      ) : null}
    </>
  )
}
