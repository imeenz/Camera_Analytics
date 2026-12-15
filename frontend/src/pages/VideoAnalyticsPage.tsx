import { useCallback, useEffect, useRef, useState } from 'react'
import { useOutletContext, useSearchParams } from 'react-router-dom'
import { AlertCircle, ArrowLeft, ArrowRight, Check, FileVideo2, History, LoaderCircle, Play, X } from 'lucide-react'
import { analysisApi, resultsApi, videoApi } from '../api/services'
import { AnalysisConfiguration } from '../components/analytics/AnalysisConfiguration'
import { AnalysisProgress } from '../components/analytics/AnalysisProgress'
import { AnalysisResults, parseMetricsCsv } from '../components/analytics/AnalysisResults'
import type { QueueSample } from '../components/analytics/AnalysisResults'
import { VideoLibrary } from '../components/analytics/VideoLibrary'
import { PageTitle } from '../components/layout/AppLayout'
import { buildAnalysisRequest, defaultAnalyticsDraft, validateAnalyticsDraft } from '../types/analytics'
import type { AnalyticsDraft } from '../types/analytics'
import type { AnalysisOutputs, AnalysisResult, Health, Session, Video, WebSocketProgressEvent } from '../types/api'
import { connectAnalysisSocket } from '../services/analysisSocket'
import { getCachedTerminalOutputs, getCachedTerminalResult } from '../services/terminalResultCache'

