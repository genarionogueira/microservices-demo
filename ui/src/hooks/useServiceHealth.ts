'use client'

import { useEffect } from 'react'
import { useFlowStore } from '@/store/useFlowStore'

export function useServiceHealth() {
  const updateNodeStatuses = useFlowStore(s => s.updateNodeStatuses)
  
  useEffect(() => {
    // Check service activity every second
    const interval = setInterval(() => {
      updateNodeStatuses()
    }, 1000)
    
    return () => clearInterval(interval)
  }, [updateNodeStatuses])
}



