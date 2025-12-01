import { create } from 'zustand'
import { Node, Edge } from '@xyflow/react'
import { Deal, Trade } from '@/types/flow'

interface ServiceActivity {
  lastUpdate: number  // timestamp
  dealCount: number
}

interface FlowState {
  // React Flow state
  nodes: Node[]
  edges: Edge[]
  
  // Deals data
  deals: Deal[]
  
  // Trades data
  trades: Trade[]
  
  // Service activity tracking
  serviceActivity: Map<string, ServiceActivity>
  
  // Connection state
  connectionStatus: 'connecting' | 'connected' | 'disconnected' | 'error'
  error: string | null
  
  // Actions
  setNodes: (nodes: Node[]) => void
  setEdges: (edges: Edge[]) => void
  addDeal: (deal: Deal) => void
  addTrade: (trade: Trade) => void
  getDealsForService: (serviceName: string) => Deal[]
  getTradesForDeal: (dealId: string) => Trade[]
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
      position: { x: 50, y: 100 },
      data: { name: 'deals_svc', status: 'running' },
    },
    {
      id: 'trading',
      type: 'service',
      position: { x: 600, y: 100 },
      data: { name: 'trading_svc', status: 'running' },
    },
  ],
  
  edges: [
    {
      id: 'deals-trading',
      source: 'deals',
      target: 'trading',
      type: 'smoothstep',
    },
  ],
  
  // Initial empty deals array
  deals: [],
  
  // Initial empty trades array
  trades: [],
  
  serviceActivity: new Map([
    ['deals_svc', { lastUpdate: Date.now(), dealCount: 0 }],
    ['trading_svc', { lastUpdate: Date.now(), dealCount: 0 }],
  ]),
  
  connectionStatus: 'connecting',
  error: null,
  
  setNodes: (nodes) => set({ nodes }),
  setEdges: (edges) => set({ edges }),
  
  addDeal: (deal) => {
    const { deals } = get()
    // Check for duplicate by ID
    const existingIndex = deals.findIndex(d => d.id === deal.id)
    if (existingIndex >= 0) {
      // Update existing deal (e.g., status change from pending to funded)
      const newDeals = [...deals]
      newDeals[existingIndex] = deal
      set({ deals: newDeals })
    } else {
      // Add new deal
      set({ deals: [...deals, deal] })
    }
  },
  
  addTrade: (trade) => {
    const { trades } = get()
    // Check for duplicate by ID (handle race conditions)
    if (trades.some(t => t.id === trade.id)) {
      return // Already exists, skip
    }
    set({ trades: [...trades, trade] })
  },
  
  getDealsForService: (serviceName) => {
    // Both services see all deals
    return get().deals
  },
  
  getTradesForDeal: (dealId) => {
    // Filter trades by deal_id
    return get().trades.filter(t => t.deal_id === dealId)
  },
  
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

