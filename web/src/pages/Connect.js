import { localState, el, Group } from '../../sdk/dom.js';

import { ArrowUpRight, Check, Copy, Download, QrCode, Smartphone } from '../../sdk/icons.js';
import { QRCodeSVG } from '../../sdk/qr.js';
import { Button, Dialog, PageHeading, RowButton } from '../components/Ui.js';
import { ru } from '../i18n/ru.js';
export function Connect({
  subscription,
  client,
  accessUrl,
  onBack,
  onClient,
  onOpen,
  onInstall,
  copy,
  canImport = true,
  importing = false,
}) {
  const [copied, setCopied] = localState(null);
  const [qr, setQr] = localState(false);
  return el(
    Group,
    null,
    el(PageHeading, {
      title: client.name,
      caption: ru.connectionHelp + ' · ' + subscription.name,
      back: onBack,
      autoFocus: true,
    }),
    el(
      'div',
      { className: 'connect-layout' },
      el(
        'section',
        { className: 'panel steps-card' },
        el(RowButton, {
          icon: el(Smartphone, { size: 23 }),
          title: client.name,
          caption: client.platforms,
          onClick: onClient,
          trailing: el('span', { className: 'text-link' }, ru.change),
        }),
        el(
          'ol',
          { className: 'connection-steps' },
          el(
            'li',
            null,
            el('span', { className: 'step-number' }, '1'),
            el(
              'div',
              null,
              el('h2', null, ru.stepInstall),
              el('p', null, client.description ?? ru.stepInstallCaption),
              el(
                'div',
                { className: 'action-list' },
                client.installLinks?.length
                  ? client.installLinks.map((link) =>
                      el(
                        Button,
                        { key: link.url, tone: 'secondary', onClick: () => onInstall(link.url) },
                        el(Download, { size: 18, 'aria-hidden': 'true' }),
                        link.label
                      )
                    )
                  : el(
                      Button,
                      { tone: 'secondary', onClick: () => onInstall() },
                      el(Download, { size: 18, 'aria-hidden': 'true' }),
                      ru.installClient(client.name)
                    )
              )
            )
          ),
          el(
            'li',
            null,
            el('span', { className: 'step-number' }, '2'),
            el(
              'div',
              null,
              el('h2', null, ru.stepAdd),
              el('p', null, canImport ? ru.stepAddCaption : ru.stepManualCaption),
              canImport
                ? el(
                    Button,
                    { onClick: onOpen, disabled: importing, 'data-ui': 'connect.import' },
                    ru.openClient(client.name),
                    el(ArrowUpRight, { size: 19 })
                  )
                : el(
                    Button,
                    { onClick: async () => setCopied(await copy(accessUrl)), 'data-ui': 'connect.import' },
                    copied ? el(Check, { size: 18 }) : el(Copy, { size: 18 }),
                    copied ? ru.copied : ru.copy
                  )
            )
          ),
          el(
            'li',
            null,
            el('span', { className: 'step-number' }, '3'),
            el('div', null, el('h2', null, ru.stepConnect), el('p', null, ru.stepConnectCaption))
          )
        )
      ),
      el(
        'aside',
        { className: 'panel fallback-card' },
        el('h2', null, ru.manualConnection),
        el('p', null, ru.fallbackCaption),
        el('label', { htmlFor: 'access-url' }, ru.linkLabel),
        el('input', {
          id: 'access-url',
          type: 'url',
          readOnly: true,
          value: accessUrl,
          onFocus: (event) => event.target.select(),
          spellCheck: false,
        }),
        el(
          Button,
          { tone: 'secondary', onClick: async () => setCopied(await copy(accessUrl)) },
          copied ? el(Check, { size: 18 }) : el(Copy, { size: 18 }),
          copied ? ru.copied : ru.copy
        ),
        el(Button, { tone: 'secondary', onClick: () => setQr(true) }, el(QrCode, { size: 19 }), ru.qr),
        copied === false && el('p', { role: 'status' }, ru.copyFailed),
        el('p', { className: 'privacy-note' }, ru.privateLink)
      )
    ),
    qr &&
      el(
        Dialog,
        { title: ru.qrTitle, onClose: () => setQr(false) },
        el('p', { className: 'muted' }, subscription.name),
        el(
          'div',
          { className: 'qr-frame' },
          el(QRCodeSVG, { value: accessUrl, size: 208, marginSize: 2, title: ru.linkLabel })
        ),
        el('p', { className: 'privacy-note' }, ru.privateLink)
      )
  );
}
