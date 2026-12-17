import { elementRef, localState, afterPaint, el } from '../../sdk/dom.js';

import { Home, Layers2, Ellipsis, Moon, Sun } from '../../sdk/icons.js';
import { Button } from './Ui.js';
import { ru } from '../i18n/ru.js';
import { navigationSection } from '../runtime/navigation.js';
function BaseShell({
  children,
  route,
  activeRoute,
  navigate,
  preset,
  theme,
  toggleTheme,
  title = ru.cabinet,
  logo,
  navigation: customNavigation,
}) {
  const app = elementRef(null),
    nav = elementRef(null);
  const active = customNavigation?.some((item) => item.route === route)
    ? route
    : (activeRoute ?? navigationSection(route));
  const navigation = (
    customNavigation ?? [
      { route: 'home', label: ru.home },
      { route: 'subscriptions', label: ru.subscriptions },
      { route: 'more', label: ru.more },
    ]
  ).map((item) => ({
    ...item,
    icon: item.route === 'home' ? Home : item.route === 'more' ? Ellipsis : Layers2,
  }));
  const [failedLogo, setFailedLogo] = localState();
  afterPaint(() => {
    const resize = () => {
      app.current?.style.setProperty(
        '--navigation-height',
        (nav.current?.getBoundingClientRect().height ?? 0) + 'px'
      );
    };
    const observer = new ResizeObserver(resize);
    if (nav.current) observer.observe(nav.current);
    resize();
    return () => observer.disconnect();
  }, []);
  const links = navigation.map((item) =>
    el(
      'a',
      {
        key: item.route,
        href: '#' + item.route,
        onClick: (event) => {
          event.preventDefault();
          navigate(item.route);
        },
        className: 'nav-link' + (active === item.route ? ' is-active' : ''),
        'aria-current': active === item.route ? 'page' : undefined,
      },
      el(item.icon, { size: 22, 'aria-hidden': 'true' }),
      el('span', null, item.label)
    )
  );
  return el(
    'div',
    { ref: app, className: 'app', 'data-preset': preset, 'data-theme': theme, 'data-ui': 'app.shell' },
    el(
      'a',
      {
        className: 'skip-link',
        href: '#main-content',
        onClick: (event) => {
          event.preventDefault();
          document.getElementById('main-content')?.focus();
        },
      },
      ru.skip
    ),
    el(
      'header',
      { className: 'app-header' },
      el(
        'div',
        { className: 'header-inner' },
        el(
          'a',
          {
            className: 'brand',
            href: '#home',
            onClick: (event) => {
              event.preventDefault();
              navigate('home');
            },
            'aria-label': title + ' — ' + ru.home,
            title: title,
          },
          logo &&
            logo !== failedLogo &&
            el('img', { className: 'brand-logo', src: logo, alt: '', onError: () => setFailedLogo(logo) }),
          el('span', null, title)
        ),
        el(
          Button,
          {
            tone: 'quiet',
            className: 'icon-button',
            onClick: toggleTheme,
            'aria-label': theme === 'light' ? ru.darkToggle : ru.lightToggle,
          },
          theme === 'light'
            ? el(Moon, { size: 22, 'aria-hidden': 'true' })
            : el(Sun, { size: 22, 'aria-hidden': 'true' })
        )
      )
    ),
    el(
      'div',
      { className: 'app-layout' },
      el(
        'aside',
        { className: 'sidebar' },
        el('p', { className: 'section-kicker' }, ru.cabinet),
        el(
          'nav',
          { className: 'desktop-nav', 'aria-label': ru.navigation, 'data-ui': 'navigation.desktop' },
          links
        )
      ),
      el(
        'main',
        { id: 'main-content', className: 'main-content', tabIndex: -1, 'data-ui': 'page.' + route },
        children
      )
    ),
    el(
      'nav',
      {
        ref: nav,
        className: 'mobile-nav',
        'aria-label': ru.mobileNavigation,
        'data-ui': 'navigation.mobile',
      },
      links
    )
  );
}
export const Shell = BaseShell;
