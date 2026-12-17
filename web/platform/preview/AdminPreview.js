import { localState, elementRef, afterUpdate, el, drawNow, afterPaint, Group } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { Check, ChevronDown, Settings } from '../../sdk/icons.js';
import { Button } from '../components/Ui.js';
import { Field } from '../components/Forms.js';
import { ApiError } from '../../sdk/api/client.js';
import { useApp } from '../../sdk/runtime/context.js';
import { customization } from '../../sdk/config.js';
const basePages = customization.pages;
import { appText as t, errorText } from '../i18n/app.js';
import { scenarios } from './contracts.js';
import { AdminEditor, EditorIcon } from './AdminEditor.js';
import { useAdminEditor } from './useAdminEditor.js';
import { connectionError } from './editorErrors.js';
function previewRoute(page, pages = basePages) {
  const parameter = pages.find((item) => item.id === page)?.preview_parameter;
  return page + (parameter ? '/' + parameter : '');
}
export function AdminPreview({ configuration: initial, onSettingsSaved }) {
  const { api, session, environment, settings } = useApp();
  const [configuration, setConfiguration] = localState(initial);
  const recheck = elementRef(() => {});
  const verified =
    (environment.kind === 'telegram' && session?.source === 'mini_app') || session?.source === 'offline';
  afterUpdate(() => {
    let active = true;
    const check = async () => {
      if (!verified) return;
      try {
        const value = await api.request('/admin/ui/preview');
        if (active) setConfiguration(value);
      } catch (error) {
        if (active && error instanceof ApiError && [401, 403].includes(error.status))
          setConfiguration(undefined);
      }
    };
    recheck.current = () => {
      void check();
    };
    const visible = () => {
      if (document.visibilityState === 'visible') void check();
    };
    const timer = window.setInterval(visible, settings.sync_interval_seconds * 1000);
    document.addEventListener('visibilitychange', visible);
    return () => {
      active = false;
      recheck.current = () => {};
      clearInterval(timer);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [api, session?.account_id, verified, settings.sync_interval_seconds]);
  if (!verified || !configuration) return null;
  return el(PreviewPanel, {
    key: session?.account_id,
    configuration: configuration,
    onSettingsSaved: onSettingsSaved,
    recheck: () => recheck.current(),
  });
}
function PreviewPanel({ configuration, onSettingsSaved, recheck }) {
  const { api, settings, route, theme, launch: query } = useApp();
  const migration = /^[a-f0-9]{32}$/.test(query?.migration) ? query.migration : null;
  const [review, setReview] = localState(Boolean(migration));
  const [panel, setPanel] = localState('cabinet');
  const [pending, setPending] = localState(false),
    [error, setError] = localState('');
  const [customDesign, setCustomDesign] = localState();
  const [candidate, setCandidate] = localState();
  const [viewNotice, setViewNotice] = localState('');
  const [viewError, setViewError] = localState('');
  const [viewConnectionLost, setViewConnectionLost] = localState(false);
  const publishedRead = elementRef(undefined);
  const [publishedPreview, setPublishedPreview] = localState();
  const [context, setContext] = localState({
    contract_version: 1,
    route: previewRoute(route),
    scenario: 'active',
    preset: settings.preset,
    theme,
    ui_version: customization.build_version,
    customization_version: customization.version,
  });
  const viewed = elementRef(context);
  const [visibleContext, setVisibleContext] = localState(context);
  const frame = elementRef(null),
    dialog = elementRef(null);
  const launch = elementRef(null),
    fileInput = elementRef(null);
  const closing = elementRef(false);
  const previewStarted = elementRef(false);
  const open = panel !== 'cabinet';
  function select(update) {
    viewed.current = { ...viewed.current, ...update };
    setContext(viewed.current);
    setVisibleContext(viewed.current);
  }
  function selectDemo(update) {
    recheck();
    select(update);
  }
  function showCandidate(value) {
    const exists = value.pages.some((page) => page.id === viewed.current.route.split('/')[0]);
    const nextRoute = exists
      ? viewed.current.route
      : previewRoute(
          value.pages.find((page) => page.id === 'home')?.id ?? value.pages[0]?.id ?? 'home',
          value.pages
        );
    select({
      route: nextRoute,
      ui_version: value.candidate.build_id,
      customization_version: value.candidate.customization_version,
    });
    setCandidate(value);
    setViewError('');
    setViewNotice(exists ? '' : _tr('AdminPreview.1'));
  }
  const editor = useAdminEditor({
    viewed: visibleContext,
    onCandidate: (value) => { if (!review) showCandidate(value); },
    onNewChat: async () => {
      await openPublished();
    },
    recoverView: () => (viewConnectionLost ? openPublished() : Promise.resolve(true)),
    polling: open && !review,
    visible: panel === 'editor',
    contextPending: pending || viewConnectionLost || Boolean(viewError),
  });
  afterUpdate(() => {
    if (!migration || !review) return;
    let active = true;
    api.request('/admin/ui/editor/preview?migration=' + migration, 'POST')
      .then(value => {
        if (!active || value.candidate.build_id !== migration) return;
        previewStarted.current = true;
        showCandidate(value);
        setPanel('preview');
      })
      .catch(reason => {
        if (active) {
          setReview(false);
          setViewError(errorText(reason));
          setPanel('editor');
        }
      });
    return () => { active = false; };
  }, [api, migration, review]);
  function activate(next) {
    if (closing.current) return;
    recheck();
    previewStarted.current = true;
    if (!open) select({ route: previewRoute(route), preset: settings.preset, theme });
    drawNow(() => setPanel(next));
  }
  function close() {
    if (pending) return;
    closing.current = true;
    if (review) {
      setReview(false);
      setCandidate(undefined);
      select({ ui_version: customization.build_version, customization_version: customization.version });
    }
    select({ preset: settings.preset });
    setPanel('cabinet');
    setError('');
    queueMicrotask(() => {
      launch.current?.querySelector('[role="switch"]')?.focus({ preventScroll: true });
      closing.current = false;
    });
  }
  afterPaint(() => {
    if (!open) {
      dialog.current?.close();
      return;
    }
    dialog.current?.showModal();
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const viewport = () => {
      dialog.current?.style.setProperty(
        '--admin-viewport-height',
        `${window.visualViewport?.height ?? window.innerHeight}px`
      );
      dialog.current?.style.setProperty('--admin-viewport-top', `${window.visualViewport?.offsetTop ?? 0}px`);
    };
    viewport();
    window.visualViewport?.addEventListener('resize', viewport);
    window.visualViewport?.addEventListener('scroll', viewport);
    return () => {
      document.body.style.overflow = previous;
      window.visualViewport?.removeEventListener('resize', viewport);
      window.visualViewport?.removeEventListener('scroll', viewport);
    };
  }, [open]);
  afterUpdate(() => {
    if (panel !== 'settings') return;
    let active = true;
    setPending(true);
    setError('');
    setCustomDesign(undefined);
    api
      .request('/ui/manifest')
      .then((value) => {
        if (active) setCustomDesign(value.manifest.customization_version !== 'base');
      })
      .catch((reason) => {
        if (active) setError(errorText(reason));
      })
      .finally(() => {
        if (active) setPending(false);
      });
    return () => {
      active = false;
    };
  }, [panel, api, candidate?.candidate.build_id, candidate?.published]);
  afterUpdate(() => {
    if (!open) return;
    const send = () =>
      frame.current?.contentWindow?.postMessage(
        { type: 'yadreno.preview', installation: configuration, context: viewed.current },
        '*'
      );
    const receive = (event) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== 'null') return;
      if (event.data?.type === 'yadreno.preview.ready') send();
      if (event.data?.type === 'yadreno.preview.interaction')
        setPanel((current) => (current === 'editor' ? 'preview' : current));
      if (
        event.data?.type === 'yadreno.preview.route' &&
        typeof event.data.route === 'string' &&
        /^[a-z][a-z0-9_.-]*(?:\/[a-zA-Z0-9_.:-]+)?$/.test(event.data.route)
      ) {
        // Readable integration context, never a privileged command channel.
        viewed.current = { ...viewed.current, route: event.data.route };
        setVisibleContext(viewed.current);
        window.dispatchEvent(new CustomEvent('yadreno:preview-context', { detail: viewed.current }));
      }
      if (
        event.data?.type === 'yadreno.preview.appearance' &&
        ['clear', 'signal', 'friendly'].includes(event.data.preset) &&
        ['light', 'dark'].includes(event.data.theme)
      ) {
        viewed.current = { ...viewed.current, preset: event.data.preset, theme: event.data.theme };
        setVisibleContext(viewed.current);
        window.dispatchEvent(new CustomEvent('yadreno:preview-context', { detail: viewed.current }));
      }
    };
    send();
    window.addEventListener('message', receive);
    window.dispatchEvent(new CustomEvent('yadreno:preview-context', { detail: viewed.current }));
    return () => {
      window.removeEventListener('message', receive);
      window.dispatchEvent(new CustomEvent('yadreno:preview-context', { detail: null }));
    };
  }, [open, context, configuration, candidate?.preview_url]);
  async function save() {
    if (pending) return;
    setPending(true);
    setError('');
    try {
      if (!customDesign && visibleContext.preset !== settings.preset) {
        const value = await api.request('/admin/ui/preset', 'POST', { preset: visibleContext.preset });
        onSettingsSaved(value);
      }
      closing.current = true;
      setPanel('cabinet');
      requestAnimationFrame(() => {
        launch.current?.querySelector('[role="switch"]')?.focus({ preventScroll: true });
        closing.current = false;
      });
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setPending(false);
    }
  }
  function openPublished() {
    if (publishedRead.current) return publishedRead.current;
    setPending(true);
    setViewError('');
    setViewNotice('');
    const read = (async () => {
      try {
        const { manifest } = await api.request('/ui/manifest');
        select({ ui_version: manifest.build_id, customization_version: manifest.customization_version });
        setCandidate(undefined);
        editor.clearPreview();
        setViewConnectionLost(false);
        setPublishedPreview(
          `/ui/versions/${manifest.build_id}/preview.html?platform=${customization.platform_version}`
        );
        return true;
      } catch (reason) {
        const network = connectionError(reason);
        setViewConnectionLost(network);
        if (network) editor.reportConnectionFailure();
        else setViewError(errorText(reason));
        return !network;
      }
    })().finally(() => {
      publishedRead.current = undefined;
      setPending(false);
    });
    publishedRead.current = read;
    return read;
  }
  const pageId = (open ? visibleContext.route : route).split('/')[0];
  const pageTitle =
    (candidate?.pages ?? basePages).find((page) => page.id === pageId)?.title ??
    basePages.find((page) => page.id === pageId)?.title ??
    pageId;
  const gear = el(
    EditorIcon,
    { label: _tr('AdminPreview.2'), onClick: () => activate('settings') },
    el(Settings, { 'aria-hidden': 'true' })
  );
  const composer = (expanded) =>
    review ? el(Button, { onClick: close }, _tr('app.cancel')) : el(AdminEditor, {
      editor: editor,
      expanded: expanded,
      onActivate: () => activate('editor'),
      onAttach: () => {
        fileInput.current?.click();
        activate('editor');
      },
      tools: gear,
      pageTitle: pageTitle,
      preview: open,
      onCollapse: () => setPanel('preview'),
      onExit: close,
      onTogglePreview: () => (open ? close() : activate('preview')),
      viewNotice: viewNotice,
      onOpenPublished: () => void openPublished(),
      loadingPublished: pending,
      recoveryError: viewError,
    });
  return el(
    Group,
    null,
    el('input', {
      ref: fileInput,
      type: 'file',
      multiple: true,
      hidden: true,
      'aria-label': _tr('AdminPreview.3'),
      onInput: (event) => {
        editor.selectFiles(event.target.files);
        event.target.value = '';
      },
    }),
    el(
      'div',
      { ref: launch, className: 'admin-preview-launch', 'data-ui': 'admin.preview' },
      !open && composer(false)
    ),
    el(
      'dialog',
      {
        ref: dialog,
        className: 'admin-preview-dialog',
        onCancel: (event) => {
          event.preventDefault();
          close();
        },
        'aria-label': _tr('AdminPreview.4'),
      },
      previewStarted.current &&
        el(
          'div',
          { className: 'admin-preview-page', inert: panel === 'settings' },
          el('iframe', {
            ref: frame,
            src:
              candidate?.preview_url ??
              publishedPreview ??
              customization.asset_base + 'preview.html?platform=' + customization.platform_version,
            sandbox: 'allow-scripts allow-forms',
            title: t.preview,
            referrerPolicy: 'no-referrer',
          })
        ),
      open &&
        el(
          Group,
          null,
          panel === 'settings'
            ? el(
                'div',
                { className: 'admin-settings-backdrop' },
                el(
                  'section',
                  { className: 'admin-settings', 'aria-label': _tr('AdminPreview.2') },
                  el(
                    'header',
                    { className: 'admin-settings-header' },
                    el('strong', null, _tr('AdminPreview.2')),
                    el(
                      EditorIcon,
                      { label: _tr('AdminPreview.5'), disabled: pending, onClick: () => setPanel('preview') },
                      el(ChevronDown, { 'aria-hidden': 'true' })
                    )
                  ),
                  el(
                    'fieldset',
                    { disabled: pending, className: 'admin-preview-fields' },
                    el(
                      Field,
                      { label: t.page },
                      el(
                        'select',
                        {
                          value: visibleContext.route.split('/')[0],
                          onInput: (e) =>
                            selectDemo({
                              route: previewRoute(e.target.value, candidate?.pages ?? basePages),
                            }),
                        },
                        (candidate?.pages ?? basePages).map((page) =>
                          el(
                            'option',
                            { value: page.id, key: page.id },
                            page.title ?? basePages.find((base) => base.id === page.id)?.title ?? page.id
                          )
                        )
                      )
                    ),
                    el(
                      Field,
                      { label: t.scenario },
                      el(
                        'select',
                        {
                          value: visibleContext.scenario,
                          onInput: (e) => selectDemo({ scenario: e.target.value }),
                        },
                        Object.entries(scenarios).map(([id, title]) =>
                          el('option', { value: id, key: id }, title)
                        )
                      )
                    ),
                    customDesign
                      ? el('p', { className: 'admin-custom-design' }, _tr('AdminPreview.6'))
                      : customDesign === false &&
                          el(
                            Field,
                            { label: t.appearance },
                            el(
                              'select',
                              {
                                value: visibleContext.preset,
                                onInput: (e) => {
                                  setError('');
                                  selectDemo({ preset: e.target.value });
                                },
                              },
                              el('option', { value: 'clear' }, 'Universal / Clear'),
                              el('option', { value: 'signal' }, 'Signal / Dark'),
                              el('option', { value: 'friendly' }, 'Friendly / Brand')
                            )
                          ),
                    el(
                      Field,
                      { label: _tr('AdminPreview.7') },
                      el(
                        'select',
                        {
                          value: visibleContext.theme,
                          onInput: (e) => selectDemo({ theme: e.target.value }),
                        },
                        el('option', { value: 'light' }, t.light),
                        el('option', { value: 'dark' }, t.dark)
                      )
                    )
                  ),
                  el('p', { className: 'admin-settings-hint' }, _tr('AdminPreview.8')),
                  error && el('p', { role: 'alert' }, error),
                  el(
                    'footer',
                    { className: 'admin-settings-actions' },
                    el(
                      Button,
                      {
                        tone: 'secondary',
                        className: 'admin-settings-cancel',
                        disabled: pending,
                        onClick: close,
                      },
                      _tr('AdminPreview.9')
                    ),
                    el(
                      Button,
                      { disabled: pending || customDesign === undefined, onClick: () => void save() },
                      el(Check, { 'aria-hidden': 'true' }),
                      !customDesign && visibleContext.preset !== settings.preset
                        ? _tr('AdminPreview.10')
                        : _tr('AdminPreview.11')
                    )
                  )
                )
              )
            : el('div', { className: 'admin-preview-overlay' }, composer(panel === 'editor'))
        )
    )
  );
}
