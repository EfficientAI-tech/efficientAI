import { Outlet, Link, useLocation } from 'react-router-dom'
import { useAuthStore } from '../store/authStore'
import { useAgentStore, type Agent } from '../store/agentStore'
import { useLicenseStore } from '../store/licenseStore'
import { useQuery } from '@tanstack/react-query'
import { apiClient } from '../lib/api'
import { Profile } from '../types/api'
import {
  LayoutDashboard,
  LogOut,
  User,
  Menu,
  Phone,
  Users,
  FileText,
  Shield,
  BarChart3,
  Plug,
  ChevronRight,
  ChevronDown,
  ChevronLeft,
  Database,
  Settings,
  Bot,
  Activity,
  PieChart,
  Bell,
  History,
  Key,
  Clock,
  Volume2,
  Gamepad2,
  ScrollText,
  Github,
  Upload,
  Wrench,
  FlaskConical,
  ClipboardCheck,
  SlidersHorizontal,
  MessageSquare,
  Gauge,
  Ruler,
  LayoutGrid,
  PhoneCall,
  AudioLines,
  ArrowLeft,
  Info,
  X,
} from 'lucide-react'
import { useState, useEffect, useRef } from 'react'
import Logo from './Logo'
import { consumeJoinNotice } from '../lib/joinNotice'
import WorkspaceSwitcher from './WorkspaceSwitcher'
import WalkthroughRail from './walkthrough/WalkthroughRail'
import { getSettingsReturnPath, rememberSettingsReturnPath } from '../lib/settingsReturnPath'

interface NavItem {
  name: string
  href: string
  icon: React.ComponentType<{ className?: string }>
  enterpriseFeature?: string
}

interface NavSection {
  title: string
  items: NavItem[]
  icon: React.ComponentType<{ className?: string }>
}

const navigationSections: NavSection[] = [
  {
    title: 'Simulations',
    icon: FlaskConical,
    items: [
      { name: 'Agents', href: '/agents', icon: Bot },
      { name: 'Personas', href: '/personas', icon: Users },
      { name: 'Scenarios', href: '/scenarios', icon: FileText },
      { name: 'Evaluators', href: '/evaluate-test-agents', icon: Gauge },
      { name: 'Results', href: '/results', icon: BarChart3 },
      { name: 'Tools', href: '/tools', icon: Wrench },
      { name: 'Red Teaming', href: '/red-team', icon: Shield },
    ],
  },
  {
    title: 'Playground',
    icon: Gamepad2,
    items: [
      { name: 'Agent Playground', href: '/playground', icon: MessageSquare },
      { name: 'Voice Playground', href: '/voice-playground', icon: Volume2, enterpriseFeature: 'voice_playground' },
    ],
  },
  {
    title: 'Evaluations',
    icon: ClipboardCheck,
    items: [
      { name: 'Prompts', href: '/prompts', icon: ScrollText },
      { name: 'Imports', href: '/call-imports', icon: Upload, enterpriseFeature: 'call_imports' },
    ],
  },
  {
    title: 'Observability',
    icon: Activity,
    items: [
      { name: 'Overview', href: '/observability', icon: LayoutGrid },
      { name: 'Calls', href: '/observability/calls', icon: PhoneCall },
      { name: 'Usage', href: '/observability/usage', icon: PieChart },
    ],
  },
  {
    title: 'Configurations',
    icon: SlidersHorizontal,
    items: [
      { name: 'Voice Bundles', href: '/voicebundles', icon: AudioLines },
      { name: 'Alerts', href: '/alerts', icon: Bell, enterpriseFeature: 'alerts' },
      { name: 'Alert History', href: '/alerts/history', icon: History, enterpriseFeature: 'alerts' },
      { name: 'Cron Jobs', href: '/cron-jobs', icon: Clock },
    ],
  },
]

const otherNavigation: NavItem[] = [
  { name: 'Dashboard', href: '/', icon: LayoutDashboard },
  { name: 'Metrics', href: '/metrics-management', icon: Ruler },
]

