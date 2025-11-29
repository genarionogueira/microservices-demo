import { create } from 'zustand'
import { Node, Edge } from '@xyflow/react'

interface ServiceActivity {
  lastUpdate: number  // timestamp
  dealCount: number
}

interface FlowState {
  // React Flow state
  nodes: Node[]
  edges: Edge[]
  
  // Service activity tracking
  serviceActivity: Map<string, ServiceActivity>
  
  // Connection state
  connectionStatus: 'connecting' | 'connected' | 'disconnected' | 'error'
  error: string | null
  
  // Actions
  setNodes: (nodes: Node[]) => void
  setEdges: (edges: Edge[]) => void
  updateServiceActivity: (serviceName: string) => void
  updateNodeStatuses: () => void
  setConnectionStatus: (status: FlowState['connectionStatus'], error?: string) => void
}

export const useFlowStore = create<FlowState>((set, get) => ({
  // Initial hardcoded nodes
  nodes: [
    {
      id: 'deals',
      type: 'service',
      position: { x: 100, y: 200 },
      data: { name: 'deals_svc', status: 'running' },
    },
    {
      id: 'trading',
      type: 'service',
      position: { x: 500, y: 200 },
      data: { name: 'trading_svc', status: 'running' },
    },
  ],
  
  edges: [
    {
      id: 'deals-trading',
      source: 'deals',
      target: 'trading',
      type: 'animated',
      animated: true,
      data: { animationSpeed: 2, animationColor: '#10b981' },
    },
  ],
  
  serviceActivity: new Map([
    ['deals_svc', { lastUpdate: Date.now(), dealCount: 0 }],
    ['trading_svc', { lastUpdate: Date.now(), dealCount: 0 }],
  ]),
  
  connectionStatus: 'connecting',
  error: null,
  
  setNodes: (nodes) => set({ nodes }),
  setEdges: (edges) => set({ edges }),
  
  updateServiceActivity: (serviceName) => {
    const activity = get().serviceActivity
    const current = activity.get(serviceName) || { lastUpdate: 0, dealCount: 0 }
    activity.set(serviceName, {
      lastUpdate: Date.now(),
      dealCount: current.dealCount + 1,
    })
    set({ serviceActivity: new Map(activity) })
    get().updateNodeStatuses()
  },
  
  updateNodeStatuses: () => {
    const now = Date.now()
    const { serviceActivity } = get()
    
    set({
      nodes: get().nodes.map(node => {
        const serviceKey = node.data.name as string
        const activity = serviceActivity.get(serviceKey)
        
        if (!activity) return node
        
        const timeSinceUpdate = now - activity.lastUpdate
        
        // Determine status based on activity age
        let status: 'running' | 'stopped' | 'error'
        if (timeSinceUpdate < 10000) status = 'running'      // < 10s
        else if (timeSinceUpdate < 30000) status = 'error'   // 10-30s (stale)
        else status = 'stopped'                               // > 30s
        
        return {
          ...node,
          data: { ...node.data, status },
        }
      }),
    })
  },
  
  setConnectionStatus: (status, error) => {
    set({ connectionStatus: status, error: error || null })
  },
}))

