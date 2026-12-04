import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy, Eye, KeyRound, Link2, MailCheck, Plus, ShieldOff } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice } from '@/components/kit/feedback'
import { FormField, SelectInput, Switch, TextInput } from '@/components/kit/inputs'
import { ConfirmDialog, Modal } from '@/components/kit/overlay'
import { Chip } from '@/components/kit/pills'
import { ME_KEY, useMe } from '@/features/auth/auth'
import type { EightDDetail, Revision } from '@/features/eight-d/types'
import { api, ApiError, tenantPath } from '@/lib/api'
import { dateTime, shortDate, timeAgo } from '@/lib/format'
import { useSlug } from '@/layout/AppLayout'
import { publicShareUrl, shareKey, useShareLinks, type CreatedShareLink, type ShareLink, type ShareStatus } from './api'

const STATUS_TONE: Record<ShareStatus, 'emerald' | 'slate' | 'rose'> = { active: 'emerald', expired: 'slate', revoked: 'rose' }

function useRevisions(report: EightDDetail, enabled: boolean) {
  const slug = useSlug()
  // same key as the Snapshots tab, so opening the dialog costs no extra request when that tab was seen
  return useQuery({ queryKey: [slug, 'eight-d', report.id, 'revisions', report.status, report.revision], enabled, queryFn: () => api<Revision[]>(tenantPath(slug, `eight-d-reports/${report.id}/revisions/`)) })
}

/** Shown when the API refuses with `email_not_verified`: one click to get the verification email. */
function VerifyEmailNotice() {
  const qc = useQueryClient()
  const { data: me } = useMe()
  const send = useMutation({
    mutationFn: () => api<{ sent: boolean }>('/api/v1/auth/send-verification/', { method: 'POST' }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ME_KEY }); toast.success(r.sent ? `Verification email sent to ${me?.email}` : 'Your email is already verified') },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <Notice tone="warning" title="Verify your email first">
      <p>Sharing sends reports outside your company, so we need to confirm {me?.email ?? 'your address'} is really yours. Click the link in the email we send, then come back and try again.</p>
      <Button size="sm" variant="secondary" className="mt-3" loading={send.isPending} onClick={() => send.mutate()}><MailCheck className="h-4 w-4" /> Send verification email</Button>
    </Notice>
  )
}

function CopyField({ value }: { value: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { toast.error('Couldn’t copy. Select the link and copy it by hand.') }
  }
  return (
    <div className="flex gap-2">
      <TextInput readOnly aria-label="Share link" value={value} onFocus={(e) => e.currentTarget.select()} className="font-mono text-xs" />
      <Button variant="secondary" onClick={copy} aria-label="Copy link">{copied ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}{copied ? 'Copied' : 'Copy'}</Button>
    </div>
  )
}

