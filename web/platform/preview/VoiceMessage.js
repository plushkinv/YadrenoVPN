import { el, elementRef, localState, afterUpdate } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { Pause, Play, Trash2 } from '../../sdk/icons.js';
export function voiceTime(seconds) {
  const value = Math.max(0, Math.floor(seconds));
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`;
}
export function VoiceWave({ peaks, progress = 0 }) {
  return el(
    'div',
    { className: 'admin-voice-wave', 'aria-hidden': 'true' },
    Array.from({ length: 40 }, (_, index) =>
      el('i', {
        key: index,
        className: index / 40 < progress ? 'played' : '',
        style: { height: `${3 + 25 * Math.sqrt(peaks[index] ?? 0)}px` },
      })
    )
  );
}
export function VoiceMessage({ clip, disabled, onRemove }) {
  const audio = elementRef(null);
  const [playing, setPlaying] = localState(false),
    [time, setTime] = localState(0),
    [error, setError] = localState('');
  afterUpdate(() => {
    const element = audio.current;
    const url = URL.createObjectURL(clip.file);
    element.src = url;
    setPlaying(false);
    setTime(0);
    setError('');
    return () => {
      element.pause();
      element.removeAttribute('src');
      element.load();
      URL.revokeObjectURL(url);
    };
  }, [clip]);
  afterUpdate(() => {
    if (disabled) audio.current?.pause();
  }, [disabled]);
  afterUpdate(() => {
    const hide = () => {
      if (document.visibilityState === 'hidden') audio.current?.pause();
    };
    document.addEventListener('visibilitychange', hide);
    return () => document.removeEventListener('visibilitychange', hide);
  }, []);
  function fail() {
    audio.current?.pause();
    setPlaying(false);
    setError(_tr('VoiceMessage.1'));
  }
  async function toggle() {
    const element = audio.current;
    if (!element) return;
    if (!element.paused) {
      element.pause();
      return;
    }
    setError('');
    try {
      if (element.error) element.load();
      await element.play();
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === 'AbortError') return;
      fail();
    }
  }
  return el(
    'div',
    { className: 'admin-voice-preview' },
    el('audio', {
      ref: audio,
      preload: 'metadata',
      onPlay: () => setPlaying(true),
      onPause: () => setPlaying(false),
      onEnded: () => {
        setPlaying(false);
        setTime(0);
      },
      onTimeUpdate: () => setTime(audio.current?.currentTime ?? 0),
      onError: fail,
    }),
    el(
      'div',
      { className: 'admin-editor-voice', 'aria-label': _tr('VoiceMessage.2') },
      el(
        'button',
        {
          type: 'button',
          className: 'button button--quiet admin-icon',
          disabled: disabled,
          onClick: () => void toggle(),
          'aria-label': playing ? _tr('VoiceMessage.3') : _tr('VoiceMessage.4'),
          'aria-pressed': playing,
        },
        playing ? el(Pause, { 'aria-hidden': 'true' }) : el(Play, { 'aria-hidden': 'true' })
      ),
      el(VoiceWave, { peaks: clip.peaks, progress: time / clip.duration }),
      el(
        'span',
        {
          className: 'admin-voice-time',
          'aria-label': _tr('VoiceMessage.5', { p0: voiceTime(clip.duration) }),
        },
        voiceTime(playing ? time : clip.duration)
      ),
      el(
        'button',
        {
          type: 'button',
          className: 'button button--quiet admin-icon',
          'aria-label': _tr('AdminEditor.27'),
          disabled: disabled,
          onClick: onRemove,
        },
        el(Trash2, { 'aria-hidden': 'true' })
      )
    ),
    error && el('p', { className: 'admin-editor-input-error', role: 'alert' }, error)
  );
}
