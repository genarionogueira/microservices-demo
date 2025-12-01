import React, { useState, useMemo } from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { Card, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useFlowStore } from '@/store/useFlowStore';

const currencyFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
});

const getStatusBadgeVariant = (status: string): 'default' | 'secondary' | 'outline' => {
  switch (status.toLowerCase()) {
    case 'pending':
      return 'secondary';
    case 'approved':
      return 'default';
    case 'funded':
      return 'outline';
    default:
      return 'secondary';
  }
};

export function ServiceNode({ data }: NodeProps): React.JSX.Element {
  const nodeData = data as { name: string; status: 'running' | 'stopped' | 'error' };
  const deals = useFlowStore(s => s.getDealsForService(nodeData.name));
  const trades = useFlowStore(s => s.trades);
  const getTradesForDeal = useFlowStore(s => s.getTradesForDeal);
  
  // Track which deals are expanded (for trading_svc)
  const [expandedDealIds, setExpandedDealIds] = useState<Set<string>>(new Set());
  
  // Calculate originated and executed counts
  const originatedCount = deals.length;
  
  const executedCount = useMemo(() => {
    return deals.filter(deal => {
      // Only count trades with status="filled"
      const filledTrades = trades.filter(t => 
        t.deal_id === deal.id && t.status === 'filled'
      );
      
      // Sum trade amounts
      const totalTradeAmount = filledTrades.reduce((sum, t) => sum + t.amount, 0);
      
      // Use epsilon comparison for floating-point precision
      // Consider executed if trade total is within $0.01 of deal amount
      return Math.abs(totalTradeAmount - deal.amount) < 0.01;
    }).length;
  }, [deals, trades]);
  
  const allProcessed = originatedCount === executedCount && originatedCount > 0;
  
  const statusVariant = {
    running: 'default',
    stopped: 'secondary',
    error: 'destructive',
  } as const;

  const statusColor = {
    running: 'bg-emerald-500',
    stopped: 'bg-gray-500',
    error: 'bg-red-500',
  } as const;
  
  const toggleDealExpansion = (dealId: string) => {
    setExpandedDealIds(prev => {
      const newSet = new Set(prev);
      if (newSet.has(dealId)) {
        newSet.delete(dealId);
      } else {
        newSet.add(dealId);
      }
      return newSet;
    });
  };
  
  const isDealsService = nodeData.name === 'deals_svc';
  const isTradingService = nodeData.name === 'trading_svc';

  return (
    <div className="service-node">
      <Handle
        type="target"
        position={Position.Left}
        className="w-3 h-3 !bg-slate-500"
      />
      
      <Card className="min-w-[450px] shadow-lg border-2">
        <CardHeader className="p-4 pb-2">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <div className={`w-2 h-2 rounded-full ${statusColor[nodeData.status]} animate-pulse`} />
              <CardTitle className="text-base font-semibold">
                {nodeData.name}
              </CardTitle>
            </div>
            <Badge variant={statusVariant[nodeData.status]} className="text-xs">
              {nodeData.status}
            </Badge>
          </div>
        </CardHeader>
        
        <div className="px-4 pb-4">
          {/* Deal Processing Metrics */}
          <div className={`mb-3 p-2 rounded-md border text-sm font-medium text-center ${
            originatedCount === 0 
              ? 'bg-gray-50 text-gray-600' 
              : allProcessed 
                ? 'bg-green-50 text-green-700 border-green-200' 
                : 'bg-yellow-50 text-yellow-700 border-yellow-200'
          }`}>
            {originatedCount} Originated | {executedCount} Executed
          </div>
          
          {deals.length === 0 ? (
            <div className="text-center py-4 text-sm text-muted-foreground">
              No deals yet
            </div>
          ) : (
            <div className="noDrag max-h-[250px] overflow-y-auto border rounded-md">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[80px]">ID</TableHead>
                    <TableHead>Amount</TableHead>
                    <TableHead>Borrower</TableHead>
                    <TableHead className="w-[80px]">Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {[...deals].reverse().map((deal) => {
                    const trades = isTradingService ? getTradesForDeal(deal.id) : [];
                    const isExpanded = expandedDealIds.has(deal.id);
                    
                    return (
                      <React.Fragment key={deal.id}>
                        <TableRow 
                          className={isTradingService ? "cursor-pointer hover:bg-muted/50" : ""}
                          onClick={() => isTradingService && toggleDealExpansion(deal.id)}
                        >
                          <TableCell className="font-mono text-xs">
                            {isTradingService && (
                              <span className="mr-1">{isExpanded ? '▼' : '▶'}</span>
                            )}
                            {deal.id.substring(0, 8)}
                          </TableCell>
                          <TableCell className="font-semibold text-sm">
                            {currencyFormatter.format(deal.amount)}
                          </TableCell>
                          <TableCell className="text-sm">{deal.borrower}</TableCell>
                          <TableCell>
                            <Badge variant={getStatusBadgeVariant(deal.status)} className="text-xs">
                              {deal.status}
                            </Badge>
                          </TableCell>
                        </TableRow>
                        
                        {/* Expanded trades section for trading_svc */}
                        {isTradingService && isExpanded && (
                          <TableRow>
                            <TableCell colSpan={4} className="bg-muted/30 p-0">
                              {trades.length === 0 ? (
                                <div className="text-center py-2 text-xs text-muted-foreground">
                                  No trades yet
                                </div>
                              ) : (
                                <div className="px-4 py-2">
                                  <Table>
                                    <TableHeader>
                                      <TableRow>
                                        <TableHead className="h-8 text-xs">ID</TableHead>
                                        <TableHead className="h-8 text-xs">Amount</TableHead>
                                        <TableHead className="h-8 text-xs">Price</TableHead>
                                        <TableHead className="h-8 text-xs">Side</TableHead>
                                        <TableHead className="h-8 text-xs">Status</TableHead>
                                      </TableRow>
                                    </TableHeader>
                                    <TableBody>
                                      {trades.map((trade) => (
                                        <TableRow key={trade.id} className="h-8">
                                          <TableCell className="font-mono text-xs py-1">
                                            {trade.id.substring(0, 8)}
                                          </TableCell>
                                          <TableCell className="text-xs py-1">
                                            {currencyFormatter.format(trade.amount)}
                                          </TableCell>
                                          <TableCell className="text-xs py-1">
                                            {trade.price.toFixed(2)}
                                          </TableCell>
                                          <TableCell className="text-xs py-1">
                                            {trade.side}
                                          </TableCell>
                                          <TableCell className="text-xs py-1">
                                            <Badge variant="outline" className="text-xs">
                                              {trade.status}
                                            </Badge>
                                          </TableCell>
                                        </TableRow>
                                      ))}
                                    </TableBody>
                                  </Table>
                                </div>
                              )}
                            </TableCell>
                          </TableRow>
                        )}
                      </React.Fragment>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </div>
      </Card>

      <Handle
        type="source"
        position={Position.Right}
        className="w-3 h-3 !bg-slate-500"
      />
    </div>
  );
}