const settingsNavigation: NavItem[] = [
  { name: 'API Keys', href: '/settings/api-keys', icon: Key },
  { name: 'Integrations', href: '/settings/integrations', icon: Plug },
  { name: 'Cloud Storage', href: '/settings/cloud-storage', icon: Database },
  { name: 'Telephony', href: '/settings/telephony', icon: Phone },
  { name: 'Members and Access', href: '/settings/members', icon: Shield },
]

const settingsEntry: NavItem = { name: 'Settings', href: '/settings/api-keys', icon: Settings }

const SIDEBAR_COLLAPSED_KEY = 'sidebarCollapsed'

function readSidebarCollapsedPreference(): boolean {
  if (typeof window === 'undefined') return false
  return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === 'true'
}

function getMainNavItems(): NavItem[] {
  const items: NavItem[] = [...otherNavigation]
  for (const section of navigationSections) {
    items.push(...section.items)
  }
  items.push(settingsEntry)
  return items
}

function isSettingsPath(pathname: string): boolean {
  return pathname === '/settings' || pathname.startsWith('/settings/')
}

function isNavItemActive(href: string, pathname: string): boolean {
  if (href === '/') {
    return pathname === '/'
  }
  if (href === '/observability') {
    return pathname === '/observability'
  }
  if (href === '/tools') {
    // Knowledge bases live under Tools; their detail pages keep the Tools item lit.
    return pathname === href || pathname.startsWith('/tools/') || pathname.startsWith('/knowledge-bases')
  }
  if (href === '/alerts') {
    return pathname === '/alerts' || (
      pathname.startsWith('/alerts/') && !pathname.startsWith('/alerts/history')
    )
  }
  if (href === '/settings/api-keys') {
    return pathname === '/settings' || pathname === href || pathname.startsWith(`${href}/`)
  }
  return pathname === href || pathname.startsWith(`${href}/`)
}

