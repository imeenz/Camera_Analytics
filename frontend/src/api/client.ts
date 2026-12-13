import axios from 'axios'
export const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1', timeout: 15000, headers: { Accept: 'application/json' } })

declare global {
  interface ImportMetaEnv { readonly VITE_API_BASE_URL?: string }
  interface ImportMeta { readonly env: ImportMetaEnv }
}



