import axios from 'axios'
const savedApiBase = typeof localStorage === 'undefined' ? null : localStorage.getItem('camera-analytics.api-base')
export const api = axios.create({ baseURL: savedApiBase || import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1', timeout: 15000, headers: { Accept: 'application/json' } })
export function setApiBaseUrl(value:string){const normalized=value.trim().replace(/\/+$/,'');api.defaults.baseURL=normalized;if(typeof localStorage!=='undefined'){if(normalized)localStorage.setItem('camera-analytics.api-base',normalized);else localStorage.removeItem('camera-analytics.api-base')}}

declare global {
  interface ImportMetaEnv { readonly VITE_API_BASE_URL?: string }
  interface ImportMeta { readonly env: ImportMetaEnv }
}



