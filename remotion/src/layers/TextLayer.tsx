import React from 'react';
import {Sequence, useCurrentFrame} from 'remotion';
import {EditCanvas, EditLayer} from '../types';
import {layerStyleMotion} from './helpers';

const TextInner: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer, canvas}) => {
  const frame = useCurrentFrame();
  const {opacity, transform} = layerStyleMotion(frame, layer);
  const style = layer.style ?? 'plain';
  const isSubtitle = style === 'subtitle';
  const isTitle = style === 'title';
  const fontSize =
    layer.size ??
    (isSubtitle
      ? Math.max(28, Math.round(canvas.width * 0.05))
      : isTitle
        ? Math.round(canvas.width * 0.11)
        : Math.round(canvas.width * 0.06));
  const x = layer.x ?? canvas.width / 2;
  const y =
    layer.y ??
    (isSubtitle ? canvas.height * 0.86 : isTitle ? canvas.height * 0.4 : canvas.height / 2);
  const boxWidth = layer.width ?? Math.round(canvas.width * (isSubtitle ? 0.84 : 0.86));
  const stroke = isSubtitle ? Math.max(3, Math.round(fontSize / 10)) : 0;

  const textStyle: React.CSSProperties = {
    position: 'absolute',
    left: x,
    top: y,
    width: boxWidth,
    transform,
    opacity,
    color: layer.color ?? '#ffffff',
    fontFamily: '"Arial", "Helvetica Neue", Helvetica, sans-serif',
    fontSize,
    fontWeight: isSubtitle || isTitle ? 700 : 400,
    lineHeight: 1.25,
    textAlign: 'center',
    whiteSpace: 'pre-wrap',
    overflowWrap: 'break-word',
  };
  if (stroke > 0) {
    textStyle.WebkitTextStroke = `${stroke}px #000000`;
    textStyle.paintOrder = 'stroke fill';
  }
  if (isTitle) {
    textStyle.textShadow = '0 6px 24px rgba(0, 0, 0, 0.6)';
  }

  return <div style={textStyle}>{layer.text ?? ''}</div>;
};

export const TextLayer: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer, canvas}) => {
  return (
    <Sequence from={layer.start ?? 0} durationInFrames={layer.duration}>
      <TextInner layer={layer} canvas={canvas} />
    </Sequence>
  );
};
