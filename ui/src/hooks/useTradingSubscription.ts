'use client'

import { useEffect } from 'react'
import { useSubscription } from 'urql'
import { useFlowStore } from '@/store/useFlowStore'
import { TradeUpdatesSubscription } from '@/graphql/subscriptions'

export function useTradingSubscription() {
  const updateServiceActivity = useFlowStore(s => s.updateServiceActivity)
  const addTrade = useFlowStore(s => s.addTrade)
  
  // Replay all historical events from the beginning (fromId: "0")
  // This ensures we get complete trade history without race conditions
  // The store's addTrade function deduplicates by ID
  const [result] = useSubscription({ 
    query: TradeUpdatesSubscription,
    variables: { fromId: "0" }
  })
  
  useEffect(() => {
    if (result.data?.tradeUpdates) {
      // Extract trade from subscription result
      const tradeUpdates = result.data.tradeUpdates
      if (tradeUpdates.trade) {
        // Convert GraphQL field names (camelCase) to internal format (snake_case)
        const trade = {
          id: tradeUpdates.trade.id,
          deal_id: tradeUpdates.trade.dealId,
          amount: tradeUpdates.trade.amount,
          price: tradeUpdates.trade.price,
          side: tradeUpdates.trade.side,
          status: tradeUpdates.trade.status,
          created_at: tradeUpdates.trade.createdAt,
          updated_at: tradeUpdates.trade.updatedAt,
          // Progress tracking fields (optional)
          amount_traded_so_far: tradeUpdates.trade.amountTradedSoFar,
          total_deal_amount: tradeUpdates.trade.totalDealAmount,
          trade_index: tradeUpdates.trade.tradeIndex,
          total_trades_count: tradeUpdates.trade.totalTradesCount,
        }
        addTrade(trade)
      }
      
      // Any trade activity indicates trading_svc is healthy
      updateServiceActivity('trading_svc')
    }
  }, [result, updateServiceActivity, addTrade])
  
  return result
}

