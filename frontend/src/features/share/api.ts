import { useQuery } from '@tanstack/react-query'
import { api, qs, tenantPath } from '@/lib/api'
import type { Page } from '@/lib/types'
import { useSlug } from '@/layout/AppLayout'

export type ShareStatus = 'active' | 'expired' | 'revoked'
export type ShareLink = {
  id: string; report: string; report_number: string; revision: string; revision_number: number; revision_kind: 'approved' | 'submitted'
  token_hint: string; recipient_name: string; recipient_email: string; expires_at: string; revoked_at: string | null
  has_password: boolean; allow_download_pdf: boolean; notify_on_view: boolean; view_count: number
  first_viewed_at: string | null; last_viewed_at: string | null; status: ShareStatus; created_by_name: string | null; created_at: string
}
/** Create response only: the raw token is never available again. */
export type CreatedShareLink = ShareLink & { token: string; url: string }

export const shareKey = (slug: string, reportId: string) => [slug, 'share-links', reportId]

export function useShareLinks(reportId: string, enabled = true) {
  const slug = useSlug()
  return useQuery({
    queryKey: shareKey(slug, reportId), enabled,
    queryFn: async () => (await api<Page<ShareLink>>(tenantPath(slug, `share-links/${qs({ report: reportId, page_size: 100 })}`))).results,
  })
}

/** The link customers open. Built from the browser's own origin so it is right in every environment. */
export const publicShareUrl = (token: string) => `${window.location.origin}/s/${token}`
