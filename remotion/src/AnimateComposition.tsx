import React from 'react';
import {AbsoluteFill} from 'remotion';
import {AudioLayer} from './layers/AudioLayer';
import {Clip} from './layers/Clip';
import {Shape} from './layers/Shape';
import {Still} from './layers/Still';
import {TextLayer} from './layers/TextLayer';
import {EditCanvas, EditLayer, OpenAnimateProps} from './types';

const renderLayer = (layer: EditLayer, canvas: EditCanvas, index: number) => {
  switch (layer.type) {
    case 'clip':
      return <Clip key={index} layer={layer} canvas={canvas} />;
    case 'image':
      return <Still key={index} layer={layer} canvas={canvas} />;
    case 'text':
      return <TextLayer key={index} layer={layer} canvas={canvas} />;
    case 'audio':
      return <AudioLayer key={index} layer={layer} canvas={canvas} />;
    case 'shape':
      return <Shape key={index} layer={layer} canvas={canvas} />;
    default:
      return null;
  }
};

export const AnimateComposition: React.FC<OpenAnimateProps> = ({edit}) => {
  return (
    <AbsoluteFill style={{backgroundColor: edit.background ?? '#000000'}}>
      {edit.layers.map((layer, index) => renderLayer(layer, edit.canvas, index))}
    </AbsoluteFill>
  );
};
