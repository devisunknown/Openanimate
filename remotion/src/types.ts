export type EditAnimation =
  | 'none'
  | 'fade'
  | 'fade_up'
  | 'slide_left'
  | 'slide_right'
  | 'zoom_in'
  | 'ken_burns'
  | 'zoom_out';

export type EditLayerType = 'clip' | 'image' | 'text' | 'audio' | 'shape';

export type EditTextStyle = 'plain' | 'subtitle' | 'title';

export type EditLayer = {
  type: EditLayerType;
  start?: number | null;
  duration: number;
  src?: string | null;
  text?: string | null;
  x?: number | null;
  y?: number | null;
  width?: number | null;
  height?: number | null;
  size?: number | null;
  color?: string | null;
  style?: EditTextStyle | null;
  volume?: number | null;
  fade_in_frames?: number | null;
  fade_out_frames?: number | null;
  animation?: EditAnimation | null;
  animation_frames?: number | null;
  opacity?: number | null;
};

export type EditCanvas = {
  width: number;
  height: number;
  fps: number;
  duration_frames: number;
};

export type EditSpec = {
  version: number;
  canvas: EditCanvas;
  background?: string | null;
  layers: EditLayer[];
};

export type OpenAnimateProps = {
  edit: EditSpec;
};
