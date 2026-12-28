import { useCallback, useEffect, useRef, useState } from 'react'

export interface Evidence {
  value: string
  quote: string
  message: string
  date: string
  by: string
}

export interface Claim {
  state: 'found' | 'contradiction' | 'no evidence' | 'failed'
  value: string | null
  evidence: Evidence[]
  earlier: Evidence[]
}

export interface Update {
  id: number
  field: string
  old_value: string | null
  new_value: string
  sources: Evidence[]
}

export interface Summary {
  id: string
  name: string
  pending: number
  brief: boolean
}

export interface Account {
  id: string
  name: string
  labels: Record<string, string>
  forecasts: string[]
  crm: Record<string, string | null>
  brief: { created_at: string; claims: Record<string, Claim> } | null
  updates: Update[]
  audit: {
    id: number
    at: string
    field: string
    old_value: string | null
    new_value: string
    actor: string
  }[]
  messages: { id: string; source: string; date: string; author: string; text: string }[]
}

export interface Unlinked {
  id: string
  date: string
  hint: string
  text: string
  link_reason: string
}

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response
  try {
    r = await fetch(url, { ...init, signal: AbortSignal.timeout(180_000) })
  } catch {
    throw new Error('The server can’t be reached.')
  }
  const body = await r.json().catch(() => null)
  if (!r.ok || body === null) {
    throw new Error(body?.error ?? `The server answered with an error (${r.status}).`)
  }
  return body as T
}

export function post<T>(url: string, body: unknown): Promise<T> {
  return call<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

/** Loads `url` and again every `every` ms. An answer for an earlier URL is never shown. */
export function useLoad<T>(url: string, every: number) {
  const [state, setState] = useState<{ url: string; data: T | null; error: string }>()
  const latest = useRef(0)
  const load = useCallback(async () => {
    const mine = ++latest.current
    try {
      const data = await call<T>(url)
      if (mine === latest.current) setState({ url, data, error: '' })
    } catch (e) {
      if (mine === latest.current) {
        setState((s) => ({ url, data: s?.url === url ? s.data : null, error: String((e as Error).message) }))
      }
    }
  }, [url])
  useEffect(() => {
    void load()
    const timer = setInterval(() => void load(), every)
    return () => {
      latest.current++
      clearInterval(timer)
    }
  }, [load, every])
  const current = state?.url === url ? state : undefined
  return { data: current?.data ?? null, error: current?.error ?? '', load }
}
