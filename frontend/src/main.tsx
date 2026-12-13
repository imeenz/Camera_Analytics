import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { Dashboard } from './components/dashboard/Dashboard'
import { PlaceholderPage } from './pages/PlaceholderPage'
import { CamerasPage } from './pages/CamerasPage'
import { LiveMonitoringPage } from './pages/LiveMonitoringPage'
import { VideoAnalyticsPage } from './pages/VideoAnalyticsPage'
import { SessionHistoryPage } from './pages/SessionHistoryPage'
import './styles.css'
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><BrowserRouter><Routes><Route element={<AppLayout/>}><Route index element={<Dashboard/>}/><Route path="monitoring" element={<LiveMonitoringPage/>}/><Route path="cameras" element={<CamerasPage/>}/><Route path="analytics" element={<VideoAnalyticsPage/>}/><Route path="heatmaps" element={<PlaceholderPage/>}/><Route path="history" element={<SessionHistoryPage/>}/><Route path="settings" element={<PlaceholderPage/>}/></Route></Routes></BrowserRouter></React.StrictMode>)



