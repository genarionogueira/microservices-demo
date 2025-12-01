'use client'

import { ReactNode } from 'react'
import { Provider } from 'urql'
import { urqlClient } from '@/lib/urql-client'

export function GraphQLProvider({ children }: { children: ReactNode }) {
  return <Provider value={urqlClient}>{children}</Provider>
}



