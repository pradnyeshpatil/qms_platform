import { Bell, BellOff, CheckCheck, Mail } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/kit/button'
import { Card, CardHeading, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton } from '@/components/kit/feedback'
import { Switch } from '@/components/kit/inputs'
import { Reveal } from '@/components/kit/motion'
import { Pager } from '@/components/kit/table'
import { Segmented } from '@/components/kit/segmented'
import { dateTime, timeAgo } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useSlug } from '@/layout/AppLayout'
import { notificationPath, useNotificationActions, useNotifications, usePreferences, useSavePreference } from './api'

function Preferences() {
  const prefs = usePreferences()
  const save = useSavePreference()
  return (
    <Card className="p-6">
      <CardHeading title="Email me when…" hint="In-app notifications always arrive. These switches only control email." />
      {prefs.isLoading ? <ListSkeleton rows={4} /> : prefs.isError ? <ErrorPanel error={prefs.error} onRetry={() => prefs.refetch()} /> : (
        <ul className="mt-2 divide-y divide-slate-100">
          {prefs.data!.map((p) => (
            <li key={p.type} className="flex items-center justify-between gap-4 py-3">
              <span className="text-sm text-slate-700">{p.label}</span>
              <Switch label={`Email: ${p.label}`} checked={p.email_enabled} onChange={(v) => save.mutate({ type: p.type, email_enabled: v })} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

export function NotificationsPage() {
  const slug = useSlug()
  const [filter, setFilter] = useState<'all' | 'unread'>('all')
  const [page, setPage] = useState(1)
  const q = useNotifications({ unread: filter === 'unread', page })
  const { markRead, markAll } = useNotificationActions()
  return (
    <>
      <PageTitle title="Notifications" subtitle="What happened on your work, newest first."
        actions={<Button variant="secondary" loading={markAll.isPending} onClick={() => markAll.mutate()}><CheckCheck className="h-4 w-4" /> Mark all read</Button>} />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-4">
          <Segmented<'all' | 'unread'> label="Show" value={filter} onChange={(v) => { setFilter(v); setPage(1) }} options={[{ value: 'all', label: 'All' }, { value: 'unread', label: 'Unread' }]} />
          <Card>
            {q.isLoading ? <ListSkeleton rows={6} /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? (
              <EmptyPanel icon={filter === 'unread' ? <BellOff className="h-6 w-6" /> : <Bell className="h-6 w-6" />} title={filter === 'unread' ? 'Nothing unread' : 'No notifications yet'} hint="You’ll be told when work is assigned to you, approvals are needed, or a deadline is close." />
            ) : (
              <ul className="divide-y divide-slate-100">
                {q.data!.results.map((n, i) => (
                  <Reveal as="li" key={n.id} index={i}>
                    <Link to={`/${slug}/${notificationPath(n)}`} onClick={() => !n.is_read && markRead.mutate(n.id)} className="flex gap-3 px-5 py-4 transition-colors hover:bg-slate-50">
                      <span aria-hidden className={cn('mt-2 h-2 w-2 shrink-0 rounded-full', n.is_read ? 'bg-slate-200' : 'bg-indigo-500')} />
                      <span className="min-w-0 flex-1">
                        <span className={cn('block text-sm', n.is_read ? 'text-slate-600' : 'font-semibold text-slate-900')}>{n.title}</span>
                        {n.body && <span className="mt-0.5 block text-sm text-slate-500">{n.body}</span>}
                        <span className="mt-1 block text-xs text-slate-400" title={dateTime(n.created_at)}>{timeAgo(n.created_at)}{n.actor_name && ` · ${n.actor_name}`}</span>
                      </span>
                      {!n.is_read && <span className="sr-only">Unread</span>}
                    </Link>
                  </Reveal>
                ))}
              </ul>
            )}
          </Card>
          {q.data && q.data.count > 20 && <Pager page={page} count={q.data.count} noun="notification" onPage={setPage} />}
        </div>
        <div className="space-y-2"><div className="flex items-center gap-2 px-1 text-xs font-medium uppercase tracking-wider text-slate-400"><Mail className="h-3.5 w-3.5" /> Email</div><Preferences /></div>
      </div>
    </>
  )
}