export default function Layout() {
  const location = useLocation()
  const { selectedAgent, setSelectedAgent, loadPreferences, isInitialized } = useAgentStore()
  const { fetchLicense } = useLicenseStore()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [desktopSidebarCollapsed, setDesktopSidebarCollapsed] = useState(readSidebarCollapsedPreference)
  const [showAgentDropdown, setShowAgentDropdown] = useState(false)

  const toggleDesktopSidebar = () => {
    setDesktopSidebarCollapsed((prev) => {
      const next = !prev
      localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(next))
      return next
    })
  }

  // Fetch agents
  const { data: agents = [], isSuccess: agentsLoaded } = useQuery({
    queryKey: ['agents'],
    queryFn: () => apiClient.listAgents(),
  })

  // Load user preferences and license info on mount
  useEffect(() => {
    loadPreferences()
    fetchLicense()
  }, [loadPreferences, fetchLicense])

  // Auto-select first agent if none is selected (after both preferences and agents are loaded)
  useEffect(() => {
    if (agentsLoaded && isInitialized && !selectedAgent && agents.length > 0) {
      setSelectedAgent(agents[0])
    }
  }, [agents, agentsLoaded, isInitialized, selectedAgent, setSelectedAgent])

  // Clear selection if selected agent no longer exists (only after both have loaded)
  useEffect(() => {
    // Only run cleanup after agents query has completed AND preferences are initialized
    if (!agentsLoaded || !isInitialized) return

    if (selectedAgent && !agents.find((a: Agent) => a.id === selectedAgent.id)) {
      if (agents.length > 0) {
        setSelectedAgent(agents[0])
      } else {
        setSelectedAgent(null)
      }
    }
  }, [agents, agentsLoaded, isInitialized, selectedAgent, setSelectedAgent])

  const [joinNotice, setJoinNotice] = useState<string | null>(null)

  useEffect(() => {
    setJoinNotice(consumeJoinNotice())
  }, [])

  useEffect(() => {
    rememberSettingsReturnPath(location.pathname, location.search)
  }, [location.pathname, location.search])

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Mobile sidebar */}
      <div
        className={`fixed inset-0 z-40 lg:hidden ${sidebarOpen ? '' : 'pointer-events-none'
          }`}
      >
        <div
          className={`fixed inset-0 bg-gray-600 bg-opacity-75 transition-opacity ${sidebarOpen ? 'opacity-100' : 'opacity-0'
            }`}
          onClick={() => setSidebarOpen(false)}
        />
        <div
          className={`fixed inset-y-0 left-0 w-64 bg-white shadow-xl transition-transform duration-300 ease-in-out ${sidebarOpen ? 'translate-x-0' : '-translate-x-full'
            }`}
        >
          <SidebarContent location={location} />
        </div>
      </div>

      {/* Desktop sidebar */}
      <div
        className={`hidden lg:fixed lg:inset-y-0 lg:z-40 lg:flex lg:flex-col transition-[width] duration-300 ease-in-out ${desktopSidebarCollapsed ? 'lg:w-16' : 'lg:w-64'
          }`}
      >
        <div className="flex flex-col h-full w-full bg-white border-r border-gray-200 shadow-sm overflow-hidden">
          <SidebarContent
            location={location}
            collapsed={desktopSidebarCollapsed}
            onToggleCollapse={toggleDesktopSidebar}
          />
        </div>
      </div>

      {/* Main content */}
      <div
        className={`flex flex-col flex-1 transition-[padding] duration-300 ease-in-out ${desktopSidebarCollapsed ? 'lg:pl-16' : 'lg:pl-64'
          }`}
      >
        {/* Top bar */}
        <div
          className={`fixed top-0 left-0 right-0 z-30 flex-shrink-0 flex h-16 bg-white shadow-sm border-b border-gray-200 transition-[left] duration-300 ease-in-out ${desktopSidebarCollapsed ? 'lg:left-16' : 'lg:left-64'
            }`}
        >
          <button
            type="button"
            className="px-4 text-gray-500 hover:text-gray-700 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-gray-500 lg:hidden"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open navigation menu"
          >
            <Menu className="h-6 w-6" />
          </button>
          <div className="flex-1 px-4 flex justify-between items-center">
            {/* Agent Selector */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setShowAgentDropdown(!showAgentDropdown)}
                className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
              >
                <Phone className="h-4 w-4 text-gray-500" />
                <span className="min-w-[120px] text-left">
                  {selectedAgent ? (
                    <>
                      {selectedAgent.name}
                      {selectedAgent.agent_id && (
                        <span className="ml-2 font-mono text-xs text-gray-500">
                          ({selectedAgent.agent_id})
                        </span>
                      )}
                    </>
                  ) : (
                    'Select Agent'
                  )}
                </span>
                <ChevronDown className="h-4 w-4 text-gray-500" />
              </button>

              {/* Dropdown */}
              {showAgentDropdown && (
                <>
                  <div
                    className="fixed inset-0 z-10"
                    onClick={() => setShowAgentDropdown(false)}
                  />
                  <div className="absolute left-0 mt-2 w-64 bg-white rounded-lg shadow-lg border border-gray-200 z-20 max-h-96 overflow-y-auto">
                    {agents.length === 0 ? (
                      <div className="px-4 py-3 text-center">
                        <p className="text-sm text-gray-500 mb-3">No agents available</p>
                        <Link
                          to="/agents"
                          onClick={() => setShowAgentDropdown(false)}
                          className="inline-block text-sm text-primary-600 hover:text-primary-700 font-medium"
                        >
                          Create your first agent →
                        </Link>
                      </div>
                    ) : (
                      <>
                        {agents.map((agent: Agent) => (
                          <button
                            key={agent.id}
                            type="button"
                            onClick={() => {
                              setSelectedAgent(agent)
                              setShowAgentDropdown(false)
                            }}
                            className={`w-full px-4 py-3 text-left hover:bg-gray-50 transition-colors ${selectedAgent?.id === agent.id
                              ? 'bg-primary-50 border-l-4 border-primary-500'
                              : 'border-l-4 border-transparent'
                              }`}
                          >
                            <div className="flex items-center justify-between">
                              <div>
                                <div className="text-sm font-medium text-gray-900">
                                  {agent.name}
                                  {agent.agent_id && (
                                    <span className="ml-2 font-mono text-xs text-gray-500">
                                      ({agent.agent_id})
                                    </span>
                                  )}
                                </div>
                                <div className="text-xs text-gray-500 mt-0.5">
                                  {agent.phone_number} • {agent.language}
                                </div>
                              </div>
                              {selectedAgent?.id === agent.id && (
                                <div className="h-2 w-2 bg-primary-500 rounded-full" />
                              )}
                            </div>
                          </button>
                        ))}
                        <div className="border-t border-gray-200 px-4 py-2">
                          <Link
                            to="/agents"
                            onClick={() => setShowAgentDropdown(false)}
                            className="text-sm text-primary-600 hover:text-primary-700 font-medium"
                          >
                            Manage Agents →
                          </Link>
                        </div>
                      </>
                    )}
                  </div>
                </>
              )}
            </div>

            <div className="flex items-center gap-4">
              <a
                href="https://github.com/EfficientAI-tech/efficientAI"
                target="_blank"
                rel="noopener noreferrer"
                className="hidden sm:flex items-center gap-2 px-3 py-1.5 text-sm font-medium text-gray-700 bg-white border border-gray-200 rounded-lg hover:bg-gray-50 hover:border-gray-300 transition-all shadow-sm"
              >
                <Github className="h-4 w-4" />
                <span>Star us on GitHub</span>
              </a>
              <Link
                to="/settings/api-keys"
                title="Settings"
                aria-label="Settings"
                className={`flex items-center justify-center w-10 h-10 rounded-lg transition-colors ${isSettingsPath(location.pathname)
                  ? 'bg-gray-100 text-gray-900'
                  : 'text-gray-500 hover:bg-gray-50 hover:text-gray-900'
                  }`}
              >
                <Settings className="h-5 w-5" />
              </Link>
              <ProfileAvatar />
            </div>
          </div>
        </div>

        {/* Page content */}
        <main className="min-w-0 flex-1 overflow-x-clip px-6 pb-6 pt-[5.5rem] transition-all duration-300">
          {joinNotice && (
            <div
              role="status"
              className="mb-4 flex items-start gap-3 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900"
            >
              <Info className="mt-0.5 h-4 w-4 flex-shrink-0 text-blue-600" />
              <p className="min-w-0 flex-1 leading-relaxed">{joinNotice}</p>
              <button
                type="button"
                onClick={() => setJoinNotice(null)}
                className="flex-shrink-0 text-blue-500 hover:text-blue-700"
                aria-label="Dismiss"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}
          <div className="min-w-0 max-w-full overflow-x-clip">
            <Outlet />
          </div>
        </main>
        <WalkthroughRail />
      </div>
    </div>
  )
}

