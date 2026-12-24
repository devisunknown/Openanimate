import {Easing, interpolate} from 'remotion';
import {EditAnimation, EditLayer} from '../types';

export const clamp01 = (value: number): number => Math.max(0, Math.min(1, value));

export const enterProgress = (frame: number, layer: EditLayer): number => {
  const frames = Math.max(1, Math.min(layer.duration, layer.animation_frames ?? 15));
  return interpolate(frame, [0, frames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
};

export const layerStyleMotion = (
  frame: number,
  layer: EditLayer,
): {opacity: number; transform: string} => {
  const animation: EditAnimation = layer.animation ?? 'none';
  const baseOpacity = layer.opacity ?? 1;
  const progress = enterProgress(frame, layer);
  const parts: string[] = ['translate(-50%, -50%)'];
  let opacity = baseOpacity;
  const last = Math.max(1, layer.duration - 1);

  switch (animation) {
    case 'fade':
      opacity *= progress;
      break;
    case 'fade_up':
      opacity *= progress;
      parts.push(`translateY(${(1 - progress) * 40}px)`);
      break;
    case 'slide_left':
      opacity *= progress;
      parts.push(`translateX(${(1 - progress) * 120}px)`);
      break;
    case 'slide_right':
      opacity *= progress;
      parts.push(`translateX(${-(1 - progress) * 120}px)`);
      break;
    case 'zoom_in':
      opacity *= progress;
      parts.push(`scale(${0.85 + 0.15 * progress})`);
      break;
    case 'ken_burns':
      parts.push(
        `scale(${interpolate(frame, [0, last], [1, 1.08], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        })})`,
      );
      break;
    case 'zoom_out':
      parts.push(
        `scale(${interpolate(frame, [0, last], [1.08, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        })})`,
      );
      break;
    default:
      break;
  }

  return {opacity, transform: parts.join(' ')};
};

export const audioVolume = (frame: number, layer: EditLayer): number => {
  const base = layer.volume ?? 1;
  const fadeIn = layer.fade_in_frames ?? 0;
  const fadeOut = layer.fade_out_frames ?? 0;
  let volume = base;
  if (fadeIn > 0) {
    volume *= clamp01(frame / fadeIn);
  }
  if (fadeOut > 0) {
    volume *= clamp01((layer.duration - 1 - frame) / fadeOut);
  }
  return clamp01(volume);
};
