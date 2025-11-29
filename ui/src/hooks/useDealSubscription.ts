'use client'

import { useEffect } from 'react'
import { useSubscription } from 'urql'
import { useFlowStore } from '@/store/useFlowStore'
import { DealUpdatesSubscription } from '@/graphql/subscriptions'

export function useDealSubscription() {
  const updateServiceActivity = useFlowStore(s => s.updateServiceActivity)
  const setConnectionStatus = useFlowStore(s => s.setConnectionStatus)
  
  const [result] = useSubscription({ query: DealUpdatesSubscription })
  
  useEffect(() => {
    if (result.fetching && !result.data) {
      setConnectionStatus('connecting')
    } else if (result.error) {
      setConnectionStatus('error', result.error.message)
    } else if (result.data) {
      setConnectionStatus('connected')
      
      // Any deal activity indicates both services are healthy
      // (deals_svc created it, trading_svc will process it)
      updateServiceActivity('deals_svc')
      updateServiceActivity('trading_svc')
    }
  }, [result, updateServiceActivity, setConnectionStatus])
  
  return result
}

