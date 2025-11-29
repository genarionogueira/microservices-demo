import React from 'react';
import { BaseEdge, EdgeProps, getSmoothStepPath } from '@xyflow/react';

export function AnimatedEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
}: EdgeProps) {
  const [edgePath] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const edgeData = data as { animationSpeed?: number; animationColor?: string } | undefined;
  const animationSpeed = edgeData?.animationSpeed || 2;
  const animationColor = edgeData?.animationColor || '#10b981'; // emerald-500

  return (
    <>
      <BaseEdge id={id} path={edgePath} />
      <circle r="6" fill={animationColor}>
        <animateMotion 
          dur={`${animationSpeed}s`} 
          repeatCount="indefinite" 
          path={edgePath} 
        />
      </circle>
    </>
  );
}

