import { Node, Edge } from '@xyflow/react';

export interface Deal {
  id: string;
  amount: number;
  borrower: string;
  status: string;
}

export interface Trade {
  id: string;
  deal_id: string;
  amount: number;
  price: number;
  side: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface ServiceData extends Record<string, unknown> {
  name: string;
  status: 'running' | 'stopped' | 'error';
}

export interface AnimatedEdgeData extends Record<string, unknown> {
  animationSpeed?: number;
  animationColor?: string;
}

export type ServiceNode = Node<ServiceData>;
export type AnimatedEdge = Edge<AnimatedEdgeData>;

