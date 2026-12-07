'use client';

import { useEffect, useRef, type RefObject } from 'react';
import { VoiceOrb, type OrbLevels } from './voice-orb';

type RecordingElement = HTMLAudioElement & {
  captureStream?: () => MediaStream;
  mozCaptureStream?: () => MediaStream;
};

// Listen to a copy of the media track. An unavailable analyser must never
// interrupt the element's own audio output.
function meterRecording(element: RecordingElement, levels: OrbLevels) {
  const capture = element.captureStream ?? element.mozCaptureStream;
  if (!capture || typeof AudioContext === 'undefined') return;
  let stream: MediaStream;
  try {
    stream = capture.call(element);
  } catch {
    return;
  }

  let context: AudioContext | undefined;
  let frame = 0;
  function connect() {
    if (context || !stream.getAudioTracks().length) return;
    try {
      context = new AudioContext();
      const analyser = context.createAnalyser();
      analyser.fftSize = 512;
      context.createMediaStreamSource(stream).connect(analyser);
      void context.resume().catch(() => {});
      const samples = new Uint8Array(analyser.fftSize);
      function measure() {
        analyser.getByteTimeDomainData(samples);
        let energy = 0;
        for (const byte of samples) {
          const value = (byte - 128) / 128;
          energy += value * value;
        }
        levels.current.agent = Math.min(1, Math.sqrt(energy / samples.length) * 1.6);
        frame = requestAnimationFrame(measure);
      }
      frame = requestAnimationFrame(measure);
    } catch {
      if (context) void context.close().catch(() => {});
      context = undefined;
    }
  }

  // A buffered recording may acquire its first audio track after play().
  stream.addEventListener('addtrack', connect);
  connect();
  return () => {
    stream.removeEventListener('addtrack', connect);
    cancelAnimationFrame(frame);
    levels.current.agent = 0;
    if (context) void context.close().catch(() => {});
    stream.getTracks().forEach(track => track.stop());
  };
}

export function SampleOrb({ audio, playing, paused }: {
  audio: RefObject<HTMLAudioElement | null>;
  playing: boolean;
  paused: boolean;
}) {
  const levels = useRef({ user: 0, agent: 0 });
  useEffect(() => {
    const element = audio.current;
    if (!element || !playing) return;
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    let stop: ReturnType<typeof meterRecording>;
    const update = () => {
      stop?.();
      stop = preference.matches ? undefined : meterRecording(element, levels);
    };
    update();
    preference.addEventListener('change', update);
    return () => {
      preference.removeEventListener('change', update);
      stop?.();
    };
  }, [audio, playing]);

  return (
    <VoiceOrb
      state={playing ? 'connected' : 'idle'}
      levelsRef={levels}
      size={144}
      className={paused ? 'vn-orb--sample-paused' : ''}
    />
  );
}
