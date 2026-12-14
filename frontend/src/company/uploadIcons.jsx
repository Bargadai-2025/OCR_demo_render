/** Icons traced from frontend/ignore/02-upload-summary.svg. Coordinates stay in the artboard. */

function Mark({ box, width, height, children }) {
  return (
    <svg viewBox={box} width={width} height={height} aria-hidden="true">
      {children}
    </svg>
  )
}

export function DocIcon() {
  return (
    <Mark box="544.6 407.4 20.6 31.2" width="21" height="31">
      <path fill="#7540a8" d="M544.82,407.57h12.41l7.76,7.76v23.27h-20.17v-31.03Z" />
      <path fill="#7540a8" d="M557.23,407.57v7.76h7.76" />
      <path fill="none" stroke="#fff" strokeWidth="2" d="M549.48,424.63h10.86M549.48,430.84h10.86" />
    </Mark>
  )
}

export function CheckIcon({ size = 31 }) {
  return (
    <Mark box="883.46 407.56 31.04 31.04" width={size} height={size}>
      <circle cx="898.98" cy="423.08" r="15.52" fill="#22a54a" />
      <path fill="none" stroke="#fff" strokeWidth="4.21" strokeLinecap="round" strokeLinejoin="round" d="M891.22,423.08l5.54,5.76,10.2-11.08" />
    </Mark>
  )
}

export function ClockIcon({ size = 31 }) {
  return (
    <Mark box="1236.34 407.56 31.04 31.04" width={size} height={size}>
      <circle cx="1251.86" cy="423.08" r="15.52" fill="#f59e0b" />
      <path fill="none" stroke="#fff" strokeWidth="3.41" strokeLinecap="round" strokeLinejoin="round" d="M1251.86,415.32v7.76l5.43,3.88" />
    </Mark>
  )
}

export function AlertIcon({ size = 31 }) {
  return (
    <Mark box="1587.94 408.6 30 30" width={size} height={size}>
      <circle cx="1602.94" cy="423.6" r="15" fill="#e02424" />
      <rect x="1601.14" y="415.6" width="3.6" height="10.5" rx="1.8" fill="#fff" />
      <circle cx="1602.94" cy="430.6" r="2.1" fill="#fff" />
    </Mark>
  )
}

export function RowClockIcon() {
  return (
    <Mark box="1451.11 597.07 22.36 22.36" width="22" height="22">
      <circle cx="1462.29" cy="608.25" r="11.18" fill="#f59e0b" />
      <path fill="none" stroke="#fff" strokeWidth="2.46" strokeLinecap="round" strokeLinejoin="round" d="M1462.29,602.66v5.59l3.91,2.8" />
    </Mark>
  )
}

export function PersonIcon() {
  return (
    <Mark box="57.5 816.5 23 23" width="22" height="22">
      <circle cx="68.7" cy="822.64" r="5.28" fill="#5a0096" />
      <path fill="#5a0096" d="M58.8,838.04c0-5.87,4.4-8.8,9.9-8.8s9.9,2.93,9.9,8.8h-19.81Z" />
    </Mark>
  )
}

export function StepClock({ done = false }) {
  return (
    <Mark box="37.2 479.7 19.2 19.2" width="16" height="16">
      <circle cx="46.77" cy="489.22" r="9.32" fill={done ? "#f1dcff" : "#dccae8"} stroke="#5a0096" />
      <path fill="none" stroke="#5a0096" strokeLinecap="round" strokeLinejoin="round" d="M46.46,482.97v7.5l5,3" />
    </Mark>
  )
}

export function BellIcon() {
  return (
    <Mark box="1764 21 42 48" width="36" height="41">
      <path fill="#fff" d="M1781.84,66.93c-3.38,0-6.14-3.2-6.14-7.14,0-.79.55-1.43,1.23-1.43s1.23.64,1.23,1.43c0,2.36,1.65,4.29,3.68,4.29s3.68-1.92,3.68-4.29c0-.79.55-1.43,1.23-1.43s1.23.64,1.23,1.43c0,3.94-2.75,7.14-6.14,7.14Z" />
      <path fill="#fff" d="M1795.34,61.22h-27c-1.58,0-2.86-1.5-2.86-3.33,0-.98.36-1.9,1-2.53.04-.04.09-.08.13-.11,2.4-2.44,3.78-5.95,3.78-9.66v-5.32c0-7.35,5.14-13.34,11.45-13.34.26,0,.54,0,.81.06.67.13,1.12.87,1.01,1.64-.11.78-.76,1.3-1.41,1.17-.13-.02-.27-.02-.4-.02-4.96,0-9,4.7-9,10.48v5.32c0,4.6-1.73,8.96-4.75,11.95-.02.02-.05.04-.07.06-.04.06-.09.16-.09.3,0,.26.19.48.41.48h27c.22,0,.41-.22.41-.48,0-.13-.04-.23-.09-.3-.02-.02-.05-.04-.07-.06-3.02-2.99-4.75-7.34-4.75-11.95v-2.08c0-.79.55-1.43,1.23-1.43s1.23.64,1.23,1.43v2.08c0,3.71,1.38,7.22,3.78,9.67.04.03.09.07.13.11.64.63,1,1.56,1,2.53,0,1.84-1.28,3.33-2.86,3.33Z" />
      <path fill="#fff" d="M1793.3,40.26c-4.51,0-8.18-4.27-8.18-9.53s3.67-9.53,8.18-9.53,8.18,4.27,8.18,9.53-3.67,9.53-8.18,9.53ZM1793.3,24.07c-3.16,0-5.73,2.99-5.73,6.67s2.57,6.67,5.73,6.67,5.73-2.99,5.73-6.67-2.57-6.67-5.73-6.67Z" />
    </Mark>
  )
}

