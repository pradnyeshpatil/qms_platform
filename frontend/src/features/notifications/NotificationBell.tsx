import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import { Bell, CheckCheck } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { Button } from '@/components/kit/button'
import { timeAgo } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useSlug } from '@/layout/AppLayout'
import { notificationPath, useNotificationActions, useNotifications, useUnreadCount } from './api'

/** Bell with an unread badge and a dropdown of the latest notifications. */
export function NotificationBell() {
  const slug = useSlug()
  const nav = useNavigate()
  const unread = useUnreadCount()
  const count = unread.data ?? 0
  const latest = useNotifications({ page_size: 8 })
  const { markRead, markAll } = useNotificationActions()
  const items = latest.data?.results ?? []
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button type="button" aria-label={count ? `Notifications, ${count} unread` : 'Notifications'}
          className="relative flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/60">
          <Bell className="h-[18px] w-[18px]" aria-hidden />
          {count > 0 && <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-semibold leading-none text-white ring-2 ring-white">{count > 99 ? '99+' : count}</span>}
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="start" sideOffset={8} collisionPadding={12}
          className="z-50 w-[22rem] max-w-[calc(100vw-1.5rem)] origin-[var(--radix-dropdown-menu-content-transform-origin)] rounded-2xl border border-slate-200/70 bg-white shadow-[var(--shadow-pop)] data-[state=open]:animate-[var(--animate-rise)]">
          <div className="flex items-center justify-between px-4 py-3">
            <p className="text-sm font-semibold text-slate-900">Notifications</p>
            <Button size="sm" variant="ghost" disabled={!count || markAll.isPending} onClick={() => markAll.mutate()}><CheckCheck className="h-3.5 w-3.5" /> Mark all read</Button>
          </div>
          <div className="scroll-thin max-h-[60vh] overflow-y-auto border-t border-slate-100">
            {latest.isLoading ? <p className="px-4 py-8 text-center text-sm text-slate-400">Loading…</p> : items.length === 0 ? (
              <p className="px-4 py-10 text-center text-sm text-slate-500">You’re all caught up.</p>
            ) : items.map((n) => (
              <DropdownMenu.Item key={n.id} onSelect={() => { if (!n.is_read) markRead.mutate(n.id); nav(`/${slug}/${notificationPath(n)}`) }}
                className="flex cursor-pointer gap-3 border-b border-slate-50 px-4 py-3 outline-none transition-colors last:border-0 data-[highlighted]:bg-slate-50">
                <span aria-hidden className={cn('mt-1.5 h-2 w-2 shrink-0 rounded-full', n.is_read ? 'bg-transparent' : 'bg-indigo-500')} />
                <span className="min-w-0 flex-1">
                  <span className={cn('block truncate text-sm', n.is_read ? 'text-slate-600' : 'font-medium text-slate-900')}>{n.title}</span>
                  {n.body && <span className="mt-0.5 line-clamp-2 block text-xs text-slate-500">{n.body}</span>}
                  <span className="mt-1 block text-[11px] text-slate-400">{timeAgo(n.created_at)}</span>
                </span>
              </DropdownMenu.Item>
            ))}
          </div>
          <DropdownMenu.Item onSelect={() => nav(`/${slug}/notifications`)} className="cursor-pointer rounded-b-2xl border-t border-slate-100 px-4 py-3 text-center text-sm font-medium text-indigo-600 outline-none data-[highlighted]:bg-indigo-50">
            See all and email settings
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
