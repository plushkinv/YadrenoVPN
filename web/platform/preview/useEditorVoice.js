import { localState, elementRef, afterUpdate } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { microphoneError, recordVoice } from './voice.js';
const emptyProgress = { duration: 0, peaks: [] };
export function useEditorVoice(visible) {
  const [clip, setClip] = localState();
  const [phase, setPhase] = localState('idle');
  const [progress, setProgress] = localState(emptyProgress);
  const [error, setError] = localState(''),
    [notice, setNotice] = localState('');
  const recorder = elementRef(undefined);
  const request = elementRef(undefined);
  const mounted = elementRef(true),
    visibleRef = elementRef(visible);
  visibleRef.current = visible;
  function finish(keep = true, message = '') {
    const active = recorder.current;
    recorder.current = undefined;
    const value = active?.finish(keep);
    request.current?.abort();
    request.current = undefined;
    setPhase('idle');
    setProgress(emptyProgress);
    if (active) {
      setClip(value);
      setError(keep && !value ? _tr('useEditorVoice.1') : '');
      setNotice(value ? message : '');
    }
  }
  async function start() {
    if (request.current) return;
    const pending = new AbortController();
    request.current = pending;
    setPhase('requesting');
    setError('');
    setNotice('');
    try {
      const value = await recordVoice({
        signal: pending.signal,
        onProgress: (value) => {
          if (mounted.current && !pending.signal.aborted) setProgress(value);
        },
        onLimit: () => finish(true, _tr('useEditorVoice.2')),
        onInterrupted: () => finish(true, _tr('useEditorVoice.3')),
      });
      if (
        !mounted.current ||
        pending.signal.aborted ||
        !visibleRef.current ||
        document.visibilityState === 'hidden'
      ) {
        value.finish(false);
        return;
      }
      recorder.current = value;
      setClip(undefined);
      setProgress(emptyProgress);
      setPhase('recording');
    } catch (reason) {
      if (mounted.current && !pending.signal.aborted) setError(microphoneError(reason));
    } finally {
      if (mounted.current && request.current === pending && !recorder.current) {
        pending.abort();
        request.current = undefined;
        setPhase('idle');
      }
    }
  }
  afterUpdate(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      recorder.current?.finish(false);
      recorder.current = undefined;
      request.current?.abort();
      request.current = undefined;
    };
  }, []);
  afterUpdate(() => {
    if (!visible) finish();
  }, [visible]);
  afterUpdate(() => {
    const hide = () => {
      if (document.visibilityState === 'hidden') finish();
    };
    document.addEventListener('visibilitychange', hide);
    return () => document.removeEventListener('visibilitychange', hide);
  }, []);
  return {
    clip,
    phase,
    progress,
    error,
    notice,
    start,
    finish,
    clear: () => {
      setClip(undefined);
      setError('');
      setNotice('');
    },
    dismissError: () => setError(''),
  };
}
