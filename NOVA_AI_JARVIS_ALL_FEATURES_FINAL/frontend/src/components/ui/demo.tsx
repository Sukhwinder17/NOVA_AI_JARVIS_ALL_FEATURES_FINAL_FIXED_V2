'use client'
import {SplineScene} from '@/components/ui/splite'
import {Card} from '@/components/ui/card'
import {Spotlight} from '@/components/ui/spotlight'
import {Box} from 'lucide-react'
export function SplineSceneBasic() {
  return <Card className="relative flex h-full min-h-[270px] w-full flex-col overflow-hidden rounded-none border-0 bg-[#0b0c0e] shadow-none">
    <Spotlight size={280} fill="white"/>
    <header className="pointer-events-none relative z-10 flex shrink-0 items-center justify-between border-b border-white/10 px-4 py-3">
      <div className="flex items-center gap-2"><Box size={15} strokeWidth={1.5}/><span className="text-sm font-medium tracking-tight">NOVA / Core</span></div>
      <span className="text-[10px] uppercase tracking-widest text-neutral-400">3D preview</span>
    </header>
    <div className="relative min-h-0 flex-1">
      <SplineScene scene="https://prod.spline.design/kZDDjO5HuC9GJUM2/scene.splinecode" className="h-full w-full"/>
    </div>
    <footer className="pointer-events-none relative z-10 shrink-0 px-4 py-2 text-xs text-neutral-400">Interactive scene · visual only</footer>
  </Card>
}
