import React, { Suspense, lazy } from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import './styles.css'
const Dashboard=lazy(()=>import('./components/dashboard/Dashboard').then(m=>({default:m.Dashboard})))
const CamerasPage=lazy(()=>import('./pages/CamerasPage').then(m=>({default:m.CamerasPage})))
const LiveMonitoringPage=lazy(()=>import('./pages/LiveMonitoringPage').then(m=>({default:m.LiveMonitoringPage})))
const VideoAnalyticsPage=lazy(()=>import('./pages/VideoAnalyticsPage').then(m=>({default:m.VideoAnalyticsPage})))
const SessionHistoryPage=lazy(()=>import('./pages/SessionHistoryPage').then(m=>({default:m.SessionHistoryPage})))
const HeatmapsPage=lazy(()=>import('./pages/HeatmapsPage').then(m=>({default:m.HeatmapsPage})))
const IntelligencePage=lazy(()=>import('./pages/IntelligencePage').then(m=>({default:m.IntelligencePage})))
const ReportDetailPage=lazy(()=>import('./pages/ReportDetailPage').then(m=>({default:m.ReportDetailPage})))
const SettingsPage=lazy(()=>import('./pages/SettingsPage').then(m=>({default:m.SettingsPage})))
function LoadingPage(){return <div className="panel route-loading">Loading workspace…</div>}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><BrowserRouter><Suspense fallback={<LoadingPage/>}><Routes><Route element={<AppLayout/>}><Route index element={<Dashboard/>}/><Route path="monitoring" element={<LiveMonitoringPage/>}/><Route path="cameras" element={<CamerasPage/>}/><Route path="analytics" element={<VideoAnalyticsPage/>}/><Route path="insights" element={<IntelligencePage/>}/><Route path="heatmaps" element={<HeatmapsPage/>}/><Route path="history" element={<SessionHistoryPage/>}/><Route path="history/:sessionId" element={<ReportDetailPage/>}/><Route path="settings" element={<SettingsPage/>}/></Route></Routes></Suspense></BrowserRouter></React.StrictMode>)
