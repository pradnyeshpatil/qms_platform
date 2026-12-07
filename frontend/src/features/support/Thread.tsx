import { Paperclip, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button } from '@/components/kit/button'
import { Notice } from '@/components/kit/feedback'
import { TextArea } from '@/components/kit/inputs'
import { Segmented } from '@/components/kit/segmented'
import { dateTime, fileSize } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { TicketMessage } from '@/features/platform/api'

const MAX_FILES = 5

export function MessageList({ messages, attachmentUrl }: { messages: TicketMessage[]; attachmentUrl: (id: string) => string }) {
  return (
    <ul className="space-y-4">
      {messages.map((m) => (
        <li key={m.id} className={cn('rounded-2xl px-5 py-4 ring-1 ring-inset', m.visibility === 'internal' ? 'bg-amber-50 ring-amber-200' : m.is_staff_message ? 'bg-indigo-50/60 ring-indigo-100' : 'bg-white ring-slate-200')}>
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <span>
              <span className="font-semibold text-slate-800">{m.author_name || 'Unknown'}</span>
              {m.is_staff_message && ' · Support'}
              {m.visibility === 'internal' && <span className="ml-2 rounded-full bg-amber-200/70 px-2 py-0.5 font-medium text-amber-900">Internal note, not visible to the customer</span>}
            </span>
            <time dateTime={m.created_at}>{dateTime(m.created_at)}</time>
          </div>
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">{m.body}</p>
          {m.attachments.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-2">
              {m.attachments.map((a) => (
                <li key={a.id}>
                  <a href={attachmentUrl(a.id)} className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-xs text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50">
                    <Paperclip className="h-3.5 w-3.5 text-slate-400" aria-hidden />{a.original_name}<span className="text-slate-400">{fileSize(a.size)}</span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  )
}

export type Draft = { body: string; files: File[]; visibility: 'public' | 'internal' }

/** Reply box with attachments. `allowInternal` adds the public / internal switch used by support staff. */
export function ReplyBox({ onSend, sending, error, allowInternal, label = 'Send reply' }: {
  onSend: (d: Draft, reset: () => void) => void; sending: boolean; error?: string; allowInternal?: boolean; label?: string
}) {
  const [body, setBody] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [visibility, setVisibility] = useState<'public' | 'internal'>('public')
  const input = useRef<HTMLInputElement>(null)
  const reset = () => { setBody(''); setFiles([]); if (input.current) input.current.value = '' }
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (body.trim()) onSend({ body: body.trim(), files, visibility }, reset) }}>
      {allowInternal && <Segmented label="Reply type" size="sm" value={visibility} onChange={setVisibility} options={[{ value: 'public', label: 'Reply to customer' }, { value: 'internal', label: 'Internal note' }]} />}
      <TextArea aria-label="Message" placeholder={visibility === 'internal' ? 'Write a note only your team can see…' : 'Write your message…'} value={body} onChange={(e) => setBody(e.target.value)} />
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {files.map((f, i) => (
            <li key={i} className="inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-2.5 py-1 text-xs text-slate-700">
              {f.name}
              <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-3 w-3" /></button>
            </li>
          ))}
        </ul>
      )}
      {files.length >= MAX_FILES && <Notice tone="info">You can attach up to {MAX_FILES} files per message.</Notice>}
      {error && <Notice>{error}</Notice>}
      <div className="flex items-center justify-between gap-3">
        <label className="inline-flex cursor-pointer items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
          <Paperclip className="h-4 w-4" aria-hidden />Attach files
          <input ref={input} type="file" multiple className="sr-only" onChange={(e) => setFiles([...files, ...Array.from(e.target.files ?? [])].slice(0, MAX_FILES))} />
        </label>
        <Button type="submit" loading={sending} disabled={!body.trim()}>{label}</Button>
      </div>
    </form>
  )
}

export function toForm(fields: Record<string, string | undefined>, files: File[]) {
  const f = new FormData()
  for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== '') f.set(k, v)
  for (const file of files) f.append('files', file)
  return f
}
