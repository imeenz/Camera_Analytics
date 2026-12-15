import { useEffect, useState } from 'react'
import axios from 'axios'
import { analysisApi, cameraApi, healthApi, resultsApi } from '../api/services'
import { api } from '../api/client'
import type { AnalysisResult, Camera, Health, Session } from '../types/api'
export function useDashboardData() {
 const [data,setData]=useState<{health:Health|null;cameras:Camera[];sessions:Session[];results:Record<string,AnalysisResult>}>({health:null,cameras:[],sessions:[],results:{}})
 const [loading,setLoading]=useState(true),[error,setError]=useState<string|null>(null),[healthError,setHealthError]=useState<string|null>(null),[revision,setRevision]=useState(0),[preferencesRevision,setPreferencesRevision]=useState(0)
 useEffect(()=>{const controller=new AbortController();setLoading(true);setError(null);setHealthError(null)
 Promise.allSettled([healthApi.get(controller.signal),cameraApi.list(controller.signal),analysisApi.list({limit:100},controller.signal)]).then(async([h,c,s])=>{
  if(controller.signal.aborted)return
  const message=(reason:unknown,label:string)=>{if(!axios.isAxiosError(reason))return label+' request failed.';const detail=reason.response?.data?.detail;if(typeof detail==='string')return label+': '+detail;if(Array.isArray(detail))return label+': '+detail.map(x=>x.msg||'Invalid request').join(' · ');if(reason.response)return label+' request failed (HTTP '+reason.response.status+').';return label+' request failed because the request could not reach its endpoint.'}
  if(h.status==='rejected')setHealthError(message(h.reason,'Health check'))
  const dataFailures=[c.status==='rejected'?message(c.reason,'Camera list'):null,s.status==='rejected'?message(s.reason,'Analysis list'):null].filter(Boolean)
  if(dataFailures.length)setError(dataFailures.join(' '))
  const sessions=s.status==='fulfilled'?s.value.sessions:[]
  const completed=sessions.filter(x=>!['queued','running'].includes(x.status)).slice(0,30)
  const pair=await Promise.allSettled(completed.map(x=>resultsApi.get(x.session_id,controller.signal)));if(controller.signal.aborted)return
  const results:Record<string,AnalysisResult>={};pair.forEach((x,i)=>{if(x.status==='fulfilled')results[completed[i].session_id]=x.value})
  setData({health:h.status==='fulfilled'?h.value:null,cameras:c.status==='fulfilled'?c.value.cameras:[],sessions,results})
 }).catch(()=>{if(!controller.signal.aborted)setError('Dashboard data could not be loaded.')}).finally(()=>{if(!controller.signal.aborted)setLoading(false)})
 return()=>controller.abort()},[revision])
 useEffect(()=>{const controller=new AbortController();const interval=Number(localStorage.getItem('camera-analytics.preferences')?JSON.parse(localStorage.getItem('camera-analytics.preferences')||'{}').refreshSeconds:10)||10;const timer=setInterval(()=>{healthApi.get(controller.signal).then(health=>{setData(current=>({...current,health}));setHealthError(null)}).catch(reason=>{if(!controller.signal.aborted){const detail=axios.isAxiosError(reason)?reason.response?.data?.detail:undefined;setHealthError(typeof detail==='string'?'Health check: '+detail:axios.isAxiosError(reason)&&reason.response?'Health check failed (HTTP '+reason.response.status+').':'Cannot reach API at '+api.defaults.baseURL+'. Check that the backend is running.')}})},interval*1000);return()=>{controller.abort();clearInterval(timer)}},[preferencesRevision])
 useEffect(()=>{const changed=()=>setPreferencesRevision(v=>v+1);window.addEventListener('camera-analytics.preferences-changed',changed);return()=>window.removeEventListener('camera-analytics.preferences-changed',changed)},[])
 return {...data,loading,error,healthError,refresh:()=>setRevision(v=>v+1)}
}







