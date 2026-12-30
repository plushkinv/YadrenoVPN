# Yadreno Admin: built-in agent guide

The built-in Yadreno Admin agent helps you maintain your server, edit bot pages and prepare broadcasts. To manage the bot through its menus, see the [administrator guide](ADMIN_GUIDE.en.md).

## Sending a long task

In an open chat, send up to five text messages less than two seconds apart. The bot combines them into one task with a blank line between parts. An exact repeat counts once and does not restart the timer.

The bot submits the task two seconds after the last new part or immediately after the fifth. Once processing starts, wait for the reply before sending a follow-up.

If you cancel, leave or switch modes, the bot tells you that the text was not sent. Commands, key entry, files and voice messages are handled separately. If the bot restarts before processing begins, send the task again.

For a long page or broadcast task, send `/yaa` without text. Wait for the prompt, then send the parts. A `/yaa` command with text submits immediately.

## Language and text customization

To reveal a hidden payment card, ask: “Show Stripe in administrator payment
settings” or “Show Ya.Seller settings.” The agent changes only card visibility.
Then enter credentials and enable the method through the ordinary admin panel.
“Hide Stripe in administration” does not disable customer payments or checks of
existing invoices. Initial visibility follows the installation language; an
explicit agent setting overrides it. A full customization reset restores initial
visibility while keeping credentials and method enablement.

Ask “Which payment methods are available in the bot and Mini App, and which are
available on the website?” To rename a method, specify the channel and screen.
For example, “Label cardlink-web ‘Pay by card’ for website purchases and
renewals.” The original Telegram Cardlink has its own caption.

To change bot text, open the page and send `/yaa`. For the website or Mini App, tell the Customizer which screen to edit and give it the new text. It uses the installation language by default. If the site already offers a language choice, the Customizer updates the label in every language available to visitors. To add a language selector, list the languages you want. Check the preview and publish the result. The choice applies only to the website. Bot updates preserve your translations and unpublished edits.

## When the required knowledge base is not ready

If the agent reports that the knowledge base is unavailable after an update, forward the full message to Yadreno Admin support. Once support confirms it is ready, send your request again. You can keep your existing access key.

## Choosing the right tool

The built-in agent has four separate tools:

| Tool | Purpose | When to use it |
| --- | --- | --- |
| **`/yaa` on a user page** | Edit the open page | When the screen to change is already in front of you |
| **`/yaa` in Broadcast** | Prepare a broadcast and its audience | When drafting or revising a broadcast |
| **🤖 Yadreno Admin — «Админ» (Admin)** | Administer the server hosting this bot | When checking, configuring or repairing a running service |
| **🛠 Кастомизация YadrenoVPN — «Кастомизатор» (Customizer)** | Customize this bot, website and Mini App | When making lasting interface or user-workflow changes |

Open **🤖 Yadreno Admin** for a Russian-language video that shows the four agent modes and helps you choose one for your task.

