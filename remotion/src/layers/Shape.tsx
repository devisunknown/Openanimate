import React from 'react';
import {Sequence, useCurrentFrame} from 'remotion';
import {EditCanvas, EditLayer} from '../types';
import {layerStyleMotion} from './helpers';

const ShapeInner: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer, canvas}) => {
  const frame = useCurrentFrame();
  const {opacity, transform} = layerStyleMotion(frame, layer);
  const x = layer.x ?? canvas.width / 2;
  const y = layer.y ?? canvas.height / 2;
  return (
    <div
      style={{
        position: 'absolute',
        left: x,
        top: y,
        width: layer.width ?? 0,
        height: layer.height ?? 0,
        backgroundColor: layer.color ?? '#ffffff',
        opacity,
        transform,
      }}
    />
  );
};

export const Shape: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer, canvas}) => {
  return (
    <Sequence from={layer.start ?? 0} durationInFrames={layer.duration}>
      <ShapeInner layer={layer} canvas={canvas} />
    </Sequence>
  );
};