export function ShareDialog({ report, open, onOpenChange }: { report: EightDDetail; open: boolean; onOpenChange: (o: boolean) => void }) {
  const slug = useSlug()
  const qc = useQueryClient()
  const revs = useRevisions(report, open)
  const [revision, setRevision] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [days, setDays] = useState('14')
  const [password, setPassword] = useState('')
  const [pdf, setPdf] = useState(true)
  const [notifyMe, setNotifyMe] = useState(true)
  const [created, setCreated] = useState<CreatedShareLink | null>(null)
  const close = (o: boolean) => { onOpenChange(o); if (!o) setTimeout(() => { setCreated(null); setPassword(''); m.reset() }, 200) }
  const m = useMutation({
    mutationFn: () => api<CreatedShareLink>(tenantPath(slug, 'share-links/'), {
      method: 'POST',
      body: { report: report.id, revision: revision || null, expires_in_days: Number(days), password, allow_download_pdf: pdf, notify_on_view: notifyMe, recipient_name: name, recipient_email: email },
    }),
    onSuccess: (r) => { setCreated(r); qc.invalidateQueries({ queryKey: shareKey(slug, report.id) }); qc.invalidateQueries({ queryKey: [slug, 'activity', report.id] }) },
  })
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {}
  const unverified = m.error instanceof ApiError && m.error.code === 'email_not_verified'
  const general = m.error && !unverified && !Object.keys(fe).length ? m.error.message : ''
  const d = Number(days)

  return (
    <Modal open={open} onOpenChange={close} title={created ? 'Link ready to send' : 'Share with a customer'}
      description={created ? undefined : 'Customers get a view-only copy of one frozen revision. No account needed, and later edits never reach them.'}
      footer={created ? <Button onClick={() => close(false)}>Done</Button> : <><Button variant="secondary" onClick={() => close(false)}>Cancel</Button><Button loading={m.isPending} disabled={!Number.isInteger(d) || d < 1 || d > 90 || (password !== '' && password.length < 8)} onClick={() => m.mutate()}><Link2 className="h-4 w-4" /> Create link</Button></>}>
      {created ? (
        <div className="space-y-4">
          <CopyField value={publicShareUrl(created.token)} />
          <Notice tone="warning" title="Copy it now">For security we only keep a fingerprint of the link, so it can’t be shown again. If you lose it, revoke it and create a new one.</Notice>
          <ul className="space-y-1 text-sm text-slate-600">
            <li>Revision {created.revision_number} ({created.revision_kind})</li>
            <li>Expires {dateTime(created.expires_at)}</li>
            <li>{created.has_password ? 'Password protected: send the password separately' : 'Anyone with the link can open it'}</li>
          </ul>
        </div>
      ) : (
        <div className="space-y-5">
          {unverified && <VerifyEmailNotice />}
          {revs.isError ? <ErrorPanel error={revs.error} /> : (
            <FormField label="Which version?" htmlFor="sh-rev" error={fe.revision} hint="Links always show a frozen snapshot, never the live draft.">
              <SelectInput id="sh-rev" value={revision} onChange={(e) => setRevision(e.target.value)} disabled={!revs.data}>
                <option value="">Latest{revs.data?.[0] ? ` (revision ${revs.data[0].revision}, ${revs.data[0].kind})` : ''}</option>
                {revs.data?.map((r) => <option key={r.id} value={r.id}>Revision {r.revision} · {r.kind} · {shortDate(r.created_at)}</option>)}
              </SelectInput>
            </FormField>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Customer contact" htmlFor="sh-name" optional hint="Only so you can tell links apart."><TextInput id="sh-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Acme quality team" /></FormField>
            <FormField label="Their email" htmlFor="sh-email" optional error={fe.recipient_email}><TextInput id="sh-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></FormField>
            <FormField label="Expires after (days)" htmlFor="sh-days" error={fe.expires_in_days} hint="1 to 90 days."><TextInput id="sh-days" type="number" min={1} max={90} value={days} onChange={(e) => setDays(e.target.value)} /></FormField>
            <FormField label="Password" htmlFor="sh-pw" optional error={fe.password ?? (password !== '' && password.length < 8 ? 'At least 8 characters.' : undefined)} hint="Share it by a different channel."><TextInput id="sh-pw" type="text" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} /></FormField>
          </div>
          <div className="space-y-3 rounded-xl bg-slate-50 p-4 ring-1 ring-slate-200/70">
            <div className="flex items-center justify-between gap-4"><div><p className="text-sm font-medium text-slate-800">Allow PDF download</p><p className="text-xs text-slate-500">The customer can save the report as a PDF.</p></div><Switch label="Allow PDF download" checked={pdf} onChange={setPdf} /></div>
            <div className="flex items-center justify-between gap-4"><div><p className="text-sm font-medium text-slate-800">Tell me when it’s opened</p><p className="text-xs text-slate-500">One notification the first time.</p></div><Switch label="Notify me on first view" checked={notifyMe} onChange={setNotifyMe} /></div>
          </div>
          {general && <Notice title="Couldn’t create the link">{general}</Notice>}
        </div>
      )}
    </Modal>
  )
}

function LinkRow({ link, reportId }: { link: ShareLink; reportId: string }) {
  const slug = useSlug()
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const revoke = useMutation({
    mutationFn: () => api(tenantPath(slug, `share-links/${link.id}/revoke/`), { method: 'POST' }),
    onSuccess: () => { setConfirm(false); qc.invalidateQueries({ queryKey: shareKey(slug, reportId) }); toast.success('Link revoked. It stops working immediately.') },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3.5">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-slate-900">{link.recipient_name || link.recipient_email || `Link ${link.token_hint}…`}</span>
          <Chip tone={STATUS_TONE[link.status]}>{link.status}</Chip>
          <Chip tone="indigo">Revision {link.revision_number}</Chip>
          {link.has_password && <Chip><KeyRound className="h-3 w-3" /> Password</Chip>}
        </div>
        <p className="mt-1 text-xs text-slate-500">
          {link.status === 'active' ? `Expires ${shortDate(link.expires_at)}` : link.status === 'expired' ? `Expired ${shortDate(link.expires_at)}` : `Revoked ${shortDate(link.revoked_at)}`}
          {' · '}<Eye className="mb-0.5 inline h-3 w-3" /> {link.view_count} view{link.view_count === 1 ? '' : 's'}{link.last_viewed_at && `, last ${timeAgo(link.last_viewed_at)}`}
          {link.created_by_name && ` · by ${link.created_by_name}`}
        </p>
      </div>
      {link.status === 'active' && <Button size="sm" variant="danger-soft" onClick={() => setConfirm(true)}><ShieldOff className="h-3.5 w-3.5" /> Revoke</Button>}
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Revoke this link?" description="The customer will no longer be able to open it. You can create a new link any time." confirmLabel="Revoke link" danger loading={revoke.isPending} onConfirm={() => revoke.mutate()} />
    </li>
  )
}

/** Links already created for this report, with a button to make another. Lives in the Snapshots tab. */
export function ShareLinksSection({ report }: { report: EightDDetail }) {
  const q = useShareLinks(report.id)
  const [open, setOpen] = useState(false)
  return (
    <Card className="mt-6 p-6">
      <CardHeading title="Customer links" hint="View-only links to a frozen revision. Revoke one and it stops working immediately."
        action={<Button size="sm" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New link</Button>} />
      {q.isLoading ? <ListSkeleton rows={2} /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : !q.data?.length ? (
        <EmptyPanel icon={<Link2 className="h-6 w-6" />} title="Not shared yet" hint="Create a link to let your customer read this report without an account." />
      ) : <ul className="divide-y divide-slate-100">{q.data.map((l) => <LinkRow key={l.id} link={l} reportId={report.id} />)}</ul>}
      <ShareDialog report={report} open={open} onOpenChange={setOpen} />
    </Card>
  )
}