export function PowerIcon() {
  return (
    <Mark box="1825.6 21.2 40 45.8" width="36" height="41">
      <path fill="#fff" d="M1845.63,25.56v-2.04c0-1.28-.9-2.31-2-2.31s-2,1.03-2,2.31v2.04c-8.99,1.15-16,9.96-16,20.62,0,11.44,8.07,20.75,18,20.75s18-9.31,18-20.75c0-10.66-7.01-19.47-16-20.62h0ZM1843.62,62.31c-7.71,0-13.99-7.24-13.99-16.13,0-8.11,5.22-14.84,11.99-15.96v9.38c0,1.28.9,2.31,2,2.31s2-1.03,2-2.31v-9.38c6.77,1.12,11.99,7.85,11.99,15.96,0,8.89-6.28,16.13-13.99,16.13h0Z" />
    </Mark>
  )
}

export function SearchIcon() {
  return (
    <Mark box="1682.5 34 22.5 23" width="22" height="22">
      <path fill="#515151" d="M1693.47,53.5c-4.35.63-8.32-2.99-8.86-8.1-.54-5.11,2.55-9.76,6.91-10.39,4.35-.63,8.32,2.99,8.86,8.1.53,5.1-2.56,9.75-6.91,10.39ZM1691.86,38.24c-2.83.41-4.84,3.44-4.49,6.75.35,3.32,2.93,5.68,5.76,5.26,2.83-.41,4.84-3.44,4.49-6.75h0c-.35-3.32-2.93-5.67-5.76-5.26Z" />
      <path fill="#515151" d="M1703.96,56.2c-.37.05-.74-.07-1.03-.33l-6.13-5.6c-.61-.55-.71-1.58-.24-2.29s1.35-.84,1.95-.28h0l6.13,5.6c.61.55.71,1.58.24,2.29-.23.34-.56.56-.93.62Z" />
    </Mark>
  )
}

export function ProgressRing() {
  return (
    <Mark box="294 505 145 128" width="130" height="114">
      <path
        fill="#f1dcff"
        stroke="#5a0096"
        strokeWidth="0.72"
        d="M406.8,623.51c-1.62,0-3.24-.62-4.48-1.85-2.47-2.47-2.47-6.48,0-8.95,10.01-10.01,15.52-23.32,15.52-37.48s-5.51-27.47-15.52-37.48-23.32-15.52-37.48-15.52-27.47,5.51-37.48,15.52-15.52,23.32-15.52,37.48,5.51,27.47,15.52,37.48c2.47,2.47,2.47,6.48,0,8.95-2.47,2.47-6.48,2.47-8.95,0-12.4-12.4-19.23-28.89-19.23-46.43s6.83-34.03,19.23-46.43c12.4-12.4,28.89-19.23,46.43-19.23s34.03,6.83,46.43,19.23c12.4,12.4,19.23,28.89,19.23,46.43s-6.83,34.03-19.23,46.43c-1.24,1.24-2.86,1.85-4.48,1.85Z"
      />
    </Mark>
  )
}

const KPI = {
  doc: DocIcon,
  ok: CheckIcon,
  warn: ClockIcon,
  alert: AlertIcon,
}

export function KpiIcon({ name }) {
  const Icon = KPI[name] || DocIcon
  return <Icon />
}

export function StatusIcon({ tone }) {
  if (tone === "ok") return <CheckIcon size={22} />
  if (tone === "alert") return <AlertIcon size={22} />
  return <RowClockIcon />
}

export function ContactIcons() {
  return (
    <span className="us-actions us-actions-plain">
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
        <path
          fill="#5a0096"
          d="M20 15.5c-1.25 0-2.45-.2-3.57-.57a1.02 1.02 0 0 0-1.02.24l-2.2 2.2a15.05 15.05 0 0 1-6.59-6.59l2.2-2.21c.28-.27.36-.66.25-1A11.36 11.36 0 0 1 8.5 4c0-.55-.45-1-1-1H4c-.55 0-1 .45-1 1 0 9.39 7.61 17 17 17 .55 0 1-.45 1-1v-3.5c0-.55-.45-1-1-1Z"
        />
      </svg>
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
        <path
          fill="#5a0096"
          d="M20 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2Zm0 4-8 5-8-5V6l8 5 8-5v2Z"
        />
      </svg>
    </span>
  )
}
