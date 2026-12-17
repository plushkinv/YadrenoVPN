import { localState, elementRef, afterUpdate } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { ApiError } from '../../sdk/api/client.js';
import {
  admissionUnknown,
  connectionError,
  editorError,
  missingCandidate,
  previewError,
} from './editorErrors.js';
import { useApp } from '../../sdk/runtime/context.js';
import { useEditorVoice } from './useEditorVoice.js';
import { maxVoiceBytes } from './voice.js';
const prefix = '/admin/ui/editor',
  maxFiles = 5;
export function useAdminEditor({
  viewed,
  onCandidate,
  onNewChat,
  recoverView,
  polling,
  visible,
  contextPending = false,
}) {
  const { api } = useApp();
  const [state, setState] = localState();
  const [message, setMessage] = localState(''),
    [files, setFiles] = localState([]);
  const voice = useEditorVoice(visible);
  const [busy, setBusy] = localState(false),
    [ready, setReady] = localState(false),
    [refreshing, setRefreshing] = localState(false);
  const [submission, setSubmission] = localState(null);
  const [actionError, setActionError] = localState(''),
    [stateError, setStateError] = localState('');
  const [failedControl, setFailedControl] = localState();
  const [inputError, setInputError] = localState(''),
    [candidateError, setCandidateError] = localState('');
  const [notice, setNotice] = localState('');
  const [uncertain, setUncertain] = localState(false),
    [checkedUncertain, setCheckedUncertain] = localState(false);
  const [candidate, setCandidate] = localState();
  const [displayedCandidate, setDisplayedCandidate] = localState();
  const [connectionLost, setConnectionLost] = localState(false);
  const alive = elementRef(true),
    operation = elementRef(false),
    generation = elementRef(0);
  const checking = elementRef(undefined);
  const candidateRequest = elementRef(undefined);
  const lastTurn = elementRef({ kind: 'message' });
  const candidateCallback = elementRef(onCandidate);
  candidateCallback.current = onCandidate;
  const newChatCallback = elementRef(onNewChat);
  newChatCallback.current = onNewChat;
  const recoverViewCallback = elementRef(recoverView);
  recoverViewCallback.current = recoverView;
  const latest = state?.latest;
  const active = Boolean(state?.local_polling || (latest && !latest.final));
  const capturing = voice.phase !== 'idle';
  const canAct = ready && !contextPending && !busy && !active && !capturing;
  const hasInput = Boolean(message.trim() || voice.clip || files.length);
  function receiveCandidate(value) {
    setCandidate(value);
    setDisplayedCandidate(value);
    setCandidateError('');
    candidateCallback.current(value);
  }
  function refreshState(forcePreview = false) {
    const started = generation.current;
    if (checking.current?.generation === started) return checking.current.promise;
    const current = () => alive.current && started === generation.current;
    setRefreshing(true);
    const promise = (async () => {
      try {
        const value = await api.request(prefix);
        if (!current()) return false;
        setState(value);
        setStateError('');
        if (value.latest?.final) {
          if (forcePreview || candidateRequest.current !== value.latest.request_id) {
            setReady(false);
            setCandidate(undefined);
            // A failed recheck must be retried even for the same completed turn.
            candidateRequest.current = undefined;
            try {
              const result = await api.request(prefix + '/preview', 'POST');
              if (!current()) return false;
              receiveCandidate(result);
            } catch (reason) {
              if (!current()) return false;
              if (connectionError(reason)) {
                setConnectionLost(true);
                setCandidateError('');
                return false;
              }
              setCandidateError(missingCandidate(reason) ? '' : previewError(reason));
              if (!(reason instanceof ApiError && [404, 409, 422].includes(reason.status))) return false;
            }
            candidateRequest.current = value.latest.request_id;
          }
          setNotice('');
        } else {
          setCandidate(undefined);
          setCandidateError('');
          candidateRequest.current = undefined;
        }
        if ((await recoverViewCallback.current?.()) === false || !current()) return false;
        setConnectionLost(false);
        setReady(true);
        return true;
      } catch (reason) {
        if (current()) {
          if (connectionError(reason)) {
            setConnectionLost(true);
            setStateError('');
          } else setStateError(editorError(reason, 'state'));
        }
      }
      return false;
    })().finally(() => {
      if (checking.current?.promise === promise) {
        checking.current = undefined;
        if (alive.current) setRefreshing(false);
      }
    });
    checking.current = { generation: started, promise };
    return promise;
  }
  async function refresh(deliberate = true) {
    // A deliberate status check also revalidates an unchanged candidate.
    const started = generation.current;
    const pending = checking.current;
    if (pending?.generation === generation.current) await pending.promise;
    if (!alive.current || started !== generation.current) return;
    if ((await refreshState(true)) && deliberate && alive.current && started === generation.current)
      setCheckedUncertain(true);
  }
  afterUpdate(() => {
    alive.current = true;
    generation.current++;
    candidateRequest.current = undefined;
    setReady(false);
    setActionError('');
    setStateError('');
    setCandidateError('');
    setCandidate(undefined);
    setDisplayedCandidate(undefined);
    setConnectionLost(false);
    setSubmission(null);
    void refreshState();
    return () => {
      alive.current = false;
      generation.current++;
    };
  }, [api]);
  afterUpdate(() => {
    if (!polling) return;
    setReady(false);
    void refresh(false);
  }, [polling, api]);
  afterUpdate(() => {
    if (!polling && !connectionLost) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refreshState();
    }, 4000);
    const show = () => {
      if (document.visibilityState === 'visible') void refresh(false);
    };
    document.addEventListener('visibilitychange', show);
    window.addEventListener('online', show);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', show);
      window.removeEventListener('online', show);
    };
  }, [polling, connectionLost, api]);
  async function perform(turn, repeat = false) {
    if (
      !canAct ||
      operation.current ||
      (uncertain && (!repeat || !checkedUncertain)) ||
      (turn.kind === 'message' && !hasInput)
    )
      return;
    operation.current = true;
    setBusy(true);
    setActionError('');
    setFailedControl(undefined);
    setInputError('');
    setNotice('');
    generation.current++;
    lastTurn.current = turn;
    let admitting = false;
    try {
      if (turn.kind === 'apply') {
        let checked;
        try {
          checked = await api.request(prefix + '/preview', 'POST');
        } catch (reason) {
          if (alive.current) {
            setCandidate(undefined);
            candidateRequest.current = undefined;
            if (connectionError(reason)) {
              setConnectionLost(true);
              setCandidateError('');
            } else setActionError(previewError(reason));
          }
          return;
        }
        if (!alive.current) return;
        receiveCandidate(checked);
        if (
          checked.candidate.build_id !== turn.candidate.candidate.build_id ||
          checked.task_id !== turn.candidate.task_id ||
          viewed.ui_version !== checked.candidate.build_id
        ) {
          lastTurn.current = { kind: 'apply', candidate: checked };
          setNotice(_tr('useAdminEditor.1'));
          return;
        }
        if (checked.published) {
          setUncertain(false);
          return;
        }
        const result = await api.request(prefix + '/apply', 'POST', {
          task_id: checked.task_id,
          build_id: checked.candidate.build_id,
        });
        if (alive.current)
          receiveCandidate({ ...checked, published: result.current_build_id === checked.candidate.build_id });
        return;
      }
      admitting = true;
      setSubmission('sending');
      if (voice.clip || files.length) {
        const body = new FormData();
        body.set('message', message);
        body.set('viewed', JSON.stringify(viewed));
        files.forEach((file) => body.append('files', file));
        if (voice.clip) body.set('voice', voice.clip.file);
        await api.request(prefix + '/uploads', 'POST', body);
      } else await api.request(prefix + '/turns', 'POST', { message, viewed });
      if (!alive.current) return;
      setSubmission('accepted');
      setMessage('');
      voice.clear();
      setFiles([]);
      setUncertain(false);
      setCheckedUncertain(false);
      setCandidate(undefined);
      setState(undefined);
      setReady(false);
      await refreshState();
    } catch (reason) {
      if (alive.current) {
        const unknown = admitting && admissionUnknown(reason);
        if (connectionError(reason)) {
          setConnectionLost(true);
          if (turn.kind === 'apply') {
            setCandidate(undefined);
            candidateRequest.current = undefined;
          }
        }
        setActionError(unknown ? '' : editorError(reason, turn.kind === 'apply' ? 'apply' : 'submit'));
        if (admitting) {
          setUncertain(unknown);
          setCheckedUncertain(false);
        }
      }
    } finally {
      operation.current = false;
      if (alive.current) {
        setBusy(false);
        setSubmission(null);
      }
    }
  }
  async function control(action) {
    if (!ready || operation.current || capturing || (action === 'new-chat' && (active || uncertain))) return;
    operation.current = true;
    setBusy(true);
    setActionError('');
    setFailedControl(undefined);
    setNotice('');
    generation.current++;
    try {
      await api.request(prefix + '/' + action, 'POST');
      if (!alive.current) return;
      if (action === 'new-chat') {
        candidateRequest.current = undefined;
        setCandidate(undefined);
      }
      await refreshState();
      if (action === 'new-chat' && alive.current) await newChatCallback.current?.();
    } catch (reason) {
      if (alive.current) {
        if (connectionError(reason)) setConnectionLost(true);
        setActionError(editorError(reason, action));
        setFailedControl(action);
      }
    } finally {
      operation.current = false;
      if (alive.current) setBusy(false);
    }
  }
  const canAttach = canAct && files.length + (voice.clip ? 1 : 0) < maxFiles;
  function selectFiles(selected) {
    if (!selected || !canAct) return;
    const added = Array.from(selected);
    if (!added.length) return;
    if (files.length + added.length + (voice.clip ? 1 : 0) > maxFiles) {
      setInputError(_tr('useAdminEditor.2'));
      return;
    }
    if (added.some((file) => file.size > maxVoiceBytes)) {
      setInputError(_tr('useAdminEditor.3'));
      return;
    }
    setFiles((current) => [...current, ...added]);
    setInputError('');
  }
  const canRecord = canAct && files.length < maxFiles;
  return {
    state,
    latest,
    active,
    message,
    setMessage,
    voice,
    files,
    busy,
    submission,
    ready: ready && !contextPending,
    refreshing,
    actionError,
    stateError,
    inputError,
    candidateError,
    notice,
    uncertain,
    candidate,
    displayedCandidate,
    connectionLost,
    reportConnectionFailure: () => {
      setConnectionLost(true);
    },
    canRepeat: failedControl
      ? ready && !busy && !capturing && (failedControl !== 'new-chat' || (!active && !uncertain))
      : canAct && (!uncertain || checkedUncertain) && (lastTurn.current.kind === 'apply' || hasInput),
    repeat: () => (failedControl ? control(failedControl) : perform(lastTurn.current, true)),
    submit: () => perform({ kind: 'message' }),
    apply: () => candidate && perform({ kind: 'apply', candidate }),
    canApply: canAct && !uncertain && Boolean(candidate && !candidate.published),
    control,
    refresh,
    microphone: () => {
      if (canRecord) void voice.start();
    },
    selectFiles,
    clearPreview: () => {
      setCandidate(undefined);
      setDisplayedCandidate(undefined);
      setCandidateError('');
    },
    removeFile: (index) => {
      setFiles((current) => current.filter((_, item) => item !== index));
      setInputError('');
    },
    canAttach,
    canRecord,
    canSubmit: canAct && !uncertain && hasInput,
  };
}
