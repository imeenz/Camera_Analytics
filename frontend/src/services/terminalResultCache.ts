import { resultsApi } from '../api/services'
import type { AnalysisOutputs, AnalysisResult } from '../types/api'

const results=new Map<string,AnalysisResult>()
const requests=new Map<string,Promise<AnalysisResult>>()
const outputs=new Map<string,AnalysisOutputs>()
const outputRequests=new Map<string,Promise<AnalysisOutputs>>()

export function getCachedTerminalResult(id:string,signal?:AbortSignal){
 const cached=results.get(id)
 if(cached)return Promise.resolve(cached)
 const existing=requests.get(id)
 if(existing)return existing
 const request=resultsApi.get(id,signal).then(result=>{results.set(id,result);return result})
 requests.set(id,request)
 void request.then(()=>requests.delete(id),()=>requests.delete(id))
 return request
}

export function getCachedTerminalOutputs(id:string,signal?:AbortSignal){
 const cached=outputs.get(id)
 if(cached)return Promise.resolve(cached)
 const existing=outputRequests.get(id)
 if(existing)return existing
 const request=resultsApi.outputs(id,signal).then(value=>{outputs.set(id,value);return value})
 outputRequests.set(id,request)
 void request.then(()=>outputRequests.delete(id),()=>outputRequests.delete(id))
 return request
}
