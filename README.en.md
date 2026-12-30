<table align="center">
  <tr>
    <td align="center" width="300"><h1><a href="README.MD"><img src="https://github.githubassets.com/images/icons/emoji/unicode/1f1f7-1f1fa.png" width="32" height="32" alt=""><br>Русский</a></h1></td>
    <td align="center" width="300"><h1><a href="README.en.md"><img src="https://github.githubassets.com/images/icons/emoji/unicode/1f1ec-1f1e7.png" width="32" height="32" alt=""><br>English</a></h1></td>
  </tr>
</table>

<p align="center">
  <img src="vpn-description.en.png" alt="Yadreno VPN — subscription management, automatic payments and flexible plans" width="100%">
</p>

<h1 align="center">A Telegram bot for automating your VPN business with 3x-UI</h1>

<p align="center">
  <b>Accept payments, deliver subscriptions and manage users — while you sleep.</b>
</p>

<p align="center">
  <a href="#1--creating-a-vps-server">🚀 Create a server</a> •
  <a href="#2--installation-and-startup">🛠️ Installation</a> •
  <a href="#3--promotion-and-updates">📈 Promotion</a> •
  <a href="#4--using-the-bot">🤖 Guides</a> •
  <a href="#-questions-and-discussion">💬 Discussion</a>
</p>

---

## ✨ Features

