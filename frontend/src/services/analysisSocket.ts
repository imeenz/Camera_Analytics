import type { WebSocketProgressEvent } from '../types/api'
export function connectAnalysisSocket(id: string, onMessage: (event: WebSocketProgressEvent) => void, onState?: (state: string) => void, retries = 4) {
 let socket: WebSocket | null = null, attempts = 0, stopped = false, timer: ReturnType<typeof setTimeout> | undefined
 const url = new URL('/api/v1/analysis/' + encodeURIComponent(id) + '/ws', import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'); url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
 const close = () => { stopped = true; if (timer) clearTimeout(timer); socket?.close(); onState?.('closed') }
 const open = () => { if (stopped) return; onState?.('connecting'); socket = new WebSocket(url); socket.onopen = () => { attempts = 0; onState?.('open') }; socket.onmessage = e => { try { const event = JSON.parse(String(e.data)) as WebSocketProgressEvent; onMessage(event); if (['completed','cancelled','stopped','failed'].includes(event.event_type)) close() } catch { onState?.('error') } }; socket.onerror = () => onState?.('error'); socket.onclose = () => { if (!stopped && attempts < retries) timer = setTimeout(() => { attempts++; open() }, Math.min(1000 * 2 ** attempts, 8000)); else onState?.('closed') } }
 open(); return { close }
}
