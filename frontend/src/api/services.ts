import { api } from './client'
import type { AnalysisOutputs, AnalysisResult, AnalysisStartRequest, Camera, CameraStreamStart, CameraStreamStatus, Health, SampleVideoList, Session, Video, VideoList, EnabledAnalytics, LineGeometry, ZoneGeometry } from '../types/api'
export interface CameraInput { name:string; location:string|null; description:string|null; source_type:'rtsp'|'webcam'; rtsp_url?:string; device_index?:number; transport:'tcp'|'udp' }
export interface CameraTest { camera_id:string; success:boolean; connection_status:string; sanitized_source:string; width:number|null; height:number|null; fps:number|null; message:string }
export interface WebcamList { webcams:{device_index:number;width:number;height:number;fps:number}[]; total:number }
export interface StartAnalysisInput { source_type:'webcam'|'rtsp'; camera_id:string; username?:string; password?:string; model_name?:'yolov8n.pt'|'yolov8s.pt'; conf_threshold?:number; frame_stride?:number; save_annotated_video?:boolean; save_heatmap?:boolean; analytics?:EnabledAnalytics; counting_line?:LineGeometry; queue_zone?:ZoneGeometry; single_zone?:ZoneGeometry; multi_zones?:ZoneGeometry[] }
export interface StartedAnalysis { session_id:string; status:string; created_at:string; source_type:string; source_reference:string; camera_id:string|null; video_id:string|null; started_at:string|null; completed_at:string|null; processed_frames:number; total_frames:number|null; processing_fps:number; progress_percentage:number|null; error_message:string|null }
export const healthApi = { get:(signal?:AbortSignal)=>api.get<Health>('/health',{signal}).then(r=>r.data) }
export const cameraApi = {
 list:(signal?:AbortSignal)=>api.get<{cameras:Camera[];total:number}>('/cameras',{signal}).then(r=>r.data),
 get:(id:string,signal?:AbortSignal)=>api.get<Camera>('/cameras/'+encodeURIComponent(id),{signal}).then(r=>r.data),
 create:(payload:CameraInput)=>api.post<Camera>('/cameras',payload).then(r=>r.data),
 update:(id:string,payload:Partial<CameraInput>)=>api.patch<Camera>('/cameras/'+encodeURIComponent(id),payload).then(r=>r.data),
 delete:(id:string)=>api.delete('/cameras/'+encodeURIComponent(id)).then(r=>r.data),
 test:(id:string,credentials?:{username?:string;password?:string})=>api.post<CameraTest>('/cameras/'+encodeURIComponent(id)+'/test',credentials??{}).then(r=>r.data),
 webcams:(maxIndex=16,signal?:AbortSignal)=>api.get<WebcamList>('/cameras/webcams',{params:{max_index:maxIndex},signal,timeout:60000}).then(r=>r.data),
 probeWebcams:(maxIndex=16,signal?:AbortSignal)=>api.post<WebcamList>('/cameras/webcams/probe',null,{params:{max_index:maxIndex},signal,timeout:60000}).then(r=>r.data),
 startStream:(id:string,credentials?:{username?:string;password?:string})=>api.post<CameraStreamStart>('/cameras/'+encodeURIComponent(id)+'/streams',credentials??{}).then(r=>r.data),
 streamStatus:(id:string,signal?:AbortSignal)=>api.get<CameraStreamStatus>('/cameras/streams/'+encodeURIComponent(id)+'/status',{signal}).then(r=>r.data),
 stopStream:(id:string)=>api.delete('/cameras/streams/'+encodeURIComponent(id)).then(r=>r.data),
 streamUrl:(path:string)=>new URL(path,api.defaults.baseURL||window.location.origin).toString()
}
export const videoApi = { upload:(form:FormData,onUploadProgress?:(loaded:number,total:number)=>void)=>api.post<Video>('/videos/upload',form,{timeout:0,onUploadProgress:event=>onUploadProgress?.(event.loaded,event.total??0)}).then(r=>r.data), list:(signal?:AbortSignal)=>api.get<VideoList>('/videos',{signal}).then(r=>r.data), samples:(signal?:AbortSignal)=>api.get<SampleVideoList>('/videos/samples',{signal}).then(r=>r.data), get:(id:string,signal?:AbortSignal)=>api.get<Video>('/videos/'+encodeURIComponent(id),{signal}).then(r=>r.data) }
export const analysisApi = {
 list:(params:{limit?:number;offset?:number;status?:string;source_type?:string;camera_id?:string}={},signal?:AbortSignal)=>api.get<{sessions:Session[];total:number}>('/analysis',{params,signal}).then(r=>r.data),
 get:(id:string,signal?:AbortSignal)=>api.get<Session>('/analysis/'+encodeURIComponent(id),{signal}).then(r=>r.data),
 start:(payload:AnalysisStartRequest|StartAnalysisInput)=>api.post<StartedAnalysis>('/analysis/start',payload).then(r=>r.data),
 stop:(id:string)=>api.post<StartedAnalysis>('/analysis/'+encodeURIComponent(id)+'/stop').then(r=>r.data),
 cancel:(id:string)=>api.post<StartedAnalysis>('/analysis/'+encodeURIComponent(id)+'/cancel').then(r=>r.data),
 results:(id:string,signal?:AbortSignal)=>api.get<AnalysisResult>('/analysis/'+encodeURIComponent(id)+'/results',{signal}).then(r=>r.data),
 outputs:(id:string,signal?:AbortSignal)=>api.get<AnalysisOutputs>('/analysis/'+encodeURIComponent(id)+'/outputs',{signal}).then(r=>r.data)
}
export const resultsApi = { get:analysisApi.results, outputs:analysisApi.outputs, timeseriesCsv:(id:string)=>api.get<string>('/analysis/'+encodeURIComponent(id)+'/export?format=csv',{responseType:'text'}).then(r=>r.data), occupancyCsv:(id:string)=>api.get<string>('/analysis/'+encodeURIComponent(id)+'/export?format=occupancy_csv',{responseType:'text'}).then(r=>r.data), artifact:(id:string,name:string)=>String(api.defaults.baseURL)+'/analysis/'+encodeURIComponent(id)+'/'+name, exportUrl:(id:string,format:string)=>String(api.defaults.baseURL)+'/analysis/'+encodeURIComponent(id)+'/export?format='+format }



