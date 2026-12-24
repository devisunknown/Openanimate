import React from 'react';
import {Video} from '@remotion/media';
import {Sequence, staticFile} from 'remotion';
import {EditLayer} from '../types';

export const Clip: React.FC<{layer: EditLayer}> = ({layer}) => {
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
