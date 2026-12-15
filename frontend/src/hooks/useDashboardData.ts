import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { analysisApi, cameraApi, healthApi } from '../api/services'
import { getCachedTerminalResult } from '../services/terminalResultCache'
import { api } from '../api/client'
import type { AnalysisResult, Camera, Health, Session } from '../types/api'
export function useDashboardData(prefetchTerminalResults=true) {
 const [data,setData]=useState<{health:Health|null;cameras:Camera[];sessions:Session[];results:Record<string,AnalysisResult>}>({health:null,cameras:[],sessions:[],results:{}})
 const [loading,setLoading]=useState(true),[error,setError]=useState<string|null>(null),[healthError,setHealthError]=useState<string|null>(null),[revision,setRevision]=useState(0),[preferencesRevision,setPreferencesRevision]=useState(0)
 const prefetchedResults=useRef(new Set<string>())
 const pendingResults=useRef(new Set<string>())
 useEffect(()=>{const controller=new AbortController();setLoading(true);setError(null);setHealthError(null)
 const requests:Promise<unknown>[]=[healthApi.get(controller.signal)]
 if(prefetchTerminalResults)requests.push(cameraApi.list(controller.signal),analysisApi.list({limit:100},controller.signal))
 Promise.allSettled(requests).then(async(values)=>{
  if(controller.signal.aborted)return
  const message=(reason:unknown,label:string)=>{if(!axios.isAxiosError(reason))return label+' request failed.';const detail=reason.response?.data?.detail;if(typeof detail==='string')return label+': '+detail;if(Array.isArray(detail))return label+': '+detail.map(x=>x.msg||'Invalid request').join(' · ');if(reason.response)return label+' request failed (HTTP '+reason.response.status+').';return label+' request failed because the request could not reach its endpoint.'}
  const h=values[0] as PromiseSettledResult<Health>
  const c=prefetchTerminalResults?values[1] as PromiseSettledResult<{cameras:Camera[];total:number}>:null
  const s=prefetchTerminalResults?values[2] as PromiseSettledResult<{sessions:Session[];total:number}>:null
  if(h.status==='rejected')setHealthError(message(h.reason,'Health check'))
  const dataFailures=[c&&c.status==='rejected'?message(c.reason,'Camera list'):null,s&&s.status==='rejected'?message(s.reason,'Analysis list'):null].filter(Boolean)
  if(dataFailures.length)setError(dataFailures.join(' '))
  const sessions=s&&s.status==='fulfilled'?s.value.sessions:[]
  setData(current=>({health:h.status==='fulfilled'?h.value:null,cameras:c&&c.status==='fulfilled'?c.value.cameras:[],sessions,results:current.results}))
 }).catch(()=>{if(!controller.signal.aborted)setError('Dashboard data could not be loaded.')}).finally(()=>{if(!controller.signal.aborted)setLoading(false)})
 return()=>controller.abort()},[revision,prefetchTerminalResults])
 useEffect(()=>{
  if(!prefetchTerminalResults)return
  const controller=new AbortController()
  const terminal=data.sessions.filter(x=>!['queued','running'].includes(x.status)).slice(0,30)
  const needed=terminal.filter(x=>!prefetchedResults.current.has(x.session_id)&&!pendingResults.current.has(x.session_id))
  needed.forEach(x=>pendingResults.current.add(x.session_id))
  Promise.allSettled(needed.map(x=>getCachedTerminalResult(x.session_id,controller.signal))).then(pair=>{
   if(controller.signal.aborted)return
   pair.forEach((x,i)=>{
    const id=needed[i].session_id
    pendingResults.current.delete(id)
    if(x.status==='fulfilled'){
     prefetchedResults.current.add(id)
     setData(current=>({...current,results:{...current.results,[id]:x.value}}))
    }
   })
  })
  return()=>{controller.abort();needed.forEach(x=>pendingResults.current.delete(x.session_id))}
 },[prefetchTerminalResults,data.sessions])
 useEffect(()=>{const controller=new AbortController();let interval=10;try{const preferences=JSON.parse(localStorage.getItem('camera-analytics.preferences')||'{}');interval=Number(preferences.refreshSeconds)||10}catch{interval=10}const timer=setInterval(()=>{if(document.hidden)return;healthApi.get(controller.signal).then(health=>{setData(current=>({...current,health}));setHealthError(null)}).catch(reason=>{if(!controller.signal.aborted){const detail=axios.isAxiosError(reason)?reason.response?.data?.detail:undefined;setHealthError(typeof detail==='string'?'Health check: '+detail:axios.isAxiosError(reason)&&reason.response?'Health check failed (HTTP '+reason.response.status+').':'Cannot reach API at '+api.defaults.baseURL+'. Check that the backend is running.')}})},interval*1000);return()=>{controller.abort();clearInterval(timer)}},[preferencesRevision])
 useEffect(()=>{const changed=()=>setPreferencesRevision(v=>v+1);window.addEventListener('camera-analytics.preferences-changed',changed);return()=>window.removeEventListener('camera-analytics.preferences-changed',changed)},[])
 return {...data,loading,error,healthError,refresh:()=>setRevision(v=>v+1)}
}







