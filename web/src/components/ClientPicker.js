import { localState, el } from '../../sdk/dom.js';

import { Check, ChevronRight } from '../../sdk/icons.js';
import { Button, Dialog } from './Ui.js';
import { Field } from './Forms.js';
import { clients } from '../runtime/environment.js';
import { ru } from '../i18n/ru.js';
import { appText as t } from '../i18n/app.js';
function devicePlatform() {
  const ua = navigator.userAgent;
  if (/Android/i.test(ua)) return 'Android';
  if (/iPhone|iPad|iPod/i.test(ua) || (/Macintosh/i.test(ua) && navigator.maxTouchPoints > 1)) return 'iOS';
  if (/Windows/i.test(ua)) return 'Windows';
  if (/Mac/i.test(ua)) return 'macOS';
  if (/Linux/i.test(ua)) return 'Linux';
  return '';
}
export function ClientPicker({ selected, onSelect, onClose }) {
  const [platform, setPlatform] = localState(() => {
    const detected = devicePlatform();
    const supported = clients
      .find((client) => client.id === selected)
      ?.platforms.split(',')
      .map((value) => value.trim());
    return detected && supported && !supported.includes(detected) ? supported[0] : detected;
  });
  const platforms = [
    ...new Set(clients.flatMap((client) => client.platforms.split(',').map((value) => value.trim()))),
  ];
  const visible = clients.filter(
    (client) => !platform || client.platforms.split(',').some((value) => value.trim() === platform)
  );
  return el(
    Dialog,
    { title: t.chooseClient, onClose: onClose },
    el(
      'div',
      { className: 'client-picker', 'data-ui': 'client.picker' },
      el(
        Field,
        { label: ru.clientDevice },
        el(
          'select',
          { value: platform, onInput: (event) => setPlatform(event.target.value) },
          el('option', { value: '' }, ru.allDevices),
          platforms.map((value) => el('option', { key: value, value: value }, value))
        )
      ),
      el(
        'div',
        { className: 'client-picker-list' },
        visible.map((client) =>
          el(
            Button,
            {
              key: client.id,
              tone: 'secondary',
              className: 'client-option',
              'aria-pressed': client.id === selected,
              onClick: () => {
                onSelect(client.id);
                onClose();
              },
            },
            el('span', { className: 'client-option-icon', 'aria-hidden': 'true' }, client.name.slice(0, 2)),
            el(
              'span',
              { className: 'client-option-copy' },
              el('strong', null, client.name),
              el('span', null, client.id === clients[0].id ? ru.defaultClient : client.platforms)
            ),
            client.id === selected
              ? el(Check, { size: 20, 'aria-hidden': 'true' })
              : el(ChevronRight, { size: 20, 'aria-hidden': 'true' })
          )
        )
      )
    )
  );
}
