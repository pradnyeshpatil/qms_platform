import { useQueryClient } from '@tanstack/react-query'
import { BarChart3, Building2, CreditCard, LifeBuoy, LogOut, ScrollText, ShieldCheck, ShieldQuestion, Tags, UserCog } from 'lucide-react'
import { Lock } from 'lucide-react'
import * as React from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Avatar } from '@/components/kit/avatar'
import { Card } from '@/components/kit/card'
import { EmptyPanel, PageLoading } from '@/components/kit/feedback'
import { Menu, MenuItem } from '@/components/kit/menu'
import { PageTransition } from '@/components/kit/motion'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { platformPath, ROLE_LABEL, useStaff, useStaffCan } from './api'

export function RequireStaff() {
  const { data, isLoading } = useStaff()
  if (isLoading) return <PageLoading />
  if (!data) return <Navigate to="/platform/login" replace />
  return <Outlet />
}

/** Page-level gate: hides the page when the role lacks the permission (the API would answer 403 anyway). */
export function RequireStaffPermission({ permission, children }: { permission: string; children: React.ReactNode }) {
  const can = useStaffCan()
  if (can(permission)) return <>{children}</>
  return <Card><EmptyPanel icon={<Lock className="h-6 w-6" />} title="Your role can’t open this page" hint={`It needs the “${permission}” permission. Ask a superadmin.`} /></Card>
}

export function PlatformLayout() {
  const { data: staff } = useStaff()
  const can = useStaffCan()
  const qc = useQueryClient()
  const nav = useNavigate()
  const { pathname } = useLocation()
  const items = [
    { to: 'analytics', label: 'Analytics', icon: BarChart3, show: can('analytics.view') },
    { to: 'companies', label: 'Companies', icon: Building2, show: can('companies.view') },
    { to: 'subscriptions', label: 'Subscriptions', icon: CreditCard, show: can('subscriptions.view') },
    { to: 'plans', label: 'Plans', icon: Tags, show: can('subscriptions.view') },
    { to: 'support', label: 'Support inbox', icon: LifeBuoy, show: can('support.view') },
    { to: 'grants', label: 'Access grants', icon: ShieldQuestion, show: can('grants.request') },
    { to: 'staff', label: 'Staff', icon: UserCog, show: can('staff.manage') },
    { to: 'audit', label: 'Audit log', icon: ScrollText, show: can('audit.view') },
  ].filter((i) => i.show)
  const name = `${staff?.first_name ?? ''} ${staff?.last_name ?? ''}`.trim() || staff?.email || 'Staff'
  const logout = async () => { await api(platformPath('auth/logout/'), { method: 'POST' }); qc.clear(); nav('/platform/login') }

  return (
    <div className="bg-app flex min-h-screen flex-col lg:flex-row">
      <aside className="border-b border-slate-200/70 bg-white/80 backdrop-blur-xl lg:sticky lg:top-0 lg:h-screen lg:w-[248px] lg:shrink-0 lg:border-b-0 lg:border-r">
        <div className="flex h-full flex-col">
          <div className="flex items-center gap-2.5 px-5 py-4">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white"><ShieldCheck className="h-5 w-5" aria-hidden /></span>
            <span><span className="block text-[15px] font-semibold leading-tight text-slate-900">Platform admin</span><span className="block text-xs text-slate-500">Staff only</span></span>
          </div>
          <nav aria-label="Platform" className="flex gap-1 overflow-x-auto px-3 pb-2 lg:flex-1 lg:flex-col lg:overflow-y-auto">
            {items.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={`/platform/${to}`} className={({ isActive }) => cn('flex items-center gap-3 whitespace-nowrap rounded-xl px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/60', isActive ? 'bg-indigo-50 text-indigo-700 ring-1 ring-indigo-100' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900')}>
                <Icon className="h-[18px] w-[18px]" aria-hidden />{label}
              </NavLink>
            ))}
          </nav>
          <div className="border-t border-slate-200/70 p-3">
            <Menu align="start" trigger={
              <button type="button" className="flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/60">
                <Avatar name={name} />
                <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium text-slate-900">{name}</span><span className="block truncate text-xs text-slate-500">{staff ? ROLE_LABEL[staff.role] : ''}</span></span>
              </button>
            }>
              <MenuItem icon={<LogOut className="h-4 w-4" />} onSelect={logout} danger>Sign out</MenuItem>
            </Menu>
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-4 pb-16 pt-6 sm:px-6 lg:px-10 lg:pt-10">
        <div className="mx-auto max-w-[1280px]"><PageTransition key={pathname}><Outlet /></PageTransition></div>
      </main>
    </div>
  )
}
