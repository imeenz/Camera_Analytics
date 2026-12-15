import type { WebSocketProgressEvent } from '../types/api'
import { api } from '../api/client'
export function connectAnalysisSocket(id: string, onMessage: (event: WebSocketProgressEvent) => void, onState?: (state: string) => void, retries = 4) {
 let socket: WebSocket | null = null, attempts = 0, stopped = false, timer: ReturnType<typeof setTimeout> | undefined, stableTimer: ReturnType<typeof setTimeout> | undefined
 const url = new URL(api.defaults.baseURL || '/api/v1', window.location.origin)
 url.pathname = `${url.pathname.replace(/\/+$/, '')}/analysis/${encodeURIComponent(id)}/ws`
 url.search = ''; url.hash = ''; url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
 const close = () => { stopped = true; if (timer) clearTimeout(timer); if (stableTimer) clearTimeout(stableTimer); socket?.close(); onState?.('closed') }
 const open = () => { if (stopped) return; onState?.('connecting'); socket = new WebSocket(url); socket.onopen = () => { onState?.('open'); stableTimer = setTimeout(() => { attempts = 0; stableTimer = undefined }, 10000) }; socket.onmessage = e => { try { const event = JSON.parse(String(e.data)) as WebSocketProgressEvent; onMessage(event); if (['completed','cancelled','stopped','failed'].includes(event.event_type) || ['completed','cancelled','stopped','failed'].includes(event.status)) close() } catch { onState?.('error') } }; socket.onerror = () => onState?.('error'); socket.onclose = () => { if (stableTimer) clearTimeout(stableTimer); stableTimer = undefined; if (!stopped && attempts < retries) timer = setTimeout(() => { attempts++; open() }, Math.min(1000 * 2 ** attempts, 8000)); else onState?.('closed') } }
 open(); return { close }
}
