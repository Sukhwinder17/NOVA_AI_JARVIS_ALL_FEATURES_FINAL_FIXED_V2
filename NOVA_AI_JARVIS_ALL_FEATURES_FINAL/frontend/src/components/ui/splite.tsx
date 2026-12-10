'use client'
import { Component, Suspense, lazy, type ReactNode, useEffect, useState } from 'react'
const Spline = lazy(() => import('@splinetool/react-spline'))
interface SplineSceneProps { scene: string; className?: string }
class SceneBoundary extends Component<{children: ReactNode}, {failed: boolean}> {
  state = {failed:false}
  static getDerivedStateFromError() { return {failed:true} }
  render() { return this.state.failed ? <div role="alert" className="grid h-full place-items-center px-5 text-center text-sm text-neutral-400">3D scene unavailable. Use Restore classic core in NOVA.</div> : this.props.children }
}
export function SplineScene({scene,className}:SplineSceneProps) {
  const [ready,setReady] = useState(false)
  const [expired,setExpired] = useState(false)
  useEffect(() => { if(ready) return; const timer=window.setTimeout(()=>setExpired(true),30000); return ()=>window.clearTimeout(timer) },[ready])
  return <div className="relative h-full w-full">
    {expired && !ready ? <div role="alert" className="grid h-full place-items-center px-5 text-center text-sm text-neutral-400">Scene loading timed out. Restore classic core or reopen 3D mode to retry.</div> :
    <SceneBoundary><Suspense fallback={<div className="w-full h-full flex items-center justify-center"><span className="loader" aria-label="Loading scene"/></div>}>
      <Spline scene={scene} className={className} onLoad={()=>setReady(true)}/>
    </Suspense></SceneBoundary>}
    {!ready && !expired && <div className="pointer-events-none absolute bottom-3 left-0 right-0 text-center text-xs text-neutral-400" role="status">Loading interactive scene…</div>}
  </div>
}
