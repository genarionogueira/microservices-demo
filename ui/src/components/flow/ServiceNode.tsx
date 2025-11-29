import React from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { Card, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';

export function ServiceNode({ data }: NodeProps): React.JSX.Element {
  const nodeData = data as { name: string; status: 'running' | 'stopped' | 'error' };
  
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

  return (
    <div className="service-node">
      <Handle
        type="target"
        position={Position.Left}
        className="w-3 h-3 !bg-slate-500"
      />
      
      <Card className="min-w-[200px] shadow-lg border-2 hover:shadow-xl transition-shadow">
        <CardHeader className="p-4">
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
      </Card>

      <Handle
        type="source"
        position={Position.Right}
        className="w-3 h-3 !bg-slate-500"
      />
    </div>
  );
}

