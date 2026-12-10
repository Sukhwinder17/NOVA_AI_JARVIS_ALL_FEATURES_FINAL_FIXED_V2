'use client'
import { useRef, useState, useEffect } from 'react'
import { motion, useSpring, useTransform, type SpringOptions } from 'framer-motion'
import { cn } from '@/lib/utils'
type SpotlightProps = {className?:string; size?:number; springOptions?:SpringOptions; fill?:string}
export function Spotlight({className,size=200,springOptions={bounce:0},fill='white'}:SpotlightProps) {
  const containerRef=useRef<HTMLDivElement>(null)
  const [isHovered,setIsHovered]=useState(false)
  const mouseX=useSpring(0,springOptions), mouseY=useSpring(0,springOptions)
  const left=useTransform(mouseX,x=>x-size/2), top=useTransform(mouseY,y=>y-size/2)
  useEffect(()=>{
    const parent=containerRef.current?.parentElement
    if(!parent) return
    const move=(event:PointerEvent)=>{const r=parent.getBoundingClientRect();mouseX.set(event.clientX-r.left);mouseY.set(event.clientY-r.top)}
    const enter=()=>setIsHovered(true),leave=()=>setIsHovered(false)
    parent.addEventListener('pointermove',move);parent.addEventListener('pointerenter',enter);parent.addEventListener('pointerleave',leave)
    return ()=>{parent.removeEventListener('pointermove',move);parent.removeEventListener('pointerenter',enter);parent.removeEventListener('pointerleave',leave)}
  },[mouseX,mouseY])
  return <motion.div aria-hidden ref={containerRef} className={cn('pointer-events-none absolute rounded-full blur-xl transition-opacity duration-200',isHovered?'opacity-15':'opacity-0',className)} style={{width:size,height:size,left,top,background:`radial-gradient(circle at center, ${fill}, transparent 80%)`}}/>
}
