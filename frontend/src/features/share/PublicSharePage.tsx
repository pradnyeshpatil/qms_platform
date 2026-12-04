import { useMutation, useQuery } from '@tanstack/react-query'
import { Clock, Download, FileX2, Lock, ShieldCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { Button } from '@/components/kit/button'
import { Card } from '@/components/kit/card'
import { EmptyPanel, Notice, PageLoading } from '@/components/kit/feedback'
import { FormField, TextInput } from '@/components/kit/inputs'
import { SECTIONS } from '@/features/eight-d/sections'
import { api, ApiError } from '@/lib/api'
import { dateTime, shortDate } from '@/lib/format'
import { columns, customEntries, entries, type Json } from './snapshot'

type Meta = { company_name: string; report_number: string; title: string; revision: number; requires_password: boolean; allow_download_pdf: boolean; expires_at: string }
type Payload = {
  company_name: string; revision: number; kind: string; shared_at: string; expires_at: string; allow_download_pdf: boolean
  report: Record<string, unknown>; comments: { author: string; body: string; created_at: string }[]
}

const base = (token: string) => `/api/v1/public/share/${encodeURIComponent(token)}/`

function useNoIndex() {
  useEffect(() => {
    const m = document.createElement('meta')
    m.name = 'robots'; m.content = 'noindex, nofollow'
    document.head.appendChild(m)
    const prev = document.title
    document.title = 'Shared report'
    return () => { m.remove(); document.title = prev }
  }, [])
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="bg-app min-h-screen px-4 py-10 sm:px-6">
      <div className="mx-auto max-w-4xl">{children}</div>
      <p className="mt-10 flex items-center justify-center gap-1.5 text-xs text-slate-400"><ShieldCheck className="h-3.5 w-3.5" /> Shared securely · view only</p>
    </div>
  )
}

function Unavailable({ error }: { error: unknown }) {
  const e = error instanceof ApiError ? error : null
  const [title, hint] =
    e?.code === 'link_expired' ? ['This link has expired', 'Ask the sender for a new link.'] :
    e?.code === 'link_revoked' ? ['This link is no longer available', 'The sender has turned it off. Ask them for a new one.'] :
    e?.status === 404 ? ['We can’t find that link', 'Check that you copied the whole address, or ask the sender to share it again.'] :
    e?.status === 429 ? ['Too many attempts', 'Please wait a few minutes and try again.'] :
    ['Something went wrong', 'Please reload the page, or try again in a moment.']
  return <Shell><Card><EmptyPanel icon={e?.code === 'link_expired' ? <Clock className="h-6 w-6" /> : <FileX2 className="h-6 w-6" />} title={title} hint={hint} /></Card></Shell>
}

function KeyValues({ items }: { items: { label: string; value: string }[] }) {
  if (!items.length) return <p className="text-sm text-slate-400">Nothing entered.</p>
  return (
    <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]">
      {items.map((i) => (<div key={i.label} className="contents"><dt className="text-[13px] font-medium text-slate-500">{i.label}</dt><dd className="whitespace-pre-wrap break-words text-sm text-slate-800">{i.value}</dd></div>))}
    </dl>
  )
}

function Rows({ rows, empty = 'No entries.' }: { rows: Json[] | undefined; empty?: string }) {
  const cols = columns(rows)
  if (!rows?.length || !cols.length) return <p className="text-sm text-slate-400">{empty}</p>
  return (
    <div className="scroll-thin overflow-x-auto rounded-xl ring-1 ring-slate-200/70">
      <table className="w-full min-w-[32rem] text-left text-sm">
        <thead className="bg-slate-50 text-xs font-semibold text-slate-500"><tr>{cols.map((c) => <th key={c.key} scope="col" className="px-3 py-2">{c.label}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r, i) => <tr key={i} className="align-top">{cols.map((c) => <td key={c.key} className="whitespace-pre-wrap break-words px-3 py-2 text-slate-700">{entries({ [c.key]: r[c.key] })[0]?.value ?? '—'}</td>)}</tr>)}
        </tbody>
      </table>
    </div>
  )
}