function ProfileAvatar() {
  const location = useLocation()
  const { logout } = useAuthStore()
  const menuRef = useRef<HTMLDivElement>(null)
  const closeTimer = useRef<number | null>(null)
  const [open, setOpen] = useState(false)
  const { data: profile } = useQuery<Profile>({
    queryKey: ['profile'],
    queryFn: () => apiClient.getProfile(),
  })

  const getInitials = () => {
    if (profile?.first_name && profile?.last_name) {
      return `${profile.first_name.charAt(0).toUpperCase()}${profile.last_name.charAt(0).toUpperCase()}`
    } else if (profile?.first_name) {
      return profile.first_name.charAt(0).toUpperCase()
    } else if (profile?.name) {
      const nameParts = profile.name.trim().split(/\s+/)
      if (nameParts.length >= 2) {
        return `${nameParts[0].charAt(0).toUpperCase()}${nameParts[nameParts.length - 1].charAt(0).toUpperCase()}`
      }
      return nameParts[0].charAt(0).toUpperCase()
    } else if (profile?.email) {
      return profile.email.charAt(0).toUpperCase()
    }
    return 'U'
  }

  const initials = getInitials()
  const displayName = profile?.name
    || [profile?.first_name, profile?.last_name].filter(Boolean).join(' ')
    || profile?.email
    || 'Account'

  const openMenu = () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current)
    setOpen(true)
  }

  const scheduleClose = () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current)
    closeTimer.current = window.setTimeout(() => setOpen(false), 120)
  }

  useEffect(() => {
    setOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  useEffect(() => () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current)
  }, [])

  return (
    <div
      ref={menuRef}
      className="relative flex items-center"
      onMouseEnter={openMenu}
      onMouseLeave={scheduleClose}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
        onClick={() => setOpen((current) => !current)}
        className={`flex items-center justify-center w-10 h-10 rounded-lg transition-colors ${open || location.pathname === '/profile'
          ? 'bg-gray-100'
          : 'hover:bg-gray-50'
          }`}
      >
        <div className="w-8 h-8 rounded-full bg-transparent border-2 border-gray-400 flex items-center justify-center text-gray-700 text-sm font-semibold">
          {initials}
        </div>
      </button>
      <div
        className={`absolute right-0 top-full z-50 w-56 origin-top-right pt-2 transition duration-150 ease-out ${open
          ? 'pointer-events-auto translate-y-0 scale-100 opacity-100'
          : 'pointer-events-none -translate-y-1 scale-95 opacity-0'
          }`}
      >
        <div role="menu" className="overflow-hidden rounded-xl border border-gray-200 bg-white py-1 shadow-lg ring-1 ring-black/5">
          <div className="border-b border-gray-100 px-3 py-2.5">
            <p className="truncate text-sm font-medium text-gray-900">{displayName}</p>
            {profile?.email && displayName !== profile.email && (
              <p className="truncate text-xs text-gray-500">{profile.email}</p>
            )}
          </div>
          <Link
            to="/profile"
            role="menuitem"
            onClick={() => setOpen(false)}
            className={`flex items-center gap-2 px-3 py-2 text-sm transition-colors ${location.pathname === '/profile'
              ? 'bg-gray-50 text-gray-900'
              : 'text-gray-700 hover:bg-gray-50 hover:text-gray-900'
              }`}
          >
            <User className="h-4 w-4 text-gray-400" />
            Profile
          </Link>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false)
              logout()
            }}
            className="group flex w-full items-center gap-2 px-3 py-2 text-sm text-gray-700 transition-colors hover:bg-red-50 hover:text-red-600"
          >
            <LogOut className="h-4 w-4 text-gray-400 transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-red-600" />
            Logout
          </button>
        </div>
      </div>
    </div>
  )
}

