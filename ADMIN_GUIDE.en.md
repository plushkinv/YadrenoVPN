# Bot administrator guide

- **Getting started** · [Sign in](#signing-in-to-the-admin-panel) · [Dashboard](#admin-dashboard) · [Language](#installation-language) · [Bot commands](#bot-commands)
- **Network** · [Servers and nodes](#servers-and-nodes) · [Device limits](#ip-address-or-device-limits) · [Monitoring](#network-monitoring) · [Synchronization](#panel-synchronization)
- **Customers** · [Users and keys](#users-and-keys) · [Support](#user-messages-and-support) · [Traffic](#traffic-accounting) · [Deleting keys](#deleting-keys)
- **Sales** · [Plans](#plans) · [Groups and subscriptions](#plan-and-server-groups) · [Trials](#trial-subscription) · [Payments](#payments) · [Balance](#user-balance)
- **Marketing** · [Statistics](#statistics) · [Broadcasts](#broadcasts-and-notifications) · [Promo codes and coupons](#promo-codes-and-coupons) · [Referrals](#referral-program)
- **Interface** · [Text and placeholders](#editing-text) · [Bottom buttons](#telegram-bottom-buttons) · [Website and Mini App](#web-and-mini-app-everyday-settings) · [YaAdmin](YAADMIN_GUIDE.en.md)
- **Maintenance** · [Backups](#backups) · [Updates and rollback](#updates) · [Logs](#logs) · [Extensions](#extensions) · [Reset](#resetting-customization) · [Support the author](#supporting-the-author)

## Installation language

The language is selected once at installation and applies to the bot, admin panel, website, Mini App and editor. Russian is the default. Updates preserve the choice. Telegram and browser preferences have no effect. This guide pairs Russian button names with English explanations.

Saved text and names stay as written. A customization reset restores the default text in the installation language. Restoring a backup brings back its language and text.

## Signing in to the admin panel

Send `/start` to your bot and tap **⚙️ Админ-панель (Admin panel)**. Only administrators see this button. **Настройки бота (Bot settings)** includes a Russian-language video on getting started.

Use `/yaa` to edit the open page and `/yaan` to start a new conversation. The [YaAdmin guide](YAADMIN_GUIDE.en.md) explains how to work with the Customizer and [send a long task in parts](YAADMIN_GUIDE.en.md#sending-a-long-task).

## Admin dashboard

Check panel and node issues, payments over the last 24 hours, user and key counts and upcoming expirations. Tap **🔄 Обновить (Refresh)** to check again. Other sections remain available while the summary loads.

Registration dates, key expiry and payment times default to Moscow time. Ask **🤖 Yadreno Admin** to change the display time zone. Daily tasks follow the server clock.

## Bot commands

Users can send any of these commands in a private chat with the bot, even if the command is missing from the Telegram menu.

| Command | What it does |
|---|---|
| `/start` | Opens the bot's home page |
| `/mykeys` or `/my_keys` | Shows the user's VPN keys |
| `/buy` | Opens the page for buying a VPN key |
| `/help` | Opens the help page |
| `/id` | Shows the user their Telegram ID |
| `/support` | Prompts the user to write a message to support |

You can assign these commands to [Telegram bottom buttons](#telegram-bottom-buttons) or include them in the welcome message, help page or broadcasts. Keep the leading `/` in messages, as in this example.

> Find your keys with /mykeys. If you need help, contact us via /support.

### How to set up the Telegram command menu

From the bot owner's account, send `/setcommands` to [@BotFather](https://t.me/BotFather) and select the bot. Send the list in one message, omitting the leading slashes.

**This list replaces the previous one.** Include any extension commands you want to keep before sending the example below. Leave administrator commands such as `/update` out of the menu.

```text
start - Home
mykeys - My keys
buy - Buy a key
help - Help
id - My Telegram ID
support - Contact support
```

To check the menu, type `/` in the chat with your bot. A normal restart preserves the menu. A [full customization reset](#resetting-customization) restores the three standard menu commands — `/start`, `/mykeys` and `/help`.

## Servers and nodes

Use **official 3X-UI 3.3.0 or later**. Add a server under **Серверы (Servers)**. The **Подключение сервера (Server connection)** screen offers a Russian-language video on three ways to add a second server.

1. Choose **🔑 По API-ключу (API key)** or **👤 Логин и пароль (Username and password)**. Two-factor authentication requires an API key. Create a separate token in 3X-UI security settings and copy it immediately.
2. Enter the panel address and credentials. For all eligible connections, tap **⏭ Пропустить (Skip)** at the virtual group step.
3. Check the version and verification time on the server card. You can disable new key issuance or remove an unused server here. For a missing or rejected API key, check it in 3X-UI and update the listed cards.

**Missing subscription link.** Open **Settings → Subscription** in 3X-UI. Enable subscriptions and verify the full subscription URL or its domain, port and path. Check that the address is reachable externally.

The server list shows availability, load, traffic and warnings, with problematic nodes first. Records sharing a panel URL have separate settings. The dashboard counts the panel and nodes once.

<details>
<summary>How to replace an address or credentials while keeping key assignments</summary>

Open the server card → **✏️ Изменить настройки (Edit settings)**. Use the arrows to enter the new address and credentials. Tap **💾 Сохранить (Save)** to check them together. The old panel can be offline. Name and virtual group changes can be saved offline.

If the check fails, the previous settings remain active. Correct the entries in the editor and save again. **❌ Отмена (Cancel)**, leaving the editor or restarting discards unsaved changes. Saving takes effect without a restart. Keys stay assigned to this server. Move the panel data to the new VPS separately.

</details>

### Virtual inbound groups

To split connections on one panel across virtual servers, add the panel several times. After the URL, enter the group number without hyphens, such as `1`, for each record. Change it on the server card or select **🌐 Все inbound’ы (All inbounds)**.

<details>
<summary>How to assign groups in 3X-UI and temporarily remove a connection</summary>

Open **Inbounds → edit connection → «Расширенный шаблон» (Advanced template) → «Всё» (All) → `"tag"`**. Keep the existing tag and append `--1` for group 1. For example, `in-443-tcp--1--2` belongs to groups 1 and 2. Preserve other numbers, avoid duplicates and check that all panel tags remain unique. A single hyphen in `-1` does not identify a group. Users do not see the markers.

The panel check can pass with an empty group. If key setup stalls, check for enabled connections with the correct tag.

- To exclude an inbound from every group, prefix **Remark** with `--!`. The next successful full sync detaches clients, usually within 30 minutes. Remove the prefix to restore the enabled inbound to active keys in matching groups.
- To keep client assignments, disable the inbound in the panel. It disappears from subscriptions while terms and limits continue to update. Re-enable it yourself. Users need to refresh the subscription in their VPN app.

</details>

### MTProto in the shared subscription

Enable an MTProto inbound in 3X-UI 3.5.0 or later. After synchronization the existing subscription includes a `tg://proxy` entry with an individual key. No separate plan is required. To exclude MTProto, prefix **Remark** with `--!`.

## IP address or device limits

Choose one mode under **Настройки бота → 📱 Ограничение устройств (Bot settings → Device limits)**. The plan's **Устройств (Devices)** field limits IP addresses by default or registered devices in device mode.

**Устройства (Devices)** requires all active primary panels to be reachable and running 3X-UI 3.7.0 or later. If the switch fails, check the panels listed on screen. Switch back to **IP-адреса (IP addresses)** at any time. New keys use the mode immediately. Existing keys switch after synchronization, usually within 30 minutes.

Users open **📱 Мои устройства (My devices)** on a configured key's card to see model, OS, app and first and last activity. They can remove one device at a time without confirmation. Opening the subscription again can register the device again.

## Users and keys

Open **Пользователи → 🔍 Выбрать пользователя (Users → Select user)**. Choose a Telegram contact or send a Telegram ID, `@username` or client email from 3X-UI. To search the panel, copy the email prefix from the user card or the full email from the configured key card.

Combine filters in **📋 Все пользователи (All users)**. For example, “With active keys” and “Trial period” find people who have ever taken a trial and currently have an unexpired key. With no filters, everyone appears.

<details>
<summary>How filters work and why a list can be empty</summary>

Every selected condition must match. A green circle marks an active filter. Clear some filters if the list is empty.

- **С активными ключами (With active keys)** checks expiry, including perpetual keys. **Ключ истёк (Key expired)** means at least one key has expired and none are still valid by date.
- **Без ключей (No keys)** excludes even users still setting up their first key.
- **Никогда не покупали (Never purchased)** means no paid purchase or renewal. Trials, free promotions, demos and balance top-ups do not count. Deleting a key preserves purchase history.
- **В боте (In the bot)** requires linked Telegram, **На сайте (On the website)** a phone and password login. Disabling the site removes only these two filters and their statistics.

Page arrows and returning from a card keep your selection. **🔎 Изменить фильтр (Change filter)** clears it and returns to page one.

</details>

**Заблокировали бота (Blocked the bot)** means Telegram cannot deliver broadcasts and expiry reminders. VPN access continues. The flag clears when the user messages the bot or taps a button again.

**Забаненные (Banned)** means an administrator selected **🚫 Заблокировать (Block)**. The bot also disables VPN access. **✅ Разблокировать (Unblock)** restores access only for keys with valid time and remaining traffic. Check the panel synchronization result.

### How to issue or change a key

The user card shows keys, [balance](#user-balance) and [referral multiplier](#referral-program). For manual issuance select **➕ Добавить ключ (Add key)**, choose the group and server, then enter traffic, duration and device count. `0` GB means unlimited traffic and `0` days means no expiry. The bot uses all eligible connections on the server.

| On the key card | Result |
|---|---|
| **📋 Показать подписку (Show subscription)** | Opens the customer's QR code, link and instructions. Requires a configured key with valid time and available traffic |
| **📅 Продлить (Extend)** | Enter days. `7` adds a week, `-7` shortens the term by a week and `0` removes expiry. A perpetual key stays perpetual. Traffic allowance and usage stay the same |
| **🔄 Сбросить трафик (Reset traffic)** | Clears usage and keeps the limit |
| **📋 Изменить тарифный план (Change plan)** | After confirmation the term restarts, usage resets and limits change. Choose a plan in the same group, including hidden plans, or **🛠 Произвольный тариф (Custom plan)** |

Use Change plan to adjust the traffic limit. There is no separate limit editor. [Paid renewal](#traffic-accounting) works differently.

### User messages and support

- **When you initiate**, select **💬 Написать (Write)** on the user's card. Only you receive replies via **💬 Ответить (Reply)**.
- **When a customer initiates**, they send `/support` or tap **💬 Написать в поддержку (Contact support)** on Home if the button is visible. All administrators see the request. Further replies go to the first administrator to respond.
- **🌐 Аккаунт #… (Account #…)** without Telegram can be managed as usual. Messaging requires the web support module. The conversation remains in the ticket after Telegram is linked.

Both parties can send text, any file format, photos, videos, GIFs, audio, voice messages, video notes, stickers or Live Photos. Captions keep their formatting. After a contact, location or poll, send text or a file instead.

The **💬 Написать в поддержку (Contact support)** button on Home starts hidden. Ask **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** to show it. The [Support link in Help](#editing-text) is a separate setting.

## Plans

Open **Оплаты → 📋 Тарифы (Payments → Plans)**, choose a group when creating a plan and set the name, duration, price, traffic and device count. Use `0` days for no expiry and `0` GB for unlimited traffic. Administrators can select hidden plans when changing a key's plan. Buyers cannot see them.

Enter one price in the base currency (RUB by default). The bot uses [exchange rates](#currency-and-exchange-rates) to show each available currency once on the plan card and Home.

Every group has a **Произвольный тариф (Custom plan)** for manual issuance and plan changes. It cannot be selected for trials or edited in the general list. Users can renew such keys with an active plan in the same group.

## Plan and server groups

In **Оплаты → 📂 Группы тарифов (Payments → Plan groups)**, group plans with eligible servers. For example, separate basic and premium access. The bot configures a key automatically when one server qualifies. With several, the user chooses.

**Payment succeeded but access is missing.** Check whether the customer chose a server. They do not need to pay again. After the first failed attempt the bot retries setup of the purchased or trial key for an hour. Time spent choosing a server is excluded from that hour. The key term is already running.

If setup still fails after an hour, all administrators receive an alert even with payment alerts off. Tap **👤 Профиль пользователя (User profile)**, match the key number and check the server and group. After fixing the issue, ask the customer to open **🔑 Мои ключи → select the key → ⚙️ Настроить (My keys → Configure)** or the subscription card on the website or Mini App.

Enable **Автосброс трафика 1-го числа (Reset traffic on the first of the month)** only for monthly groups. Usage resets to zero for active keys. **The current plan allowance replaces any accumulated allowance.** Custom keys get their individual allowance and unlimited keys stay unlimited. Leave reset off for cumulative plans.

Confirming **🗑️ Удалить группу (Delete group)** moves plans and servers to **«Основная» (Main)**. Existing keys retain the server, term, traffic and device count. Renewals and plan changes use the main group's plans. Existing orders keep their purchased terms.

### Linking to a main subscription

To include a second key's servers in the main subscription, open the **additional** key's group → **🔗 Привязка к подписке (Link to a subscription)**. Select the main subscription's group. The main subscription requires official 3X-UI 3.4.0 or later. Each key keeps its own term, limits, link, QR code, renewal, replacement and deletion.

<details>
<summary>When subscriptions are linked and what the customer sees</summary>

After issuance the bot looks for suitable active subscriptions owned by the same user. With none, the key stays separate. With one, linking is automatic. With several, the user can choose a subscription or **Продолжить отдельно (Continue separately)**. If setup finishes in the background without a choice, the key stays separate.

In the Mini App, **Основная подписка (Main subscription)** appears after purchase, trial issuance or replacement of an unlinked key. Select **Привязать (Link)** or **Оставить отдельно (Keep separate)**. The regular card has no merge button.

Linking applies to new keys and replacements of unlinked keys. Buying a main subscription later does not link existing keys. Changing groups or choosing **Не привязывать (Do not link)** preserves existing links. Chains may span several groups without repetitions or cycles.

</details>

## Trial subscription

In **Оплаты → 🎁 Пробная подписка (Payments → Trial subscription)** select an active or hidden regular plan, check the confirmation text and enable the offer. Only eligible users see the Home button. Custom plans are ineligible.

**Check the limits.** `0` days grants a perpetual key and `0` GB unlimited traffic. If setup fails, [check the existing key](#plan-and-server-groups).

Ask **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** for additional trial offers, separate buttons or a selection page. Home keeps the main offer. All trials share one confirmation page.

The default is one trial per user. Ask Yadreno Admin to allow one per group. Previous activations count. A trial taken before group mode existed blocks further trials in all groups. Switching back to one per user counts any previous activation.

## Payments

Under **💳 Оплаты (Payments)**, select a method, fill in the provider credentials, enable payments and check the status. A Russian-language video shows how to connect cards and SBP through Platega.

| Method | What to enter or check |
|---|---|
| Telegram Stars | Enable payments and check the [rate](#currency-and-exchange-rates) |
| Direct ЮКасса (YooKassa) | Shop ID and Secret Key |
| WATA | JWT token from **Профиль → API (Profile → API)** |
| [Platega](#platega) | Merchant ID and API key |
| [Cardlink](#cardlink-for-telegram-and-the-website) | Shop ID and API token per shop |
| [TG Payments](#tg-payments) | Provider token from BotFather |
| [Crypto Pay](#crypto-pay-through-cryptobot) | App token from @CryptoBot. Ya.Seller USDT has a separate card |
| [International providers](#nowpayments-stripe-paypal-paytabs-and-myfatoorah) | Credentials vary by provider |
| [Balance](#user-balance) | Depends on the referral reward mode under **Маркетинг (Marketing)** |
| Демооплата (РФ) (Demo payment) | Demonstration only, no money is charged |

**Сообщать об оплатах (Payment notifications)** alerts all administrators to purchases, renewals and top-ups. Each notice includes the user, plan or credited amount, amount paid, method and any applied code.

### If a buyer selected Back after paying

When a buyer cancels an order or changes methods, the bot checks the issued invoice with YooKassa, Platega, both Cardlink shops, Stripe, PayPal, PayTabs, MyFatoorah and NOWPayments. A confirmed payment completes the order. If the invoice is still awaiting payment, cancellation releases the promo code. Ask the buyer to avoid paying through the old link after cancellation.

If a transfer is processing, partially paid or cannot be verified, the invoice and discount stay reserved. Ask the buyer to check the same invoice later. WATA checks depend on its request limit. While payment remains unconfirmed, a buyer can go back or switch methods and the previous invoice stays open. Paying both invoices results in two purchases.

### Cardlink for Telegram and the website

Enable **Cardlink** for the bot and Mini App and **cardlink-web** for the standalone site, even when buyers sign in through Telegram. The new website card starts empty and disabled. Both shops have a 10 RUB minimum. Keep the original credentials to check older website invoices. Telegram Stars and TG Payments are available in the bot and Mini App.

### Method visibility in administration

Russian installations hide the five international providers below. Other languages hide direct YooKassa. Ya.Seller is hidden in every language. To show a card, ask the Customizer or Yadreno Admin, for example, “Show Stripe under Payments.”

**Hiding a card keeps payments active.** Disable the method itself to stop new payments. A full customization reset restores visibility for the installation language and preserves credentials.

### NOWPayments, Stripe, PayPal, PayTabs and MyFatoorah

<details>
<summary>Credentials, currencies and setup requirements for five providers</summary>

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

For MyFatoorah, check that the selected region’s currency matches your account. Supported currencies are AED, SAR, QAR, EGP, BHD, KWD, OMR and JOD.

</details>

### TG Payments

Get the selected provider's token from BotFather. Save it in **TG Payments** and select a supported currency, RUB or USD. Enable receipts for YooKassa in RUB. Other connections can disable receipts. This option does not apply to USD. Changes affect new invoices. Direct YooKassa has separate settings.

### Crypto Pay through @CryptoBot

Crypto Pay is configured separately from Ya.Seller:

1. Open @CryptoBot → **Crypto Pay** → **Create App** and obtain the app API token.
2. In your bot, open **Оплаты → Crypto Pay → Изменить API-токен (Payments → Crypto Pay → Change API token)** and send the token. The bot deletes the message and masks the saved token.
3. Press **Включено (Enabled)**.

A RUB or USD invoice is valid for 60 minutes. The buyer selects a coin in Crypto Pay. You do not need to configure per-coin exchange rates or a webhook. The bot checks payment automatically during the first 30 minutes. While the invoice is valid, the buyer can also press **✅ Я оплатил (I have paid)**.

You can still check existing invoices after disabling Crypto Pay. If the bot will not let you replace the token, wait for active invoices to be paid or expire. If a check fails temporarily, try again later.

### Platega

To connect Platega, contact **@platega_connect_manager** and **make sure to mention promo code `PLUSHKIN`**: it gives a **1% fee reduction for each payment method**. A ready-to-send Russian message is: «Хочу подключить Platega по промокоду PLUSHKIN» (I would like to connect Platega using promo code PLUSHKIN).

After connecting, enter the **Merchant ID** and **API key** from your account. Leave **Callback URL** in the Platega panel empty: the bot checks payment status itself.

If the Platega address changes, verify it with the provider and ask **🤖 Yadreno Admin** to update it. The bot sends your API key there.

### Currency and exchange rates

In **Оплаты → 💱 Валюта и курсы (Payments → Currency and rates)**, enter the payment currency units per unit of base currency. Use a positive number with a decimal point or comma. Rate changes apply to new invoices only. Crypto Pay accepts the base currency amount without individual coin rates.

**Switching the base currency cancels unpaid invoices** and releases promo codes. The bot verifies a backup and converts plan prices, balances and referral earnings. Paid transactions keep their original currency.

<details>
<summary>How to switch from RUB to USD</summary>

1. Tap **💵 Сменить базовую валюту на USD (Change base currency to USD)**.
2. Enter the rate in the direction shown. For `1 USD = 90 RUB`, send `90`.
3. Review prices, balances, earnings and the number of invoices to cancel. Tap **✅ Переключить на USD (Switch to USD)**.

The bot adjusts RUB, USDT and Stars rates to preserve amounts. It checks active Crypto Pay invoices and closes unpaid ones with the provider. Confirmed payments complete issuance or crediting first. If checking or closing cannot be confirmed, the base currency stays unchanged. If a payment is in progress, wait for completion and try again.

</details>

## User balance

On the user card, next to **💰 Баланс (Balance)** select **➕ Пополнить (Credit)** or **➖ Списать (Debit)** and enter the amount in the base currency.

**To enable balance payments**, open **Маркетинг → 🔗 Реферальная система (Marketing → Referral program)**. Check that the program is enabled and the mode button reads **💰 Режим: На баланс (Mode: To balance)**. Customers can use their balance for purchases or renewals and pay any remainder with another available method. There is no separate partial payment switch.

In this mode, ask the Customizer to add **💰 Пополнить (Top up)** for customers. The customer enters an amount and chooses an external payment method. Even with a discount, the full requested amount is credited.

## Statistics

Enable the [HTTPS website](#connect-the-website) and open **Админ-панель → Маркетинг → 📊 Статистика (Admin panel → Marketing → Statistics)** in a private chat with the bot. Statistics appears first in Marketing and opens the reports in a separate Mini App. Only bot administrators can view the reports.

Tap the period name to choose a day, week, month, quarter, year or all time. Use the arrows to move between periods. Dates use the bot's time zone and weeks start on Monday. Select a metric below the chart and tap a point to inspect it. The table button lists exact values. Tap ⓘ for the calculation.

- **Оплаты → Обзор (Payments → Overview).** Cash received includes external plan payments and balance top-ups. Plan sales include purchases and renewals after discounts, including any balance used. Spending balance never counts as a second cash receipt. Plans are ranked by sales value. Tap **Покупки (Purchases)** to compare order counts. If the history includes multiple currencies, select one next to the dates.
- **Оплаты → Доход по месяцам (Payments → Monthly revenue).** Tap a bar to see how much comes from earlier payments and that month's payments, broken down by plan. A three-month plan paid for in December at ₽300 contributes ₽100 each to December, January and February. Stripes mark future portions of plans already paid for. Terms are rounded to the nearest whole month. Short or unknown terms count as one month. Expenses are not deducted.
- **Пользователи (Users).** Each buyer counts once per period even with several orders. First-time buyers can include people who registered earlier. New user conversion measures the share of new users who bought a plan in the same period.
- **Маркетинг (Marketing).** Select referrals, promo codes or coupons to see referred buyers and rewards by level, link visits and code redemptions, or coupons issued and redeemed by source. A coupon can be issued in one month and redeemed in another.

## Broadcasts and notifications

1. Open **Маркетинг → 📢 Рассылка (Marketing → Broadcast)** and tap **✉️ Сообщение (Message)** or **📊 Опрос (Poll)** if a poll is saved. Send text, a photo with a caption or a poll. Text and captions accept [placeholders](#editing-text), for example `Hi, %user_name%! Your keys — /mykeys`.
2. Choose recipients. Without filters all eligible Telegram users receive the message. Conditions apply together. For example, **Брали пробный период (Took a trial)** and **Никогда не покупали (Never purchased)** find trial users who never bought a key.
3. Under **🔘 Инлайн-кнопки (Inline buttons)** select buttons for text or photos. The selection persists. Tap **👁️ Превью (Preview)** to see your own data. Values and available buttons may differ by recipient.
4. Tap **🚀 Начать рассылку (Start broadcast)** and check the filters and recipient count. **Sending starts only after ✅ Разослать N (Send to N)**. Changes to content, filters or count require fresh confirmation. Sending is unavailable with zero recipients.

**🛑 Остановить рассылку (Stop broadcast)** finishes the current send and stops subsequent ones. Use the same button if an interrupted broadcast still appears active. Check the report before relaunching.

In the `/yaa` [broadcast editor](YAADMIN_GUIDE.en.md#2-yaa--broadcast-editor), **💾 Сохранить (Save)** saves your edits and keeps the conversation open. **🚀 К запуску (Prepare to send)** saves, previews and opens the confirmation screen.

<details>
<summary>How to broadcast a poll and keep existing votes</summary>

Create a poll in the bot chat or forward an open poll without forwarding protection. Regular polls, multiple answers and quizzes are supported. Everyone votes in one poll. The wording is shared, without placeholders or buttons. The bot warns before sending a non-anonymous poll.

With no votes the bot creates a fresh copy. With votes, choose a fresh count without attribution or keep votes with the visible source. Use **🛑 Закрыть опрос (Close poll)** in the report for a fresh copy. Close an original poll at its source.

</details>

**Key expiry reminders.** Under **Маркетинг → Рассылка → ⏰ Настройки автоуведомлений (Marketing → Broadcast → Automatic notification settings)** choose how many days before expiry to remind the user. Open **📝 Текст уведомления (Notification text)** and insert `%key(field=time_left)%` for a detailed countdown or `%key(field=days_left)%` for whole days. In broadcasts and alerts `%referral_link%` belongs to the recipient. It requires an enabled referral program.

## Promo codes and coupons

Choose a discount tool under **Маркетинг (Marketing)**. Customers enter either code via **🎟 Ввести промокод (Enter promo code)** during purchase or renewal. The button appears when at least one code is available.

- **🎟 Промокоды (Promo codes)** work for different customers, once per person. Set a discount, expiry and optional overall limit. On the card, disable the code or copy the link `https://t.me/<bot>?start=pr_<CODE>`. Opening the link saves the code for the next purchase or renewal.
- **🎫 Купоны (Coupons)** work once each. For manual distribution, set the discount, lifetime and quantity. The bot returns a list to copy.

Use `0%` to track purchases and `100%` for free issuance without an invoice. Codes are consumed upon successful payment or free issuance. Canceling an unpaid invoice releases the reservation. Use `/yaa` to edit entry and validation messages.

### Automatic coupons

Under **Маркетинг → Купоны (Marketing → Coupons)** each scenario has its own switch, discount, lifetime and usage statistics.

- **Автовыдача при покупке (Auto-issue on purchase)** gives a coupon for a paid purchase, renewal or balance top-up. Trials, demos and free operations are excluded. By default the coupon appears in the payment confirmation. Ask the Customizer to move it to key delivery or send it separately.
- **Автовыдача не продлившим ключ (Auto-issue to lapsed customers)** starts disabled. Choose a delay of 1–30 full days (default 7). This applies to new cases where all keys expire. If the customer has an active key again, delivery is canceled. The card shows the pending count.

## Editing text

Under **Настройки бота → ✏️ Изменить тексты (Bot settings → Edit text)** select Home, Help, pre-payment text or key delivery. For the **Новости (News)** and **Поддержка (Support)** buttons in Help, you can change the label, set an address starting with `https://` or `http://`, or hide the button.

Review the preview and send new text. The bot saves it immediately and keeps the previous attachment. To replace it, send a photo, video or GIF with a caption. Use **🗑 Удалить медиа (Remove media)** to clear it. For key delivery this editor accepts text only.

Edit trial text in **Оплаты → Пробная подписка (Payments → Trial subscription)**, referral text in **Маркетинг → Реферальная система (Marketing → Referral program)** and expiry reminders in [broadcast settings](#broadcasts-and-notifications). For other user screens open the page and send [`/yaa`](YAADMIN_GUIDE.en.md#1-yaa--current-page-editor). For a customer-only screen describe it under **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**.

To rename a payment method, tell the Customizer whether to change the purchase label, renewal label or both. This also covers extension methods. The stock website and Mini App pick up the labels the next time plan selection loads.

### Placeholders: what to write and what the user sees

The bot fills placeholders with recipient data. For example, `Hello, %user_name%!` becomes “Hello, Anna!” Where available, the editor’s help button shows examples for the selected text.

| Task | What to insert |
|---|---|
| Display balance or active key count | `%user_balance%` or `%keys_active%` |
| List plans in all groups or group 1 only | `%tariffs%` or `%tariffs(group_id=1)%`. Remove the placeholder to hide the list |
| Show a personal link or statistics with referrals enabled | `%referral_link%` or `%referral_stats%` |
| List keys | `%keys_list%` |
| Show key name and time remaining | `%key(field=name)% — %key(field=time_left)%` |
| Provide a copyable address or regular link | `%key_copy%` or `%key_link%` |

**Check the preview.** Missing data leaves only the surrounding words. An ordinary broadcast selects no particular key or payment. An unknown name remains visible on a page and prevents saving a broadcast.

<details>
<summary>User, key and expiry details</summary>

- Name, Telegram username and ID — `%user_name%`, `%user_username%`, `%telegram_id%`. Registration date — `%user_registered_at%`. Bot username without @ — `%bot_username%`.
- Total and inactive keys — `%keys_total%`, `%keys_expired%`.
- Key cards, delivery, list rows and reminders support `%key(field=id)%`, `%key(field=status)%`, `%key(field=traffic)%`, `%key(field=server)%`, `%key(field=tariff)%`, `%key(field=device_limit)%`.
- `%key(field=expires_at)%` is the expiry date. `%key(field=days_left)%` counts whole days at check time. `%key(field=time_left)%` gives the time left when preparing the message, for example “2 days, 13 hours, 29 minutes.” Sent messages stay unchanged.
- For perpetual keys the date and remaining time show **Без срока (No expiry)** and the day count is empty. Expired keys have zero time left.

</details>

<details>
<summary>Button links and importing a subscription into an app</summary>

To add a button to the key delivery message, open **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)**. For example, “Add an Open subscription button below the QR code using `%key_link%`.”

With Web enabled, you can also request the **Добавить в INCY (Add to INCY)** button. Test it with your own subscription. Keep the personal link private.

</details>

<details>
<summary>How to display a coupon at key delivery</summary>

Insert `%payment_coupon%` in **Текст выдачи ключа (Key delivery text)**. If this payment earned a coupon, the bot shows its code and discount. Showing it again does not issue another coupon.

For your own layout use `%payment_coupon(field=code)%`, `%payment_coupon(field=discount_percent)%%` and `%payment_coupon(field=lifetime_days)%`. The final `%` in the discount example is literal.

</details>

## Referral program

Open **Маркетинг → 🔗 Реферальная система (Marketing → Referral program)**, enable the program and check **Режим (Mode)**. Tapping the button switches rewards between days added to a key and balance credit. **Switching to days or disabling the program prevents customers from [paying from their balance](#user-balance).**

Set percentages by level. Level one is direct invitations, level two their invitees and level three the next link. Disabled levels are hidden and excluded. Payments made entirely from the account balance earn no referral rewards.

Set a multiplier between `0` and `10` on the user card. It multiplies each enabled level's rate. With `30%` and `5x`, the user sees `150%`. There is no 100% cap. The levels screen keeps the base rate. Money rounds to the smallest currency unit and days round up to a whole day.

For referrer alerts about new referrals or their purchases, ask Yadreno Admin to configure the events, levels and wording.

## Traffic accounting

Paid renewal adds the allowance to the limit and preserves usage. For example, 70 GB used out of 100 GB becomes 70 GB out of 200 GB after buying another 100 GB. To carry unused traffic into the next month, disable the [group reset](#plan-and-server-groups).

An unlimited plan removes the traffic cap. A valid key gains the paid term. Changing from a perpetual plan to a fixed term starts the term at payment. A perpetual plan removes the expiry.

When time or traffic runs out, [a key may disappear from the panel before it disappears from the bot](#deleting-keys).

## Panel synchronization

Under **Пользователи (Users)**, choose the direction based on where the correct data is.

| Where you made changes | What to select |
|---|---|
| In the bot | **📤 Выгрузить в панель (Export to panel)** to apply bot data in 3X-UI |
| In 3X-UI | **📥 Загрузить из панели (Import from panel)** to import only expiry and traffic |

Review creations, updates and skipped records for each server. Nothing changes until **✅ Применить изменения (Apply changes)**. The button appears only when there are changes.

Import preserves the plan, bans, access, device count and server. Recorded usage cannot decrease. An expired key changes if it was extended or made perpetual.

On confirmation the bot checks the panel again for the previewed keys. Key changes wait until completion. Pages and payments remain available. Start another sync after the first one finishes. For removals use [separate cleanup](#deleting-keys).

If you added a panel below 3X-UI 3.7.0 while device mode was on, update it to 3.7.0 or later before issuing new keys. Existing limits remain in place.

## Deleting keys

**One key.** Tap **🗑️ Удалить ключ (Delete key)** on the key card. After confirmation the bot removes its key and tries to delete the panel client. **There is no automatic refund.** If the result confirms only database deletion, check 3X-UI separately. The client may still have access there.

**Time or traffic ran out.** Daily checks normally remove panel access while keeping the key in the bot for renewal. By default, after 30 days of continuous inactivity, the bot removes the key once panel removal is confirmed. If the panel is unavailable, the bot retries later.

**Bulk cleanup is irreversible.** Open **Пользователи → 🗑️ Синхронизация удалённых (Users → Sync deletions)**.

- **🧹 Очистить панель (Clean panel)** removes bot-managed clients missing from the bot on reachable active servers. Check the report for servers the bot could reach.
- **🗑️ Очистить базу (Clean database)** starts with a report. Review the category and number of keys before confirming.

| In the report | What to check |
|---|---|
| Без сервера (No server) | Some buyers may have paid but have yet to select a server |
| Удалённый сервер (Deleted server) | The server is gone from bot settings. Check for outstanding customer commitments |
| Нет на панели (Missing on panel) | The server responded. The bot checks missing clients again before deletion |
| Сервер не отвечает (Unreachable) or disabled | **Forced deletion removes all its keys from the bot.** For temporary outages, wait for recovery and scan again |

## Telegram bottom buttons

Ask **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** to assign [commands](#bot-commands) to buttons below the input field. For example, “Place My keys and Support side by side.” Send `/start` to check the separate keyboard message. Regular page buttons remain available.

Buttons also work during data entry. After disabling the keyboard, previously displayed buttons may remain, but the labels stop triggering commands. See [emoji and message settings](YAADMIN_GUIDE.en.md#telegram-bottom-buttons).

## Resetting customization

**A full reset removes Telegram customizations, saved broadcast content, and extension files and data.** The website and Mini App revert to the standard design and lose their drafts. The [default command menu](#bot-commands) returns. Users, keys, servers, plans, payments, history, domain and HTTPS stay in place.

Send `/custom_reset` as an administrator. Reviewing the list changes nothing. To proceed, confirm and type the exact phrase on screen (`СБРОСИТЬ КАСТОМЫ` for Russian). The bot creates backups first and lists them in its report. After success reopen the Mini App or refresh the website. If an error occurs, check the report for changes already applied.

## Backups

Use **Настройки бота → 🧰 Техничка → 📦 Создать бэкап (Bot settings → Maintenance → Create a backup)** to request a fresh archive. Only you receive it. All administrators get the daily archive, by default around 03:05 server time. Local copies last seven days.

The archive includes bot data and settings, customizations, extensions, website and Mini App design and available VPN panel copies. The caption lists skipped panels. **Server configuration and HTTPS certificates are excluded.** Web form uploads and network measurement history are also excluded. Support attachments remain in Telegram.

### Restore or move servers

**Restoring replaces current bot data. Changes after the backup date will be lost.** The installed version and bot connection settings remain. Restoring the archive does not restore 3X-UI panels automatically.

1. When moving, stop the old instance. Install a compatible version on the new server with the same token and administrator access. **Техничка (Maintenance)** includes the Russian video **Как перенести бота на новый сервер (Moving the bot to a new server)**.
2. In the original chat, find an archive up to **20 MB** with **📥 Загрузить или восстановить этот бэкап (Download or restore this backup)**. The bot downloads and checks the Telegram copy. A failed check leaves current data intact.
3. Review the date and contents. **❌ Отмена (Cancel)** keeps everything unchanged. **✅ Восстановить (Restore)** replaces data and restarts the bot. Wait for the report. Restore failures have no automatic rollback.
4. If you used the website or Mini App, open the installer on the new server, choose **Подключить сайт и Mini App — домен и HTTPS (Connect website and Mini App — domain and HTTPS)** and check that you can sign in.

## Updates

### 1. Ordinary admin-panel update — the primary method

Open **Настройки бота → Техничка → Обновления (Bot settings → Maintenance → Updates)**, check for updates and confirm installation. Choose a stable release for routine use. If an intermediate release is required, the bot offers it first. Check for updates again after installing it.

The bot saves a backup before installation. After **«Обновление запущено» (Update started)**, wait for the result message. If the new version fails to start, the bot automatically restores the previous version and its data.

If you edited the bot's program files yourself, a routine update may stop, and a required intermediate release may overwrite your edits. If **«Обновление не началось» (Update did not start)** reports a file permission issue, the previous version keeps running. Give the message to your server administrator and retry once the permissions are fixed.

Update notices are enabled by default. Ask Yadreno Admin to turn them off. Beta-only releases do not trigger alerts. For testing, open Updates manually and choose **🧪 Накатить бета-версию (Install beta)**.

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

### Switching to the new site editor

<details>
<summary>What to do if updates require a site migration</summary>

The bot checks the published site. A standard site updates automatically even if the old editor contains an unpublished draft. That draft is discarded. Disabled web access stays disabled.

If you published custom changes, your site and bot keep running while further regular updates pause. Open **Bot settings → Maintenance → Updates** or use the reminder.

You can still preview and edit a draft in the Mini App. If the editor reports a draft error when you select **Apply**, check **Updates** for a migration notice.

- **Перенести мой сайт (Migrate my site)** starts the Customizer with your key and consumes tokens. Contact [@plushkinva](https://t.me/plushkinva) for reimbursement. The result may need further work.
- **Доработать с агентом (Refine with the agent)** continues a migration already in progress. If the publication button is missing, ask the agent to finish preparing the site in this conversation.
- **Посмотреть результат (Preview result)** opens the draft in the Mini App when web access is configured and enabled. Check your pages, buttons and styling. Select **Доработать с агентом (Refine with the agent)** to request changes.
- **Опубликовать и разблокировать обновления (Publish and unlock updates)** replaces your live site with the checked draft without another agent request.
- **Установить стандартный сайт (Install the standard site)** creates a backup and replaces the site and draft after separate confirmation. Users, keys, Telegram settings and extensions stay intact.

If a backup preview warns that its site is incompatible, your current site stays in place or the standard site is installed. Other data is restored from the backup. The original archive is retained.

</details>

## Logs

Under **Настройки бота → Техничка → Скачать логи (Bot settings → Maintenance → Download logs)** choose **📄 Полный лог (Full log)**, **⚠️ Ошибки (Errors)** or **📤 Отправить в Ядрёно Админ (Send to Yadreno Admin)** for analysis. Save any logs you need before selecting **🧹 Очистить логи (Clear logs)**.

## Extensions

Open **🧩 Расширения (Extensions)** in the main admin menu to see whether loading is enabled, how many files are present and the result of the last startup.

- **Загрузка включена / Загрузка выключена (Loading enabled / Loading disabled)**. Change this setting and restart the bot for it to take effect.
- **Редактирование ядра → Запрещено / Разрешено (Core editing → Forbidden / Allowed)**. By default, the Customizer can edit the interface, settings and extensions. Choose **Разрешено (Allowed)** only if you want to let it change the program itself. Such edits may complicate bot updates. The setting takes effect immediately, including for `/yaa` and the Mini App editor. **🤖 Yadreno Admin** has separate access to the server.

If an extension has settings, select its name. Use the buttons to toggle options and send a message for other values. Saved secrets are masked and can be replaced or cleared.

If an extension page or command will not open, select **📋 Подробности (Details)** to see loaded extensions, errors and the status of scheduled tasks. Press **🔄 Обновить (Refresh)** to see the latest result. To get help from the Customizer, provide the page or extension name and the error message.

After restarting, you can type a loaded extension's command in the chat. To show it in the Telegram menu as well, the bot owner adds it through @BotFather.

## Supporting the author

**🤍 Поддержка автора (Support the author)** lists links and payment details for voluntary contributions.

## Web and Mini App: everyday settings

The bot works without a site. **Настройки бота → Веб и Mini App (Bot settings → Web and Mini App)** contains a Russian setup video, website address, access switches and phone verification.

### Connect the website

1. Point a dedicated domain or subdomain at the server IP. Automatic setup requires ports 80 and 443 to be free or managed by compatible Nginx.
2. Open the [installer menu](README.en.md#2--installation-and-startup) over SSH. Select **🌐 Подключить сайт и Mini App — домен и HTTPS (Connect website and Mini App — domain and HTTPS)** and enter the domain. Repeat after a server move.
3. After confirmation check the HTTPS address, enable Web in the admin panel and tap **👁 Открыть Mini App (Open Mini App)** in the private bot chat.

If VPN occupies port 443, coordinate the move first to protect customer access. For an external proxy or a manual setup warning, pass the on-screen instructions to the server administrator or [Yadreno Admin](https://t.me/YadrenoAdmin_Bot). Then verify VPN, panel and subscriptions.

### Telegram sign-in and linking

<details>
<summary>Add Telegram sign-in to the website</summary>

In the @BotFather Mini App choose your bot → **Login Widget**. Select **Switch to OpenID Connect Login** if offered.

1. Add the website HTTPS address with a trailing `/` to **Redirect URIs**.
2. Add the same address without a path or trailing `/` to **Trusted Origins**. For a single **Allowed URLs** list, add both addresses there.
3. Keep **Signing Algorithm → RS256 (Default)**. In **Веб и Mini App (Web and Mini App)** choose **Telegram-вход включён (Telegram sign-in enabled)**. Client ID and Client Secret entry is unnecessary.

Telegram sign-in starts disabled on the first update with this feature. For a custom sign-in screen ask the Customizer to add the button. Canceling Telegram sign-in leaves phone and password login available.

</details>

**Telegram sign-in opens the linked account.** To merge accounts, sign in by phone, choose **Привязать Telegram (Link Telegram)**, confirm in the bot and finish on the website. Check the final account and number. The phone and password replace the previous login details on the Telegram-linked account. Balances add up, subscriptions remain separate and payments and tickets are retained. Replace the old referral link. If the response is lost, sign in again using the transferred credentials or Telegram.

### Phone verification

Verification starts disabled. Under **Веб и Mini App (Web and Mini App)** choose **Подтверждение обязательно (Verification required)**, configure one method and check for **«работает» (working)**. While disabled or unconfigured, registration skips verification and phone password recovery is unavailable.

Verification applies to registration, adding or changing a number and password recovery. Phone and password suffice to sign in. During a provider outage verification stays mandatory, with no automatic method change.

<details>
<summary>Configure Ucaller calls, mobile authorization or SMS</summary>

- **⭐ Звонки (Calls)** is the default. [Register with Ucaller through the author's referral link](https://ucaller.ru/?invite=26951). In **«Мои сервисы» (My services)** create a service and copy the ID and secret key. Users enter the last four digits of the calling number without answering. Check prices with the provider.
- **Моб. авторизация (Mobile authorization)**. Get an API key from [SMS Aero](https://smsaero.ru/) under **«Настройки → API и SMPP» (Settings → API and SMPP)**. Enter email, key and an approved mobile authorization sender name. The user confirms on the SIM card. SMS fallback displays a code field.
- **СМС (SMS)**. Use the same SMS Aero email and API key with a separate SMS sender name. For timely delivery arrange to disable manual moderation through the provider agreement. Codes have six digits.

Select a field and send its value, or `-` to clear it. The bot deletes the message and hides the secret. Switching methods or disabling verification preserves credentials. Keep them out of support conversations.

Checks last five minutes. If delivery is unconfirmed, wait for the code or call. Retry after the pause. The form checks SIM-PUSH status automatically.

</details>

### Design and preview

Open the Mini App in the private chat and enable **Предпросмотр (Preview)** in the **Редактор (Editor)** bar. Only administrators see it. Preview uses demo subscriptions and orders with your own plans and trials.

- **Ready-made design.** In the stock interface use the gear icon to try one of three designs. Choose **Сохранить оформление (Save design)** for everyone or **Отменить и выйти (Cancel and exit)**. Users choose their own light or dark mode.
- **Custom edits.** Connect the Customizer, describe the task and preview before **Применить (Apply)**. The stock design updates with the bot. Custom changes, including drafts, are preserved. Drafts never publish automatically. [Files, voice and versions](YAADMIN_GUIDE.en.md#shared-rules-for-the-website-and-bot).
- **Preparation error.** Users keep seeing the published site. Send support the editor message with its diagnostic ID.

<details>
<summary>What customers see in the account area</summary>

Change the bot's name and photo in @BotFather. Allow up to five minutes and refresh the account area. Without a photo only the name appears. An account without Telegram keeps its name through phone or password changes. Linking Telegram displays the Telegram name. To change future account names, give the Customizer at least three different options. A full reset preserves the list.

Use the arrow by the name to change the Home subscription. Opening another card in **Подписки (Subscriptions)** keeps the current choice, marked **На главной (On Home)**. Profile, payments, bonuses, import and help are in **Ещё (More)**.

Happ is suggested by default. Choose a device and another client such as INCY in the app picker. It remembers your choice. If automatic import is unavailable use the link or QR code. Ask the Customizer to change the app list or order.

</details>

## Network monitoring

Open **Админ-панель → Серверы → Мониторинг сети (Admin panel → Servers → Network monitoring)** in a private bot chat with the HTTPS site enabled. If the network is not connected yet, tap **Мониторинг VPN-сети (VPN network monitoring)** in the **Подключите сеть (Connect your network)** prompt. Yadreno Admin opens the scenario preview. Start it there for your existing 3X-UI network. Monitoring runs independently after setup.

To connect another Master panel, start **VPN network monitoring** in Yadreno Admin for that panel and specify the same bot. Only enrolled networks appear. Several virtual servers on the same panel share one network.

With one network, the overview opens directly. With multiple networks, tap a card to open one. Tap its name under **YadrenoVPN** to switch networks or select **Все (All)**. Servers, checks, balancers, charts, online counts and incidents belong to the selected network. The bell settings and latency warning threshold apply to all networks.

When you open **Servers** or tap **Refresh**, the red badge shows the number of active outages. When there are no outages, orange counts quality warnings and missing reports. This works even with notifications off.

Replacing a server under the same ID and role keeps seven days of charts on its card. A link retains its history while the entry, exit and protocol stay the same. A different pair or protocol starts a separate link. Wait for fresh readings after reconfiguration. An interrupted incident shows its start and end times without sending a recovery alert.

One server can combine Master, entry and exit roles. Each customer inbound and each route has its own check. If VLESS and Hysteria 2 share an address, you can see which one failed.

For WireGuard and AmneziaWG, compare tunnel status, HTTPS and the exit IP. If the peer responds but HTTPS fails, check routing and access to the control endpoint. An IP mismatch means the request reached the endpoint from a different address. Interfaces shows whether the local devices are up.

- **Overview** highlights an affected path. Online users count owners of known active keys. Key counts are separate. Traffic is summed across entries and can include service traffic when interface counters are used.
- In **Серверы (Servers)** open an entry and check services, resources and the latest report time. **VPN с Master (VPN from Master)** shows whether the test server could connect. A local check on a combined Master and entry leaves external access unverified. Customers on another network may see different results.
- In **Проверки (Checks)** select a protocol and an inbound or route. The strip spans 30 minutes. Inter-server WireGuard and AmneziaWG tunnels show packet loss. VLESS, Hysteria 2, Trojan, Shadowsocks, VMess and client checks from Master show the failed request ratio. Open a row to inspect the chart, last success and downtime. A dash means no reading.
- **Incidents** includes ongoing events and seven days of history. Only topology and preferences are backed up with the bot. Use the bell to enable optional admin alerts. Simultaneous failures on routes to a common exit arrive together. All alerts are initially off. Loss of the bot's own Telegram connection can prevent delivery.

Hover over a yellow strip segment to see the time and cause. Select it to open the corresponding reading on the one-hour chart. On a phone you can also tap the check to see its latest warning. Yellow diamonds indicate warnings, hollow circles indicate unconfirmed failures. Tap a point to see details below the chart. Older readings may lack a cause or threshold.

The bell menu sets a network-wide latency warning threshold, initially 500 ms. A single Master check reaching the threshold triggers a warning. A link uses the mean of at least five readings over the last two minutes. Changes apply to subsequent reports even when notifications are off.

Incidents in the main list and in the detail view are grouped by start date in the device time zone. The count beside the date reflects the current filters. Each row gives the start and end times, duration and outcome. An end time marked “+1 d” falls on the next day.

### Balancers

Once Auto-select is enrolled, open **Servers → Network monitoring → Balancers** and select an entry. Active key counts and shares show the current distribution. Traffic shares cover the past hour by default. You can also choose 6 hours, 24 hours or 7 days. Each share is the sum of bytes for that exit divided by the total across the entry's exits for the period. A dash indicates missing readings or a zero total. Tap an exit to view charts. An exit without its own probe can show link statistics while its server load remains unknown.

The seven-day **Switches** history shows daily totals for records and key transfers. A row groups keys with the same direction and cause in one report. The clock gives the report time. A key can move more than once a day. A row with no available destination counts only towards the number of records.

Each balancer has a separate latency setting. On new entries, latency must stay above 500 ms for five minutes by default to cause a latency-based switch. Existing entries keep their saved thresholds, including 400 ms.

Use **Settings** to adjust the check interval, consecutive failures, latency and failed check thresholds, observation window, recovery period, idle timeout and number of top candidates. The probe receives changes in its next report response and confirms them on a subsequent report. Compare the requested and applied revisions while a change is pending.

By default a key keeps its exit for 30 minutes after its last connection closes. A recovered server does not displace active clients. Confirmed failure or prolonged poor service closes existing flows before switching exits. Clients may need to reconnect. If every exit is down, Auto-select connections are temporarily unavailable.