function SectionBody({ code, snap }: { code: string; snap: Json }) {
  const list = (k: string) => snap[k] as Json[] | undefined
  const one = (k: string) => entries(snap[k] as Json | undefined)
  switch (code) {
    case 'D0': return <KeyValues items={one('d0')} />
    case 'D1': return <Rows rows={list('team_members')} empty="No team members listed." />
    case 'D2': return <KeyValues items={one('d2')} />
    case 'D3': return <Rows rows={list('containment_actions')} empty="No containment actions." />
    case 'D4': return (<div className="space-y-5"><KeyValues items={one('d4')} />{!!list('why_steps')?.length && <div><h4 className="mb-2 text-[13px] font-semibold text-slate-600">5 Whys</h4><Rows rows={list('why_steps')} /></div>}{!!list('fishbone_causes')?.length && <div><h4 className="mb-2 text-[13px] font-semibold text-slate-600">Possible causes</h4><Rows rows={list('fishbone_causes')} /></div>}</div>)
    case 'D5': return <Rows rows={list('corrective_actions')} empty="No corrective actions." />
    case 'D6': return <Rows rows={list('validations')} empty="No validations." />
    case 'D7': return <Rows rows={list('preventive_actions')} empty="No preventive actions." />
    default: return (<div className="space-y-5"><KeyValues items={one('d8')} />{!!list('approvals')?.length && <div><h4 className="mb-2 text-[13px] font-semibold text-slate-600">Approval</h4><Rows rows={list('approvals')} /></div>}</div>)
  }
}

function ReportView({ token, access, data, meta }: { token: string; access: string; data: Payload; meta: Meta }) {
  const snap = data.report as Json
  const header = snap.report as Json
  const customDef = snap.custom_data as { report?: Parameters<typeof customEntries>[0]; sections?: Record<string, Parameters<typeof customEntries>[0]> } | undefined
  const pdf = useMutation({
    mutationFn: async () => {
      const res = await fetch(`${base(token)}pdf/`, { headers: access ? { 'X-Share-Access': access } : {} })
      if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null))
      const url = URL.createObjectURL(await res.blob())
      const a = Object.assign(document.createElement('a'), { href: url, download: `${meta.report_number}-rev${data.revision}.pdf` })
      document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url)
    },
  })
  const top = entries({ complaint: header.complaint_number ? `${header.complaint_number}${header.complaint_title ? ` · ${header.complaint_title}` : ''}` : null, customer: header.customer_name, team_leader: header.team_leader_name, approver: header.approver_name, opened: header.opened_date, target_close: header.target_close_date, status_at_snapshot: header.status })
  const extra = customEntries(customDef?.report)
  return (
    <Shell>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">{data.company_name}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight text-slate-900">{meta.title || meta.report_number}</h1>
          <p className="mt-1 text-sm text-slate-500"><span className="font-mono">{meta.report_number}</span> · Revision {data.revision} ({data.kind}) · Shared {shortDate(data.shared_at)} · Available until {dateTime(data.expires_at)}</p>
        </div>
        {data.allow_download_pdf && <Button loading={pdf.isPending} onClick={() => pdf.mutate()}><Download className="h-4 w-4" /> Download PDF</Button>}
      </header>
      {pdf.error && <div className="mb-4"><Notice title="Couldn’t download the PDF">{pdf.error.message}</Notice></div>}
      <Card className="mb-5 p-6"><KeyValues items={[...top, ...extra]} /></Card>
      <div className="space-y-5">
        {SECTIONS.map((s) => {
          const sec = (snap.sections as Json[] | undefined)?.find((x) => x.code === s.code)
          const custom = customEntries(customDef?.sections?.[s.code])
          return (
            <Card key={s.code} className="p-6">
              <h2 className="mb-4 flex items-baseline gap-2 text-lg font-semibold text-slate-900"><span className="rounded-md bg-indigo-50 px-1.5 py-0.5 font-mono text-xs text-indigo-700">{s.code}</span>{s.title}</h2>
              {sec && sec.status !== 'complete' && <p className="mb-3 text-xs text-slate-400">Section status: {String(sec.status).replace(/_/g, ' ')}</p>}
              <SectionBody code={s.code} snap={snap} />
              {custom.length > 0 && <div className="mt-5 border-t border-slate-100 pt-4"><KeyValues items={custom} /></div>}
            </Card>
          )
        })}
      </div>
      {data.comments.length > 0 && (
        <Card className="mt-5 p-6">
          <h2 className="mb-4 text-lg font-semibold text-slate-900">Notes from {data.company_name}</h2>
          <ul className="space-y-4">{data.comments.map((c, i) => <li key={i}><p className="text-sm font-medium text-slate-800">{c.author || data.company_name} <span className="font-normal text-slate-400">· {dateTime(c.created_at)}</span></p><p className="mt-1 whitespace-pre-wrap text-sm text-slate-700">{c.body}</p></li>)}</ul>
        </Card>
      )}
    </Shell>
  )
}