type Stage='select'|'configure'|'processing'|'results'
type LayoutData={health:Health|null}
const terminal=new Set(['completed','failed','cancelled','stopped'])
type TerminalResultSnapshot={result:AnalysisResult|null;outputs:AnalysisOutputs|null;queueSeries:QueueSample[];error:string}
const terminalResultCache=new Map<string,TerminalResultSnapshot>()
const terminalResultFetches=new Map<string,Promise<void>>()
function errorText(error:unknown){const e=error as {response?:{status?:number;data?:{detail?:unknown}}};const d=e.response?.data?.detail;if(typeof d==='string')return d;if(Array.isArray(d))return d.map(v=>v.msg||'Invalid request').join(' · ');if(e.response?.status)return 'The API returned HTTP '+e.response.status+'.';return error instanceof Error?error.message:'The request could not be completed.'}
export function VideoAnalyticsPage(){
 const {health}=useOutletContext<LayoutData>(),[search,setSearch]=useSearchParams()
 const [uploaded,setUploaded]=useState<Video[]>([]),[samples,setSamples]=useState<Video[]>([]),[libraryLoading,setLibraryLoading]=useState(true),[libraryError,setLibraryError]=useState(''),[videoError,setVideoError]=useState('')
 const [selectedId,setSelectedId]=useState<string|null>(null),[localPreview,setLocalPreview]=useState<string|null>(null),[localPreviewId,setLocalPreviewId]=useState<string|null>(null),previewRef=useRef<string|null>(null)
 const [uploading,setUploading]=useState(false),[uploadProgress,setUploadProgress]=useState<number|null>(null)
 const [config,setConfig]=useState<AnalyticsDraft>(()=>{const initial=defaultAnalyticsDraft();try{const prefs=JSON.parse(localStorage.getItem('camera-analytics.analytics-defaults')||'{}');return {...initial,...prefs}}catch{return initial}}),[configKnown,setConfigKnown]=useState(true),[configError,setConfigError]=useState('')
 const [stage,setStage]=useState<Stage>('select'),[busyStart,setBusyStart]=useState(false),[actionBusy,setActionBusy]=useState(false),[notice,setNotice]=useState('')
 const [session,setSession]=useState<Session|null>(null),[event,setEvent]=useState<WebSocketProgressEvent|null>(null),[socketState,setSocketState]=useState('closed'),[reconnect,setReconnect]=useState(0),sessionStatusRef=useRef<Session['status']|null>(null)
 sessionStatusRef.current=session?.status??null
 const [result,setResult]=useState<AnalysisResult|null>(null),[outputs,setOutputs]=useState<AnalysisOutputs|null>(null),[queueSeries,setQueueSeries]=useState<QueueSample[]>([]),[resultLoading,setResultLoading]=useState(false),[resultError,setResultError]=useState('')
 const [sessions,setSessions]=useState<Session[]>([]),[historyLoading,setHistoryLoading]=useState(false),[historyError,setHistoryError]=useState(''),[historyOpen,setHistoryOpen]=useState(false)
 const selectedVideo=[...uploaded,...samples].find(v=>v.id===selectedId)||null
 const replacePreview=(url:string|null,videoId:string|null=null)=>{if(previewRef.current)URL.revokeObjectURL(previewRef.current);previewRef.current=url;setLocalPreview(url);setLocalPreviewId(videoId)}
 useEffect(()=>()=>{if(previewRef.current)URL.revokeObjectURL(previewRef.current)},[])
 const loadLibrary=useCallback(async(signal?:AbortSignal)=>{setLibraryLoading(true);setLibraryError('');const [u,s]=await Promise.allSettled([videoApi.list(signal),videoApi.samples(signal)]);if(signal?.aborted)return;setUploaded(u.status==='fulfilled'?u.value.videos:[]);setSamples(s.status==='fulfilled'?s.value.samples:[]);if(u.status==='rejected'||s.status==='rejected')setLibraryError(errorText(u.status==='rejected'?u.reason:(s as PromiseRejectedResult).reason));setLibraryLoading(false)},[])
 const loadHistory=useCallback(async(signal?:AbortSignal)=>{setHistoryLoading(true);setHistoryError('');try{const response=await analysisApi.list({limit:100},signal);if(!signal?.aborted)setSessions(response.sessions)}catch(e){if(!signal?.aborted)setHistoryError(errorText(e))}finally{if(!signal?.aborted)setHistoryLoading(false)}},[])
 useEffect(()=>{const controller=new AbortController();void loadLibrary(controller.signal);void loadHistory(controller.signal);return()=>controller.abort()},[loadLibrary,loadHistory])
 const restoreRef=useRef<(id:string)=>void>(()=>{})
 const fetchOutputs=useCallback((id:string,force=false)=>{
  const cached=terminalResultCache.get(id)
  if(cached&&(!force||!cached.error)){setResultLoading(false);setResultError(cached.error);setResult(cached.result);setOutputs(cached.outputs);setQueueSeries(cached.queueSeries);return Promise.resolve()}
  const existing=terminalResultFetches.get(id)
  if(existing)return existing
  setResultLoading(true);setResultError('');setResult(null);setOutputs(null);setQueueSeries([])
  const promise=(async()=>{
   const [r,o]=await Promise.allSettled([getCachedTerminalResult(id),getCachedTerminalOutputs(id)])
   let nextResult:AnalysisResult|null=null,nextOutputs:AnalysisOutputs|null=null,nextQueue:QueueSample[]=[],err=''
   if(r.status==='fulfilled')nextResult=r.value;else err=errorText(r.reason)
   if(o.status==='fulfilled'){
    nextOutputs=o.value
    if(o.value.has_timeseries_csv){
     try{nextQueue=parseMetricsCsv(await resultsApi.timeseriesCsv(id))}
     catch{if(!err)err='Metrics time series could not be loaded.'}
    }
   }else if(!err)err=errorText(o.reason)
   terminalResultCache.set(id,{result:nextResult,outputs:nextOutputs,queueSeries:nextQueue,error:err})
   setResult(nextResult);setOutputs(nextOutputs);setQueueSeries(nextQueue);setResultError(err);setResultLoading(false)
  })().finally(()=>terminalResultFetches.delete(id))
  terminalResultFetches.set(id,promise)
  return promise
 },[])
 const loadSession=useCallback(async(id:string)=>{setResultError('');try{const current=await analysisApi.get(id);sessionStatusRef.current=current.status;setSession(current);setEvent(null);if(current.video_id){let video=[...uploaded,...samples].find(v=>v.id===current.video_id);if(!video){try{video=await videoApi.get(current.video_id)}catch{video=undefined}}if(video)setSelectedId(video.id)}setConfigKnown(false);didQuery.current=id;setStage(terminal.has(current.status)?'results':'processing');if(terminal.has(current.status))void fetchOutputs(id);setSearch({session:id});setHistoryOpen(false)}catch(e){setNotice('Could not open session: '+errorText(e))}},[fetchOutputs,uploaded,samples,setSearch])
 restoreRef.current=(id:string)=>{void loadSession(id)}
 const querySession=search.get('session')
 const didQuery=useRef('')
 useEffect(()=>{if(querySession&&querySession!==didQuery.current){didQuery.current=querySession;restoreRef.current(querySession)}else if(!querySession){didQuery.current=''}},[querySession])
 const upload=async(file:File)=>{const extension=file.name.split('.').pop()?.toLowerCase();if(!['mp4','avi'].includes(extension||'')){setVideoError('Only MP4 and AVI files are supported.');return}if(file.size===0){setVideoError('The selected file is empty.');return}setVideoError('');setUploading(true);setUploadProgress(0);const body=new FormData();body.append('file',file);try{const item=await videoApi.upload(body,(loaded,total)=>setUploadProgress(total?Math.min(100,Math.round(loaded/total*100)):null));setUploaded(old=>[item,...old.filter(v=>v.id!==item.id)]);setSelectedId(item.id);replacePreview(URL.createObjectURL(file),item.id);setNotice('Video uploaded and validated.');setStage('select');await loadHistory()}catch(e){setVideoError(errorText(e))}finally{setUploading(false);setUploadProgress(null)}}
 const selectVideo=(video:Video)=>{setSelectedId(video.id);setVideoError('');if(video.id!==localPreviewId)replacePreview(null)}
 const beginConfiguration=()=>{if(!selectedVideo){setVideoError('Choose a video before configuring an analysis.');return}setConfigError('');setStage('configure')}
 const start=async()=>{if(!selectedVideo){setStage('select');setVideoError('Choose a video before starting.');return}const invalid=validateAnalyticsDraft(config);if(invalid){setConfigError(invalid);return}setBusyStart(true);setConfigError('');setNotice('');try{const started=await analysisApi.start(buildAnalysisRequest(selectedVideo,config));sessionStatusRef.current=started.status;setSession({...started,error_message:started.error_message});setEvent(null);setConfigKnown(true);setResult(null);setOutputs(null);setQueueSeries([]);setStage('processing');setSearch({session:started.session_id});didQuery.current=started.session_id;setNotice('Analysis session accepted by the backend.');void loadHistory()}catch(e){setConfigError(errorText(e))}finally{setBusyStart(false)}}
 const refreshSession=useCallback(async(id:string)=>{try{const current=await analysisApi.get(id);sessionStatusRef.current=current.status;setSession(current);if(terminal.has(current.status)){setStage('results');void fetchOutputs(id);void loadHistory()}}catch(e){setResultError(errorText(e))}},[fetchOutputs,loadHistory])
 useEffect(()=>{if(!session?.session_id)return;setSocketState('connecting');const socket=connectAnalysisSocket(session.session_id,e=>{setEvent(e);const terminalEvent=terminal.has(e.event_type)||terminal.has(e.status);if(terminalEvent)console.debug('[analysis-terminal-snapshot]',e.status,sessionStatusRef.current);if(terminalEvent&&!terminal.has(sessionStatusRef.current??''))void refreshSession(session.session_id)},state=>setSocketState(state));return()=>socket.close()},[session?.session_id,reconnect,refreshSession])
 const stop=async(cancel:boolean)=>{if(!session)return;if(cancel&&!window.confirm('Cancel this analysis session?'))return;setActionBusy(true);try{const updated=cancel?await analysisApi.cancel(session.session_id):await analysisApi.stop(session.session_id);sessionStatusRef.current=updated.status;setSession(updated);setNotice(cancel?'Cancellation requested.':'Graceful stop requested.');void loadHistory()}catch(e){setResultError(errorText(e))}finally{setActionBusy(false)}}
 const clearSession=()=>{sessionStatusRef.current=null;setSession(null);setEvent(null);setResult(null);setOutputs(null);setQueueSeries([]);setSearch({});didQuery.current='';setStage(selectedVideo?'configure':'select');setConfigKnown(true);setConfig(defaultAnalyticsDraft())}
 const stages:[Stage,string][]=[['select','1 · Video selection'],['configure','2 · Configure'],['processing','3 · Processing'],['results','4 · Results']]
 const canShow=(name:Stage)=>name==='select'||(name==='configure'&&!!selectedVideo)||(name==='processing'&&!!session)||(name==='results'&&!!session&&terminal.has(session.status))
 return <><PageTitle eyebrow="VIDEO INTELLIGENCE" title="Video analytics" description="Select a source, configure analytics, and inspect session outputs." action={<button className="quiet-button" onClick={()=>{setHistoryOpen(v=>!v);void loadHistory()}}><History size={14}/>Session history <span className="history-count">{sessions.length}</span></button>}/>
 {notice&&<div className="inline-success" role="status"><Check size={14}/>{notice}<button aria-label="Dismiss" onClick={()=>setNotice('')}><X size={13}/></button></div>}
 <div className="analytics-steps" aria-label="Analysis workflow">{stages.map(([key,title],i)=><button key={key} onClick={()=>{if(canShow(key))setStage(key)}} disabled={!canShow(key)} className={stage===key?'current':canShow(key)?'available':''}><span className="step-number">{i+1}</span>{title}</button>)}</div>
 {historyOpen&&<section className="panel history-panel"><div className="panelhead"><h2>Analysis session history</h2><button className="iconbtn" onClick={()=>setHistoryOpen(false)} aria-label="Close session history"><X size={15}/></button></div>{historyError&&<div className="inline-error compact">{historyError}<button className="quiet-button" onClick={()=>void loadHistory()}>Retry</button></div>}{historyLoading?<div className="history-empty"><LoaderCircle className="spin" size={16}/>Loading sessions…</div>:sessions.length===0?<div className="history-empty">No analysis sessions have been recorded by the backend.</div>:<div className="history-list">{sessions.map(s=><button key={s.session_id} className={'history-row '+(session?.session_id===s.session_id?'active':'')} onClick={()=>void loadSession(s.session_id)}><span className={'history-status status-'+s.status}/><span className="history-session"><b>{s.source_reference}</b><small>{new Date(s.created_at).toLocaleString()} · {s.source_type}</small></span><span className={'badge '+(s.status==='completed'?'good':s.status==='failed'?'bad':'unknown')}>{s.status}</span><span className="history-progress">{s.progress_percentage===null?'':s.progress_percentage.toFixed(0)+'%'}</span></button>)}</div>}</section>}
 {stage==='select'&&<><div className="stage-heading"><div><h2>Select a source video</h2><p>Choose a backend sample or upload a local MP4/AVI file.</p></div></div><VideoLibrary uploaded={uploaded} samples={samples} selectedId={selectedId} onSelect={selectVideo} onUpload={upload} loading={libraryLoading} uploading={uploading} uploadProgress={uploadProgress} error={videoError||libraryError} refresh={()=>void loadLibrary()}/>{selectedVideo&&<div className="selected-video-panel panel"><div className="selected-preview">{localPreview&&localPreviewId===selectedVideo.id&&selectedVideo.source_type==='file'?<video src={localPreview} controls preload="metadata"/>:<div className="preview-unavailable"><FileVideo2 size={23}/><b>Source preview unavailable</b><span>The API returns source metadata but does not provide an input-video playback endpoint. The uploaded local file can be previewed until this page is closed.</span></div>}</div><div className="selected-video-info"><span className="eyebrow">SELECTED SOURCE</span><h3>{selectedVideo.name}</h3><div className="selected-video-meta"><span>{selectedVideo.source_type==='sample'?'Backend sample':'Uploaded file'}</span><span>{selectedVideo.format.toUpperCase()}</span><span>{selectedVideo.width} × {selectedVideo.height}</span><span>{selectedVideo.fps.toFixed(1)} FPS</span><span>{selectedVideo.duration_sec===null?'Duration unavailable':Math.floor(selectedVideo.duration_sec/60)+'m '+Math.floor(selectedVideo.duration_sec%60)+'s'}</span></div><p>Frame count: {selectedVideo.frame_count===null?'Unknown':selectedVideo.frame_count.toLocaleString()} · Size: {selectedVideo.file_size_bytes===null?'Unavailable':(selectedVideo.file_size_bytes/1048576).toFixed(1)+' MB'}</p><button className="primary-button" onClick={beginConfiguration}>Configure analytics <ArrowRight size={14}/></button></div></div>}</>}
 {stage==='configure'&&selectedVideo&&<><div className="stage-heading"><div><button className="back-link" onClick={()=>setStage('select')}><ArrowLeft size={13}/>Change video</button><h2>Configure analysis</h2><p>Review each setting; only enabled analytics are requested from the backend.</p></div><div className="selected-chip"><FileVideo2 size={14}/>{selectedVideo.name}</div></div><AnalysisConfiguration value={config} onChange={setConfig} availableModels={health?.available_models||[]}/>{configError&&<div className="inline-error"><AlertCircle size={15}/>{configError}</div>}<section className="panel config-review"><div><span className="eyebrow">REVIEW BEFORE STARTING</span><h3>{selectedVideo.name}</h3><p>{config.model_name} · confidence {config.conf_threshold.toFixed(2)} · frame stride {config.frame_stride} · {config.max_frames?config.max_frames+' frame limit':'full video'}</p><small>{Object.entries(config.analytics).filter(([key,value])=>key!=='detection'&&value).map(([key])=>key.split('_').join(' ')).join(' · ')||'No analytics selected'}</small></div><button className="primary-button" onClick={()=>void start()} disabled={busyStart}>{busyStart?<LoaderCircle className="spin" size={14}/>:<Play size={14}/>}Start analysis</button></section></>}
 {stage==='processing'&&session&&<><div className="stage-heading"><div><h2>Monitor processing</h2><p>Progress is driven by the session WebSocket, with automatic reconnection.</p></div><button className="quiet-button" onClick={()=>{setHistoryOpen(true);void loadHistory()}}><History size={14}/>Open session history</button></div><AnalysisProgress session={session} event={event} connection={socketState} enabled={configKnown?config.analytics:null} onStop={()=>void stop(false)} onCancel={()=>void stop(true)} onReconnect={()=>setReconnect(v=>v+1)} actionBusy={actionBusy}/>{terminal.has(session.status)&&<div className="results-next"><span>Session ended · {session.status}</span><button className="primary-button" onClick={()=>{setStage('results');void fetchOutputs(session.session_id,true)}}>Open results <ArrowRight size={14}/></button></div>}</>}
 {stage==='results'&&session&&<><div className="stage-heading"><div><button className="back-link" onClick={()=>setStage('processing')}><ArrowLeft size={13}/>Session progress</button><h2>Session results</h2><p>Metrics, charts and files returned for this analysis.</p></div><button className="quiet-button" onClick={clearSession}>New analysis</button></div><AnalysisResults session={session} result={result} outputs={outputs} queueSeries={queueSeries} loading={resultLoading} error={resultError}/></>}
 </>
}




