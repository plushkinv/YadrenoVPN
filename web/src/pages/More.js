import { el, Group } from '../../sdk/dom.js';
import { LifeBuoy, Palette, UserRound } from '../../sdk/icons.js';
import { PageHeading, RowButton } from '../components/Ui.js';
import { ru } from '../i18n/ru.js';
export function More({ accountLabel, appearance, help }) {
  return el(
    Group,
    null,
    el(PageHeading, { title: ru.more, caption: ru.moreCaption }),
    el(
      'section',
      { className: 'panel more-list' },
      el(
        'div',
        { className: 'account-summary' },
        el('span', { className: 'icon-box' }, el(UserRound, { size: 24 })),
        el('div', null, el('strong', null, accountLabel), el('p', null, ru.accountCaption))
      ),
      el(RowButton, {
        icon: el(Palette, { size: 23 }),
        title: ru.appearance,
        caption: ru.appearanceCaption,
        onClick: appearance,
      }),
      el(RowButton, {
        icon: el(LifeBuoy, { size: 23 }),
        title: ru.help,
        caption: ru.quickHelpCaption,
        onClick: help,
      })
    )
  );
}