/** Public, no-login page behind /s/:token. */
export function PublicSharePage() {
  useNoIndex()
  const token = useParams().token ?? ''
  const meta = useQuery({ queryKey: ['share-meta', token], queryFn: () => api<Meta>(base(token)), retry: false })
  const [access, setAccess] = useState<string | null>(null)
  const [password, setPassword] = useState('')
  const unlock = useMutation({
    mutationFn: () => api<{ access: string }>(`${base(token)}unlock/`, { method: 'POST', body: { password } }),
    onSuccess: (r) => setAccess(r.access),
  })
  const ready = meta.data && (!meta.data.requires_password || access)
  const report = useQuery({
    queryKey: ['share-report', token, access], enabled: !!ready, retry: false, staleTime: Infinity,
    queryFn: () => api<Payload>(`${base(token)}report/`, { headers: access ? { 'X-Share-Access': access } : {} }),
  })

  // the access token lasts 30 minutes; once the server says it lapsed, treat the visitor as locked out again
  const lapsed = report.error instanceof ApiError && report.error.code === 'password_required'
  const authed = lapsed ? null : access

  if (meta.isLoading) return <PageLoading />
  if (meta.isError) return <Unavailable error={meta.error} />
  const m = meta.data!
  if (m.requires_password && !authed) {
    const locked = unlock.error instanceof ApiError && unlock.error.status === 429
    return (
      <Shell>
        <Card className="mx-auto max-w-md p-8">
          <span className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600"><Lock className="h-5 w-5" aria-hidden /></span>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{m.company_name} shared a report with you</h1>
          <p className="mt-2 text-sm text-slate-500">{m.title || m.report_number} · enter the password you were given to open it.</p>
          <form className="mt-6 space-y-4" onSubmit={(e) => { e.preventDefault(); if (password && !unlock.isPending) unlock.mutate() }}>
            <FormField label="Password" htmlFor="share-pw" error={unlock.error instanceof ApiError && !locked ? unlock.error.fieldErrors.password ?? unlock.error.message : undefined}>
              <TextInput id="share-pw" type="password" autoComplete="off" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
            </FormField>
            {locked && <Notice title="Too many wrong passwords">This link is paused for a few minutes. Try again later.</Notice>}
            <Button type="submit" size="lg" className="w-full" loading={unlock.isPending} disabled={!password || locked}>Open report</Button>
          </form>
        </Card>
      </Shell>
    )
  }
  if (report.isLoading || !report.data) {
    return report.isError && !lapsed ? <Unavailable error={report.error} /> : <PageLoading />
  }
  return <ReportView token={token} access={authed ?? ''} data={report.data} meta={m} />
}
