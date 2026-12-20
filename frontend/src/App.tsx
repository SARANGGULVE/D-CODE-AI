import { useState } from 'react'
import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import JobTray from './components/JobTray'
import Catalog from './pages/Catalog'
import Dashboard from './pages/Dashboard'
import Hunt from './pages/Hunt'
import LensAssist from './pages/LensAssist'
import ReportDetail from './pages/ReportDetail'
import Reports from './pages/Reports'
import Scan from './pages/Scan'

// Material-style icons (24px viewBox), drawn inline so no icon package is needed.
const ICON: Record<string, string> = {
  home: 'M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z',
  catalog:
    'M19 3h-4.18C14.4 1.84 13.3 1 12 1s-2.4.84-2.82 2H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 0c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm2 14H7v-2h7v2zm3-4H7v-2h10v2zm0-4H7V7h10v2z',
  detect: 'M5 9.2h3V19H5zM10.6 5h2.8v14h-2.8zm5.6 8H19v6h-2.8z',
  reports:
    'M20.54 5.23l-1.39-1.68C18.88 3.21 18.47 3 18 3H6c-.47 0-.88.21-1.16.55L3.46 5.23C3.17 5.57 3 6.02 3 6.5V19c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V6.5c0-.48-.17-.93-.46-1.27zM12 17.5L6.5 12H10v-2h4v2h3.5L12 17.5zM5.12 5l.81-1h12l.94 1H5.12z',
  chevron: 'M7.41 15.41 12 10.83l4.59 4.58L18 14l-6-6-6 6z',
  collapse: 'M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z',
  menu: 'M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z',
}

function Icon({ name }: { name: string }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={ICON[name]} />
    </svg>
  )
}

type Item = { to: string; label: string }
const GROUPS: { label: string; icon: string; items: Item[] }[] = [
  { label: 'Catalog', icon: 'catalog', items: [{ to: '/catalog', label: 'Designs' }] },
  {
    label: 'Detection',
    icon: 'detect',
    items: [
      { to: '/scan', label: 'Scan Images' },
      { to: '/hunt', label: 'Hunt the Web' },
      { to: '/lens', label: 'Google Lens (Assisted)' },
    ],
  },
  { label: 'Reports', icon: 'reports', items: [{ to: '/reports', label: 'Match Reports' }] },
]

function Group({ label, icon, items, collapsed }: { label: string; icon: string; items: Item[]; collapsed: boolean }) {
  const { pathname } = useLocation()
  const current = items.some((i) => pathname === i.to || pathname.startsWith(i.to + '/'))
  const [open, setOpen] = useState(true)
  if (collapsed) {
    // icon rail: the group icon opens its first page; the name shows on hover
    return (
      <NavLink to={items[0].to} className={`nav-item ${current ? 'current' : ''}`} title={label}>
        <Icon name={icon} />
      </NavLink>
    )
  }
  return (
    <div className="nav-group">
      <button className={`nav-item nav-head ${current ? 'current' : ''}`} onClick={() => setOpen((o) => !o)}>
        <Icon name={icon} />
        <span>{label}</span>
        <span className={`chev ${open ? '' : 'closed'}`}>
          <Icon name="chevron" />
        </span>
      </button>
      {open && (
        <div className="nav-sub">
          {items.map((i) => (
            <NavLink key={i.to} to={i.to} className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
              {i.label}
            </NavLink>
          ))}
        </div>
      )}
    </div>
  )
}

export default function App() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('sidebar') === 'collapsed')
  const toggle = () =>
    setCollapsed((c) => {
      localStorage.setItem('sidebar', c ? 'expanded' : 'collapsed')
      return !c
    })

  return (
    <div className={`shell ${collapsed ? 'collapsed' : ''}`}>
      <aside className="sidebar">
        <div className="brand">
          {collapsed ? (
            <img className="brand-icon" src="/favicon.png" alt="D-CODE AI" />
          ) : (
            <img src="/logo-dark.png" alt="D-CODE AI - Design Copy & Originality Detection Engine" />
          )}
        </div>
        <button
          className="nav-item nav-toggle"
          onClick={toggle}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          <Icon name={collapsed ? 'menu' : 'collapse'} />
          <span>Collapse</span>
        </button>
        <div className="nav-title">Navigation</div>
        <nav>
          <NavLink to="/" end className={({ isActive }) => `nav-item ${isActive ? 'current' : ''}`} title="Home">
            <Icon name="home" />
            <span>Home</span>
          </NavLink>
          {GROUPS.map((g) => (
            <Group key={g.label} {...g} collapsed={collapsed} />
          ))}
        </nav>
        <p className="sidebar-note">
          Scores are an automated screening signal, not legal advice. Every case needs review by an IP lawyer.
        </p>
      </aside>
      <main className="content">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/catalog" element={<Catalog />} />
          <Route path="/scan" element={<Scan />} />
          <Route path="/hunt" element={<Hunt />} />
          <Route path="/lens" element={<LensAssist />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/reports/:id" element={<ReportDetail />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <JobTray />
    </div>
  )
}
