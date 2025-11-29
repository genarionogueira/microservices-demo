export const DealUpdatesSubscription = `
  subscription DealUpdates {
    dealUpdates {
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

