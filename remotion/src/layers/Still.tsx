import React from 'react';
import {Img, Sequence, staticFile, useCurrentFrame} from 'remotion';
import {EditCanvas, EditLayer} from '../types';
import {layerStyleMotion} from './helpers';

const StillInner: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer, canvas}) => {
  const frame = useCurrentFrame();
  const {opacity, transform} = layerStyleMotion(frame, layer);
  const x = layer.x ?? canvas.width / 2;
  const y = layer.y ?? canvas.height / 2;
  return (
    <Img
      src={staticFile(layer.src ?? '')}
      style={{
        position: 'absolute',
        left: x,
        top: y,
        width: layer.width ? `${layer.width}px` : undefined,
        maxWidth: layer.width ? undefined : canvas.width,
        opacity,
        transform,
      }}
    />
  );
};

export const Still: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer, canvas}) => {
  return (
    <Sequence from={layer.start ?? 0} durationInFrames={layer.duration}>
      <StillInner layer={layer} canvas={canvas} />
    </Sequence>
  );
};
