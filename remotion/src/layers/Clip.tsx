import React from 'react';
import {Video} from '@remotion/media';
import {Sequence, staticFile} from 'remotion';
import {EditCanvas, EditLayer} from '../types';

export const Clip: React.FC<{layer: EditLayer; canvas: EditCanvas}> = ({layer}) => {
  return (
    <Sequence from={layer.start ?? 0} durationInFrames={layer.duration}>
      <Video
        src={staticFile(layer.src ?? '')}
        objectFit="cover"
        muted
        style={{width: '100%', height: '100%', opacity: layer.opacity ?? 1}}
      />
    </Sequence>
  );
};
