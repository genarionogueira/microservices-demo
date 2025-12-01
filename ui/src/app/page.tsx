'use client'

import { useMemo } from 'react'
import { ReactFlow, Background, Controls, MiniMap, BackgroundVariant } from '@xyflow/react'
import '@xyflow/react/dist/style.css'

import { useFlowStore } from '@/store/useFlowStore'
import { useDealSubscription } from '@/hooks/useDealSubscription'
import { useTradingSubscription } from '@/hooks/useTradingSubscription'
import { useServiceHealth } from '@/hooks/useServiceHealth'
import { ServiceNode } from '@/components/flow/ServiceNode'
import { ConnectionIndicator } from '@/components/ConnectionIndicator'

export default function Home() {
  const nodes = useFlowStore(s => s.nodes)
  const edges = useFlowStore(s => s.edges)
  const connectionStatus = useFlowStore(s => s.connectionStatus)
  const error = useFlowStore(s => s.error)
  
  const nodeTypes = useMemo(() => ({ service: ServiceNode as any }), [])
  
  // Subscribe to deal updates (infers service health)
  useDealSubscription()
  
  // Subscribe to trade updates (shows trades in trading_svc)
  useTradingSubscription()
  
  // Monitor service health based on activity timestamps
  useServiceHealth()
  
  return (
    <div className="h-screen w-screen relative">
      <ConnectionIndicator status={connectionStatus} error={error} />
      
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        className="bg-slate-50"
      >
        <Background variant={BackgroundVariant.Dots} gap={12} size={1} />
        <Controls />
        <MiniMap nodeStrokeWidth={3} zoomable pannable />
      </ReactFlow>
    </div>
  )
}