The [separate admin Mini App](ADMIN_GUIDE.en.md#network-monitoring) lets you switch between networks on different Master panels, check each inbound and route, and view traffic and a week of incidents. It supports AmneziaWG, WireGuard, VLESS, Hysteria 2, Trojan, Shadowsocks and VMess. It requires the HTTPS site and one probe per reporting host.

The [Auto-select VPN balancer](YAADMIN_GUIDE.en.md#auto-select-vpn-balancer) adds one connection to the existing subscription. A dedicated Russian server chooses one foreign exit per key. Network monitoring shows traffic shares, load and switch history.

| 🛡 Bot features | 💳 Payments and finance |
| :--- | :--- |
| ⚡ **Installation and setup in 3 clicks** (our main advantage!)<br><br>🚀 **All popular protocols:** VLESS (Reality, WS, gRPC), VMess, Trojan, Shadowsocks<br>🎁 **Trial subscriptions:** a configurable free trial for new customers<br>📂 **Server groups and plans:** flexible subscription tiers, such as Basic and Premium<br>🌍 **Multiple servers in one subscription:** through a 3x-ui master panel and nodes<br>🔗 **Referral program (up to 3 levels):** rewards as bonus days or internal account credit<br>🎟 **Promo codes, promotional links and coupons:** discounts, campaign tracking and single-use codes<br>🔔 **Smart broadcasts and automatic notifications:** subscription expiry reminders<br>👥 **Full control:** server statistics, limit resets and key management directly in the Telegram admin panel | 💰 **Payment options:**<br>• 💳 **Cards:** YooKassa, Cardlink (Telegram), cardlink-web (website), WATA, Platega<br>• 🪙 **Cryptocurrency:** CryptoBot (USDT, TON and more)<br>• ⭐ **Telegram Stars and TG Payments**<br>• 🌐 **NOWPayments, Stripe, PayPal, PayTabs, MyFatoorah**<br><br>💱 **RUB/USD base currency:** one plan price with automatic amount calculation for payment methods<br>🛒 **Unified internal balance:** user top-ups are available through customization and are not enabled in the default menu<br>💎 **Split payments:** cover part of the price with account credit and pay the remainder using a convenient payment method<br>🔄 **Full automation:** subscription delivery and renewal with automatic retries if initial setup fails<br>📊 **Clear statistics:** detailed sales and revenue reports<br>👥 Individual referral multipliers for partners and manual balance management |

<br>
<h2 align="center">
  <a href="https://t.me/YadrenoAdmin_Bot">🚀 Order a turnkey installation from ₽500</a>
</h2>
<p align="center">
  <b>VPN server setup + VPN panel + sales bot, all connected and ready to work together!</b>
</p>
<p align="center">
  <sub><i>The service is performed automatically by the YadrenoAdmin AI agent, without the author's personal involvement. A successful result is not guaranteed.</i></sub>
</p>
<br>

## 🎥 Video tutorials and overviews

For a quick start and an introduction to the system's features, watch these tutorials by the author. **All videos are in Russian (Russian-language videos).**

* 🎛️ [**Your bot is installed. What should you set up first in YadrenoVPN?**](https://www.youtube.com/watch?v=_plVw1ynynw) — Follow along in a working bot's admin panel. See where to set prices, why a customer might not see the free trial button, and how to choose who gets a broadcast.
* ✨ [**Four ways to use the Telegram AI agent in six minutes**](https://www.youtube.com/watch?v=riXyrDivTa8) — Want a new page with buttons or a broadcast with a cover image? See what to ask the agent for in each chat, how to preview a broadcast before sending it, and where to request a server check.
* 💳 [**Take card and SBP payments in your bot with Platega**](https://www.youtube.com/watch?v=sP5sVtbxbXI) — Follow the store from application to approval. See what the author changed after review, then follow a test purchase from the Telegram payment button to Russia's Faster Payments System (SBP).
* 🤖 [**Turnkey VPN service: an AI agent does everything for ₽500**](https://www.youtube.com/watch?v=Bjb56K5FV0Q) — How to launch a VPN business automatically using our AI agent, which connects 3x-ui and the Telegram bot for you.
* 🌐 [**How Yadreno Admin builds a VPN across seven servers**](https://www.youtube.com/watch?v=vnn4oZ_Ff_k) — Watch several hours of the agent's work in 42 minutes. Follow the author's first request through to a working network as Yadreno Admin configures the servers and links them with tunnels.

---

## 1. 🚀 Creating a VPS server

**Recommended hosting:** [VDSina](https://www.vdsina.com/?partner=y7b4tz6w9mgf) — a 10 Gbps connection and one-click VPN installation.

- [4VPS](https://4vps.su/r/1JTpcS6HhHc7) offers a wide choice of locations and 5 free IP address changes. For each change, choose a subnet and receive a randomly assigned address. Use this link for a 10% bonus on your first top-up.
- [Play2GO](https://play2go.cloud/?ref_id=oW-KDwU6jmk) is my pick for a VPS on the tightest budget. I also recommend it for domain registration. Free WHOIS Privacy keeps the owner's contact details out of public searches.

### Step 2: Create a VPS server

1. In your VDSina account, click **"Создать сервер" (Create server)** and select **3X-UI VPN**.
2. Choose a **location** — for a VPN, a **data center abroad** such as Amsterdam or Frankfurt is preferable.
3. Choose a **plan** — the minimum configuration is enough to start:
   - **1 vCPU**
   - **1 GB RAM**
   - **10 GB SSD**

   > This is enough for approximately 20–50 simultaneous VPN users.

4. Click **"Создать" (Create)** and wait for the server to start, usually 1–2 minutes.
5. Once it is created, you will receive:
   - the server's **IP address**;
   - a **username**, usually `root`;
   - an **SSH password**;
   - a link to the 3X-UI VPN control panel, such as `https://[IP_ADDRESS]/secret/`.

## 2. 🛠️ Installation and startup

These steps are for Ubuntu 24.04. Connect to the server over SSH as root and run the following command.

```bash
bash <(curl -sL https://raw.githubusercontent.com/plushkinv/YadrenoVPN/main/install.sh)
```

1. Select **1) 🚀 Установка (Installation)**.
2. Choose a language with ↑/↓ and press Enter. In a basic terminal, enter the language number. Russian is highlighted first. The bot, admin panel, website and Mini App will use this language. You can only choose it during installation.
3. Enter your bot token and your Telegram ID. The installer will set up and start the bot.
4. When you see **✅ Установка завершена! (Installation complete!)**, open your bot in Telegram, send `/start` and select **⚙️ Админ-панель (Admin panel)**.

For a routine update, open **Настройки бота → Техничка → Обновления (Bot settings → Maintenance → Updates)**. If Telegram is unavailable, run the same command over SSH and select **2) 🔄 Мягкое обновление (Soft update)**. For overwrite and rollback instructions, see the [administrator guide](ADMIN_GUIDE.en.md#updates).

## 3. 📈 Promotion and updates

### Automatic marketing

Add the [Ya.Footer](https://yadreno.ru/footer/) bot to your Telegram channel. It automatically adds a button or link to your VPN bot to each of your posts. This can significantly increase your sales! 🚀

### Keeping up with updates

Subscribe to the [Ядрёно.ру](https://t.me/YadrenoRu) channel for bot updates, new features and bug fixes. We recommend checking for updates regularly and installing them through the bot's admin panel.

---

## 4. 🤖 Using the bot

Detailed information about the admin panel and the built-in agent is available in separate documents:

👉 **[Administrator guide](ADMIN_GUIDE.en.md)**

👉 **[YaAdmin / Yadreno Admin guide](YAADMIN_GUIDE.en.md)**

---

## 💬 Questions and discussion

Example of a working bot: https://t.me/Yadreno_VPNbot

For questions about the bot or its deployment, contact https://t.me/YadrenoAdmin_Bot — it can answer your questions and install everything for you!

For human support or suggestions about the bot's development, join the private chat through https://t.me/YadrenoAdmin_Bot.

_The chat also covers:_

- advertising;
- improving protocol configuration;
- working around allowlists;
- and much more.

---

## 👤 Author and support

**Developer:** [Plushkin Blog](https://t.me/plushkin_blog)

I am raising funds to develop an MMORTS game with a fair economy and no pay-to-win. Players will not be able to buy anything from the game's author: no exclusive items or unlimited resources for wealthy players.

Your support is much appreciated — even ₽100 helps. Every contribution counts! ;)

💳 **Russian bank cards:** https://yoomoney.ru/fundraise/1GJ73GGRJBC.260318
💰 **USDT (TON/BSC/ARBITRUM):** https://t.me/Ya_SellerBot?start=item-40
