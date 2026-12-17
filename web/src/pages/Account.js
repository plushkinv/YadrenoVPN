import { localState, el, Group, afterUpdate } from '../../sdk/dom.js';

import { Download, LockKeyhole, Send, UserRound } from '../../sdk/icons.js';
import { ApiError } from '../api/client.js';
import { Badge, Button, PageHeading, RowButton } from '../components/Ui.js';
import { Field, Form, Failure, Resource } from '../components/Forms.js';
import { useApp, useAction, useBack, useResource } from '../runtime/context.js';
import { appText as t } from '../i18n/app.js';
import { remember, stored } from '../runtime/storage.js';
import { usePhoneVerification, VerificationFields } from '../components/PhoneVerification.js';
export function Authentication() {
  const back = useBack();
  const { launch, api, authenticated, bootstrap, route, navigate, loginWithTelegram } = useApp();
  const [phone, setPhone] = localState('');
  const [password, setPassword] = localState('');
  const [current, setCurrent] = localState('');
  const [verificationRequired, setVerificationRequired] = localState(false);
  const [done, setDone] = localState(false);
  const action = useAction();
  const mode =
    route === 'register'
      ? 'register'
      : route === 'reset'
        ? 'reset'
        : route === 'credentials'
          ? 'credentials'
          : 'login';
  const verification = usePhoneVerification(phone, mode);
  const proof = verification.proof;
  const needsVerification =
    mode === 'reset' ||
    (mode === 'register' && bootstrap.auth.verification_required) ||
    (mode !== 'login' && verificationRequired);
  const title =
    mode === 'register'
      ? t.register
      : mode === 'reset'
        ? t.reset
        : mode === 'credentials'
          ? t.credentials
          : t.login;
  async function submit() {
    await action.run(async () => {
      if (needsVerification && !proof) {
        await verification.advance();
        return;
      }
      const path = mode === 'credentials' ? '/account/credentials' : '/auth/' + mode;
      const body = { phone, password };
      if (proof) body.proof = proof;
      if (mode === 'credentials' && current) body.current_password = current;
      if (mode === 'register') {
        const ref = launch.ref;
        if (ref) body.referral_code = ref;
      }
      try {
        if (mode === 'reset') {
          await api.request('/auth/password/reset', 'POST', { phone, password, proof });
          setDone(true);
          return;
        }
        const session = await api.request(path, 'POST', body);
        authenticated(session);
      } catch (error) {
        if (mode !== 'login' && error instanceof ApiError && error.code === 'verification_proof_required') {
          setVerificationRequired(true);
          verification.reset();
        } else {
          if (error instanceof ApiError && error.code === 'verification_proof_invalid') verification.reset();
          throw error;
        }
      }
    });
  }
  if (done)
    return el(
      'section',
      { className: 'panel' },
      el('p', { role: 'status' }, t.resetDone),
      el(Button, { onClick: () => navigate('login') }, t.login)
    );
  return el(
    Group,
    null,
    el(PageHeading, { title: title, back: mode === 'login' ? undefined : back }),
    el(
      'section',
      { className: 'panel form-panel' },
      mode === 'login' &&
        bootstrap.auth.telegram_login_available &&
        el(
          Button,
          { disabled: action.busy, 'aria-busy': action.busy, onClick: () => action.run(loginWithTelegram) },
          t.telegramLogin
        ),
      bootstrap.auth.unverified_phone_warning_required &&
        mode !== 'login' &&
        el('p', { className: 'notice' }, t.noRecovery),
      el(
        Form,
        {
          onSubmit: submit,
          busy: action.busy || verification.busy,
          submitDisabled: needsVerification && !proof && verification.submitDisabled,
          submit:
            needsVerification && !proof
              ? verification.challenge && !verification.terminal
                ? verification.phase === 'code_required'
                  ? t.verifyCode
                  : t.checkVerification
                : bootstrap.auth.verification_method === 'ucaller'
                  ? t.requestCall
                  : t.requestVerification
              : title,
        },
        el(
          Field,
          { label: t.phone },
          el('input', {
            type: 'tel',
            autoComplete: 'tel',
            required: true,
            maxLength: 64,
            value: phone,
            onInput: (e) => {
              setPhone(e.target.value);
              verification.reset();
              setVerificationRequired(false);
            },
          })
        ),
        mode === 'credentials' &&
          el(
            Field,
            { label: t.currentPassword },
            el('input', {
              type: 'password',
              autoComplete: 'current-password',
              maxLength: 128,
              value: current,
              onInput: (e) => setCurrent(e.target.value),
            })
          ),
        el(
          Field,
          { label: mode === 'login' ? t.password : t.newPassword },
          el('input', {
            type: 'password',
            autoComplete: mode === 'login' ? 'current-password' : 'new-password',
            required: true,
            minLength: mode === 'login' ? undefined : 6,
            maxLength: mode === 'login' ? undefined : 128,
            value: password,
            onInput: (e) => setPassword(e.target.value),
          })
        ),
        needsVerification && el(VerificationFields, { verification: verification })
      ),
      el(Failure, { error: action.error }),
      needsVerification &&
        verification.challenge &&
        !proof &&
        !verification.terminal &&
        el(
          Button,
          {
            tone: 'quiet',
            disabled: !verification.canResend || action.busy || verification.busy,
            onClick: () => action.run(() => verification.advance(true)),
          },
          t.repeatVerification
        ),
      mode === 'login' &&
        el(
          'div',
          { className: 'button-row' },
          el(Button, { tone: 'quiet', onClick: () => navigate('register') }, t.register),
          bootstrap.auth.password_recovery_available &&
            el(Button, { tone: 'quiet', onClick: () => navigate('reset') }, t.reset)
        ),
      (mode === 'register' || mode === 'reset') &&
        el(
          'div',
          { className: 'button-row' },
          el(Button, { tone: 'quiet', onClick: () => navigate('login') }, t.login)
        )
    )
  );
}
export function Account() {
  const back = useBack();
  const { navigate, logout } = useApp();
  const state = useResource('/me');
  const action = useAction();
  return el(
    Group,
    null,
    el(PageHeading, { title: t.account, back: back }),
    el(
      'div',
      { className: 'account-page' },
      el(Resource, { state: state }, (profile) =>
        el(
          'section',
          { className: 'panel account-panel' },
          el(
            'div',
            { className: 'account-summary' },
            el('span', { className: 'icon-box' }, el(UserRound, { size: 24, 'aria-hidden': 'true' })),
            el(
              'h2',
              null,
              (!profile.telegram_id && profile.account_name) ||
                profile.first_name ||
                profile.username ||
                `${t.account} ${profile.account_id}`
            )
          ),
          el(
            'dl',
            { className: 'account-details' },
            el(
              'div',
              null,
              el('dt', null, t.accountPhone),
              el(
                'dd',
                { className: profile.credentials.phone ? undefined : 'muted' },
                profile.credentials.phone
                  ? el('bdi', { dir: 'ltr' }, profile.credentials.phone)
                  : t.phoneMissing
              )
            ),
            el(
              'div',
              null,
              el('dt', null, t.telegram),
              el(
                'dd',
                null,
                el(
                  Badge,
                  { tone: profile.telegram_id ? 'success' : 'neutral' },
                  profile.telegram_id ? t.telegramConnected : t.telegramUnlinked
                ),
                profile.telegram_id &&
                  profile.username &&
                  el('bdi', { dir: 'ltr', className: 'muted' }, '@', profile.username)
              )
            )
          ),
          el(
            'div',
            { className: 'account-actions' },
            el(RowButton, {
              icon: el(LockKeyhole, { size: 22, 'aria-hidden': 'true' }),
              title: t.credentials,
              onClick: () => navigate('credentials'),
            }),
            !profile.telegram_id &&
              el(RowButton, {
                icon: el(Send, { size: 22, 'aria-hidden': 'true' }),
                title: t.telegramLink,
                onClick: () => navigate('telegram-link'),
              }),
            el(RowButton, {
              icon: el(Download, { size: 22, 'aria-hidden': 'true' }),
              title: t.import,
              onClick: () => navigate('import'),
            })
          )
        )
      ),
      el(Failure, { error: action.error }),
      el(
        'div',
        { className: 'button-row' },
        el(Button, { tone: 'quiet', disabled: action.busy, onClick: () => action.run(logout) }, t.logout)
      )
    )
  );
}
export function TelegramLink() {
  const back = useBack();
  const { api, environment, refresh, navigate, session } = useApp();
  const action = useAction();
  const savedKey = `${session?.account_id}.telegram-link`;
  const [link, setLink] = localState(() => {
    const value = stored(savedKey, null);
    return value && value.expires_at * 1000 > Date.now() ? value : undefined;
  });
  const [status, setStatus] = localState();
  const runLink = (operation) =>
    action.run(async () => {
      try {
        await operation();
      } catch (error) {
        if (error instanceof ApiError && error.code === 'link_invalid') {
          remember(savedKey, null);
          setLink(undefined);
          setStatus(undefined);
        }
        throw error;
      }
    });
  return el(
    Group,
    null,
    el(PageHeading, { title: t.telegramLink, back: back }),
    el(
      'section',
      { className: 'panel form-panel' },
      el('p', null, t.linkCaption),
      !link
        ? el(
            Button,
            {
              disabled: action.busy,
              onClick: () =>
                action.run(async () => {
                  const value = await api.request('/account/telegram/link', 'POST');
                  remember(savedKey, value);
                  setLink(value);
                }),
            },
            t.continue
          )
        : el(
            'div',
            { className: 'action-list' },
            el(Button, { onClick: () => environment.openLink(link.telegram_url) }, t.openTelegram),
            el(
              Button,
              {
                tone: 'secondary',
                disabled: action.busy,
                onClick: () =>
                  runLink(async () =>
                    setStatus(
                      await api.request('/account/telegram/link/status', 'POST', { token: link.token })
                    )
                  ),
              },
              t.linkCheck
            ),
            status?.telegram_id && status.state === 'confirmed'
              ? el(
                  Group,
                  null,
                  el('p', null, status.first_name || String(status.telegram_id)),
                  status.merge &&
                    el(
                      'p',
                      { className: 'notice' },
                      t.mergeWarning,
                      ' ',
                      t.account,
                      ': ',
                      status.target_account_id,
                      '. ',
                      t.phone,
                      ': ',
                      el('bdi', { dir: 'ltr' }, status.phone),
                      '.'
                    ),
                  el(
                    Button,
                    {
                      disabled: action.busy,
                      onClick: () =>
                        runLink(async () => {
                          await api.request('/account/telegram/link/finish', 'POST', {
                            token: link.token,
                            telegram_id: status.telegram_id,
                          });
                          remember(savedKey, null);
                          refresh();
                          navigate('account');
                        }),
                    },
                    t.linkFinish
                  )
                )
              : status && el('p', { role: 'status' }, t.linkWaiting)
          ),
      el(Failure, { error: action.error })
    )
  );
}
export function SubscriptionImport() {
  const back = useBack();
  const { api, refresh, navigate } = useApp();
  const [url, setUrl] = localState('');
  const [result, setResult] = localState(null);
  const [groupId, setGroupId] = localState('');
  const [pollError, setPollError] = localState();
  const action = useAction();
  afterUpdate(() => {
    if (result?.state !== 'pending') return;
    let active = true;
    let timer;
    async function check() {
      try {
        const keys = await Promise.all(result.key_ids.map((id) => api.request('/subscriptions/' + id)));
        if (!active) return;
        setPollError(undefined);
        if (keys.length && keys.every((key) => key.access_status === 'ready')) {
          setResult({ state: 'completed', key_ids: result.key_ids, groups: [] });
          refresh();
          return;
        }
      } catch (error) {
        if (active) setPollError(error);
      }
      if (active) timer = setTimeout(check, 3000);
    }
    void check();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [api, result, refresh]);
  const submit = () =>
    action.run(async () => {
      const next = await api.request('/subscription-imports', 'POST', {
        url,
        ...(groupId ? { group_id: Number(groupId) } : {}),
      });
      setResult(next);
      setPollError(undefined);
      refresh();
    });
  return el(
    Group,
    null,
    el(PageHeading, { title: t.import, back: back }),
    el(
      'section',
      { className: 'panel form-panel' },
      result?.state === 'completed'
        ? el(
            Group,
            null,
            el('div', { role: 'status' }, el('h2', null, t.importDone)),
            el(Button, { onClick: () => navigate('subscriptions') }, t.subscriptions)
          )
        : result?.state === 'pending'
          ? el(
              Group,
              null,
              el('p', { role: 'status' }, t.importPending),
              el(Button, { disabled: action.busy, onClick: submit }, t.retry),
              el(Button, { tone: 'secondary', onClick: () => navigate('subscriptions') }, t.subscriptions)
            )
          : el(
              Group,
              null,
              el('p', null, t.importCaption),
              el(
                Form,
                { busy: action.busy, submit: t.import, onSubmit: submit },
                el(
                  Field,
                  { label: t.importUrl },
                  el('input', {
                    type: 'url',
                    required: true,
                    maxLength: 2048,
                    autoComplete: 'off',
                    value: url,
                    onInput: (e) => {
                      setUrl(e.target.value);
                      setResult(null);
                      setGroupId('');
                    },
                  })
                ),
                result?.state === 'select_group' &&
                  el(
                    Field,
                    { label: t.importGroup },
                    el(
                      'select',
                      { required: true, value: groupId, onInput: (e) => setGroupId(e.target.value) },
                      el('option', { value: '', disabled: true }, t.importGroup),
                      result.groups.map((group) =>
                        el('option', { key: group.id, value: group.id }, group.name)
                      )
                    )
                  )
              )
            ),
      el(Failure, { error: action.error || pollError })
    )
  );
}
