import React from 'react';
import {Audio} from '@remotion/media';
import {Sequence, staticFile, useCurrentFrame} from 'remotion';
import {EditCanvas, EditLayer} from '../types';
import {audioVolume} from './helpers';

const AudioInner: React.FC<{layer: EditLayer}> = ({layer}) => {
  const frame = useCurrentFrame();
  return (
    <Audio src={staticFile(layer.src ?? '')} volume={audioVolume(frame, layer)} />
  );
};

export const AudioLayer: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer}) => {
  return (
    <Sequence from={layer.start ?? 0} durationInFrames={layer.duration}>
      <AudioInner layer={layer} />
    </Sequence>
  );
};
