import React from 'react';
import {Composition} from 'remotion';
import {AnimateComposition} from './AnimateComposition';
import {OpenAnimateProps} from './types';

const defaultEdit: OpenAnimateProps['edit'] = {
  version: 1,
  canvas: {width: 1080, height: 1920, fps: 30, duration_frames: 30},
  background: '#000000',
  layers: [],
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="OpenAnimate"
      component={AnimateComposition}
      width={defaultEdit.canvas.width}
      height={defaultEdit.canvas.height}
      fps={defaultEdit.canvas.fps}
      durationInFrames={defaultEdit.canvas.duration_frames}
      defaultProps={{edit: defaultEdit}}
      calculateMetadata={({props}) => ({
        durationInFrames: props.edit.canvas.duration_frames,
        width: props.edit.canvas.width,
        height: props.edit.canvas.height,
        fps: props.edit.canvas.fps,
      })}
    />
  );
};