During testing, only administrators of `@Yadreno_VPNbot` see **Админ-панель → Маркетинг → 📊 Статистика (Admin panel → Marketing → [Statistics](ADMIN_GUIDE.en.md#statistics))** in a private chat with the HTTPS site enabled. Customer site themes do not affect these reports.

To stop the current request in either the Admin or Customizer chat, send `/cancel`.

### Core editing

Open **🧩 Расширения (Extensions)** in the main admin menu. **Редактирование ядра (Core editing)** controls what you allow the Customizer to change.

- **Запрещено (Forbidden)** is the default. The Customizer can edit the interface, settings and user extensions.
- **Разрешено (Allowed)** also lets the Customizer edit the program itself. Such changes may complicate bot updates.

The setting takes effect immediately, including for `/yaa` and the Mini App editor. **🤖 Yadreno Admin** has separate access to the server's files when carrying out your requests.

## First connection

**🤖 Yadreno Admin** and **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** are in the main admin menu. `/yaa` uses the same access.

If the agent is not connected:

1. Open [@YadrenoAdmin_Bot](https://t.me/YadrenoAdmin_Bot).
2. Under **Профиль (Profile)**, create an access key for YadrenoVPN.
3. Return to your bot, press **🔑 Указать api_key (Set api_key)** and send the key. Send only the key on one line, without quotes, a caption, explanations or embedded spaces.

If the bot moved to another server and the old key is no longer accepted, create a new key and press **🔑 Заменить api_key (Replace api_key)**.

For **«Ключ Yadreno Admin повреждён» (Yadreno Admin key is damaged)**, press **🔑 Заменить api_key (Replace api_key)** and send the full key on one line.

If the report has a **▶ Продолжить (Continue)** button, press it to resume the task. If the agent offers to continue and there is no button, send the literal `продолжай` in the same chat. **🚪 Выйти (Exit)** opens the bot's home page. The report stays in the conversation. When leaving the broadcast editor, you can save or discard the draft.

## Images from the agent

Ask, for example, “Draw a cover for the summer promotion.” Telegram shows the cover as a photo. Select **Download original** to get the finished image at full quality. When you ask for several variants, each photo has a position, title and short code. Follow up by text or voice with “Put the second one on the help page”, or use its title or code. In the Web editor, use **Download** beside the filename.

You can specify the destination in the same request, for example “Create a cover and put it in my broadcast draft” or “Draw an illustration for the help page and add it to that page.” Preview the broadcast and launch it with the usual button. For a website, ask the agent to add the image to the design, check the preview and apply the changes when ready.

## Voice messages and audio recordings

All four tools accept voice messages and audio recordings. In **Админ (Admin)** and **Кастомизатор (Customizer)**, open the appropriate chat and send voice. For a page or broadcast, send `/yaa` without text; the bot asks what you want to do. Then send voice, a recording or text. The agent does not start before that message. **⬅️ Назад (Back)** closes input.

A voice message is treated as your request. An ordinary audio recording, including one sent as a file, is material for analysis: add the task in its caption or describe it in the conversation. The agent asks for clarification if the task is unclear.

OGG/Opus and WAV are supported up to **10 MB per file**. The bot shows transcription status, then the agent's answer. A full transcript is not posted automatically; request it separately if needed. Ordinary cancellation and status checking become available once processing starts. A voice request to the broadcast editor prepares a draft; sending still requires separate confirmation.

## 1. `/yaa` — current-page editor

### Purpose

Open a user page and send `/yaa`. The agent will know which screen you mean. You can also name another page in the same request or ask for changes across several bot and website screens.

### How to use it

1. Open the page to change.
2. Send `/yaa`, wait for the bot's invitation, and describe the result using text, voice or an audio recording. You can also send `/yaa` together with the task text immediately.
3. After the first answer, continue with ordinary messages; there is no need to repeat `/yaa`.

To replace media, attach a photo, video or GIF with the command and explain what to do in its caption.

### Starting a new conversation with `/yaan`

Send `/yaan` with a task to start a new conversation and submit the request immediately. Without text, it opens a new conversation and invites you to describe the task. If the agent is busy, wait for the result or cancel the current task, then send the new request again.

### Sending website images from Telegram

Attach an image in the Customizer chat or with `/yaa`/`/yaan` and describe where it belongs. You do not need to open the target web page first. The web bar and Telegram offer the same Customizer capabilities, but their conversations stay separate. Uploaded files remain available for seven days; a copy placed on the website survives independently of the temporary original.

### What you can request

- rewrite or shorten the open page's text;
- replace or remove media;
- rename, show, hide or reorder available buttons;
- change a button's color, icon or link;
- assign different colors to individual plans or servers on the open page;
- give the page the desired style.

Examples:

- `/yaa shorten the heading and make the text friendlier`;
- `/yaa rename the «Купить ключ» (Buy key) button to «Connect VPN»`;
- `/yaa make the support button green and link it to @my_support`;
- `/yaa on this page, make the «Месяц» (Month) plan blue and «Год» (Year) green`;
- `/yaa put this photo on the current page`;
- `/yaa remove the media and keep only text`.

### Tool boundaries

To change another page, name it in your request or open it and send `/yaa` there. You can also use the **Кастомизатор (Customizer)** chat. Changing a button's label or color preserves its action.

To place a button next to Home, ask for that position. Home can appear in different rows on different pages. Buttons with different display conditions can share a position. An application's button appears only once the application is active and its action is available.

The bot shortens button labels longer than 64 characters. With placeholders, the displayed length depends on each user's data. Payment buttons keep the full amount.

If you customized the sign-in page, ask the Customizer, for example, “Add Telegram sign-in alongside phone and password and keep the current design.” First configure sign-in in @BotFather and enable it in the admin panel. Follow the steps in the [administrator guide](ADMIN_GUIDE.en.md#web-and-mini-app-everyday-settings).

The same Customizer can change the hidden phone-account name list: “Replace names for new accounts without Telegram with Northern Wind, Quiet Harbor, Polar Star.” At least three distinct nonempty names are required; language and word count are unrestricted. The list applies immediately to future assignments. An assigned name survives phone, password and list changes; after linking Telegram, the Telegram name is displayed. Customization reset does not change the list. For a saved custom design, ask separately to display the assigned name on the account card while preserving the design.

## 2. `/yaa` — broadcast editor

### Purpose

Under **Маркетинг → Рассылка (Marketing → Broadcast)**, `/yaa` opens a separate broadcast editor instead of the page editor. It works with the current draft and understands that section's audience settings.

### Editor capabilities

- write a broadcast from scratch;
- shorten, rewrite or change the text's style;
- prepare a photo caption;
- add or replace a photo;
- create an ordinary poll or quiz;
- select recipients from described conditions;
- prepare content for preview, saving or sending.

Recipient conditions can be combined and apply simultaneously. Asking for a broadcast “to everyone” clears earlier selected conditions.

Examples:

- `/yaa prepare a message for users who took a trial and never purchased`;
- `/yaa write a short, friendly announcement about new plans`;
- `/yaa include each recipient's personal referral link`;
- `/yaa shorten this text and add a few emoji`;
- `/yaa create a poll about support quality`.

After the first request, continue normally: `make it shorter`, `change the heading`, `add a photo`, `show it only to users who bought a subscription`. Voice and audio recordings also work. To start with voice, send `/yaa` without text in Broadcast and wait for the invitation.

Page placeholders work in text and photo captions: `%user_name%` is the recipient's name and `%referral_link%` their personal referral link. For example:

```text
Hello, %user_name%! Your link: %referral_link%
```

With fictional data:

```text
Hello, Anna! Your link: https://t.me/ExampleBot?start=ref_demo
```

The bot inserts each recipient's personal data at send time; previews and **🚀 К запуску (Prepare to send)** show your own data. Referral links require the referral program to be enabled. Specific key or payment values are empty without a related event. Polls remain shared by all participants.

For a key-specific notification, `Key: %key(field=name)%` can show `Key: Home`. `Days left: %key(field=days_left)%` shows whole days, such as `Days left: 2`. `%key(field=time_left)%` shows days, hours and minutes, such as `2 дн., 13 ч., 29 мин.` with Russian labels. `Until: %key(field=expires_at)%` shows a date, such as `Until: 2030-01-03`. Older names still work in saved texts. See more examples in the [administrator guide](ADMIN_GUIDE.en.md#placeholders-what-to-write-and-what-the-user-sees).

### Drafts and sending

On **Рассылка (Broadcast)** send `/yaa` and describe the buttons you want under the text or photo. Try “Place Buy and Help side by side and make Buy green” or “Add a button to my promo page and keep it in the list for future broadcasts.” You can supply a link, including `%referral_link%` for each recipient’s personal referral link. Preview the result and save the draft.

Sending keeps your selection. Switching off an added button removes it unless you asked to keep it in the list. You can re-enable a saved button under **🔘 Инлайн-кнопки (Inline buttons)**. Home buttons update automatically except for fields you changed for broadcasts. Ask “Use the home page color for Buy again” to resume automatic updates. The home page stays unchanged. Polls go out without buttons.

The editor always works through a draft and never sends a broadcast itself. Even “send to everyone” only prepares content for launch.

Actions below the editor's response:

- **👁 Превью (Preview)** — view the broadcast as a Telegram message;
- **💾 Сохранить (Save)** — apply the draft and continue;
- **🚀 К запуску (Prepare to send)** — save the draft and open the final preview;
- **🚪 Выйти (Exit)** — close the editor.

Actual sending starts only after separately pressing **✅ Разослать N (Send to N)** on the final screen. Changes to content, buttons, conditions or recipient count require renewed confirmation.

### Tool boundaries

The editor handles the current draft and broadcast settings. It does not change bot pages, automatic messages or server operation. Use the **Кастомизатор (Customizer)** for lasting user-message changes.

## 3. «Админ» — administering the current server

### Purpose

**🤖 Yadreno Admin** is a general administrator for the server hosting the current bot. It diagnoses, configures and maintains the running VPN service.

The built-in Admin is already on that server; you do not need to provide SSH access to the same machine.

### Tasks you can delegate

- check the bot, server and VPN panel;
- find and explain log errors;
- investigate failed key issuance or payments;
- help with users, keys, subscriptions and payments;
- configure or restore connected services;
- perform maintenance and verify the result;
- analyze an attached log, photo or document.

Examples:

- `Check the bot's status and explain whether there are any errors now`;
- `Find why key issuance stopped and fix it`;
- `Review the logs after the update and explain the problem in plain language`;
- `Check the VPN-panel connection and restore it`;
- `Check why this user's payment did not complete`.

In the same chat, ask “Restore the Platega API base URL to `https://api.payplatform.cc`” or “Allow 10 seconds to connect and 30 seconds per attempt for all payment APIs.” The total includes connection time. Changes take effect without restarting the bot.

### The single-server boundary

The built-in Admin serves **only the server hosting this bot**.

To administer another server or several servers, **use the main agent** [@YadrenoAdmin_Bot](https://t.me/YadrenoAdmin_Bot). Do not use the built-in agent as a control center for other servers.

Admin is not intended for page design or user-interface development. Use the **Кастомизатор (Customizer)** or contextual `/yaa` instead.

## 4. «Кастомизатор» — customizing this bot

### Purpose

**🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** changes the appearance and user-facing capabilities of this particular bot. It is not server administration or incident recovery. Its result is a bot that looks or behaves as your project requires.

The **🛠 Кастомизация YadrenoVPN (YadrenoVPN customization)** screen has two Russian-language videos. The first shows how to design matching screen covers with voice prompts. The second shows how to give every button emoji from the same Premium set.

### Customizer capabilities

- change text, media, buttons and presentation throughout the user interface;
- create informational pages and connect them with buttons;
- change navigation and user-section placement;
- translate the user interface into another language;
- customize messages and automatic notifications, including remaining subscription time in days, hours and minutes;
- set how many hours after registration an unattributed user can follow a referral link;
- add supported user workflows and local capabilities;
- request text, IDs or numbers, including decimal amounts, through ordinary messages and ask several questions sequentially;
- configure automatic actions after payment or a trial, including conditions based on purchase history and the inviter;
- create and activate promo codes and coupons within user workflows;
- apply direct discounts with prices shown during plan selection;
- create workflows that safely debit a user's balance and open a built-in support request;
- start a new support conversation with a selected user through a user workflow, retaining ordinary replies and operator assignment;
- customize an administrator's incoming support card: text, media, buttons and conditions for request-specific actions;
- add key purchase or replacement buttons at a chosen place in the menu
- create workflows that link a newly purchased key to a selected subscription belonging to the same user, or manage existing links between that user's keys;
- change several related screens together so they remain consistent.

For **📱 Мои устройства (My devices)**, the Customizer can change page text, button labels, device-row formatting and empty-list/error messages. Only the administrator switches **IP-адреса / Устройства (IP addresses / Devices)** under **Настройки бота (Bot settings)**; the Customizer does not enable the mode or bypass the 3X-UI version check.

Individual plans and servers can have different colors. Colors belong to a specific screen, so purchase and renewal can differ. List all relevant screens when requesting matching colors. Renaming or reordering a plan or server preserves its color.

Keys, devices and eligible subscriptions differ per user. These lists support one shared button color per page, not individual item colors.

Examples:

- `Translate the bot's entire user interface into English`;
- `Create a Service rules page and add a button on Home`;
- `Shorten purchase messages and give all buttons a consistent style`;
- `Add a balance top-up button to the user's profile and design the complete workflow`;
- `In my workflow, first request the recipient ID as a normal message, then the amount, then show confirmation`;
- `Add an exchange of 500 rubles from balance for a certificate, and open a built-in support request after the debit`;
- `Change the buttons below the administrator's reply in built-in support`;
- `Add a status and a Close request button to the administrator's incoming request card`;
- `Create a separate page with additional trial offers`;
- `Allow referral attribution within 24 hours of registration`;
- `Add a purchase button for the «Пакет трафика» (Traffic package) plan to my page, then after issuance ask which of the user's subscriptions it should join`;
- `Create a linked-subscriptions management page: show the user's keys and let them attach or detach an additional key`.

You do not need to explain implementation. Describe the desired user outcome; the Customizer chooses a suitable safe approach.

Incoming support cards are customized in this chat. Specify administrator actions and when their buttons should appear. The user's original text or file arrives separately; saved changes apply to new cards.

A custom linking workflow does not require a predefined lookup group. The Customizer can connect one user's keys from any groups in a chosen direction and create several such links.

### Telegram bottom buttons

Ask the Customizer: “Add ‘🏠 Start’, ‘🔑 My keys’ and ‘💬 Support’ buttons below the input field, while keeping ordinary page buttons.” You can change labels, rows and mappings to existing user commands, including loaded extension commands. Administrator commands are unavailable for this keyboard.

If your bot can use custom emoji, ask “Add the Pulsar key with ID
`5348414987209582762` before the label on the ‘My keys’ bottom button.”
To replace it, send another emoji or its ID. To remove it, ask “Remove the icon
from the ‘My keys’ bottom button.” The button will still open the key list.

The keyboard appears on the next `/start`. The bot sends a separate keyboard message and retains it in the chat. Its text is customizable, for example: “⌨️ Keyboard ready. Choose a command below.” Each new `/start` sends this message again; navigating Home by button does not repeat it. No restart is needed. A button acts like its command, including during data entry. Manually sending the identical label also invokes that command.

To stop installing the keyboard, ask to clear the bottom-button setting. An already displayed keyboard is not explicitly removed, and its previous labels stop being interpreted as commands. Full customization reset clears the same setting. By default no bottom keyboard is configured and there are no extra messages.

### Customizer boundaries

In input workflows, any ordinary bot button or command cancels the current question. The chosen action may immediately ask another question. External-link, copy and Mini App launch buttons do not cancel input. Unfinished conversations do not survive a restart; users start the workflow again.

For a strictly single-use discount, request automatic coupon issuance and application so the user need not type a code. A direct “discount until first payment” condition is checked when an invoice is created, so several invoices created beforehand may receive that discount.

The Customizer:

- works only with this bot;
- does not administer the server or VPN panel;
- does not perform one-off operations on a particular user, key or payment;
- does not bypass security, payment or data-preservation rules;
- does not link keys belonging to different users, a key to itself, or links forming a cycle;
- can link keys without asking you for subscription URLs or VPN-panel credentials
- leaves the choice of limit mode to the administrator and device management to the user on the key card
- does not replace Admin for incident diagnosis or server-state analysis.

You can ask the Customizer to perform an action after a key is issued. If the bot restarts during a purchase, the action can resume after issuance. If the additional action fails, the payment and the issued key are preserved.

The Customizer can also add a separate video tutorial immediately after the QR code for a newly purchased or trial subscription. Provide the video and desired text. Simply reopening a key does not trigger it; specify whether delivery errors should be retried. A separate notification can target someone else, such as a referrer or administrator. Explicitly describe the recipient and content.

You can configure a message when a particular key becomes inactive because its time or traffic is exhausted. Describe the text, recipient and extra conditions, such as sending only when the user has no other active keys. The reaction runs once per continuous inactive period; after access is restored, the key can become inactive again. This is separate from ordinary reminders about upcoming expiry.

Through the Customizer, set how many inactive days precede deletion from the panel and how many precede deletion from the bot. Both delays treat time and traffic exhaustion equally. If the key regains valid time and available traffic before deletion, the previous countdown resets.

Ask for a delayed action after a duration or on a specific date. For example: “Three days after registration, remind the user about a subscription if they have not bought anything,” or “Three days after key expiry, check for active subscriptions and send an offer if appropriate.” Specify timing, conditions, recipient and text. Saved tasks survive bot restarts; overdue tasks run after startup. Check their state in extension diagnostics. Full customization reset stops unfinished tasks.

For one open screen, `/yaa` is convenient. For several parts of the bot or a new user workflow, use the Customizer.

## Returning to default customization

For a full reset, send `/custom_reset` as an administrator, review the preview and confirm with the exact phrase displayed by the bot (`СБРОСИТЬ КАСТОМЫ` in Russian). This restores the original Telegram and Web/Mini App appearance for the installed bot version. The published design, unpublished edits, selected design and initial theme are reset.

The bot creates backups first and reports their locations. Users, subscriptions, payments, website connection, domain and HTTPS are preserved. Reload the website or reopen the Mini App after success. On error, the report shows completed stages; reset may have applied partially. **«Новый чат» (New chat)** clears only the conversation and does not replace this command.

The backup lets you restore bot data and continue editing the design. When moving servers, set up the server environment and HTTPS certificates separately.

## Managing conversations

Each of the four tools has its own conversation. Page-editor, broadcast-editor, Admin and Customizer contexts are not mixed.

Main buttons:

- **🆕 Новый чат (New chat)** — start without previous conversation context;
- **🔑 Заменить api_key (Replace api_key)** — connect a different access key;
- **❌ Отмена (Cancel)** — stop the running task;
- **🔄 Ну чё там? (Any update?)** — request current task status or the last answer;
- **📄 Открыть ответ (Open answer)** — open the full answer if supplied;
- **🚪 Выйти (Exit)** — close the current conversation screen and return to the menu.

## Writing requests

Use ordinary language and explain:

- what is happening or what should change;
- where it should work;
- the desired result;
- what must remain unchanged.

For example:

`On the purchase page, replace the long description with a short one, but keep the existing buttons.`

`Check why keys are not issued after the update. Explain the cause first, then fix it and verify the result.`

`Create a section with iPhone and Android instructions and link to it from Help.`

Technical implementation instructions are unnecessary; a clear goal and expected result are enough.

## When a request does not start

- For **«Ключ Yadreno Admin повреждён» (Yadreno Admin key is damaged)**, press **🔑 Заменить api_key (Replace api_key)** and send only the key on one line, without quotes or explanation. The task is not submitted and has no cancellation or status buttons.
- If the key is rejected or revoked, create another in [@YadrenoAdmin_Bot](https://t.me/YadrenoAdmin_Bot) and press **🔑 Заменить api_key (Replace api_key)**.
- If the agent reports a plan restriction or quota, check your profile in the main Yadreno Admin bot.
- For temporary connection errors, retry later.
- In Telegram, status and cancel buttons appear only for tasks that actually started.

### Shared rules for the website and bot

When switching editors, select **Migrate my site** in the update message. The Customizer uses the published version to prepare a draft. Continue the conversation with **Refine with the agent**. Visitors see the existing site until you confirm publication. Migration and further edits consume tokens from your key. Contact [@plushkinva](https://t.me/plushkinva) for reimbursement. See the [administrator guide](ADMIN_GUIDE.en.md#switching-to-the-new-site-editor).

To finish the migration, open **Bot settings → Maintenance → Updates** in Telegram. When the result is ready, review it and select **Publish and unlock updates**. After confirmation, reopen the editor for regular changes.

Describe what website visitors should see and be able to do, including visitors without Telegram. The website and bot pages can be styled separately. For website correspondence, connect a support module. Requests appear in shared support and the customer receives replies on the website. Connect the domain and HTTPS through the installer menu.

To change the account area's name or avatar, update the bot profile in @BotFather. Allow up to five minutes and refresh the account area. For a custom header or colors, describe them to the Customizer.

Open the Mini App from the admin panel in a private chat with the bot. The **Редактор (Editor)** bar above the bottom menu shows the page name. Only administrators see it. Enable **Предпросмотр (Preview)**, then press the page name or up arrow to open the editor. The down arrow collapses it. To return to the live account area, switch preview off or select **Выйти из предпросмотра (Exit preview)**. If an edited page stops opening, you can still ask the editor to fix it.

Open the gear menu to choose a preview page, scenario and theme. Preview subscriptions and orders use sample data. Plans and trial offers are your own. With the stock interface, you can try three designs here. **Сохранить оформление (Save design)** shows your choice to all users. **Отменить и выйти (Cancel and exit)** keeps the previous design. After publishing your own design, you will see **Свой дизайн (Custom design)**. Use **Применить (Apply)** to publish an agent draft separately.

The standard account area's default client is Happ. Users can select another for their device, including INCY. Selection opens the client description, official downloads and instructions. **«Добавить в …» (Add to …)** opens a separate HTTPS handoff page for the chosen app. The browser may require another **«Открыть» (Open)** click. With Web/Mini App enabled, request the same button on the bot's subscription-delivery page. The generated URL is private like the subscription; account-area styling does not remove the launch page. **«Как подключиться» (How to connect)** opens instructions; **«Назад» (Back)** returns to the originating screen. Describe the desired app list, order, installation links or presentation to the agent; these belong to account-area design.

On compact Home, select a subscription with the arrow beside its name. Opening a card from **«Подписок» (Subscriptions)** does not change the Home selection; it is marked **«На главной» (On Home)**. A plan already includes validity and limits, with no separate duration selection. The three ready-made designs share one structure and open the editor from the bottom bar. Ask the agent to change layout or labels while preserving familiar actions and return navigation. A bot update does not automatically replace saved custom design with a newer stock design.

Type a request, attach files with the paperclip or press the microphone. **Стоп (Stop)** ends recording. You can listen to it, delete it or send it. Collapsing the editor stops the recording and keeps text and attachments. For a microphone error, choose **Проверить снова (Try again)** or **Написать текстом (Write text)**. Select **Отправить (Send)** and follow the request status.

The paperclip accepts images, text and Markdown, configurations, source files and OGG/Opus/WAV audio. Combine text, files and one microphone recording, or send files alone. Up to five files total, including voice, are accepted at 10 MiB each. Remove attachments individually; they clear after message acceptance. Paste images, screenshots or files with Ctrl+V/Cmd+V on desktop or **«Вставить» (Paste)** on mobile. They appear in the same attachment list and are sent only by pressing Send. If Telegram or the browser does not provide the clipboard file, use the paperclip. Ordinary text pasting is unchanged; both methods share the same file limits. To place your image, attach it and describe the destination. The temporary original is deleted after seven days; the copy saved in the design remains.

Preview is available before connecting an agent. To edit the design, connect the Yadreno Admin Customizer. Ask “show it without applying” and review the draft. To publish the version you see, press **Применить (Apply)** and wait for **Применено (Applied)**. If the connection drops, press **Обновить статус (Refresh status)**. You can also ask the agent to edit and publish the design in one request. Working edits are saved automatically.

**«Обновить статус» (Refresh status)** and **«Новый чат» (New chat)** are in **«…»**. Stop appears for an active task. New chat returns preview to the published version while preserving your typed message and working changes. A stop acknowledgement does not mean changes were rolled back. Closing the bar does not cancel an accepted task. If preview is unavailable, retry loading or open the currently published version without losing input.

Preview works without a new draft: before the first task, after an ordinary answer or after cancellation, the opened version remains visible. Absence of a draft is not an error. **«Черновик»/«Применено» (Draft/Applied)** refers to the displayed version. If a draft is outdated or its files unavailable, the editor explains why; it cannot be applied.

Temporary connection loss shows a small icon beside settings. Click or hover to read the explanation. The page, typed text, files and recording remain. Connectivity is checked automatically; after successful refresh the icon disappears, without repeating the task.

If you see **«Не удалось подтвердить отправку. Запрос мог быть принят» (Could not confirm sending. The request may have been accepted)**, press **Проверить статус (Check status)**. Your text, recording and files stay in the editor. If the outcome is still unknown, you can select **Отправить повторно (Send again)**. This may create a second task.

The web-editor conversation is shared by the installation's administrators but separate from the ordinary Customizer chat and bot-page editing.

The web editor, the Customizer chat and `/yaa` can all edit the same design. To discard unpublished edits or restore a design from the past seven days, tell the agent which result you want. Restoring a design preserves payments, subscriptions and VPN settings. If the restored design cannot be applied, users continue to see the live site.

For example, ask “Add a form to send a PDF receipt to support.” Website and Mini App forms can accept files up to 20 MiB, including attachments without a message. Payment still needs to be verified separately. Uploaded files are kept for seven days. If you need longer storage, say so in your request. These files are excluded from bot backups.

To test sending a real file, sign in to an account in preview. If the form rejects a file of an allowed size after an update, rerun **Подключить сайт и Mini App — домен и HTTPS (Connect website and Mini App — domain and HTTPS)** in the installer. If an external proxy handles HTTPS, give the setup report to its administrator.

If the editor reports a technical error, give support the message and diagnostic ID. The same ID identifies the details in the bot log.

## Network monitoring

In YadrenoAdmin, open **YadrenoVPN → Ready-made scenarios → VPN network monitoring**. You can also tap the scenario name in the VPN bot’s **Подключите сеть (Connect your network)** prompt to open the same preview. To start, you need a plan that includes network expansion and SSH access to the Master. The agent checks each entry and exit, asks about ambiguous links and requests access to the remaining servers. This works with existing YadrenoVPN and compatible 3x-UI deployments, including multiple exits per entry.

YadrenoAdmin installs one probe per machine, even when it combines Master, entry and exit roles. It checks each configured inbound and route separately and reports to your VPN bot. Supported protocols include AmneziaWG, WireGuard, VLESS, Hysteria 2, Trojan, Shadowsocks and VMess. Client checks use dedicated monitoring credentials.

If one bot serves multiple Master panels, connect them one at a time. For each additional Master, start **VPN network monitoring** again in YadrenoAdmin and specify the same bot. Existing networks keep their checks and history. If the installed version supports only one network, update the VPN bot first. During network expansion the agent adds checks only if monitoring is already set up for that Master.

You can also ask for monitoring in a regular **YadrenoVPN** skill chat. When replacing a server, identify the node it takes over. For example, “Replace the Netherlands exit, keep its monitoring history and verify every entry that uses it.” Replacing a probe requires no access to the former machine. If interrupted, ask the agent to check fresh reports and finish the remaining hosts.

You can also opt in when creating a network. If the website is disabled, the agent shows the proposed changes on the Master domain and asks before publishing the customer portal. When you expand a monitored network, the agent adds the new pairs. Administrator alerts start disabled.

In your VPN bot’s private chat, open **Admin → Servers → Network monitoring**. The [administrator guide](ADMIN_GUIDE.en.md#network-monitoring) explains what each check measures.

## Auto-select VPN balancer

In a compatible version of YadrenoAdmin, open **YadrenoVPN → Ready-made scenarios → Auto-select VPN balancer**. You need an existing 3x-UI Master, YadrenoVPN Web over HTTPS, foreign exits and a dedicated Russian VPS with its own IP and domain. Prepare SSH access to the Master, the new VPS and any nodes that need connecting. If the VPS is already in use, the agent lists affected services and asks for separate approval.

Enter the domain, complete the SSH form and describe any preferred servers or protocols. The agent selects one route per exit using its existing tunnel or cascade. You can opt in standalone foreign VPN nodes without a Russian entry. Network-wide monitoring is optional.

After verification the existing subscription gains an Auto-select connection alongside the fixed locations. Each key uses one exit until idle or failover. See [network monitoring](ADMIN_GUIDE.en.md#balancers) for settings and charts.
