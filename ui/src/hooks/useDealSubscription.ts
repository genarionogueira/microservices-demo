'use client'

import { useEffect } from 'react'
import { useSubscription } from 'urql'
import { useFlowStore } from '@/store/useFlowStore'
import { DealUpdatesSubscription } from '@/graphql/subscriptions'

export function useDealSubscription() {
  const updateServiceActivity = useFlowStore(s => s.updateServiceActivity)
  const setConnectionStatus = useFlowStore(s => s.setConnectionStatus)
  const addDeal = useFlowStore(s => s.addDeal)
  
  // Replay all historical events from the beginning (fromId: "0")
  // This ensures we get complete deal history without race conditions
  // The store's addDeal function deduplicates by ID
  const [result] = useSubscription({ 
    query: DealUpdatesSubscription,
    variables: { fromId: "0" }
  })
  
  useEffect(() => {
    if (result.fetching && !result.data) {
      setConnectionStatus('connecting')
    } else if (result.error) {
      setConnectionStatus('error', result.error.message)
    } else if (result.data?.dealUpdates) {
      setConnectionStatus('connected')
      
      // Extract deal from subscription result
      const dealUpdates = result.data.dealUpdates
      if (dealUpdates.deal) {
        addDeal(dealUpdates.deal)
      }
      
      // Any deal activity indicates both services are healthy
      // (deals_svc created it, trading_svc will process it)
      updateServiceActivity('deals_svc')
      updateServiceActivity('trading_svc')
    }
  }, [result, updateServiceActivity, setConnectionStatus, addDeal])
  
  return result
}

