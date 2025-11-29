import { Node, Edge } from '@xyflow/react';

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