function SidebarContent({
  location,
  collapsed = false,
  onToggleCollapse,
}: {
  location: ReturnType<typeof useLocation>
  collapsed?: boolean
  onToggleCollapse?: () => void
}) {
  const [expandedSections, setExpandedSections] = useState<Set<string>>(
    () => new Set(navigationSections.map((section) => section.title))
  )
  const settingsOpen = isSettingsPath(location.pathname)
  const backPath = getSettingsReturnPath()

  const toggleSection = (title: string) => {
    const newExpanded = new Set(expandedSections)
    if (newExpanded.has(title)) {
      newExpanded.delete(title)
    } else {
      newExpanded.add(title)
    }
    setExpandedSections(newExpanded)
  }

  const isSectionActive = (section: NavSection) => {
    return section.items.some(item => isNavItemActive(item.href, location.pathname))
  }

  if (collapsed) {
    return (
      <div className="flex flex-col h-full">
        <div className="flex flex-col items-center flex-shrink-0 py-3 border-b border-gray-200 gap-2">
          <Link to="/" aria-label="EfficientAI home" className="rounded-md">
            <Logo showText={false} />
          </Link>
          {onToggleCollapse && (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="p-1.5 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-md transition-colors"
              aria-label="Expand sidebar"
              title="Expand sidebar"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="relative flex-1 min-h-0 overflow-hidden">
          <nav
            className={`absolute inset-0 overflow-y-auto transition-transform duration-300 ease-in-out ${settingsOpen ? '-translate-x-full pointer-events-none' : 'translate-x-0'
              }`}
            aria-hidden={settingsOpen}
          >
            <div className="flex min-h-full flex-col px-2 py-3">
              <div className="space-y-1">
                {getMainNavItems().filter((item) => item.href !== settingsEntry.href).map((item) => (
                  <SidebarIconLink
                    key={item.href}
                    item={item}
                    isActive={isNavItemActive(item.href, location.pathname)}
                  />
                ))}
              </div>
              <div className="mt-auto border-t border-gray-200 pt-2">
                <SidebarIconLink
                  item={settingsEntry}
                  isActive={isNavItemActive(settingsEntry.href, location.pathname)}
                />
              </div>
            </div>
          </nav>
          <nav
            className={`absolute inset-0 overflow-y-auto transition-transform duration-300 ease-in-out ${settingsOpen ? 'translate-x-0' : 'translate-x-full pointer-events-none'
              }`}
            aria-hidden={!settingsOpen}
            aria-label="Settings"
          >
            <div className="flex min-h-full flex-col px-2 py-3">
              <div className="space-y-1">
                {settingsNavigation.map((item) => (
                  <SidebarIconLink
                    key={item.href}
                    item={item}
                    isActive={isNavItemActive(item.href, location.pathname)}
                  />
                ))}
              </div>
              <div className="mt-auto border-t border-gray-200 pt-2">
                <SidebarIconLink
                  item={{ name: 'Back to app', href: backPath, icon: ArrowLeft }}
                  isActive={false}
                />
              </div>
            </div>
          </nav>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between flex-shrink-0 px-4 h-16 border-b border-gray-200">
        <Link to="/" aria-label="EfficientAI home" className="rounded-md">
          <Logo />
        </Link>
        {onToggleCollapse && (
          <button
            type="button"
            onClick={onToggleCollapse}
            className="hidden lg:flex p-1.5 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-md transition-colors"
            aria-label="Collapse sidebar"
            title="Collapse sidebar"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
        )}
      </div>
      {/* Workspace switcher - sits above the Dashboard nav so the
          active workspace context is always visible in the sidebar
          (and not buried in the top header). The small label above
          the switcher makes it explicit that the dropdown scopes
          the whole left-nav to a workspace, not just an org. */}
      <div className="flex-shrink-0 px-3 py-3 border-b border-gray-200">
        <div className="px-1 mb-1.5 text-xs font-semibold text-gray-500 uppercase tracking-wide">
          Workspace
        </div>
        <WorkspaceSwitcher />
      </div>
      <div className="relative flex-1 min-h-0 overflow-hidden">
        <div
          className={`absolute inset-0 flex flex-col transition-transform duration-300 ease-in-out ${settingsOpen ? '-translate-x-full pointer-events-none' : 'translate-x-0'
            }`}
          aria-hidden={settingsOpen}
        >
          <nav className="flex-1 overflow-y-auto px-2 pt-4">
            <div className="flex min-h-full flex-col">
              <div className="space-y-1">
                {otherNavigation.map((item) => (
                  <SidebarTextLink
                    key={item.href}
                    item={item}
                    isActive={isNavItemActive(item.href, location.pathname)}
                  />
                ))}
              </div>

              <div className="mt-1 space-y-1">
                {navigationSections.map((section) => {
                  const isExpanded = expandedSections.has(section.title)
                  const isActive = isSectionActive(section)
                  const SectionIcon = section.icon

                  return (
                    <div key={section.title}>
                      <button
                        type="button"
                        onClick={() => toggleSection(section.title)}
                        className={`w-full group flex items-center justify-between px-2 py-2 text-sm font-medium rounded-md ${isActive
                          ? 'bg-gray-100 text-gray-900'
                          : 'text-gray-700 hover:bg-gray-50 hover:text-gray-900'
                          }`}
                      >
                        <div className="flex items-center">
                          <SectionIcon
                            className={`mr-3 flex-shrink-0 h-5 w-5 ${isActive ? 'text-gray-700' : 'text-gray-400 group-hover:text-gray-500'
                              }`}
                          />
                          {section.title}
                        </div>
                        {isExpanded ? (
                          <ChevronDown className="h-4 w-4 text-gray-400" />
                        ) : (
                          <ChevronRight className="h-4 w-4 text-gray-400" />
                        )}
                      </button>
                      {isExpanded && (
                        <div className="ml-6 mt-1 space-y-1">
                          {section.items.map((item) => (
                            <SidebarTextLink
                              key={item.href}
                              item={item}
                              isActive={isNavItemActive(item.href, location.pathname)}
                              iconClassName="h-4 w-4"
                              inactiveTextClassName="text-gray-600"
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
              <div className="mt-auto border-t border-gray-200">
                <SidebarTextLink item={settingsEntry} isActive={false} paddingClassName="py-4" />
              </div>
            </div>
          </nav>
        </div>
        <nav
          className={`absolute inset-0 overflow-y-auto transition-transform duration-300 ease-in-out ${settingsOpen ? 'translate-x-0' : 'translate-x-full pointer-events-none'
            }`}
          aria-hidden={!settingsOpen}
          aria-label="Settings"
        >
          <div className="flex min-h-full flex-col px-2 pt-4">
            <div className="space-y-1">
              {settingsNavigation.map((item) => (
                <SidebarTextLink
                  key={item.href}
                  item={item}
                  isActive={isNavItemActive(item.href, location.pathname)}
                />
              ))}
            </div>
            <div className="mt-auto border-t border-gray-200">
              <SidebarTextLink
                item={{ name: 'Back to app', href: backPath, icon: ArrowLeft }}
                isActive={false}
                paddingClassName="py-4"
              />
            </div>
          </div>
        </nav>
      </div>
    </div>
  )
}

function SidebarTextLink({
  item,
  isActive,
  iconClassName = 'h-5 w-5',
  inactiveTextClassName = 'text-gray-700',
  paddingClassName = 'py-2',
}: {
  item: NavItem
  isActive: boolean
  iconClassName?: string
  inactiveTextClassName?: string
  paddingClassName?: string
}) {
  return (
    <Link
      to={item.href}
      className={`group flex items-center px-2 ${paddingClassName} text-sm font-medium rounded-md relative overflow-hidden ${isActive
        ? 'bg-gradient-to-r from-gray-900 via-gray-700 to-gray-400 text-white'
        : `${inactiveTextClassName} hover:bg-gray-50 hover:text-gray-900`
        }`}
    >
      <item.icon
        className={`mr-3 flex-shrink-0 ${iconClassName} ${isActive ? 'text-white' : 'text-gray-400 group-hover:text-gray-500'
          }`}
      />
      {item.name}
    </Link>
  )
}

function SidebarIconLink({
  item,
  isActive,
}: {
  item: NavItem
  isActive: boolean
}) {
  return (
    <Link
      to={item.href}
      title={item.name}
      className={`group relative flex items-center justify-center p-2 rounded-md transition-colors ${isActive
        ? 'bg-gradient-to-r from-gray-900 via-gray-700 to-gray-400 text-white'
        : 'text-gray-500 hover:bg-gray-50 hover:text-gray-900'
        }`}
    >
      <item.icon
        className={`h-5 w-5 flex-shrink-0 ${isActive ? 'text-white' : 'text-gray-400 group-hover:text-gray-500'
          }`}
      />
    </Link>
  )
}

