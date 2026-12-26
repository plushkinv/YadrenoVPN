# Bot administrator guide

This document covers only the actions available through the Yadreno VPN Telegram bot's admin panel.

Advanced changes through the built-in YaAdmin / Yadreno Admin agent, the `/yaa` and `/yaan` commands, additional settings, custom pages and detailed button configuration are covered separately in [YAADMIN_GUIDE.en.md](YAADMIN_GUIDE.en.md). In the agent chat, you can [send a long task in parts](YAADMIN_GUIDE.en.md#sending-a-long-task).

## Installation language

The language is chosen once during installation and applies to the bot, admin panel, website, Mini App and editor panel. Russian is the default. Telegram and browser language preferences do not change it; there is no language switch in settings. Updates preserve the chosen language.

This guide shows Russian button names with English explanations. Other languages use the same layout and actions. Saved names, messages, broadcasts and administrator edits are not translated automatically. Resetting customization restores stock texts in the installation language. Restoring a backup restores that backup's language and texts.

## Signing in to the admin panel

Administrators see the **⚙️ Админ-панель (Admin panel)** button on the bot's home page.

The admin panel provides:

- a summary of the bot, panels and nodes;
- server management;
- user and key management;
- plans, plan groups and trial subscriptions;
- payment methods;
- broadcasts and notifications;
- promo codes, promotional links and coupons;
- bot settings, text and links;
- backups, updates, logs and extension diagnostics;
- referral program settings;
- access to **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** to change the bot's interface;
- access to **🤖 Yadreno Admin** for advanced tasks.

## Admin dashboard

The admin dashboard shows a brief operational summary:

- the status of VPN panels and nodes;
- important issues, if any;
- payments over the past day;
- user and key counts;
- active keys and keys nearing expiry.

The dashboard flags unavailable panels and nodes. You can use the buttons or open another section while statistics load. To see the latest figures on the dashboard, in the server list or on a server card, press **🔄 Обновить (Refresh)**.

Open **Настройки бота (Bot settings)** for a Russian-language video on what to configure after installation. Select **🧰 Техничка (Maintenance)** to create a backup, check for updates, download logs or stop the bot.

## Servers and nodes

In **Серверы (Servers)**, administrators can:

- add a VPN server;
- view the server list and status;
- open a server card;
- change panel connection details;
- enable or disable a server for key issuance;
- delete an unused server;
- view node status if the panel supports it.

The server list summarizes panel and node availability, load, traffic and warnings. If there are many nodes, it shows problematic nodes first, then some healthy ones, and collapses the remainder into a short summary. A server card shows the selected panel's settings and statistics.

If the same physical panel is added several times with the same URL, monitoring shows it once, even with different API keys or virtual inbound groups. The dashboard also counts its metrics and nodes once. Buttons for opening and configuring each added entry remain separate.

On the **Подключение сервера (Connect a server)** screen, a Russian-language video shows three ways to add a second server.

When adding a server, first choose a connection method:

- **🔑 По API-ключу (Using an API key)**. Create a dedicated API token in the 3X-UI security settings and copy it immediately. This method also works with two-factor authentication enabled.
- **👤 Логин и пароль (Username and password)**. Enter your panel credentials. If two-factor authentication is enabled, choose the API key option.

Both methods require official 3X-UI version 3.3.0 or later. The bot checks the connection before saving. On success, the server card shows the panel version and check time. If the check fails, the log has more details.

If you receive **«Панель не принимает API-ключ» (The panel is rejecting the API key)**, check the key in 3X-UI. If the error persists, replace it on each listed server card under **Серверы (Servers)**. For **«API-ключ панели не указан» (Panel API key is missing)**, add the key on the server card.

To replace an existing server connection, open its card → **✏️ Изменить настройки (Edit settings)**.
Use the arrows to enter the new address and username/password or API key, then
press **💾 Сохранить (Save)**. Until then, the entered values stay in the editor.
The bot checks the complete new configuration. The old panel need not be
reachable, and restarting the bot is unnecessary.

If the check fails, the saved settings remain unchanged and your entries remain
in the editor: correct them and save again. **❌ Отмена (Cancel)**, leaving the
editor or restarting the bot discards unsaved changes. Name and virtual
inbound-group changes can be saved while the panel is unavailable. Changing the
connection preserves existing keys' association with this server; it does not
itself transfer panel data to a new VPS.

### Virtual inbound groups

One physical 3X-UI panel can be added as several virtual servers, each with its own inbound set. In the add-server wizard, after the URL, enter only the group number without hyphens, such as `1` or `2`. This field is optional: **⏭ Пропустить (Skip)** keeps the ordinary mode, where the server uses all eligible inbounds. You can change the group in the server card or clear it with **🌐 Все inbound’ы (All inbounds)**.

Configure the group in the panel under:
**3X-UI → Inbounds → edit the connection → «Расширенный шаблон» (Advanced template) → «Всё» (All) → the `"tag"` field**.

Modify only the end of the existing `tag`, adding `--1`, `--2`, `--3` and so on. For example:

```json
"tag": "in-443-tcp--1"
```

An inbound can belong to several virtual servers. Append a continuous sequence of markers: `in-443-tcp--1--2` belongs to groups 1 and 2. When adding, removing or moving membership, preserve the original `tag` prefix and other group numbers; replace only the relevant marker. Do not repeat markers, and check that all final panel `tag` values remain unique before saving.

Do not use a single-hyphen suffix such as `-1`: it can overlap with automatically generated 3X-UI tags and is not recognized as a group. Technical `tag` markers are not displayed in connection names shown to users.

Excluding an inbound from user subscriptions is separate: put `--!` at the beginning of **Remark**, not in `tag`. If Remark starts with `--!` after leading spaces, the inbound is excluded regardless of its group markers. The bot detaches existing clients during the next successful full synchronization, usually within 30 minutes. After removing `--!`, an enabled inbound in the appropriate group is added back to active keys.

Disabling an inbound normally in 3X-UI preserves client bindings: the panel itself stops including it in subscriptions. Renewals and limit changes continue to apply, so customers retain current expiry dates and limits when it is enabled again. The bot does not enable an inbound or its node itself. Customers must refresh their subscription in their VPN app to see the new connection set.

The connection check verifies the panel and API, but does not require an inbound for the specified group to exist yet. An empty group can be saved, but key issuance will not complete until the `tag` configuration is corrected.

### MTProto in the shared subscription

On 3X-UI version 3.5.0 or later, MTProto can join the same shared subscription as ordinary VPN protocols. No separate plan or issuance is needed: the user keeps the existing subscription URL, and the panel adds `tg://proxy` with an individual key.

Create and enable an MTProto inbound in 3X-UI. It will appear in existing subscriptions at the next synchronization. To exclude it from subscriptions, add `--!` to the start of its name.

## IP address or device limits

Under **Настройки бота (Bot settings)** → **📱 Ограничение устройств (Device limits)**, choose one common mode for all keys:

- **IP-адреса (IP addresses)** — the standard mode, supported by all compatible panels;
- **Устройства (Devices)** — limits registered devices and requires 3X-UI version 3.7.0 or later.

To enable device mode, all active main panels must be reachable and running version 3.7.0 or later. If the switch fails, the screen lists the panels to check. You can switch back to IP limits at any time.

The **Устройств (Devices)** value in a plan sets the number of IP addresses or registered devices, depending on the selected mode. New keys use the mode immediately. Existing keys switch at the next synchronization, usually within 30 minutes.

In device mode, the user's configured key card includes **📱 Мои устройства (My devices)**. The list is fetched directly from the panel and shows model, OS, app, first seen and last seen. Individual devices can be removed immediately without confirmation. Opening the subscription from that device again may register it again; this is normal. There is no remove-all-devices button.

## Users and keys

In **Пользователи (Users)**, search for a customer by Telegram ID, username or key details.

Open **📋 Все пользователи (All users)** to browse the list and configure filters. Each filter is independent: `🟢` means selected and `⚪` means off. Multiple filters are combined with **AND**: for example, **«С активными ключами» (With active keys)** and **«Пробный период» (Trial period)** show users who have ever activated a trial and currently have an unexpired key. Without filters, everyone is shown, including banned users.

Available filters:

- **С активными ключами (With active keys)** — has a key with an unexpired or unlimited validity period.
- **Без ключей (Without keys)** — has no keys at all; a key awaiting setup still counts as a key.
- **Ключ истёк (Key expired)** — has an expired key and no key with a current validity period.
- **Никогда не покупали (Never purchased)** — has no successful paid key purchase or renewal. Trials, entirely free promotions, demos and balance top-ups do not count as purchases. Deleting a purchased key does not erase purchase history.
- **Пробный период (Trial period)** — has activated a trial at least once.
- **В боте (In the bot)** — Telegram is linked; **На сайте (On the website)** — phone/password login is configured. Selecting both shows users with both logins. These two filters and statistics appear only while the website is enabled.
- **Забаненные (Banned)** — blocked by an administrator.
- **Заблокировали бота (Blocked the bot)** — blocked the bot themselves in Telegram.

Filters appear in two columns on the first page only; the list updates immediately after a click. On later pages, **🔎 Изменить фильтр (Change filters)** returns to the first page and clears the entire selection. Page arrows and returning from a user card preserve filters. If no user matches, an empty list appears and the selected filters remain available to change. If the website is disabled while browsing, the next action clears only **«В боте» (In the bot)** and **«На сайте» (On the website)**, retains the other filters, and opens the first page.

In the general list, each button first shows `@username` or Telegram ID, followed after `=` by the user's first and last name if saved in their profile.

An account without linked Telegram appears as **«🌐 Аккаунт #…» (Account #…)**. Its card indicates that Telegram is absent; private messaging is unavailable.

Such accounts still support keys, manual issuance and renewal, plan changes, blocking, balance adjustments and referral multipliers. Correspondence is available through a connected web support module: replies are saved in the ticket history. Linking Telegram later does not send old web messages there.

A user card provides:

- user profile and status;
- the user's keys;
- manual key issuance;
- key renewal;
- plan changes;
- used-traffic resets;
- key deletion;
- blocking and unblocking;
- manual balance credits or debits;
- an individual referral multiplier;
- private messages sent on behalf of the bot.

For manual issuance, select a group and an available server in that group, then set traffic, validity and device count. There is no protocol selection: the bot applies the logical key to every eligible inbound on the selected server. Traffic `0` means unlimited, and `0` days means no expiry.

In an active key's card, the first button, **📋 Показать подписку (Show subscription)**, opens the same QR code, copyable link and instructions that the user sees. It is available when the subscription is configured, unexpired and has traffic remaining. **⬅️ Назад (Back)** returns to that key's card; **🈴 На главную (Home)** opens the admin menu.

For a ready key, **📋 Изменить тарифный план (Change plan)** completely reissues its terms: it assigns a new plan, validity period, traffic allowance and device count from the current time, and resets used traffic. Choose any ordinary plan in the current group, including hidden plans, or **🛠 Произвольный тариф (Custom plan)** to enter individual values. The bot asks for confirmation before applying the change. This differs from an ordinary paid renewal, which accumulates validity and the final traffic allowance.

**📅 Продлить (Renew)** changes only the key's validity, including **«Без срока» (No expiry)** when you enter `0`. Used traffic, the current limit and the VPN panel counter are not reset. To reset usage separately, use **🔄 Сбросить трафик (Reset traffic)**.

The key card shows its current plan and effective device count, including an individual value for a custom plan.

The upper traffic limit of an existing key cannot be changed separately. To start a new allowance, change the plan; to reset only usage, use **🔄 Сбросить трафик (Reset traffic)**.

If a user has blocked the bot in Telegram, the admin panel shows that status. This alone does not disable VPN access: access changes only through administrator actions on the user or their keys.

### User messages and support

On a user card, **💬 Написать (Write a message)** opens a quick conversation with the customer.

An administrator can send text or a file of any format in one message, such as a PDF, text document or archive. Photos, videos, GIFs, audio, voice messages, video messages, stickers and Live Photos are also supported. Captions and formatting are preserved. Users have the same options when opening a support request or replying.

If a contact, location or poll is sent instead of supported content, the bot asks for a suitable message. You can retry immediately.

The user receives a bot message with **💬 Ответить (Reply)**. Their reply goes to the administrator who started the conversation.

Users can also initiate support if the home page has **💬 Написать в поддержку (Contact support)** enabled or by using `/support`. User-initiated requests go to all administrators. The first administrator to reply takes ownership; later user replies go only to that administrator.

The home-page **💬 Написать в поддержку (Contact support)** button is hidden by default. Enable it through home-page button customization in YaAdmin / Yadreno Admin.

The screen asking users to enter a support request and the support status messages can be edited through YaAdmin using `/yaa` directly on the open screen. Back/cancel buttons and support correspondence work automatically.

The request card delivered to the administrator after the user's message can be customized through **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**: change its text, media and buttons, or add actions tailored to the particular request. Describe the action and the conditions for showing it. The user's original message or file arrives separately; card changes apply to new support messages.

## Plans

In **Тарифы (Plans)**, administrators can:

- create a plan;
- set its name, duration, price, traffic allowance and device count;
- select its group;
- enable or hide it;
- change an existing plan's parameters.

A hidden plan is not offered to buyers, but an administrator can use it when fully reissuing a key in the same group.

Enter `0` for the duration to offer a plan with **Без срока (No expiry)**, or for traffic to offer **Безлимит (Unlimited)** traffic.

Each group has an internal **Произвольный тариф (Custom plan)**. Buyers do not see it, it cannot be selected for a trial, and it is not editable in the general plan list. Administrators use it only for manual issuance or reissuance. Users can later renew such keys using an ordinary active plan in the same group.

A plan has one price in the bot's common base currency: RUB by default, with an option to switch to USD. Separate manually entered prices per currency are not used. The bot calculates RUB, USDT, Telegram Stars and connected payment-method currencies using coefficients from **Оплаты (Payments)**. The plan card shows calculated prices in all currencies currently available for payment, just like the plan list on the home page. A currency is not repeated for multiple providers. Prices omit unnecessary zeros, such as `1` instead of `1.0` and `1.5` instead of `1.50`.

## Plan and server groups

Groups separate plans and servers, for example into basic and premium access.

Administrators can:

- create a group;
- assign a plan to a group;
- assign a server to a group;
- control which servers are available for a plan;
- independently enable or disable **Автосброс трафика 1-го числа (Automatic traffic reset on the 1st)** for each group.

If a paid plan has one available server, the bot can issue or configure its key automatically. If there are several servers, the user selects one in the bot.

If initial setup fails for a trial or purchased subscription, the bot saves the
key and tries again about every five minutes for up to one hour. Time spent
waiting for the customer to choose a server is excluded. The subscription keeps
its original expiry. The customer does not need to pay again.

On success the bot sends the key in Telegram. If setup still fails after an
hour, the customer receives instructions and every administrator receives an
alert with a **👤 Профиль пользователя (User profile)** button, even when payment
alerts are off. Open the profile, match the key number and check whether the
server is available for that plan. Once the issue is resolved, ask the customer
to open **🔑 Мои ключи (My Keys)**, select that key and press **⚙️ Настроить
(Configure)**. The website and Mini App show the status and setup action in
subscription details. After the hour ends, each click starts one attempt.

To delete a group, open **Оплаты → Группы тарифов (Payments → Plan groups)**, select the group and confirm **🗑️ Удалить группу (Delete group)**. Its plans and servers move to **Основная (Main)**. Existing keys keep their server, expiry, traffic allowance and device limit. Renewals and plan changes use the main group's plans. Orders placed before deletion keep their purchased terms.

Automatic reset is no longer a bot-wide setting. In a group with first-of-month resets enabled, active keys receive their current plan's allowance again, while usage and notification thresholds are reset. A custom key receives its saved individual allowance. Unlimited keys remain unlimited, but their usage counters also restart. Groups without automatic resets continue accumulating purchased allowances as before.

You can therefore offer accumulating traffic plans and monthly allowance plans simultaneously in different groups. Enabling automatic reset for an accumulating group really does replace its unused remainder with the current plan's allowance on the first day of the month.

### Linking to a main subscription

The group card includes **🔗 Привязка к подписке (Link to a subscription)**. For example, sell an unlimited monthly key in one group and a separate traffic allowance key in another, then include the second key's servers in the first key's subscription.

This setting belongs to the additional key's group. Select the group in which the bot should look for a subscription to link to, or **Не привязывать (Do not link)**. After an ordinary purchase and issuance of the additional key, the bot checks the same user's eligible active keys in the selected group:

- if none are eligible, the purchase still completes and the new key remains separate;
- if exactly one is eligible, the bot links the new subscription automatically;
- if several are eligible, the user selects one after issuance or presses **Продолжить отдельно (Continue separately)**.

If the bot finishes issuing a key on its own after an interruption and several subscriptions qualify, the new key stays separate.

The Mini App uses the same group setting. **Основная подписка (Main subscription)** selection appears after a completed purchase, trial issuance or replacement of an unlinked key. With several options, choose **Привязать (Link)** or **Оставить отдельно (Keep separate)**. The ordinary subscription card has no separate merge button. Linking adds servers to the shared URL but does not combine the two keys' validity periods or limits.

The Telegram selection screen shows the first 50 eligible keys. For longer lists, you can ask the Customizer to add search or pagination.

The additional key stays in **«Мои ключи» (My keys)** with its own link and QR code. It can be purchased, renewed, replaced or deleted separately.

Linking applies only to new issuance and replacement of a key that is not yet linked. If a user first buys the additional key and later buys an eligible key in the selected group, the bot does not search for older keys automatically. Changing the lookup group or disabling linking also leaves existing links unchanged. Use the Customizer for a tailored workflow.

You can form chains across several groups, but cannot choose the same group or create a cycle; the bot rejects that configuration. The target key must be on a server running official 3X-UI 3.4.0 or later. Servers on 3.3.x remain supported for ordinary keys, but cannot receive linked subscriptions in this workflow.

## Trial subscription

The standard **Пробная подписка (Trial subscription)** section controls the main trial offer. You can:

- enable or disable the main offer;
- select an ordinary active or hidden plan;
- edit the shared trial confirmation page.

The standard home-page button shows only the main offer. It appears when the offer is enabled, a plan is selected, and the user is still eligible. The group's internal **Произвольный тариф (Custom plan)** cannot be selected.

Through **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**, create additional trial offers using other ordinary plans and add dedicated buttons. Place several direct buttons on a page or create an informational page listing the offers. There is no ready-made system screen that automatically lists every trial; its contents and presentation are chosen by the administrator.

All new offers use one of two modes:

- **Один пробник на пользователя (One trial per user)** — the first activation makes every other offer unavailable. This is the default.
- **Один пробник в каждой группе тарифов (One trial per plan group)** — the user can activate only one offer within a group, but an offer in another group remains available.

To change the mode, ask Yadreno Admin to enable the option you want. In per-group mode, users can take a trial in groups they have not used. Switching back to one trial per user counts any previous activation. Users who took a trial before group mode became available remain ineligible for another trial in any group.

All offers share one editable confirmation page. A plan with `0` days or `0` GB issues a true **Без срока (No expiry)** or **Безлимит (Unlimited)** key. If VPN-panel setup temporarily fails after confirmation, the created key remains in **Моих ключах (My keys)** for another setup attempt; a second trial is not issued.

## Payments

In **Оплаты (Payments)**, administrators manage available payment methods. The Russian-language video below the heading shows how to accept card and SBP payments with Platega.

Supported methods:

- **Telegram Stars**;
- **Crypto Pay through @CryptoBot**;
- **USDT through Ya.Seller**;
- **TG Payments**;
- **ЮКасса (YooKassa)**;
- **WATA**;
- **Platega**;
- **Cardlink** for Telegram and **cardlink-web** for the website;
- **NOWPayments, Stripe, PayPal, PayTabs and MyFatoorah**;
- **user balance**;
- **demo payment**, when needed to check workflows.

For each method, the admin panel provides the relevant controls: enable or disable payments, enter connection details from the provider account, and check current status.

### Cardlink for Telegram and the website

**Cardlink**, **Telegram Stars** and **TG Payments** are available in the bot and
the Mini App. Customers on the standalone website use **cardlink-web**, including
those who signed in with Telegram.

To accept new website payments, open **Payments → cardlink-web**, enter the
website shop ID and API token, then enable payments. On installation or upgrade,
this card starts disabled with empty credentials. Both cards accept payments
from 10 RUB. Website invoices issued before the upgrade continue to use the
original **Cardlink** shop credentials.

### Method visibility in administration

Russian installations initially hide the five new providers and show direct
YooKassa. Other installation languages show the new providers and hide direct
YooKassa. Ya.Seller is initially hidden in every language; other methods, including
TG Payments, remain visible. Ask the Customizer or Yadreno Admin, for example:
“Show Stripe in the administrator's Payments section.”

Hiding a card does not disable payments, hide an already connected method from
customers or prevent checking existing invoices. Use the method's enable switch
to stop new payments. A full customization reset restores visibility for the
installation language while keeping connection details and enablement.

### NOWPayments, Stripe, PayPal, PayTabs and MyFatoorah

Open the provider card in **Payments**, fill in its fields, set the required rate
in **Currency and rates**, then enable payments. New methods start disabled.

| Provider | Connection details | Invoice currency |
| --- | --- | --- |
| NOWPayments | API key, account email and password | USD |
| Stripe | Secret API key | USD |
| PayPal | Client ID, Client Secret and Live or Sandbox environment | USD |
| PayTabs | Profile ID, Server Key and account region | USD |
| MyFatoorah | API token, region and matching account currency | Account currency |

These payment methods require no dedicated domain or incoming notifications. Use credentials for the selected provider environment. With PayTabs, the buyer returns to the bot manually after paying. The order completes once it is paid in full.

MyFatoorah supports AED, SAR, QAR, EGP, BHD, KWD, OMR and JOD. Selecting a region
fills its currency; check it against the account. BHD, KWD, OMR and JOD use three
decimal places, the others two. Enter the fixed rate in the direction shown by
the bot. A new rate affects new invoices only. Installation language never changes
the RUB/USD base currency by itself.

### TG Payments

TG Payments connects a payment provider through Telegram. Obtain the selected
provider's token through BotFather, save it in **TG Payments**, and choose RUB or
USD as supported by that connection. Enable the separate receipt option for
YooKassa with RUB; it can be disabled for other connections and does not apply to
USD. Direct YooKassa is configured separately. Updates preserve previous settings
and invoices; changing currency or receipt mode affects new invoices.

### Crypto Pay through @CryptoBot

Crypto Pay is configured separately from Ya.Seller:

1. Open @CryptoBot → **Crypto Pay** → **Create App** and obtain the app API token.
2. In your bot, open **Оплаты → Crypto Pay → Изменить API-токен (Payments → Crypto Pay → Change API token)** and send the token. The bot deletes the message and masks the saved token.
3. Press **Включено (Enabled)**.

A RUB or USD invoice is valid for 60 minutes. The buyer selects a coin in Crypto Pay. You do not need to configure per-coin exchange rates or a webhook. The bot checks payment automatically during the first 30 minutes. While the invoice is valid, the buyer can also press **✅ Я оплатил (I have paid)**.

You can still check existing invoices after disabling Crypto Pay. If the bot will not let you replace the token, wait for active invoices to be paid or expire. If a check fails temporarily, try again later.

Ya.Seller remains functional. Its card is hidden by default regardless of enablement;
ask the Customizer or Yadreno Admin to show it when you need to change its connection.

To connect Platega, contact **@platega_connect_manager** and **make sure to mention promo code `PLUSHKIN`**: it gives a **1% fee reduction for each payment method**. A ready-to-send Russian message is: «Хочу подключить Platega по промокоду PLUSHKIN» (I would like to connect Platega using promo code PLUSHKIN).

After connecting, enter the **Merchant ID** and **API key** from your account. Leave **Callback URL** in the Platega panel empty: the bot checks payment status itself.

The bot creates and checks Platega payments through `https://api.payplatform.cc`. If Platega support suggests another address, ask **🤖 Yadreno Admin** to change the base URL. Leave out `/v2/transaction/process`. Verify the address with the provider because the bot sends your API key there.

Payment API requests allow 5 seconds to connect and 15 seconds for the entire attempt, including the connection. Ask **🤖 Yadreno Admin** to change either limit. The new limits apply to all built-in payment APIs starting with the next request. Higher limits can mean longer waits during an outage.

**💱 Валюта и курсы (Currency and rates)** shows the current base currency and fixed conversion coefficients. Each coefficient means `1 base currency = X payment currency`. For example, with a USD base, set the RUB, USDT or Stars amount corresponding to `1 USD`. These coefficients serve the relevant payment methods and price previews. Crypto Pay receives the base RUB/USD amount directly and needs no per-coin rate.

RUB is the default base currency. To switch to USD:

1. Press **💵 Сменить базовую валюту на USD (Change base currency to USD)**.
2. Enter the transition rate in the displayed direction, for example the number `90` for `1 USD = 90 RUB`.
3. Review the preview of plan prices, total user balances, referral earnings and the number of unpaid invoices to cancel.
4. Press **✅ Переключить на USD (Switch to USD)**.

Before changing the currency, the bot creates and verifies a database backup. Plan prices, current user balances and current referral earnings are recalculated automatically. Other currency coefficients are carried over so that switching the base alone does not immediately change RUB, USDT or Stars invoice amounts. You can edit the coefficients afterward.

Unpaid invoices are canceled and their reserved promo codes released. Active Crypto Pay invoices are first checked and deleted through the provider; if payment is detected, ordinary issuance or crediting completes first. If status or invoice deletion cannot be confirmed, the currency stays unchanged. If another provider has already confirmed payment or the bot is issuing access, switching is temporarily unavailable; wait for processing to finish. Historical paid operations are not recalculated and retain their original currency in reports.

To change an ordinary coefficient, enter a positive number with a decimal point or comma. The new coefficient applies only to new invoices; existing invoices retain their original calculation. Automatic online rate updates do not change invoice amounts.

When payment notifications are enabled, administrators receive a message for every successful purchase, renewal or user top-up. It includes the user, plan or credited amount, actual amount paid, payment method, applied promo code or coupon, and key operation details.

## User balance

Balance can be used for purchases inside the bot when that method is enabled.

Administrators can:

- manually credit a user's balance;
- debit it;
- view it on the user card;
- allow key purchases using balance.

If a user pays part of the price with balance, the remainder can be paid through another available method when that workflow is enabled.

Self-service top-ups are not part of the standard menu. They can be added through YaAdmin / Yadreno Admin customization. The user specifies the amount to credit and selects a payment method; the bot creates and checks the invoice. Balance cannot be used to top up itself. If a promo code reduces the payment, the user still receives the full amount they requested to credit.

## Broadcasts and notifications

In the broadcast editor, ask Yadreno Admin to draw a photo and place it in the draft. Check the caption and image in the preview before launching the broadcast.

Under **Маркетинг (Marketing)** → **Рассылка (Broadcast)**, prepare content for users:

- write text;
- add a photo with a caption;
- send or forward a native Telegram poll;
- preview the content;
- select recipients;
- start sending.

Text and photo captions support page placeholders. For example:

```text
Hello, %user_name%! Invite friends using your link: %referral_link%
```

Example output with fictional data:

```text
Hello, Anna! Invite friends using your link: https://t.me/ExampleBot?start=ref_demo
```

Each recipient sees their own name and referral link. The referral program must be enabled. Both the ordinary preview and the `/yaa` editor preview show data for the administrator opening them.

Values depend on the message context: an ordinary broadcast is not associated with a particular key or payment, so placeholders requiring that data are empty. The bot validates placeholder names and parameters when saving. Poll text is shared by all participants.

Open **🔘 Инлайн-кнопки (N) (Inline buttons)** and select the buttons you want. A green circle marks a selected button. Text and photo broadcasts show one button per row in home page order, followed by buttons saved through `/yaa` just for broadcasts. The picker needs no typed address.

The selection survives sending, replacing text or photos, and restarting the bot. Polls go out without buttons. The next text or photo uses the same selection. Check **👁 Превью (Preview)** before sending. Recipients may see different buttons depending on eligibility, for example for a free trial.

Changes to a home button’s label, color, icon or action carry over automatically. Fields you explicitly changed through `/yaa` for broadcasts keep those changes. You can ask the editor to restore the home appearance, put two buttons side by side or add a link.

Recipient conditions are independent. Enable several to combine them with **AND**. With none selected, the broadcast targets all available users. Conditions cover users with active keys, without active keys, who never purchased, with expired keys, and who took a trial. **«Никогда не покупали» (Never purchased)** means no successful paid purchase or renewal, so combine it with **«Брали пробный период» (Took a trial)** to target trial users who have not subsequently paid.

Recipient count updates after each toggle. If nobody matches, the screen states that the broadcast cannot start and provides no send-confirmation buttons.

On the same screen, send `/yaa` and describe the desired text, photo caption, poll, style and recipient conditions. Follow-up instructions need no repeated command. Changes are saved in a separate draft and do not affect the working broadcast until you press **💾 Сохранить (Save)** or **🚀 К запуску (Prepare to send)**. To start with voice, send `/yaa` without text, then send a voice message, audio recording or text after the invitation. Voice can also continue an existing editor conversation.

**🚀 К запуску (Prepare to send)** displays a real Telegram preview but sends nothing yet. Sending starts only after the second button, **✅ Разослать N (Send to N)**. Changes to the text, selected conditions or recipient count require fresh confirmation.

Create a poll directly in the bot conversation or prepare it in Saved Messages, a group or a channel. Closed polls and forwarding-protected messages are rejected. Ordinary polls, multiple-answer polls and quizzes are supported.

If an imported poll has no votes, the bot automatically prepares a clean copy under its own identity. If votes already exist, you can restart counting without showing the source, or retain results with a visible source. All recipients participate in one shared poll.

The bot warns before sending a non-anonymous poll. For a clean poll, the final report includes **🛑 Закрыть опрос (Close poll)**. A poll with a retained source must be closed where it was created.

During sending, **🛑 Остановить рассылку (Stop broadcast)** stops the process gracefully: a send already in progress finishes, no new messages are sent, and the bot shows the final report.

The notifications section lets you configure key-expiry reminder text. The bot inserts current user and key data when sending.

Key-expiry and traffic-remaining reminders support all `%key(field=...)%` placeholders. For example, `Time remaining: %key(field=time_left)%` produces `Time remaining: 2 дн., 13 ч., 29 мин.` (2 days, 13 hours, 29 minutes with the default Russian unit labels), while `%key(field=days_left)%` gives complete days. The Customizer can change day, hour and minute labels. Older `%key_name%`, `%key_days_left%` and Russian aliases continue to work.

Common page placeholders, including `%referral_link%`, also work in key-expiry, traffic-remaining, new-referral and referral-purchase notifications. The personal link belongs to the notification recipient; the new referral or buyer name refers to the person being reported. Saved texts and older Russian placeholder names remain supported.

## Promo codes and coupons

**Маркетинг (Marketing)** offers two discount tools.

**Промокоды (Promo codes)** are reusable campaign and partner codes. Reuse applies across different customers: one user can successfully use the same code only once. Share a code as text or as a promotional link such as `https://t.me/<bot>?start=pr_<CODE>`. Following the link saves the code for the next purchase or renewal.

Under **Маркетинг (Marketing)** → **Промокоды (Promo codes)**, you can:

- add a code;
- set a discount from 0 to 100%;
- set an expiry date;
- set a total redemption limit across different users or leave it unlimited;
- enable or disable the code;
- open its card and copy the promotional link.

A 0% discount tracks visits and purchases without changing the price. A 100% discount makes a purchase or renewal free; no external invoice is created.

A code is used only after successful payment completion or successful free issuance with a 100% discount. Canceling an unpaid invoice does not consume the user's eligibility: its reservation is released and the code can be used again. After successful use, the code is cleared from the active payment and does not affect subsequent payments.

**Купоны (Coupons)** are single-use codes. Give one to a customer or partner, or use them in a channel giveaway. Users enter them in the same field as promo codes.

The promo-code/coupon input screen and the result of checking a code or promotional link can be edited through YaAdmin using `/yaa` on that screen. Back buttons and code verification work automatically.

The **🎟 Ввести промокод (Enter promo code)** button appears on purchase and renewal screens only if at least one available promo code or coupon exists: enabled, unexpired and below its redemption limit.

Under **Маркетинг (Marketing)** → **Купоны (Coupons)**, you can:

- open **Автовыдача при покупке (Automatic issuance after purchase)**;
- open **Автовыдача не продлившим ключ (Automatic issuance to users who did not renew)**;
- generate a batch of single-use coupons.

The main screen shows whether each scenario is enabled. Inside a scenario, select **Включено | Выключено (Enabled | Disabled)**. Each has all-time statistics — issued, redeemed, active, expired and conversion — plus its own discount and lifetime settings.

**Автовыдача при покупке (Automatic issuance after purchase)** runs after any successful paid purchase, renewal or internal balance top-up. It does not issue a coupon after free access with a 100% promo discount, a trial, demo payment or a zero-payment operation.

The user receives one coupon after payment. For a new key purchase, the payment confirmation shows the code and discount before the key is issued. Through **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**, you can ask to show the coupon at key delivery or send it in a separate message. Use `%payment_coupon%` for the formatted block. For your own text, use `%payment_coupon(field=code)%` for the code, `%payment_coupon(field=discount_percent)%` for the discount and `%payment_coupon(field=lifetime_days)%` for the lifetime in days.

**Автовыдача не продлившим ключ (Automatic issuance to users who did not renew)** is disabled by default. It sends a coupon to a customer whose keys have all expired and who has no active or perpetual key. Set a delay of 1–30 complete days, with 7 days as the default. The screen also shows how many deliveries are pending.

Enabling the scenario starts tracking only new customer departures. Historical expirations and periods while the feature was disabled do not become a delayed broadcast. Before sending, the bot rechecks the user's keys; if the customer has returned, delivery is canceled. A future departure can make them eligible for one coupon again.

Customize this message, its media and buttons through **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**. By default it has separate **🔑 Мои ключи (My keys)** and **🈴 На главную (Home)** buttons.

The coupon generator asks for discount, lifetime and quantity in sequence, then returns all generated codes as one copyable block.

## Editing text

Under **Настройки бота (Bot settings)** → **✏️ Редактирование текстов (Edit text)**, change the main texts without restarting the bot.

The ordinary admin panel edits:

- home-page text;
- help text;
- pre-payment text;
- trial subscription text;
- the referral page;
- key-expiry notification text;
- key-delivery text;
- links and labels for **Новости (News)** and **Поддержка (Support)** buttons.

The editor shows a preview. To save a new version, send text or media with a caption in the chat. Use **🗑 Удалить медиа (Remove media)** to remove media.

Payment methods in the Mini App and website use the same names as the corresponding bot buttons. Through **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**, rename these buttons, including extension payment methods. Purchase and renewal have separate labels; specify that both screens should match if needed. New names appear when plan selection next loads; there is no need to rename methods separately in the standard web interface.

### Placeholders: what to write and what the user sees

A placeholder is a variable replaced with data when the bot displays a page or sends a message. Use the English forms below. Examples use fictional data and default formatting: each user has their own names, amounts, dates and links, and formatting can be changed through the Customizer. Russian literals in generated output below illustrate the default interface; their meanings are explained in English.

The editor's help provides examples for the selected text. Placeholders also work in button labels, and link placeholders work in URL-button addresses when the required data is available. Ready-made multiline blocks are primarily intended for message text.

| Template | Purpose | Example output |
| --- | --- | --- |
| `Hello, %user_name%!` | Recipient's name | `Hello, Anna!` |
| `%user_username%` | Telegram username, if set | `@anna` |
| `ID: %telegram_id%` | Recipient's Telegram ID | `ID: 123456789` |
| `%bot_username%` | Bot username without @ | `ExampleBot` |
| `%page_key%` | Current page identifier | `main` |
| `Member since %user_registered_at%` | Registration date | `Member since 2026-09-01` |
| `Balance: %user_balance%` | Current balance | `Balance: 150 ₽` |
| `Total keys: %keys_total%` | Key count | `Total keys: 3` |
| `Active: %keys_active%` | Active keys | `Active: 2` |
| `Inactive: %keys_expired%` | Other keys | `Inactive: 1` |

**Plans and referrals.** `%tariffs%` displays a list without a heading, for example:

```text
• Месяц — 199 ₽
• Год — 1990 ₽
```

Here the saved plan names mean Month and Year. `%tariffs(group_id=1)%` lists only group 1, for example `• Месяц — 199 ₽`. Substitute the required group number. If no plans match, the list is empty; price formatting depends on configured currencies. To omit plans from the text, omit the placeholder; no separate marker is needed.

`Invite friends: %referral_link%` → `Invite friends: https://t.me/ExampleBot?start=ref_demo`.
`%referral_stats%` shows enabled levels and, for monetary rewards, the balance. Example for one level:

```text
✅ Уровень 1 (10%): 3 чел. — 60 ₽

💰 Ваш баланс: 150 ₽
```

This means Level 1 (10%): 3 people — ₽60; your balance: ₽150. With day-based rewards, an amount is replaced by a duration such as `3 дн.` (3 days). The referral program must be enabled and the user known to the bot. Without that data, the link and statistics are empty.

**Current key.** These values are available on the key card and delivery screen, in each key-list row, and in expiry and traffic-remaining notifications. An ordinary broadcast does not select a key automatically.

| Template | Purpose | Example output |
| --- | --- | --- |
| `Number: %key(field=id)%` | Key number | `Number: 42` |
| `Key: %key(field=name)%` | Key name | `Key: Home` |
| `%key(field=status)%` | Status indicator | `🟢` |
| `%key(field=traffic)%` | Used traffic and limit | `10.00 GB из 100.00 GB (10.0%)` — 10 GB out of 100 GB |
| `Until: %key(field=expires_at)%` | Expiry date | `Until: 2030-01-03` |
| `Server: %key(field=server)%` | Server name | `Server: Germany` |
| `Plan: %key(field=tariff)%` | Plan name | `Plan: Month` |
| `Devices: %key(field=device_limit)%` | Device limit | `Devices: 3` |
| `Days left: %key(field=days_left)%` | Remaining days | `Days left: 2` |
| `Time remaining: %key(field=time_left)%` | Days, hours and minutes | `Time remaining: 2 дн., 13 ч., 29 мин.` — 2 days, 13 hours, 29 minutes |

The expiry date is not the remaining duration. For a perpetual key, the date and remaining-time fields show `Без срока` (No expiry), while days left is empty. After expiry, remaining time is zero. In notifications, the day count is calculated at check time and detailed remaining time at message preparation. Sent text does not update itself.

`%keys_list%` shows the user's complete key list with each row's saved formatting. Example for one key:

```text
🔑 Домашний
🟢 · 10.00 GB из 100.00 GB (10.0%)
📅 До 2030-01-03
📍 Германия
```

This shows the Home key, 10 GB used out of 100 GB, valid until 2030-01-03, on the Germany server.

**Links and buttons.** On key delivery, `%key_copy%` shows `https://vpn.example/sub/demo` as copyable monospace text, while `%key_link%` shows the same address as a regular link. If Web/Mini App is enabled, ask the Customizer to add an **«Добавить в INCY» (Add to INCY)** button or one for another supported app. For INCY, the complete URL-button address is `%client_import_url(client=incy)%`. It opens a page that hands the subscription to the app; the browser may require another **«Открыть INCY» (Open INCY)** click. The generated link is private, just like the subscription. The button is hidden when Web is disabled or outside delivery of a specific subscription.

URL forms encode addresses when inserted **into a parameter of a button URL**:

| Button URL with placeholder | Example resolved URL |
| --- | --- |
| `https://app.example/import?url=%key_link_url%` | `https://app.example/import?url=https%3A%2F%2Fvpn.example%2Fsub%2Fdemo` |
| `https://app.example/share?url=%referral_link_url%` | `https://app.example/share?url=https%3A%2F%2Ft.me%2FExampleBot%3Fstart%3Dref_demo` |
| `https://app.example/pay?url=%payment_link_url%` | `https://app.example/pay?url=https%3A%2F%2Fpay.example%2Finvoice%2Fdemo` |

In ordinary page text, URL forms show the unencoded address. For a button opening the subscription directly, `%key_link%` → `https://vpn.example/sub/demo` is sufficient. Likewise, ordinary referral or payment links can serve as complete button URLs. `https://`, `http://` and `tg://` are allowed.

**Payments and coupons.** A related payment is required. Coupon values appear only after a coupon has already been issued for that payment; a placeholder does not issue a new one.

| Template | Purpose | Example output |
| --- | --- | --- |
| `%payment_provider%` | Payment method | `ЮKassa` |
| `%payment_tariff%` | Plan being paid for | `Месяц` (Month) |
| `Amount due: %payment_amount%` | Amount with currency | `Amount due: 199 ₽` |
| `%payment_link%` | Payment URL | `https://pay.example/invoice/demo` |
| `Code: %payment_coupon(field=code)%` | Issued coupon code | `Code: GIFT15` |
| `Discount: %payment_coupon(field=discount_percent)%%` | Discount; the template adds the % sign | `Discount: 15%` |
| `Valid for %payment_coupon(field=lifetime_days)% days` | Coupon lifetime | `Valid for 7 days` |

Instead of individual values, `%payment_coupon%` displays a ready-made block:

```text
🎫 Купон на следующую покупку

Скидка: 15%
GIFT15
```

This means Coupon for your next purchase; discount: 15%; code: GIFT15.

The automatic message for users who did not renew uses different values: `Code: %promo_code%` → `Code: RETURN15`, `Discount: %promo_discount%%` → `Discount: 15%`, and `Until: %promo_expires_at%` → `Until: 10.01.2030`.

**Placeholders in saved texts.** Older Russian names still work. For example, `%ключ_имя%` and `%key_name%` show the key name, while `%ключ_дней_до_окончания%` and `%key_days_left%` show the number of complete days left. To omit the plan list from your text, remove `%tariffs%`. The older `%no_tariffs%` and `%без_тарифов%` do not affect the list.

Some ready-made blocks only work on their own page. For example, `%profile%` can show the user's name, Telegram ID and balance on the profile page and be empty on a new page. For new text, choose individual values from the tables above. To edit a support message or check result, use `/yaa` on the relevant screen.

When required data is absent, a known placeholder becomes empty but surrounding words remain. For example, `Key: %key(field=name)%` becomes `Key: `. Unknown names remain visible on rendered pages; the broadcast editor rejects unknown names and invalid parameters when saving.

The **Мои ключи (My keys)** page, key cards, key-operation statuses, payment-method plan selection, payment QR screen, payment-check statuses, crypto-payment handoff, balance-payment screen, demo-payment screen, user-facing payment-method buttons and additional informational pages are customized through YaAdmin / Yadreno Admin. See [YAADMIN_GUIDE.en.md](YAADMIN_GUIDE.en.md).

## Referral program

Under **Маркетинг (Marketing)** → **Реферальная система (Referral program)**, administrators can:

- enable or disable the program;
- choose a reward type;
- configure levels;
- change the percentage or bonus-day count;
- manage balances and individual multipliers on user cards.

An individual multiplier scales the base percentage of every enabled level. With a base of `30%`, `5.0x` gives an effective `150%`, while `1.25x` gives `37.5%`. The value is not capped at `100%`: to obtain `50%` from a base of `10%`, set `5.0x`.

Users see effective percentages including their personal multiplier on their referral page. Admin level settings still show base percentages, while user cards show the multiplier `x`. Balance rewards are rounded to the smallest monetary unit; day rewards are rounded upward to a whole day.

The entire program and each level use the standard **Включено | Выключено (Enabled | Disabled)** pair. The colored indicator shows the selected state.

A disabled level is hidden from users and excluded from calculations.

## Traffic accounting

The bot tracks key traffic and shows it to users and administrators.

Administrators can:

- inspect a key's traffic usage;
- set a plan allowance;
- fully reissue a key under an ordinary or custom plan;
- reset used traffic;
- start panel synchronization.

If a key exhausts its allowance, the bot can restrict access and show a clear message to the user.

Paid renewals remain cumulative: finite validity is extended and a limited plan's traffic allowance is added to the current upper limit. Buying an unlimited plan makes the corresponding validity or traffic unlimited. Renewing a perpetual key with a finite plan starts its new period at payment time; a perpetual plan keeps it without expiry.

## Panel synchronization

The admin panel helps reconcile bot and VPN-panel data.

Available actions:

- export bot data to the panel;
- import current panel state into the bot;
- clean up extra panel entries;
- remove bot keys that are already absent from the panel.

Both synchronization directions first perform a check only. The preview lists, per server, how many keys will be created or updated, validity/traffic changes, skipped entries and errors. Nothing changes until **✅ Применить изменения (Apply changes)** is pressed. If no changes are needed, no apply button appears.

After confirmation, the bot fetches fresh panel data and applies only the key set shown in the preview. While applying, new key creation, renewal, movement, replacement and deletion wait for completion. Page viewing, payments and other bot sections continue working. If another manual synchronization is already running, a second is not queued; the bot asks you to retry later.

Importing **from the panel into the bot** transfers only validity and traffic state. The plan, blocking, device count, access state and key placement retain their bot settings. Historical usage never decreases; unlimited traffic and perpetual validity are recognized correctly. An expired key changes only if the panel actually renewed it or made it perpetual.

If you add a panel that is too old for device mode while that mode is enabled, existing keys keep their limits. To issue new keys on the panel, update 3X-UI to version 3.7.0 or later.

Ordinary synchronization does not delete unrelated or orphaned panel clients. Use the separate **Очистить панель (Clean panel)** action with its own confirmation.

## Deleting keys

Delete a key from the user card or key card.

If the server is reachable, the bot deletes the key both locally and on the panel. If it is unreachable, the admin panel warns and offers forced deletion only for cases where the server is permanently lost.

## Telegram bottom buttons

Through **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**, request buttons below the input field for **«Старт» (Start)**, **«Мои ключи» (My keys)**, **«Поддержка» (Support)** or other available user commands. Ordinary page buttons remain. Every `/start` sends a separate message with the keyboard and retains it in the chat; its text is also customizable. Navigating home by button does not repeat this message; without a configured keyboard, there is no extra message. No restart is needed. Buttons act as their corresponding commands even during data entry. See [YAADMIN_GUIDE.en.md](YAADMIN_GUIDE.en.md#telegram-bottom-buttons).

If your bot can use custom emoji, send the emoji or its ID to the Customizer
and specify the bottom button's label. You can also use that label to ask for a
replacement or removal of the icon. Send `/start` to see the change.

Clearing the setting, including during a full reset, stops keyboard installation and interpretation of its labels as commands. An already displayed keyboard is not explicitly removed.

## Resetting customization

The hidden `/custom_reset` command in the bot chat restores Telegram and Web/Mini App customization to the installed version's defaults. Send it as an administrator, review the actions, press confirmation, then send the exact phrase displayed in your interface (`СБРОСИТЬ КАСТОМЫ` in Russian).

It resets custom texts, pages, routes and extensions, plus the published Web design, unpublished edits, preset and initial theme. The editor bar updates with the bot independently of the design. Before resetting, the bot creates backups and reports their locations.

Users, subscriptions, payments, history, website connection, domain and HTTPS are preserved. After success, reopen the Mini App or reload the website. If an error stops the operation, use the completed stages in the report: some changes may already have been applied. This command resets all customization together; ordinary bot updates continue preserving it.

## Backups

Open **Настройки бота (Bot settings) → 🧰 Техничка (Maintenance) → 📦 Создать бэкап (Create a backup)**. The bot builds an archive and sends it privately to you. Its name includes date and time, and its caption identifies manual creation. Daily archives still go to all administrators. Local copies are kept for seven days.

If you are moving servers, open **Как перенести бота на новый сервер (How to move your bot to a new server)** in Maintenance for a Russian-language walkthrough.

Manual and daily backups include bot data and settings, customizations, extensions, website and Mini App design, and available VPN-panel backups. If the bot could not back up a panel, the archive caption says so.

When moving to another server, set up the server environment and HTTPS certificates separately. This also applies to backups made before updates or customization resets.

Files users upload through website or Mini App forms are excluded, even if an extension saved them long term. Attachments already sent to support remain accessible through Telegram correspondence.

New archive messages include **📥 Загрузить или восстановить этот бэкап (Download or restore this backup)**. It also works after moving the same Telegram bot to another server:

1. Install and start a compatible version there with the same bot token and administrator access. Stop the previous bot instance.
2. In the previous chat, press the button below the desired archive. The bot downloads it from Telegram and validates it, even if the destination has no local copies.
3. Review what will be restored. **✅ Восстановить (Restore)** replaces current data with the selected copy and restarts the bot. All later changes to that data will be lost. **❌ Отмена (Cancel)** leaves working data unchanged.
4. Wait for the result message. After a move, run **«Подключить сайт и Mini App — домен и HTTPS» (Connect website and Mini App — domain and HTTPS)** in the installer, then check the website and account area.

Restoring preserves the installed bot version and its connection settings. You can continue editing the website design. VPN-panel backups stay inside the archive. The bot does not restore data on the panels themselves.

The Telegram restore button accepts archives up to **20 MB**. If the download or archive check fails, the bot keeps the current data. If a restore fails while applying changes, read the result message. There is no automatic rollback at this stage. Only archives sent with a restore button can be restored via that button.

## Updates

### Switching to the new site editor

The bot checks the published site. A standard site updates automatically even if the old editor contains an unpublished draft. That draft is discarded. Disabled web access stays disabled.

If you published custom changes, your site and bot keep running while further regular updates pause. Open **Bot settings → Maintenance → Updates** or use the reminder.

- **Migrate my site** starts the Customizer with your key and consumes tokens. Contact [@plushkinva](https://t.me/plushkinva) for reimbursement. The result may need further work.
- **Preview result** opens the draft in the Mini App when web access is configured and enabled. Check your pages, buttons and styling. Select **Refine with the agent** to request changes.
- **Publish and unlock updates** replaces your live site with the checked draft without another agent request.
- **Install the standard site** creates a backup and replaces the site and draft after separate confirmation. Users, keys, Telegram settings and extensions stay intact.

If a backup preview warns that its site is incompatible, your current site stays in place or the standard site is installed. Other data is restored from the backup. The original archive is retained.

### 1. Ordinary admin-panel update — the primary method

Open **Настройки бота → Техничка → Обновления (Bot settings → Maintenance → Updates)**, check for updates and confirm installation. Choose a stable release for routine use. If an intermediate release is required, the bot offers it first. Check for updates again after installing it.

The bot saves a backup before installation. After **«Обновление запущено» (Update started)**, wait for the result message. If the new version fails to start, the bot automatically restores the previous version and its data.

If you edited the bot's program files yourself, a routine update may stop, and a required intermediate release may overwrite your edits. If **«Обновление не началось» (Update did not start)** reports a file permission issue, the previous version keeps running. Give the message to your server administrator and retry once the permissions are fixed.

### 2. Console soft update — the standard fallback

If Telegram is unavailable or the update could not start from the admin panel, connect to the server over SSH as root and open the installer menu.

```bash
bash <(curl -sL https://raw.githubusercontent.com/plushkinv/YadrenoVPN/main/install.sh)
```

Select **2) 🔄 Мягкое обновление (Soft update)**. The installer selects a stable release, installs required releases in order and restores the previous version and data if the new version fails to start. Changes to the bot's program files will stop this update. If a newer test release is already installed, you will stay on that version.

### 3. Forced overwrite through the admin panel

If changes to the bot's files stopped a routine update and you want to restore the official version, select **⚠️ Принудительно перезаписать (Force overwrite)**. Save a separate copy of your edits to those files before confirming.

The bot creates a backup and replaces the program files. Connection settings, bot data, backups, local extensions and additional files are preserved. Required intermediate releases are installed in order. If the new version fails to run, roll back manually.

### 4. Hidden `/update` command — emergency soft update

If the usual update methods are unavailable and you have verified that you can go directly to the target version, send `/update` to the bot as an administrator. The command creates a backup but may skip a required intermediate release. Changes to the program files will stop the update. If it fails, roll back manually.

### 5. Console hard overwrite — the last resort

If the bot's files are damaged and a soft update is impossible, open the installer menu over SSH and select **3) ⚠️ Жёсткая перезапись (Hard overwrite)**. The bot stops. The installer creates a backup and restores the official files for the stable release.

Your edits to the program will be overwritten and additional files in the bot's folder may be deleted. Connection settings, bot data, backups, local extensions and logs are preserved. This method can skip required intermediate releases. If it fails, roll back manually.

### Manual rollback

1. In Telegram, open **Настройки бота → Техничка → Обновления → ↩️ Откатить обновление (Bot settings → Maintenance → Updates → Roll back update)**. If the bot will not start, open the installer menu over SSH and select **4) ↩️ Откат обновления (Roll back update)**.
2. Choose a restore point by version and creation time. Up to three recent points from the last seven days are available.
3. Check the date before confirming. **Rollback restores the bot version and its data to the time of the backup.** The bot will lose any users, payments, keys and settings changes recorded since that time. Edits to program files will also be overwritten. Bot connection settings, local extensions and data on the VPN panels are preserved.

For help updating the bot or setting up update notifications, contact Yadreno Admin.

## Logs

Under **Настройки бота (Bot settings) → Техничка (Maintenance) → Скачать логи (Download logs)**, you can:

- download the full log;
- download the error list;
- clear current logs;
- send a log to YaAdmin / Yadreno Admin for analysis.

Agent-assisted log analysis is covered in [YAADMIN_GUIDE.en.md](YAADMIN_GUIDE.en.md).

## Extensions

Open **🧩 Расширения (Extensions)** in the main admin menu to see whether loading is enabled, how many files are present and the result of the last startup.

- **Загрузка включена / Загрузка выключена (Loading enabled / Loading disabled)**. Change this setting and restart the bot for it to take effect.
- **Редактирование ядра → Запрещено / Разрешено (Core editing → Forbidden / Allowed)**. By default, the Customizer can edit the interface, settings and extensions. Choose **Разрешено (Allowed)** only if you want to let it change the program itself. Such edits may complicate bot updates. The setting takes effect immediately, including for `/yaa` and the Mini App editor. **🤖 Yadreno Admin** has separate access to the server.

If an extension has settings, select its name. Use the buttons to toggle options and send a message for other values. Saved secrets are masked and can be replaced or cleared.

If an extension page or command will not open, select **📋 Подробности (Details)** to see loaded extensions, errors and the status of scheduled tasks. Press **🔄 Обновить (Refresh)** to see the latest result. To get help from the Customizer, provide the page or extension name and the error message.

After restarting, you can type a loaded extension's command in the chat. To show it in the Telegram menu as well, the bot owner adds it through @BotFather.

## Supporting the author

**💚 Поддержка автора (Support the author)** contains payment details and links for supporting project development.

It has no effect on bot operation and exists only for voluntary support.

## Web and Mini App: everyday settings

An account without linked Telegram receives a permanent name such as «Ядрён батон 001». The name survives phone and password changes. After the user links Telegram, the account shows their Telegram name.

To change the list of names, ask the Customizer, for example, “Name new accounts without Telegram Northern Wind, Quiet Harbor or Polar Star.” Give at least three different names. The change applies to future accounts. The list survives a full customization reset. If you use a custom design, you can ask for the name to appear on the account card.

To add Telegram sign-in alongside phone/password, open the @BotFather Mini App and select your bot → **Login Widget**:

1. If **Switch to OpenID Connect Login** appears, press it.
2. Add the website's HTTPS address with a trailing `/` to **Redirect URIs**.
3. Add the same address without a path or trailing `/` to **Trusted Origins**.
4. Keep **Signing Algorithm → RS256 (Default)**.

If BotFather shows a single **Allowed URLs** list, add the addresses there. Then enable **Вход через Telegram (Telegram sign-in)** under **Настройки → Веб и Mini App (Settings → Web and Mini App)**. You do not need to enter Client ID or Client Secret in the bot. Telegram sign-in is initially disabled after updating. If a user cancels Telegram sign-in, they can sign in with their phone and password.

Ordinary Telegram sign-in opens the service account linked to Telegram. To merge accounts, the user signs in by phone, selects **Привязать Telegram (Link Telegram)**, confirms in the bot and completes the action on the website. The screen shows the resulting account and transferred number. The transferred phone number and password replace the previous website login credentials of the account linked to Telegram; balances are combined, subscriptions remain separate, and payments and support requests are retained. Replace the old referral link with the main account's link. If the response is lost, sign in again with the transferred phone/password or through Telegram.

Under **Настройки бота → Веб и Mini App (Bot settings → Web and Mini App)**, a Russian-language video below the heading shows how to launch the mini-site and Mini App on your own domain. Here you can see the current address and enable the site once its domain is connected. To connect a domain for the first time or after moving servers, open the installer menu over SSH.

1. Point a dedicated domain or subdomain at your server's IP address.
2. Select **🌐 Подключить сайт и Mini App — домен и HTTPS (Connect website and Mini App — domain and HTTPS)** and enter the domain. For automatic setup, ports 80 and 443 must be free or served by a compatible Nginx installation.
3. Wait for the confirmation that setup succeeded. Open the new account-area button and visit the site's HTTPS address.

If you use an external proxy or the wizard reports **«Требуется дополнительная ручная настройка сервера» (Additional manual server configuration is required)**, follow its instructions or give the highlighted block to your server administrator. If a working VPN connection uses port 443, plan the change first so customers keep their access. Afterwards, check the VPN, panel and subscriptions. For setup help, contact [Yadreno Admin](https://t.me/YadrenoAdmin_Bot).

You can also use the bot without a website.

Unmodified design updates with the bot. After any edits, including unapplied ones, both your design and working account area are preserved. Updates do not mix them with the stock version. Unapplied edits do not activate themselves. Review the preview before applying.

The first row contains **«Подтверждение обязательно» (Verification required)**. Enabling it reveals three methods: **⭐ Звонки (Calls)**, **Моб.Авторизация (Mobile authorization)** and **СМС (SMS)**. Select only one; its settings button appears below. Verification is disabled by default, with calls selected. Disabling verification or switching methods preserves credentials.

If verification is off or the selected service still needs setup, the card warns that registration proceeds without phone verification and password recovery by phone is unavailable. When the status reads **«работает» (works)**, the warning disappears. Users must verify their phone number when registering, adding or changing a number, or resetting a password. They can still sign in with their phone number and password. If the service is temporarily unavailable, verification remains required. The bot does not switch methods automatically.

- **⭐ Primary option — Ucaller calls.** Register through the [author's referral link](https://ucaller.ru/?invite=26951). Under **«Мои сервисы» (My services)**, create a service and copy its identifier and secret key to the settings card. The user enters the caller number's last four digits without answering. This is a budget verification option; check current pricing in Ucaller.
- **SMS Aero mobile authorization.** Register at [smsaero.ru](https://smsaero.ru/), obtain an API key under **«Настройки → API и SMPP» (Settings → API and SMPP)** and connect a sender name for mobile authorization. Enter your email, API key and sender name. The user confirms on their SIM card. If the service offers SMS, the form displays a code field.
- **Ordinary SMS through SMS Aero.** Enter email, API key and an approved SMS sender name. For timely code delivery, disable manual moderation by signing the provider's agreement in your account. Messages include the bot's display name and a six-digit code.

SMS Aero email and API key are shared by both methods; sender names are separate. Select a field in the card: the input screen provides the provider link and explains where to find the value. Ucaller also shows the author's referral link. Send the value as a message, or `-` to clear it. The input message is deleted and a saved secret is not shown again. Do not send provider passwords or keys in support conversations.

Verification lasts five minutes. If sending is unconfirmed, wait for the call or code; another request requires pressing the button after a pause. For SIM-PUSH, the form polls status itself; do not resend the request.

To change the name or avatar in the account area, edit the bot profile in @BotFather. Allow up to five minutes and refresh the account area. A bot without a photo shows only its name.

Choose a ready-made design in the Mini App editor. For a custom header or colors, describe them to the Customizer. Users can switch between light and dark themes at the top of the account area.

The Web card shows the current interface status. When a new version is ready, the open account area offers to refresh its interface.

To see the account area as a user would, open the Mini App from this section in a private chat with the bot and enable **Предпросмотр (Preview)** in the **Редактор (Editor)** bar. Only administrators see the bar. Preview subscriptions and orders use sample data. Plans and trial offers are your own.

If you use the stock interface, open the gear menu, try one of the three designs and select **Сохранить оформление (Save design)** to show it to all users. Select **Отменить и выйти (Cancel and exit)** to keep the previous design.

The standard account area suggests Happ for connecting. **«Добавить в Happ» (Add to Happ)** hands the subscription directly to the selected app; **«Как подключиться» (How to connect)** opens instructions. **«Назад» (Back)** returns to the originating screen, including import opened from Profile or More. App selection lets users choose a device and another client, including INCY; an explicit choice is remembered. Selection opens the app description with download links and connection steps. V2Box offers Google Play and App Store. Where automatic import is unavailable, a link and QR code are provided. Ask the Customizer to change the app list, order or presentation.

Home shows one selected subscription. The arrow next to its name switches it in place; viewing another card under **«Подписках» (Subscriptions)** does not change the Home selection. The selected subscription is marked **«На главной» (On Home)** in the list. Purchase and renewal offer ready-made plans, each including duration, limits and price. All three designs keep the same action layout. Profile, payments, available bonuses, import and help are grouped under **«Ещё» (More)**; the editor opens from the bottom bar.

To change an account page, describe the task in the Mini App editor. Ask to preview the result and select **Применить (Apply)** when you are ready for users to see it. All administrators can preview. Editing requires a connected Customizer. For images, voice messages, drafts and restoring an earlier design, see the [YaAdmin guide](YAADMIN_GUIDE.en.md#shared-rules-for-the-website-and-bot).

If the editor cannot prepare the new design, users continue to see the published site. When contacting support, include the editor message and its diagnostic ID.

## Network monitoring

Open **Admin → Servers → Network monitoring** in a private bot chat with the HTTPS site enabled. This separate admin Mini App starts in dark mode. Use the sun icon to change it. Use the YadrenoAdmin VPN network monitoring scenario for an existing 3x-UI network. Collection continues independently after setup.

When you open **Servers** or tap **Refresh**, the red badge shows the number of active outages. When there are no outages, orange counts quality warnings and missing reports. This works even with notifications off.

Each host runs a small monitoring probe. The Master probe tests entries, entry probes test links and exit probes report local health. A healthy AWG status on an exit means that all monitored interfaces are up. Compare it with packet loss on each tunnel to check reachability.

- **Overview** highlights an affected path. Online users count owners of known active keys. Key counts are separate. Traffic is summed across entries and can include service traffic when interface counters are used.
- **Servers** shows services, resources and last readings. A real VPN connection from Master runs every five minutes with one retry after 30 seconds. This single vantage point cannot prove access from a particular customer network.
- **Links** shows all exits under each entry. Strips cover 30 minutes. AWG measures packet loss inside a tunnel. VLESS measures failed HTTPS checks through a dedicated profile. Open a row for details and downtime. Missing reports leave path health unknown. A dash means no reading.
- **Incidents** includes ongoing events and seven days of history. Only topology and preferences are backed up with the bot. Use the bell to enable optional admin alerts. All are initially off. Loss of the bot's own Telegram connection can prevent delivery.
