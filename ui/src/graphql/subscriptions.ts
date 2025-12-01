// Query to fetch all deals (optional fallback if subscription replay doesn't work)
export const DealsQuery = `
  query Deals {
    deals {
      id
      amount
      borrower
      status
    }
  }
`

export const DealUpdatesSubscription = `
  subscription DealUpdates($fromId: String) {
    dealUpdates(fromId: $fromId) {
      eventType
      deal {
        id
        amount
        borrower
        status
      }
    }
  }
`

export const TradeUpdatesSubscription = `
  subscription TradeUpdates($fromId: String) {
    tradeUpdates(fromId: $fromId) {
      eventType
      trade {
        id
        dealId
        amount
        price
        side
        status
        createdAt
        updatedAt
        amountTradedSoFar
        totalDealAmount
        tradeIndex
        totalTradesCount
      }
    }
  }
`


