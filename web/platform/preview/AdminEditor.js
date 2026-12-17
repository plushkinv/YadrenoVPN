import { el, localState, elementRef, afterPaint, afterUpdate, Group } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import {
  ArrowUp,
  Check,
  ChevronDown,
  ChevronUp,
  Download,
  Expand,
  LogOut,
  Mic,
  MoreHorizontal,
  Paperclip,
  Plus,
  RefreshCw,
  Square,
  Trash2,
  X,
} from '../../sdk/icons.js';
import { Button } from '../components/Ui.js';
import { useApp } from '../../sdk/runtime/context.js';
import { VoiceMessage, VoiceWave, voiceTime } from './VoiceMessage.js';
import { EditorConnection } from './EditorConnection.js';
export function EditorIcon({ label, children, className = '', ...props }) {
  return el(
    Button,
    { tone: 'quiet', className: 'admin-icon ' + className, 'aria-label': label, title: label, ...props },
    children
  );
}
function ImageDownload({ requestId, image }) {
  const { api } = useApp();
  const [busy, setBusy] = localState(false),
    [failed, setFailed] = localState(false);
  async function save() {
    setBusy(true);
    setFailed(false);
    try {
      if (!api.download) throw new Error('Binary download unavailable');
      const file = await api.download(
        '/admin/ui/editor/requests/' +
          encodeURIComponent(requestId) +
          '/files/' +
          encodeURIComponent(image.file_id)
      );
      const url = URL.createObjectURL(file);
      const link = document.createElement('a');
      link.href = url;
      link.download = image.filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  const label = _tr('AdminEditor.downloadImage', { p0: image.caption || image.filename });
  if (image.download_url)
    return el(
      'a',
      { href: image.download_url, download: image.filename },
      el(Download, { 'aria-hidden': 'true' }),
      label
    );
  return el(
    'div',
    null,
    el(
      Button,
      { tone: 'secondary', disabled: busy, onClick: () => void save() },
      el(Download, { 'aria-hidden': 'true' }),
      label
    ),
    failed && el('p', { role: 'alert' }, _tr('AdminEditor.imageUnavailable'))
  );
}
function ActivityDots() {
  return el(
    'span',
    { className: 'admin-editor-dots', 'aria-hidden': 'true' },
    el('span', null),
    el('span', null),
    el('span', null)
  );
}
export function AdminEditor({
  editor,
  expanded,
  onActivate,
  onAttach,
  tools,
  pageTitle = _tr('AdminEditor.1'),
  preview = true,
  onCollapse,
  onExit,
  onTogglePreview,
  viewNotice,
  onOpenPublished,
  loadingPublished,
  recoveryError,
}) {
  const input = elementRef(null),
    menu = elementRef(null),
    menuButton = elementRef(null);
  const header = elementRef(null);
  const [large, setLarge] = localState(false),
    [menuOpen, setMenuOpen] = localState(false);
  const focusPending = elementRef(expanded);
  const voice = editor.voice,
    recording = voice.phase === 'recording',
    requesting = voice.phase === 'requesting';
  const activity =
    editor.submission === 'sending'
      ? _tr('AdminEditor.2')
      : editor.active && !editor.latest?.final
        ? editor.latest?.progress?.content || _tr('AdminEditor.3')
        : editor.submission === 'accepted' && !editor.latest?.final
          ? _tr('AdminEditor.3')
          : null;
  afterPaint(() => {
    const element = header.current;
    const measure = () => {
      const height = `${element.getBoundingClientRect().height}px`;
      element.parentElement?.style.setProperty('--admin-editor-header-height', height);
      element.closest('.admin-preview-dialog')?.style.setProperty('--admin-editor-header-height', height);
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);
  afterPaint(() => {
    focusPending.current = expanded;
    if (!expanded) setMenuOpen(false);
  }, [expanded]);
  afterPaint(() => {
    if (expanded && editor.ready && focusPending.current) {
      input.current?.focus({ preventScroll: true });
      focusPending.current = false;
    }
  }, [expanded, editor.ready]);
  afterPaint(() => {
    if (input.current) input.current.style.height = '';
  }, [large]);
  afterUpdate(() => {
    if (!menuOpen) return;
    menu.current?.querySelector('button:not(:disabled)')?.focus();
    const outside = (event) => {
      if (!menu.current?.contains(event.target) && !menuButton.current?.contains(event.target))
        setMenuOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [menuOpen]);
  const closeMenu = () => {
    setMenuOpen(false);
    menuButton.current?.focus();
  };
  const status =
    preview &&
    editor.displayedCandidate &&
    el(
      'span',
      { className: 'admin-editor-candidate' },
      el('span', { 'aria-hidden': 'true' }, '\u00B7'),
      editor.displayedCandidate.published
        ? el(
            'span',
            { className: 'admin-editor-applied' },
            el(Check, { 'aria-hidden': 'true' }),
            _tr('AdminEditor.4')
          )
        : el('span', { className: 'admin-editor-draft' }, _tr('AdminEditor.5'))
    );
  return el(
    'section',
    {
      className: 'admin-editor' + (expanded ? ' admin-editor--expanded' : ''),
      'aria-label': _tr('AdminEditor.6'),
    },
    el(
      'header',
      { ref: header, className: 'admin-editor-header' },
      el(
        'div',
        { className: 'admin-editor-heading' },
        expanded
          ? el(
              'strong',
              { className: 'admin-editor-page', title: _tr('AdminEditor.7', { p0: pageTitle }) },
              _tr('AdminEditor.8'),
              pageTitle
            )
          : el(
              'button',
              {
                type: 'button',
                className: 'admin-editor-open admin-editor-page',
                onClick: onActivate,
                'aria-label': _tr('AdminEditor.9'),
                title: _tr('AdminEditor.7', { p0: pageTitle }),
              },
              _tr('AdminEditor.8'),
              pageTitle
            ),
        el(
          'div',
          { className: 'admin-editor-version' },
          el(
            'button',
            {
              type: 'button',
              className: 'admin-preview-toggle',
              role: 'switch',
              'aria-checked': preview,
              'aria-label': _tr('AdminEditor.10'),
              disabled: loadingPublished,
              onClick: onTogglePreview,
            },
            _tr('AdminEditor.10'),
            el('span', { className: 'admin-preview-switch', 'aria-hidden': 'true' }, el('span', null))
          ),
          status
        )
      ),
      editor.connectionLost && el(EditorConnection, null),
      tools,
      el(
        EditorIcon,
        {
          label: expanded ? _tr('AdminEditor.11') : _tr('AdminEditor.12'),
          onClick: expanded ? onCollapse : onActivate,
        },
        expanded ? el(ChevronDown, { 'aria-hidden': 'true' }) : el(ChevronUp, { 'aria-hidden': 'true' })
      )
    ),
    expanded &&
      el(
        Group,
        null,
        el(
          'div',
          { className: 'admin-editor-content' },
          el(
            'div',
            { className: 'admin-editor-answer', 'aria-live': 'polite' },
            activity &&
              el(
                'p',
                { className: 'admin-editor-activity' },
                el(ActivityDots, null),
                el('span', null, activity)
              ),
            editor.latest?.final
              ? editor.latest.final.content_html !== undefined
                ? el('div', { className: 'rich-content', trustedHtml: editor.latest.final.content_html })
                : el('p', null, editor.latest.final.content)
              : !activity && editor.latest?.progress
                ? el('p', null, editor.latest.progress.content)
                : null,
            editor.latest?.final?.attachments?.map((image) =>
              el(ImageDownload, {
                key: editor.latest.request_id + '/' + (image.result_id || image.file_id),
                requestId: editor.latest.request_id,
                image: image,
              })
            ),
            Boolean(editor.latest?.final?.invalid_attachments) &&
              el('p', { role: 'status' }, _tr('AdminEditor.imageUnavailable')),
            editor.active &&
              el(
                'div',
                { className: 'admin-editor-task' },
                el(
                  'div',
                  { className: 'admin-editor-actions' },
                  el(
                    Button,
                    {
                      tone: 'secondary',
                      disabled: !editor.ready || editor.busy || recording || requesting,
                      onClick: () => void editor.control('cancel'),
                    },
                    el(Square, { 'aria-hidden': 'true' }),
                    editor.latest?.cancel_button_text ??
                      editor.latest?.progress?.cancel_button_text ??
                      _tr('AdminEditor.13')
                  ),
                  editor.latest?.resume_allowed &&
                    !editor.latest.final &&
                    !editor.state?.local_polling &&
                    el(
                      Button,
                      {
                        tone: 'secondary',
                        disabled: !editor.ready || editor.busy,
                        onClick: () => void editor.control('resume'),
                      },
                      _tr('AdminEditor.14')
                    )
                )
              ),
            editor.notice && el('p', { role: 'status' }, editor.notice),
            viewNotice && el('p', { role: 'status' }, viewNotice)
          ),
          editor.canApply &&
            el(
              'div',
              { className: 'admin-editor-apply' },
              el(Button, { onClick: () => void editor.apply() }, _tr('AdminEditor.15'))
            ),
          (editor.actionError || editor.uncertain) &&
            el(
              'div',
              { className: 'admin-editor-error', role: 'alert' },
              editor.actionError && el('p', null, editor.actionError),
              editor.uncertain && el('p', { role: 'status' }, _tr('AdminEditor.16')),
              el(
                'div',
                { className: 'admin-editor-actions' },
                editor.uncertain &&
                  el(
                    Button,
                    {
                      tone: 'secondary',
                      disabled: editor.busy || editor.refreshing,
                      onClick: () => void editor.refresh(),
                    },
                    _tr('AdminEditor.17')
                  ),
                editor.canRepeat &&
                  el(
                    Button,
                    { tone: 'secondary', onClick: () => void editor.repeat() },
                    editor.uncertain ? _tr('AdminEditor.18') : _tr('ApplicationBoundary.3')
                  )
              )
            ),
          editor.stateError &&
            el(
              'div',
              { className: 'admin-editor-error', role: 'alert' },
              el('p', null, editor.stateError),
              el(
                Button,
                {
                  tone: 'secondary',
                  disabled: editor.busy || editor.refreshing,
                  onClick: () => void editor.refresh(),
                },
                _tr('AdminEditor.19')
              )
            ),
          (editor.candidateError || recoveryError) &&
            el(
              'div',
              { className: 'admin-editor-error', role: 'alert' },
              el('p', null, recoveryError || editor.candidateError),
              el(
                'div',
                { className: 'admin-editor-actions' },
                !recoveryError &&
                  el(
                    Button,
                    {
                      tone: 'secondary',
                      disabled: editor.busy || editor.refreshing || loadingPublished,
                      onClick: () => void editor.refresh(),
                    },
                    _tr('AdminEditor.20')
                  ),
                onOpenPublished &&
                  el(
                    Button,
                    {
                      tone: 'secondary',
                      disabled: editor.busy || editor.refreshing || loadingPublished,
                      onClick: onOpenPublished,
                    },
                    _tr('AdminEditor.21')
                  )
              )
            )
        ),
        el(
          'form',
          {
            className: 'admin-editor-compose',
            onSubmit: (event) => {
              event.preventDefault();
              void editor.submit();
            },
          },
          editor.files.length > 0 &&
            el(
              'ul',
              { className: 'admin-editor-files', 'aria-label': _tr('AdminEditor.22') },
              editor.files.map((file, index) =>
                el(
                  'li',
                  { key: index },
                  el(
                    'span',
                    null,
                    file.name,
                    ' \u00B7 ',
                    Math.max(1, Math.ceil(file.size / 1024)),
                    ' ',
                    _tr('AdminEditor.23')
                  ),
                  el(
                    EditorIcon,
                    {
                      label: _tr('AdminEditor.24', { p0: file.name }),
                      disabled: editor.busy || recording || requesting,
                      onClick: () => editor.removeFile(index),
                    },
                    el(X, { 'aria-hidden': 'true' })
                  )
                )
              )
            ),
          voice.clip &&
            !recording &&
            el(VoiceMessage, { clip: voice.clip, disabled: editor.busy, onRemove: voice.clear }),
          recording
            ? el(
                'div',
                { className: 'admin-voice-recording' },
                el(
                  'div',
                  { className: 'admin-editor-voice' },
                  el('span', { className: 'admin-record-dot', 'aria-hidden': 'true' }),
                  el('span', { className: 'admin-voice-time' }, voiceTime(voice.progress.duration)),
                  el(VoiceWave, { peaks: voice.progress.peaks }),
                  el(
                    Button,
                    { tone: 'quiet', 'aria-label': _tr('AdminEditor.25'), onClick: () => voice.finish() },
                    el(Square, { 'aria-hidden': 'true' }),
                    _tr('AdminEditor.26')
                  ),
                  el(
                    EditorIcon,
                    { label: _tr('AdminEditor.27'), onClick: () => voice.finish(false) },
                    el(Trash2, { 'aria-hidden': 'true' })
                  )
                ),
                el('p', { className: 'admin-voice-caption', role: 'status' }, _tr('AdminEditor.28'))
              )
            : el(
                Group,
                null,
                requesting &&
                  el(
                    'div',
                    { className: 'admin-voice-request' },
                    el('span', { role: 'status' }, _tr('AdminEditor.29')),
                    el(Button, { tone: 'quiet', onClick: () => voice.finish(false) }, _tr('app.cancel'))
                  ),
                el(
                  'div',
                  { className: 'admin-editor-input-well' },
                  el('textarea', {
                    ref: input,
                    'aria-label': _tr('AdminEditor.30'),
                    placeholder: _tr('AdminEditor.31'),
                    value: editor.message,
                    maxLength: 8192,
                    rows: large ? 5 : 2,
                    onInput: (event) => editor.setMessage(event.target.value),
                    onPaste: (event) => {
                      const files = Array.from(event.clipboardData.files);
                      if (!files.length)
                        for (const item of Array.from(event.clipboardData.items)) {
                          if (item.kind === 'file') {
                            const file = item.getAsFile();
                            if (file) files.push(file);
                          }
                        }
                      if (!files.length) return;
                      event.preventDefault();
                      editor.selectFiles(files);
                    },
                    disabled: !editor.ready || editor.busy || editor.active,
                  }),
                  el(
                    'div',
                    { className: 'admin-editor-tools' },
                    el(
                      EditorIcon,
                      { label: _tr('AdminEditor.32'), disabled: !editor.canAttach, onClick: onAttach },
                      el(Paperclip, { 'aria-hidden': 'true' })
                    ),
                    el(
                      EditorIcon,
                      {
                        label: _tr('AdminEditor.33'),
                        disabled: !editor.canRecord,
                        onClick: editor.microphone,
                      },
                      el(Mic, { 'aria-hidden': 'true' })
                    ),
                    el(
                      'button',
                      {
                        ref: menuButton,
                        type: 'button',
                        className: 'button button--quiet admin-icon',
                        'aria-label': _tr('AdminEditor.34'),
                        'aria-expanded': menuOpen,
                        onClick: () => setMenuOpen((value) => !value),
                      },
                      el(MoreHorizontal, { 'aria-hidden': 'true' })
                    ),
                    el('span', { className: 'admin-editor-spacer' }),
                    activity && el(ActivityDots, null),
                    el(
                      Button,
                      {
                        type: 'submit',
                        'aria-label': _tr('AdminEditor.35'),
                        title: _tr('AdminEditor.35'),
                        className: 'admin-icon admin-editor-send',
                        disabled: !editor.canSubmit,
                      },
                      el(ArrowUp, { 'aria-hidden': 'true' })
                    )
                  )
                )
              ),
          voice.notice && el('p', { className: 'admin-voice-caption', role: 'status' }, voice.notice),
          voice.error &&
            el(
              'div',
              { className: 'admin-editor-input-error', role: 'alert' },
              el('p', null, voice.error),
              el(
                'div',
                { className: 'admin-editor-actions' },
                el(
                  Button,
                  { tone: 'quiet', disabled: !editor.canRecord, onClick: editor.microphone },
                  _tr('AdminEditor.36')
                ),
                el(
                  Button,
                  {
                    tone: 'quiet',
                    onClick: () => {
                      voice.dismissError();
                      input.current?.focus();
                    },
                  },
                  _tr('AdminEditor.37')
                )
              )
            ),
          editor.inputError &&
            el('p', { className: 'admin-editor-input-error', role: 'alert' }, editor.inputError)
        ),
        menuOpen &&
          el(
            'div',
            {
              ref: menu,
              className: 'admin-editor-menu',
              'aria-label': _tr('AdminEditor.34'),
              onKeyDown: (event) => {
                if (event.key === 'Escape') {
                  event.preventDefault();
                  event.stopPropagation();
                  closeMenu();
                }
              },
            },
            el(
              Button,
              {
                tone: 'quiet',
                disabled: editor.busy || editor.refreshing,
                onClick: () => {
                  closeMenu();
                  void editor.refresh();
                },
              },
              el(RefreshCw, { 'aria-hidden': 'true' }),
              _tr('AdminEditor.19')
            ),
            el(
              Button,
              {
                tone: 'quiet',
                disabled:
                  !editor.ready ||
                  editor.busy ||
                  editor.active ||
                  editor.uncertain ||
                  recording ||
                  requesting,
                onClick: () => {
                  closeMenu();
                  void editor.control('new-chat');
                },
              },
              el(Plus, { 'aria-hidden': 'true' }),
              _tr('AdminEditor.38')
            ),
            el(
              Button,
              {
                tone: 'quiet',
                onClick: () => {
                  closeMenu();
                  setLarge((value) => !value);
                  input.current?.focus();
                },
              },
              el(Expand, { 'aria-hidden': 'true' }),
              large ? _tr('AdminEditor.39') : _tr('AdminEditor.40')
            ),
            onExit &&
              el(
                Button,
                {
                  tone: 'quiet',
                  onClick: () => {
                    closeMenu();
                    onExit();
                  },
                },
                el(LogOut, { 'aria-hidden': 'true' }),
                _tr('AdminEditor.41')
              )
          )
      )
  );
}
